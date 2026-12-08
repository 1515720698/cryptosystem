"""HTTP B/S server for the Commercial-Crypto Electronic Document System."""
from __future__ import annotations

import json
import mimetypes
import re
import sqlite3
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import services
from .audit import query_audit_logs, verify_audit_chain
from .auth import AuthError, PermissionDeniedError, authenticate_user, get_session_user, logout_user, require_permission
from .config import DB_PATH, DEFAULT_HOST, DEFAULT_PORT, WEB_DIR
from .crypto_module import CryptoError, CryptoModule
from .db import get_connection, init_db


class AppContext:
    """Shared application state with thread-local SQLite connections."""

    def __init__(self, db_path: Path | None = None, crypto: CryptoModule | None = None) -> None:
        self.db_path = db_path or DB_PATH
        self.crypto = crypto or CryptoModule()
        self._local = threading.local()
        conn = get_connection(self.db_path)
        init_db(conn, self.crypto)
        conn.close()

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = get_connection(self.db_path)
            self._local.conn = c
        return c


def make_handler(ctx: AppContext):
    """Create a request handler bound to AppContext."""

    class EdocHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            # Quiet standard console noise; actions go to SM3-chained audit_logs
            pass

        def _client_ip(self) -> str:
            return self.client_address[0] if self.client_address else "127.0.0.1"

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except Exception as exc:
                raise services.ServiceError(f"请求 JSON 格式无效: {exc}") from exc

        def _send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_static(self, rel_path: str) -> None:
            clean = rel_path.lstrip("/") or "index.html"
            target = (WEB_DIR / clean).resolve()
            if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "资源不存在"})
                return
            mime, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _current_user(self) -> dict:
            auth_hdr = self.headers.get("Authorization", "")
            token = auth_hdr[7:].strip() if auth_hdr.startswith("Bearer ") else ""
            user = get_session_user(ctx.conn(), token)
            if not user:
                raise AuthError("未登录或会话已过期，请重新登录")
            return user

        def _dispatch(self, method: str) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}

            if method == "GET" and not path.startswith("/api/"):
                self._send_static(path)
                return

            conn = ctx.conn()
            crypto = ctx.crypto
            ip = self._client_ip()

            try:
                if method == "GET" and path == "/api/health":
                    self._send_json(HTTPStatus.OK, {"status": "ok", "engine": crypto.engine_info()})
                    return

                if method == "POST" and path == "/api/auth/login":
                    data = self._read_json()
                    res = authenticate_user(conn, crypto, data.get("username", ""), data.get("password", ""), ip)
                    self._send_json(HTTPStatus.OK, res)
                    return

                user = self._current_user()

                if method == "POST" and path == "/api/auth/logout":
                    auth_hdr = self.headers.get("Authorization", "")
                    token = auth_hdr[7:].strip() if auth_hdr.startswith("Bearer ") else ""
                    logout_user(conn, crypto, token, user, ip)
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return

                if method == "GET" and path == "/api/auth/me":
                    self._send_json(HTTPStatus.OK, {"user": user})
                    return

                if method == "GET" and path == "/api/meta/dicts":
                    dicts = [d for d in services.list_data_dicts(conn) if d["enabled"]]
                    self._send_json(HTTPStatus.OK, {"items": dicts})
                    return

                if method == "GET" and path == "/api/meta/receivers":
                    self._send_json(HTTPStatus.OK, {"items": services.list_receivers(conn)})
                    return

                # --- Document Routes ---
                if method == "GET" and path == "/api/docs":
                    box = qs.get("box", "outbox")
                    perm_map = {"outbox": "doc:view_outbox", "review": "doc:review", "inbox": "doc:view_inbox"}
                    require_permission(conn, crypto, user, perm_map.get(box, "doc:view_outbox"), "DOCUMENT", box, ip)
                    items = services.list_documents(conn, user, box, qs.get("keyword", ""), qs.get("status", ""))
                    self._send_json(HTTPStatus.OK, {"items": items})
                    return

                if method == "POST" and path == "/api/docs":
                    require_permission(conn, crypto, user, "doc:draft", "DOCUMENT", "NEW", ip)
                    res = services.draft_document(conn, crypto, user, self._read_json(), ip)
                    self._send_json(HTTPStatus.CREATED, res)
                    return

                if m := re.fullmatch(r"/api/docs/(\d+)", path):
                    doc_id = int(m.group(1))
                    allowed = any(
                        p in user.get("permissions", [])
                        for p in ("doc:view_outbox", "doc:view_inbox", "doc:review")
                    )
                    if not allowed:
                        require_permission(conn, crypto, user, "doc:view_outbox", "DOCUMENT", str(doc_id), ip)
                    res = services.view_document_detail(conn, crypto, user, doc_id, ip)
                    self._send_json(HTTPStatus.OK, res)
                    return

                if m := re.fullmatch(r"/api/docs/(\d+)/submit", path):
                    doc_id = int(m.group(1))
                    require_permission(conn, crypto, user, "doc:draft", "DOCUMENT", str(doc_id), ip)
                    self._send_json(HTTPStatus.OK, services.submit_document_for_review(conn, crypto, user, doc_id, ip))
                    return

                if m := re.fullmatch(r"/api/docs/(\d+)/review", path):
                    doc_id = int(m.group(1))
                    require_permission(conn, crypto, user, "doc:review", "DOCUMENT", str(doc_id), ip)
                    body = self._read_json()
                    res = services.review_document(conn, crypto, user, doc_id, bool(body.get("approved", True)), body.get("comment", ""), ip)
                    self._send_json(HTTPStatus.OK, res)
                    return

                if m := re.fullmatch(r"/api/docs/(\d+)/send", path):
                    doc_id = int(m.group(1))
                    require_permission(conn, crypto, user, "doc:send", "DOCUMENT", str(doc_id), ip)
                    self._send_json(HTTPStatus.OK, services.send_document(conn, crypto, user, doc_id, ip))
                    return

                if m := re.fullmatch(r"/api/docs/(\d+)/receive", path):
                    doc_id = int(m.group(1))
                    require_permission(conn, crypto, user, "doc:receive", "DOCUMENT", str(doc_id), ip)
                    self._send_json(HTTPStatus.OK, services.receive_document(conn, crypto, user, doc_id, ip))
                    return

                if m := re.fullmatch(r"/api/docs/(\d+)/process", path):
                    doc_id = int(m.group(1))
                    require_permission(conn, crypto, user, "doc:process", "DOCUMENT", str(doc_id), ip)
                    body = self._read_json()
                    self._send_json(HTTPStatus.OK, services.process_document(conn, crypto, user, doc_id, body.get("process_note", ""), ip))
                    return

                # --- SysAdmin Routes ---
                if path == "/api/orgs" and method == "GET":
                    require_permission(conn, crypto, user, "sys:org_manage", "ORG", "LIST", ip)
                    self._send_json(HTTPStatus.OK, {"items": services.list_orgs(conn)})
                    return
                if path == "/api/orgs" and method == "POST":
                    require_permission(conn, crypto, user, "sys:org_manage", "ORG", "CREATE", ip)
                    self._send_json(HTTPStatus.CREATED, services.create_org(conn, crypto, user, self._read_json(), ip))
                    return
                if m := re.fullmatch(r"/api/orgs/(\d+)", path):
                    org_id = int(m.group(1))
                    require_permission(conn, crypto, user, "sys:org_manage", "ORG", str(org_id), ip)
                    if method == "PUT":
                        services.update_org(conn, crypto, user, org_id, self._read_json(), ip)
                        self._send_json(HTTPStatus.OK, {"ok": True})
                        return
                    if method == "DELETE":
                        services.delete_org(conn, crypto, user, org_id, ip)
                        self._send_json(HTTPStatus.OK, {"ok": True})
                        return

                if path == "/api/users" and method == "GET":
                    if "sys:user_manage" not in user["permissions"] and "sec:key_manage" not in user["permissions"]:
                        require_permission(conn, crypto, user, "sys:user_manage", "USER", "LIST", ip)
                    self._send_json(HTTPStatus.OK, {"items": services.list_users(conn)})
                    return
                if path == "/api/users" and method == "POST":
                    require_permission(conn, crypto, user, "sys:user_manage", "USER", "CREATE", ip)
                    self._send_json(HTTPStatus.CREATED, services.create_user(conn, crypto, user, self._read_json(), ip))
                    return
                if m := re.fullmatch(r"/api/users/(\d+)", path):
                    if method == "PUT":
                        uid = int(m.group(1))
                        require_permission(conn, crypto, user, "sys:user_manage", "USER", str(uid), ip)
                        services.update_user(conn, crypto, user, uid, self._read_json(), ip)
                        self._send_json(HTTPStatus.OK, {"ok": True})
                        return
                if m := re.fullmatch(r"/api/users/(\d+)/reset_password", path):
                    if method == "POST":
                        uid = int(m.group(1))
                        require_permission(conn, crypto, user, "sys:user_manage", "USER", str(uid), ip)
                        services.reset_user_password(conn, crypto, user, uid, self._read_json().get("new_password", ""), ip)
                        self._send_json(HTTPStatus.OK, {"ok": True})
                        return

                if path == "/api/system/backup" and method == "POST":
                    require_permission(conn, crypto, user, "sys:backup", "SYSTEM", "BACKUP", ip)
                    self._send_json(HTTPStatus.OK, services.backup_database(conn, crypto, user, ip))
                    return

                if path == "/api/dicts" and method == "GET":
                    require_permission(conn, crypto, user, "sys:dict_manage", "DATA_DICT", "LIST", ip)
                    self._send_json(HTTPStatus.OK, {"items": services.list_data_dicts(conn)})
                    return
                if path == "/api/dicts" and method == "POST":
                    require_permission(conn, crypto, user, "sys:dict_manage", "DATA_DICT", "UPSERT", ip)
                    self._send_json(HTTPStatus.OK, services.upsert_data_dict(conn, crypto, user, self._read_json(), ip))
                    return
                if m := re.fullmatch(r"/api/dicts/(\d+)", path):
                    if method == "DELETE":
                        did = int(m.group(1))
                        require_permission(conn, crypto, user, "sys:dict_manage", "DATA_DICT", str(did), ip)
                        services.delete_data_dict(conn, crypto, user, did, ip)
                        self._send_json(HTTPStatus.OK, {"ok": True})
                        return

                # --- SecAdmin Routes ---
                if path == "/api/permissions" and method == "GET":
                    require_permission(conn, crypto, user, "sec:perm_manage", "ROLE", "MATRIX", ip)
                    self._send_json(HTTPStatus.OK, services.get_permissions_matrix(conn))
                    return
                if m := re.fullmatch(r"/api/permissions/([a-z_]+)", path):
                    if method == "PUT":
                        role = m.group(1)
                        require_permission(conn, crypto, user, "sec:perm_manage", "ROLE", role, ip)
                        body = self._read_json()
                        services.update_role_permissions(conn, crypto, user, role, body.get("permissions", []), ip)
                        self._send_json(HTTPStatus.OK, {"ok": True})
                        return

                if path == "/api/keys" and method == "GET":
                    require_permission(conn, crypto, user, "sec:key_manage", "CRYPTO_KEY", "LIST", ip)
                    self._send_json(HTTPStatus.OK, {"items": services.list_keys(conn)})
                    return
                if path == "/api/keys/logs" and method == "GET":
                    require_permission(conn, crypto, user, "sec:key_manage", "CRYPTO_KEY", "LOGS", ip)
                    self._send_json(HTTPStatus.OK, {"items": services.list_key_logs(conn, qs.get("key_uid", ""))})
                    return
                if path == "/api/keys/sm2" and method == "POST":
                    require_permission(conn, crypto, user, "sec:key_manage", "CRYPTO_KEY", "SM2_GEN", ip)
                    body = self._read_json()
                    res = services.generate_sm2_key_for_user(conn, crypto, user, int(body.get("user_id", 0)), body.get("remark", ""), ip)
                    self._send_json(HTTPStatus.CREATED, res)
                    return
                if path == "/api/keys/sm4/rotate" and method == "POST":
                    require_permission(conn, crypto, user, "sec:key_manage", "CRYPTO_KEY", "SM4_ROTATE", ip)
                    body = self._read_json()
                    res = services.rotate_storage_sm4_key(conn, crypto, user, body.get("remark", ""), ip)
                    self._send_json(HTTPStatus.CREATED, res)
                    return
                if m := re.fullmatch(r"/api/keys/([A-Za-z0-9_-]+)/revoke", path):
                    if method == "POST":
                        kuid = m.group(1)
                        require_permission(conn, crypto, user, "sec:key_manage", "CRYPTO_KEY", kuid, ip)
                        body = self._read_json()
                        services.revoke_key(conn, crypto, user, kuid, body.get("reason", "安全策略吊销"), ip)
                        self._send_json(HTTPStatus.OK, {"ok": True})
                        return
                if m := re.fullmatch(r"/api/keys/([A-Za-z0-9_-]+)/destroy", path):
                    if method == "POST":
                        kuid = m.group(1)
                        require_permission(conn, crypto, user, "sec:key_manage", "CRYPTO_KEY", kuid, ip)
                        services.destroy_key(conn, crypto, user, kuid, ip)
                        self._send_json(HTTPStatus.OK, {"ok": True})
                        return
                if m := re.fullmatch(r"/api/keys/([A-Za-z0-9_-]+)/export_public", path):
                    if method == "GET":
                        kuid = m.group(1)
                        require_permission(conn, crypto, user, "sec:key_manage", "CRYPTO_KEY", kuid, ip)
                        self._send_json(HTTPStatus.OK, services.export_public_key(conn, crypto, user, kuid, ip))
                        return

                # --- AuditAdmin Routes ---
                if path == "/api/audit/logs" and method == "GET":
                    require_permission(conn, crypto, user, "audit:log_view", "AUDIT_LOG", "QUERY", ip)
                    items = query_audit_logs(
                        conn,
                        actor=qs.get("actor", ""),
                        action=qs.get("action", ""),
                        result=qs.get("result", ""),
                        keyword=qs.get("keyword", ""),
                        limit=int(qs.get("limit", "200")),
                    )
                    self._send_json(HTTPStatus.OK, {"items": items})
                    return
                if path == "/api/audit/verify" and method == "GET":
                    require_permission(conn, crypto, user, "audit:log_view", "AUDIT_LOG", "VERIFY", ip)
                    self._send_json(HTTPStatus.OK, verify_audit_chain(conn, crypto))
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"接口不存在: {method} {path}"})

            except AuthError as exc:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": str(exc)})
            except PermissionDeniedError as exc:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
            except (services.ServiceError, CryptoError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"服务器内部错误: {exc}"})

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def do_PUT(self) -> None:
            self._dispatch("PUT")

        def do_DELETE(self) -> None:
            self._dispatch("DELETE")

    return EdocHandler


def run_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    ctx = AppContext()
    server = ThreadingHTTPServer((host, port), make_handler(ctx))
    info = ctx.crypto.engine_info()
    print(f"[EDOC] 电子公文交换系统已启动: http://{host}:{port}")
    print(f"[EDOC] 密码引擎: {info['openssl_version']} ({info['openssl_bin']})")
    print(f"[EDOC] 数据库路径: {ctx.db_path}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[EDOC] 正在停止服务器...")
    finally:
        server.server_close()
