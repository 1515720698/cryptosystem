"""Business, three-admin management, key lifecycle, and document workflow services."""
from __future__ import annotations

import base64
import datetime as _dt
import json
import secrets
import shutil
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

from .audit import record_audit
from .config import ALL_PERMISSIONS, BACKUP_DIR, DB_PATH, ROLE_LABELS
from .db import future_iso, utc_now_iso

if TYPE_CHECKING:
    from .crypto_module import CryptoModule


class ServiceError(Exception):
    """Domain validation or state transition error."""


# ----------------------------------------------------------------------
# Internal Key Helpers
# ----------------------------------------------------------------------
def _log_key_event(conn: sqlite3.Connection, key_uid: str, action: str, actor: str, detail: str) -> None:
    conn.execute(
        "INSERT INTO key_lifecycle_logs (key_uid, action, actor, detail, created_at) VALUES (?, ?, ?, ?, ?)",
        (key_uid, action, actor, detail, utc_now_iso()),
    )


def _touch_key_usage(conn: sqlite3.Connection, key_uid: str) -> None:
    conn.execute(
        "UPDATE crypto_keys SET usage_count = usage_count + 1, last_used_at = ? WHERE key_uid = ?",
        (utc_now_iso(), key_uid),
    )


def get_active_storage_key(conn: sqlite3.Connection, crypto: CryptoModule) -> tuple[str, bytes]:
    row = conn.execute(
        "SELECT * FROM crypto_keys WHERE key_type = 'SM4_STORAGE' AND status = 'ACTIVE' ORDER BY version DESC LIMIT 1"
    ).fetchone()
    if not row:
        raise ServiceError("系统中没有可用的激活 SM4 存储主工作密钥，请联系安全保密管理员生成或轮换")
    raw_hex = crypto.unwrap_secret(row["wrapped_secret"]).decode("ascii")
    _touch_key_usage(conn, row["key_uid"])
    conn.commit()
    return row["key_uid"], bytes.fromhex(raw_hex)


def get_storage_key_by_uid(conn: sqlite3.Connection, crypto: CryptoModule, key_uid: str) -> bytes:
    row = conn.execute("SELECT * FROM crypto_keys WHERE key_uid = ?", (key_uid,)).fetchone()
    if not row:
        raise ServiceError(f"存储密钥 {key_uid} 不存在")
    if row["status"] == "DESTROYED":
        raise ServiceError(f"存储密钥 {key_uid} 已销毁，无法解密历史密文")
    raw_hex = crypto.unwrap_secret(row["wrapped_secret"]).decode("ascii")
    return bytes.fromhex(raw_hex)


def get_active_user_sm2(conn: sqlite3.Connection, crypto: CryptoModule, user_id: int) -> tuple[str, str, str]:
    row = conn.execute(
        "SELECT * FROM crypto_keys WHERE owner_user_id = ? AND key_type = 'SM2_KEYPAIR' AND status = 'ACTIVE' ORDER BY version DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    if not row:
        raise ServiceError(f"用户 ID={user_id} 尚未分配有效 SM2 密钥对，请联系安全保密管理员生成")
    sk_pem = crypto.unwrap_secret(row["wrapped_secret"]).decode("utf-8")
    _touch_key_usage(conn, row["key_uid"])
    conn.commit()
    return row["key_uid"], sk_pem, row["public_key_pem"]


def get_sm2_by_uid(conn: sqlite3.Connection, crypto: CryptoModule, key_uid: str) -> tuple[str | None, str, str]:
    row = conn.execute("SELECT * FROM crypto_keys WHERE key_uid = ?", (key_uid,)).fetchone()
    if not row:
        raise ServiceError(f"SM2 密钥 {key_uid} 不存在")
    sk_pem = None
    if row["status"] != "DESTROYED":
        sk_pem = crypto.unwrap_secret(row["wrapped_secret"]).decode("utf-8")
    return sk_pem, row["public_key_pem"], row["status"]


# ----------------------------------------------------------------------
# Key Lifecycle Management (secadmin)
# ----------------------------------------------------------------------
def list_keys(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT k.id, k.key_uid, k.owner_user_id, u.username AS owner_username, u.real_name AS owner_name,
                  k.key_type, k.algorithm, k.version, k.status, k.public_key_pem,
                  k.usage_count, k.created_at, k.expires_at, k.last_used_at,
                  k.revoked_at, k.destroyed_at, k.remark,
                  CASE WHEN k.wrapped_secret = 'DESTROYED' THEN 'DESTROYED' ELSE 'KEK+SM4-CBC+HMAC-SM3 密文封装' END AS secret_protection
           FROM crypto_keys k
           LEFT JOIN users u ON k.owner_user_id = u.id
           ORDER BY k.id DESC"""
    ).fetchall()
    return [dict(r) for r in rows]


def list_key_logs(conn: sqlite3.Connection, key_uid: str = "") -> list[dict]:
    if key_uid:
        rows = conn.execute(
            "SELECT * FROM key_lifecycle_logs WHERE key_uid = ? ORDER BY id DESC LIMIT 100",
            (key_uid,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM key_lifecycle_logs ORDER BY id DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]


def generate_sm2_key_for_user(
    conn: sqlite3.Connection,
    crypto: CryptoModule,
    actor: dict,
    target_user_id: int,
    remark: str = "",
    client_ip: str = "127.0.0.1",
) -> dict:
    user = conn.execute("SELECT * FROM users WHERE id = ?", (target_user_id,)).fetchone()
    if not user:
        raise ServiceError("目标用户不存在")
    now = utc_now_iso()
    exp = future_iso(365)

    max_row = conn.execute(
        "SELECT COALESCE(MAX(version), 0) AS max_ver FROM crypto_keys WHERE owner_user_id = ? AND key_type = 'SM2_KEYPAIR'",
        (target_user_id,),
    ).fetchone()
    next_ver = int(max_row["max_ver"]) + 1

    # Rotate previous active SM2 keys
    prev_actives = conn.execute(
        "SELECT key_uid FROM crypto_keys WHERE owner_user_id = ? AND key_type = 'SM2_KEYPAIR' AND status = 'ACTIVE'",
        (target_user_id,),
    ).fetchall()
    for p in prev_actives:
        conn.execute("UPDATE crypto_keys SET status = 'ROTATED' WHERE key_uid = ?", (p["key_uid"],))
        _log_key_event(conn, p["key_uid"], "ROTATE", actor["username"], f"因生成新版本 V{next_ver} 自动轮换为历史版本")

    sk_pem, pk_pem = crypto.sdf_generate_keypair_sm2()
    wrapped_sk = crypto.wrap_secret(sk_pem.encode("utf-8"))
    key_uid = f"SM2-U{target_user_id}-V{next_ver}"
    note = remark.strip() or f"为用户 {user['username']} 签发 SM2 密钥对 V{next_ver}"
    conn.execute(
        """INSERT INTO crypto_keys
           (key_uid, owner_user_id, key_type, algorithm, version, status,
            public_key_pem, wrapped_secret, created_at, expires_at, remark)
           VALUES (?, ?, 'SM2_KEYPAIR', 'SM2-256', ?, 'ACTIVE', ?, ?, ?, ?, ?)""",
        (key_uid, target_user_id, next_ver, pk_pem, wrapped_sk, now, exp, note),
    )
    _log_key_event(conn, key_uid, "GENERATE", actor["username"], note)
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "KEY_GENERATE_SM2", "CRYPTO_KEY", key_uid, "SUCCESS", note, client_ip
    )
    return {"key_uid": key_uid, "version": next_ver, "public_key_pem": pk_pem}


def rotate_storage_sm4_key(
    conn: sqlite3.Connection,
    crypto: CryptoModule,
    actor: dict,
    remark: str = "",
    client_ip: str = "127.0.0.1",
) -> dict:
    now = utc_now_iso()
    exp = future_iso(365)
    max_row = conn.execute(
        "SELECT COALESCE(MAX(version), 0) AS max_ver FROM crypto_keys WHERE key_type = 'SM4_STORAGE'"
    ).fetchone()
    next_ver = int(max_row["max_ver"]) + 1

    prev_actives = conn.execute(
        "SELECT key_uid FROM crypto_keys WHERE key_type = 'SM4_STORAGE' AND status = 'ACTIVE'"
    ).fetchall()
    for p in prev_actives:
        conn.execute("UPDATE crypto_keys SET status = 'ROTATED' WHERE key_uid = ?", (p["key_uid"],))
        _log_key_event(conn, p["key_uid"], "ROTATE", actor["username"], f"轮换为新存储密钥 V{next_ver}（旧密钥保留用于历史解密）")

    raw_sm4 = secrets.token_bytes(16)
    wrapped = crypto.wrap_secret(raw_sm4.hex().encode("ascii"))
    key_uid = f"SM4-STORAGE-V{next_ver}"
    note = remark.strip() or f"轮换生成系统 SM4 存储工作密钥 V{next_ver}"
    conn.execute(
        """INSERT INTO crypto_keys
           (key_uid, owner_user_id, key_type, algorithm, version, status,
            public_key_pem, wrapped_secret, created_at, expires_at, remark)
           VALUES (?, NULL, 'SM4_STORAGE', 'SM4-CBC+HMAC-SM3', ?, 'ACTIVE', '', ?, ?, ?, ?)""",
        (key_uid, next_ver, wrapped, now, exp, note),
    )
    _log_key_event(conn, key_uid, "GENERATE", actor["username"], note)
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "KEY_ROTATE_SM4", "CRYPTO_KEY", key_uid, "SUCCESS", note, client_ip
    )
    return {"key_uid": key_uid, "version": next_ver}


def revoke_key(
    conn: sqlite3.Connection,
    crypto: CryptoModule,
    actor: dict,
    key_uid: str,
    reason: str = "安全策略吊销",
    client_ip: str = "127.0.0.1",
) -> None:
    row = conn.execute("SELECT * FROM crypto_keys WHERE key_uid = ?", (key_uid,)).fetchone()
    if not row:
        raise ServiceError("密钥不存在")
    if row["status"] == "DESTROYED":
        raise ServiceError("密钥已销毁，无法吊销")
    now = utc_now_iso()
    conn.execute(
        "UPDATE crypto_keys SET status = 'REVOKED', revoked_at = ? WHERE key_uid = ?",
        (now, key_uid),
    )
    _log_key_event(conn, key_uid, "REVOKE", actor["username"], reason)
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "KEY_REVOKE", "CRYPTO_KEY", key_uid, "SUCCESS", reason, client_ip
    )


def destroy_key(
    conn: sqlite3.Connection,
    crypto: CryptoModule,
    actor: dict,
    key_uid: str,
    client_ip: str = "127.0.0.1",
) -> None:
    row = conn.execute("SELECT * FROM crypto_keys WHERE key_uid = ?", (key_uid,)).fetchone()
    if not row:
        raise ServiceError("密钥不存在")
    if row["status"] == "ACTIVE":
        raise ServiceError("激活状态的密钥请先吊销或轮换，再执行安全销毁")
    now = utc_now_iso()
    conn.execute(
        "UPDATE crypto_keys SET status = 'DESTROYED', wrapped_secret = 'DESTROYED', destroyed_at = ? WHERE key_uid = ?",
        (now, key_uid),
    )
    _log_key_event(conn, key_uid, "DESTROY", actor["username"], "安全擦除加密私钥/对称密钥材料")
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "KEY_DESTROY", "CRYPTO_KEY", key_uid, "SUCCESS", "密钥密文已安全销毁", client_ip
    )


def export_public_key(
    conn: sqlite3.Connection,
    crypto: CryptoModule,
    actor: dict,
    key_uid: str,
    client_ip: str = "127.0.0.1",
) -> dict:
    row = conn.execute("SELECT * FROM crypto_keys WHERE key_uid = ?", (key_uid,)).fetchone()
    if not row or not row["public_key_pem"]:
        raise ServiceError("该密钥不包含可导出的 SM2 公钥")
    _log_key_event(conn, key_uid, "DISTRIBUTE", actor["username"], "导出 SM2 公钥用于分发校验（私钥不可导出）")
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "KEY_EXPORT_PUBLIC", "CRYPTO_KEY", key_uid, "SUCCESS", "导出公钥 PEM", client_ip
    )
    return {"key_uid": key_uid, "algorithm": row["algorithm"], "status": row["status"], "public_key_pem": row["public_key_pem"]}


# ----------------------------------------------------------------------
# Organizations, Users, Permissions, Dicts, Backup
# ----------------------------------------------------------------------
def list_orgs(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM orgs ORDER BY id ASC").fetchall()
    return [dict(r) for r in rows]


def create_org(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, data: dict, client_ip: str = "127.0.0.1") -> dict:
    code = (data.get("code") or "").strip()
    name = (data.get("name") or "").strip()
    contact = (data.get("contact") or "").strip()
    parent_id = data.get("parent_id") or None
    if not code or not name:
        raise ServiceError("单位编码和单位名称不能为空")
    try:
        cur = conn.execute(
            "INSERT INTO orgs (code, name, parent_id, contact, created_at) VALUES (?, ?, ?, ?, ?)",
            (code, name, parent_id, contact, utc_now_iso()),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ServiceError(f"单位编码或名称已存在: {exc}") from exc
    org_id = int(cur.lastrowid)
    record_audit(conn, crypto, actor["username"], actor["role"], "ORG_CREATE", "ORG", str(org_id), "SUCCESS", f"新建单位 {code} {name}", client_ip)
    return {"id": org_id, "code": code, "name": name}


def update_org(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, org_id: int, data: dict, client_ip: str = "127.0.0.1") -> None:
    row = conn.execute("SELECT * FROM orgs WHERE id = ?", (org_id,)).fetchone()
    if not row:
        raise ServiceError("组织单位不存在")
    name = (data.get("name") or row["name"]).strip()
    contact = (data.get("contact") if data.get("contact") is not None else row["contact"]).strip()
    conn.execute("UPDATE orgs SET name = ?, contact = ? WHERE id = ?", (name, contact, org_id))
    conn.commit()
    record_audit(conn, crypto, actor["username"], actor["role"], "ORG_UPDATE", "ORG", str(org_id), "SUCCESS", f"更新单位 {name}", client_ip)


def delete_org(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, org_id: int, client_ip: str = "127.0.0.1") -> None:
    used = conn.execute("SELECT COUNT(*) AS cnt FROM users WHERE org_id = ?", (org_id,)).fetchone()["cnt"]
    if used > 0:
        raise ServiceError("该单位下仍有关联用户，无法删除")
    conn.execute("DELETE FROM orgs WHERE id = ?", (org_id,))
    conn.commit()
    record_audit(conn, crypto, actor["username"], actor["role"], "ORG_DELETE", "ORG", str(org_id), "SUCCESS", f"删除单位 ID={org_id}", client_ip)


def list_users(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT u.id, u.username, u.real_name, u.role, u.org_id, o.name AS org_name,
                  u.status, u.failed_attempts, u.locked_until, u.created_at
           FROM users u JOIN orgs o ON u.org_id = o.id
           ORDER BY u.id ASC"""
    ).fetchall()
    res = []
    for r in rows:
        item = dict(r)
        item["role_label"] = ROLE_LABELS.get(item["role"], item["role"])
        res.append(item)
    return res


def list_receivers(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT u.id, u.username, u.real_name, u.role, u.org_id, o.name AS org_name
           FROM users u JOIN orgs o ON u.org_id = o.id
           WHERE u.status = 'ACTIVE' AND u.role = 'operator'
           ORDER BY u.id ASC"""
    ).fetchall()
    return [dict(r) for r in rows]


def create_user(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, data: dict, client_ip: str = "127.0.0.1") -> dict:
    username = (data.get("username") or "").strip()
    real_name = (data.get("real_name") or "").strip()
    role = (data.get("role") or "").strip()
    org_id = int(data.get("org_id") or 0)
    password = data.get("password") or ""
    if not username or not real_name or role not in ROLE_LABELS or not org_id or len(password) < 6:
        raise ServiceError("请填写完整用户信息，口令长度至少 6 位")
    salt_hex, sm3_hash = crypto.hash_password_sm3(password)
    try:
        cur = conn.execute(
            """INSERT INTO users (username, real_name, role, org_id, password_salt, password_hash, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE', ?)""",
            (username, real_name, role, org_id, salt_hex, sm3_hash, utc_now_iso()),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ServiceError(f"用户名已存在或组织单位无效: {exc}") from exc
    uid = int(cur.lastrowid)
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "USER_CREATE", "USER", str(uid), "SUCCESS",
        f"创建用户 {username} ({role})，口令已以加盐 SM3 杂凑存储", client_ip
    )
    return {"id": uid, "username": username, "role": role}


def update_user(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, user_id: int, data: dict, client_ip: str = "127.0.0.1") -> None:
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        raise ServiceError("用户不存在")
    real_name = (data.get("real_name") or row["real_name"]).strip()
    role = (data.get("role") or row["role"]).strip()
    if role not in ROLE_LABELS:
        raise ServiceError("无效角色")
    org_id = int(data.get("org_id") or row["org_id"])
    status = (data.get("status") or row["status"]).strip()
    if status not in ("ACTIVE", "DISABLED"):
        raise ServiceError("无效账号状态")
    conn.execute(
        "UPDATE users SET real_name = ?, role = ?, org_id = ?, status = ?, failed_attempts = 0, locked_until = NULL WHERE id = ?",
        (real_name, role, org_id, status, user_id),
    )
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "USER_UPDATE", "USER", str(user_id), "SUCCESS",
        f"更新用户 {row['username']}：role={role}, status={status}", client_ip
    )


def reset_user_password(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, user_id: int, new_password: str, client_ip: str = "127.0.0.1") -> None:
    if len(new_password) < 6:
        raise ServiceError("新口令长度至少 6 位")
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        raise ServiceError("用户不存在")
    salt_hex, sm3_hash = crypto.hash_password_sm3(new_password)
    conn.execute(
        "UPDATE users SET password_salt = ?, password_hash = ?, failed_attempts = 0, locked_until = NULL, status = 'ACTIVE' WHERE id = ?",
        (salt_hex, sm3_hash, user_id),
    )
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "USER_PWD_RESET", "USER", str(user_id), "SUCCESS",
        f"重置用户 {row['username']} 口令（加盐 SM3 重新计算）", client_ip
    )


def get_permissions_matrix(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT role, perm_code, perm_name, enabled, updated_by, updated_at FROM role_permissions ORDER BY role, perm_code").fetchall()
    matrix: dict[str, dict[str, bool]] = {r: {} for r in ROLE_LABELS}
    for row in rows:
        matrix.setdefault(row["role"], {})[row["perm_code"]] = bool(row["enabled"])
    return {
        "roles": [{"role": k, "label": v} for k, v in ROLE_LABELS.items()],
        "permissions": [{"code": c, "name": n} for c, n in ALL_PERMISSIONS],
        "matrix": matrix,
    }


def update_role_permissions(
    conn: sqlite3.Connection,
    crypto: CryptoModule,
    actor: dict,
    role: str,
    enabled_codes: list[str],
    client_ip: str = "127.0.0.1",
) -> None:
    if role not in ROLE_LABELS:
        raise ServiceError("无效角色")
    enabled_set = set(enabled_codes)
    now = utc_now_iso()
    for code, name in ALL_PERMISSIONS:
        val = 1 if code in enabled_set else 0
        conn.execute(
            """INSERT INTO role_permissions (role, perm_code, perm_name, enabled, updated_by, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(role, perm_code) DO UPDATE SET enabled = excluded.enabled, updated_by = excluded.updated_by, updated_at = excluded.updated_at""",
            (role, code, name, val, actor["username"], now),
        )
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "PERM_UPDATE", "ROLE", role, "SUCCESS",
        f"更新角色 {role} 权限集：{sorted(enabled_set)}", client_ip
    )


def list_data_dicts(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM data_dicts ORDER BY dict_type, sort_order, id").fetchall()
    return [dict(r) for r in rows]


def upsert_data_dict(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, data: dict, client_ip: str = "127.0.0.1") -> dict:
    dtype = (data.get("dict_type") or "").strip()
    dkey = (data.get("dict_key") or "").strip()
    dlabel = (data.get("dict_label") or "").strip()
    sort_order = int(data.get("sort_order") or 1)
    enabled = 1 if data.get("enabled", True) else 0
    if not dtype or not dkey or not dlabel:
        raise ServiceError("字典类型、键与显示名称均不能为空")
    conn.execute(
        """INSERT INTO data_dicts (dict_type, dict_key, dict_label, sort_order, enabled)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(dict_type, dict_key) DO UPDATE SET
               dict_label = excluded.dict_label, sort_order = excluded.sort_order, enabled = excluded.enabled""",
        (dtype, dkey, dlabel, sort_order, enabled),
    )
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "DICT_UPSERT", "DATA_DICT", f"{dtype}:{dkey}", "SUCCESS", f"维护数据字典 {dtype}.{dkey}={dlabel}", client_ip
    )
    return {"dict_type": dtype, "dict_key": dkey, "dict_label": dlabel}


def delete_data_dict(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, dict_id: int, client_ip: str = "127.0.0.1") -> None:
    conn.execute("DELETE FROM data_dicts WHERE id = ?", (dict_id,))
    conn.commit()
    record_audit(conn, crypto, actor["username"], actor["role"], "DICT_DELETE", "DATA_DICT", str(dict_id), "SUCCESS", f"删除数据字典 ID={dict_id}", client_ip)


def backup_database(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, client_ip: str = "127.0.0.1") -> dict:
    db_file = conn.execute("PRAGMA database_list").fetchone()["file"]
    backup_dir = (Path(db_file).parent / "backups") if db_file else BACKUP_DIR
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_file = backup_dir / f"edoc_backup_{ts}.db"
    conn.commit()
    dst_conn = sqlite3.connect(str(backup_file))
    try:
        conn.backup(dst_conn)
    finally:
        dst_conn.close()
    sm3_hex = crypto.sdf_hash_sm3(backup_file.read_bytes())
    (backup_file.with_suffix(".db.sm3")).write_text(f"{sm3_hex}  {backup_file.name}\n", encoding="utf-8")
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "SYS_BACKUP", "DATABASE", backup_file.name, "SUCCESS",
        f"创建数据库备份 {backup_file.name}（SM3={sm3_hex[:16]}...）", client_ip
    )
    return {"backup_file": backup_file.name, "sm3": sm3_hex, "size_bytes": backup_file.stat().st_size}


# ----------------------------------------------------------------------
# Electronic Document Workflow (Draft -> Review -> Send -> Receive -> Process)
# ----------------------------------------------------------------------
def _generate_doc_no(conn: sqlite3.Connection) -> str:
    year = _dt.datetime.now(_dt.timezone.utc).year
    cnt = conn.execute("SELECT COUNT(*) AS c FROM documents").fetchone()["c"]
    return f"GW-{year}-{int(cnt) + 1:04d}"


def draft_document(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, data: dict, client_ip: str = "127.0.0.1") -> dict:
    title = (data.get("title") or "").strip()
    content = data.get("content") or ""
    receiver_id = int(data.get("receiver_id") or 0)
    doc_type = (data.get("doc_type") or "通知").strip()
    security_level = (data.get("security_level") or "内部").strip()
    urgency = (data.get("urgency") or "普通").strip()
    submit_review = bool(data.get("submit_review", False))

    if not title or not content.strip() or not receiver_id:
        raise ServiceError("公文标题、正文与收文人不能为空")

    recv = conn.execute("SELECT id, org_id, username, status FROM users WHERE id = ?", (receiver_id,)).fetchone()
    if not recv or recv["status"] != "ACTIVE":
        raise ServiceError("收文人不存在或未启用")

    storage_key_uid, storage_key = get_active_storage_key(conn, crypto)
    plain_bytes = content.encode("utf-8")
    content_sm3 = crypto.sdf_hash_sm3(plain_bytes)
    iv_b64, cipher_b64 = crypto.sdf_encrypt_sm4(storage_key, plain_bytes)
    storage_hmac = crypto.sdf_hmac_sm3(storage_key, base64.b64decode(iv_b64) + base64.b64decode(cipher_b64))

    doc_no = _generate_doc_no(conn)
    status = "PENDING_REVIEW" if submit_review else "DRAFT"
    now = utc_now_iso()
    cur = conn.execute(
        """INSERT INTO documents
           (doc_no, title, doc_type, security_level, urgency,
            sender_id, sender_org_id, receiver_id, receiver_org_id,
            status, storage_key_uid, storage_iv, storage_cipher, storage_hmac, content_sm3,
            created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            doc_no, title, doc_type, security_level, urgency,
            actor["id"], actor["org_id"], recv["id"], recv["org_id"],
            status, storage_key_uid, iv_b64, cipher_b64, storage_hmac, content_sm3,
            now, now,
        ),
    )
    conn.commit()
    doc_id = int(cur.lastrowid)
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "DOC_DRAFT", "DOCUMENT", doc_no, "SUCCESS",
        f"起草公文《{title}》，状态={status}，SM4存储密文+SM3摘要={content_sm3[:16]}...", client_ip
    )
    return {"id": doc_id, "doc_no": doc_no, "status": status, "content_sm3": content_sm3}


def submit_document_for_review(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, doc_id: int, client_ip: str = "127.0.0.1") -> dict:
    doc = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if not doc:
        raise ServiceError("公文不存在")
    if doc["sender_id"] != actor["id"]:
        raise ServiceError("仅起草人可提交审核")
    if doc["status"] not in ("DRAFT", "REJECTED"):
        raise ServiceError(f"当前状态 {doc['status']} 不允许提交审核")
    conn.execute("UPDATE documents SET status = 'PENDING_REVIEW', updated_at = ? WHERE id = ?", (utc_now_iso(), doc_id))
    conn.commit()
    record_audit(conn, crypto, actor["username"], actor["role"], "DOC_SUBMIT_REVIEW", "DOCUMENT", doc["doc_no"], "SUCCESS", "提交发文审核", client_ip)
    return {"id": doc_id, "doc_no": doc["doc_no"], "status": "PENDING_REVIEW"}


def _review_sign_payload(doc_no: str, content_sm3: str, reviewer_id: int, decision: str, reviewed_at: str) -> bytes:
    return json.dumps(
        {
            "doc_no": doc_no,
            "content_sm3": content_sm3,
            "reviewer_id": reviewer_id,
            "decision": decision,
            "reviewed_at": reviewed_at,
        },
        sort_keys=True,
    ).encode("utf-8")


def review_document(
    conn: sqlite3.Connection,
    crypto: CryptoModule,
    actor: dict,
    doc_id: int,
    approved: bool,
    comment: str,
    client_ip: str = "127.0.0.1",
) -> dict:
    doc = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if not doc:
        raise ServiceError("公文不存在")
    if doc["status"] != "PENDING_REVIEW":
        raise ServiceError("仅待审核状态的公文可进行审核")
    decision = "APPROVED" if approved else "REJECTED"
    now = utc_now_iso()
    rev_key_uid, rev_sk_pem, _ = get_active_user_sm2(conn, crypto, actor["id"])
    sig_payload = _review_sign_payload(doc["doc_no"], doc["content_sm3"], actor["id"], decision, now)
    review_sig = crypto.sdf_sign_sm2(rev_sk_pem, sig_payload)

    conn.execute(
        """UPDATE documents
           SET status = ?, reviewer_id = ?, review_comment = ?, reviewed_at = ?,
               review_sig = ?, review_key_uid = ?, updated_at = ?
           WHERE id = ?""",
        (decision, actor["id"], comment.strip(), now, review_sig, rev_key_uid, now, doc_id),
    )
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "DOC_REVIEW", "DOCUMENT", doc["doc_no"], "SUCCESS",
        f"审核结果={decision}，已附加审核员 SM2 数字签名 ({rev_key_uid})", client_ip
    )
    return {"id": doc_id, "doc_no": doc["doc_no"], "status": decision, "review_key_uid": rev_key_uid}


def _decrypt_storage_content(conn: sqlite3.Connection, crypto: CryptoModule, doc: sqlite3.Row) -> bytes:
    s_key = get_storage_key_by_uid(conn, crypto, doc["storage_key_uid"])
    actual_hmac = crypto.sdf_hmac_sm3(
        s_key, base64.b64decode(doc["storage_iv"]) + base64.b64decode(doc["storage_cipher"])
    )
    if not secrets.compare_digest(actual_hmac, doc["storage_hmac"]):
        raise ServiceError("静态存储密文 HMAC-SM3 校验失败（存储文件疑似被篡改）")
    plain_bytes = crypto.sdf_decrypt_sm4(s_key, doc["storage_iv"], doc["storage_cipher"])
    if not secrets.compare_digest(crypto.sdf_hash_sm3(plain_bytes), doc["content_sm3"]):
        raise ServiceError("静态存储明文 SM3 摘要不一致")
    return plain_bytes


def send_document(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, doc_id: int, client_ip: str = "127.0.0.1") -> dict:
    doc = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if not doc:
        raise ServiceError("公文不存在")
    if doc["sender_id"] != actor["id"]:
        raise ServiceError("仅起草人可执行公文发送")
    if doc["status"] != "APPROVED":
        raise ServiceError("仅审核通过（APPROVED）的公文才允许发送")

    plain_bytes = _decrypt_storage_content(conn, crypto, doc)
    sender_key_uid, sender_sk_pem, _ = get_active_user_sm2(conn, crypto, doc["sender_id"])
    recv_key_uid, _, recv_pk_pem = get_active_user_sm2(conn, crypto, doc["receiver_id"])

    sender_user = conn.execute("SELECT username FROM users WHERE id = ?", (doc["sender_id"],)).fetchone()
    recv_user = conn.execute("SELECT username FROM users WHERE id = ?", (doc["receiver_id"],)).fetchone()

    envelope = crypto.seal_digital_envelope(
        plain_bytes,
        sender_private_pem=sender_sk_pem,
        receiver_public_pem=recv_pk_pem,
        metadata={
            "doc_no": doc["doc_no"],
            "sender": sender_user["username"],
            "receiver": recv_user["username"],
        },
    )
    now = utc_now_iso()
    conn.execute(
        """UPDATE documents
           SET status = 'SENT', envelope_json = ?, sender_key_uid = ?, receiver_key_uid = ?,
               sent_at = ?, updated_at = ?
           WHERE id = ?""",
        (json.dumps(envelope, ensure_ascii=False), sender_key_uid, recv_key_uid, now, now, doc_id),
    )
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "DOC_SEND", "DOCUMENT", doc["doc_no"], "SUCCESS",
        f"封发带签名的 SM2+SM4 数字信封给 {recv_user['username']} ({sender_key_uid} -> {recv_key_uid})", client_ip
    )
    return {"id": doc_id, "doc_no": doc["doc_no"], "status": "SENT"}


def _receipt_sign_payload(doc_no: str, content_sm3: str, receiver_id: int, received_at: str) -> bytes:
    return json.dumps(
        {
            "doc_no": doc_no,
            "content_sm3": content_sm3,
            "receiver_id": receiver_id,
            "received_at": received_at,
        },
        sort_keys=True,
    ).encode("utf-8")


def receive_document(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, doc_id: int, client_ip: str = "127.0.0.1") -> dict:
    doc = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if not doc:
        raise ServiceError("公文不存在")
    if doc["receiver_id"] != actor["id"]:
        raise ServiceError("仅指定收文人可签收该公文")
    if doc["status"] != "SENT":
        raise ServiceError("仅已发送（SENT）状态的公文可签收")

    envelope = json.loads(doc["envelope_json"])
    _, sender_pk_pem, _ = get_sm2_by_uid(conn, crypto, doc["sender_key_uid"])
    recv_sk_pem, _, recv_status = get_sm2_by_uid(conn, crypto, doc["receiver_key_uid"])
    if not recv_sk_pem or recv_status == "DESTROYED":
        raise ServiceError("收文人解密私钥不可用")

    sender_user = conn.execute("SELECT username FROM users WHERE id = ?", (doc["sender_id"],)).fetchone()
    recv_user = conn.execute("SELECT username FROM users WHERE id = ?", (doc["receiver_id"],)).fetchone()

    plain_bytes, checks = crypto.open_digital_envelope(
        envelope,
        receiver_private_pem=recv_sk_pem,
        sender_public_pem=sender_pk_pem,
        metadata={
            "doc_no": doc["doc_no"],
            "sender": sender_user["username"],
            "receiver": recv_user["username"],
        },
    )

    now = utc_now_iso()
    rec_key_uid, active_recv_sk, _ = get_active_user_sm2(conn, crypto, actor["id"])
    receipt_payload = _receipt_sign_payload(doc["doc_no"], doc["content_sm3"], actor["id"], now)
    receipt_sig = crypto.sdf_sign_sm2(active_recv_sk, receipt_payload)

    conn.execute(
        """UPDATE documents
           SET status = 'RECEIVED', received_at = ?, receipt_sig = ?, receipt_key_uid = ?, updated_at = ?
           WHERE id = ?""",
        (now, receipt_sig, rec_key_uid, now, doc_id),
    )
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "DOC_RECEIVE", "DOCUMENT", doc["doc_no"], "SUCCESS",
        f"验证发送方 SM2 签名并解封 SM2+SM4 数字信封完成签收，生成签收回执签名 ({rec_key_uid})", client_ip
    )
    return {
        "id": doc_id,
        "doc_no": doc["doc_no"],
        "status": "RECEIVED",
        "verification": checks,
        "plaintext_preview": plain_bytes.decode("utf-8", errors="replace")[:120],
    }


def process_document(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, doc_id: int, process_note: str, client_ip: str = "127.0.0.1") -> dict:
    doc = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if not doc:
        raise ServiceError("公文不存在")
    if doc["receiver_id"] != actor["id"]:
        raise ServiceError("仅指定收文人可办理该公文")
    if doc["status"] != "RECEIVED":
        raise ServiceError("请先签收公文后再办理")
    if not process_note.strip():
        raise ServiceError("请填写公文处理/办理意见")
    now = utc_now_iso()
    conn.execute(
        "UPDATE documents SET status = 'PROCESSED', process_note = ?, processed_at = ?, updated_at = ? WHERE id = ?",
        (process_note.strip(), now, now, doc_id),
    )
    conn.commit()
    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "DOC_PROCESS", "DOCUMENT", doc["doc_no"], "SUCCESS",
        f"公文办理归档：{process_note.strip()[:80]}", client_ip
    )
    return {"id": doc_id, "doc_no": doc["doc_no"], "status": "PROCESSED"}


def list_documents(conn: sqlite3.Connection, actor: dict, box: str = "outbox", keyword: str = "", status_filter: str = "") -> list[dict]:
    clauses = []
    params: list = []
    if box == "outbox":
        clauses.append("d.sender_id = ?")
        params.append(actor["id"])
    elif box == "review":
        if status_filter == "PENDING_REVIEW":
            clauses.append("d.status = 'PENDING_REVIEW'")
        else:
            clauses.append("(d.status = 'PENDING_REVIEW' OR d.reviewer_id = ?)")
            params.append(actor["id"])
    elif box == "inbox":
        clauses.append("d.receiver_id = ? AND d.status IN ('SENT', 'RECEIVED', 'PROCESSED')")
        params.append(actor["id"])
    else:
        clauses.append("(d.sender_id = ? OR d.receiver_id = ?)")
        params.extend([actor["id"], actor["id"]])

    if status_filter and box != "review":
        clauses.append("d.status = ?")
        params.append(status_filter)
    if keyword:
        clauses.append("(d.doc_no LIKE ? OR d.title LIKE ?)")
        params.extend([f"%{keyword}%", f"%{keyword}%"])

    where_sql = "WHERE " + " AND ".join(clauses)
    rows = conn.execute(
        f"""SELECT d.id, d.doc_no, d.title, d.doc_type, d.security_level, d.urgency,
                   d.status, d.sender_id, su.real_name AS sender_name, so.name AS sender_org,
                   d.receiver_id, ru.real_name AS receiver_name, ro.name AS receiver_org,
                   d.reviewer_id, revu.real_name AS reviewer_name, d.review_comment,
                   d.content_sm3, d.created_at, d.sent_at, d.received_at, d.processed_at
            FROM documents d
            JOIN users su ON d.sender_id = su.id
            JOIN orgs so ON d.sender_org_id = so.id
            JOIN users ru ON d.receiver_id = ru.id
            JOIN orgs ro ON d.receiver_org_id = ro.id
            LEFT JOIN users revu ON d.reviewer_id = revu.id
            {where_sql}
            ORDER BY d.id DESC""",
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def view_document_detail(conn: sqlite3.Connection, crypto: CryptoModule, actor: dict, doc_id: int, client_ip: str = "127.0.0.1") -> dict:
    doc = conn.execute(
        """SELECT d.*, su.username AS sender_username, su.real_name AS sender_name, so.name AS sender_org,
                  ru.username AS receiver_username, ru.real_name AS receiver_name, ro.name AS receiver_org,
                  revu.real_name AS reviewer_name
           FROM documents d
           JOIN users su ON d.sender_id = su.id
           JOIN orgs so ON d.sender_org_id = so.id
           JOIN users ru ON d.receiver_id = ru.id
           JOIN orgs ro ON d.receiver_org_id = ro.id
           LEFT JOIN users revu ON d.reviewer_id = revu.id
           WHERE d.id = ?""",
        (doc_id,),
    ).fetchone()
    if not doc:
        raise ServiceError("公文不存在")

    allowed = (
        doc["sender_id"] == actor["id"]
        or doc["receiver_id"] == actor["id"]
        or (actor["role"] == "reviewer" and (doc["status"] == "PENDING_REVIEW" or doc["reviewer_id"] == actor["id"]))
    )
    if not allowed:
        raise ServiceError("无权查看该公文")

    crypto_report = {
        "storage_cipher_preview": doc["storage_cipher"][:64] + "...",
        "storage_key_uid": doc["storage_key_uid"],
        "content_sm3": doc["content_sm3"],
        "review_sig_verified": None,
        "envelope_verified": None,
        "receipt_sig_verified": None,
    }

    # Verify reviewer SM2 signature if reviewed
    if doc["review_sig"] and doc["review_key_uid"]:
        _, rev_pk, _ = get_sm2_by_uid(conn, crypto, doc["review_key_uid"])
        rev_decision = "REJECTED" if doc["status"] == "REJECTED" else "APPROVED"
        rev_payload = _review_sign_payload(doc["doc_no"], doc["content_sm3"], doc["reviewer_id"], rev_decision, doc["reviewed_at"])
        crypto_report["review_sig_verified"] = crypto.sdf_verify_sm2(rev_pk, rev_payload, doc["review_sig"])

    # Verify receipt SM2 signature if received/processed
    if doc["receipt_sig"] and doc["receipt_key_uid"]:
        _, rec_pk, _ = get_sm2_by_uid(conn, crypto, doc["receipt_key_uid"])
        rec_payload = _receipt_sign_payload(doc["doc_no"], doc["content_sm3"], doc["receiver_id"], doc["received_at"])
        crypto_report["receipt_sig_verified"] = crypto.sdf_verify_sm2(rec_pk, rec_payload, doc["receipt_sig"])

    # Decrypt plaintext via digital envelope for receiver after SENT, or via storage SM4 key for sender/reviewer
    if doc["receiver_id"] == actor["id"] and doc["envelope_json"]:
        envelope = json.loads(doc["envelope_json"])
        _, sender_pk, _ = get_sm2_by_uid(conn, crypto, doc["sender_key_uid"])
        recv_sk, _, recv_status = get_sm2_by_uid(conn, crypto, doc["receiver_key_uid"])
        if not recv_sk or recv_status == "DESTROYED":
            raise ServiceError("收文人私钥已销毁，无法解封查看公文")
        plain_bytes, env_checks = crypto.open_digital_envelope(
            envelope,
            receiver_private_pem=recv_sk,
            sender_public_pem=sender_pk,
            metadata={"doc_no": doc["doc_no"], "sender": doc["sender_username"], "receiver": doc["receiver_username"]},
        )
        crypto_report["envelope_verified"] = env_checks
        crypto_report["envelope_summary"] = {
            "protocol": envelope["protocol"],
            "sender_key_uid": doc["sender_key_uid"],
            "receiver_key_uid": doc["receiver_key_uid"],
            "wrapped_dek_preview": envelope["wrapped_dek"][:48] + "...",
            "signature_preview": envelope["signature"][:48] + "...",
        }
    else:
        plain_bytes = _decrypt_storage_content(conn, crypto, doc)
        if doc["envelope_json"]:
            envelope = json.loads(doc["envelope_json"])
            _, sender_pk, _ = get_sm2_by_uid(conn, crypto, doc["sender_key_uid"])
            sign_payload = json.dumps(
                {
                    "doc_no": doc["doc_no"],
                    "sender": doc["sender_username"],
                    "receiver": doc["receiver_username"],
                    "iv": envelope["iv"],
                    "cipher": envelope["cipher"],
                    "wrapped_dek": envelope["wrapped_dek"],
                    "plain_sm3": envelope["plain_sm3"],
                    "hmac_sm3": envelope["hmac_sm3"],
                },
                sort_keys=True,
                ensure_ascii=False,
            ).encode("utf-8")
            crypto_report["envelope_verified"] = {
                "signature_verified": crypto.sdf_verify_sm2(sender_pk, sign_payload, envelope["signature"])
            }
            crypto_report["envelope_summary"] = {
                "protocol": envelope["protocol"],
                "sender_key_uid": doc["sender_key_uid"],
                "receiver_key_uid": doc["receiver_key_uid"],
                "wrapped_dek_preview": envelope["wrapped_dek"][:48] + "...",
                "signature_preview": envelope["signature"][:48] + "...",
            }

    record_audit(
        conn, crypto, actor["username"], actor["role"],
        "DOC_VIEW", "DOCUMENT", doc["doc_no"], "SUCCESS",
        "解密查看公文并完成国密签名/摘要验真", client_ip
    )
    return {
        "id": doc["id"],
        "doc_no": doc["doc_no"],
        "title": doc["title"],
        "doc_type": doc["doc_type"],
        "security_level": doc["security_level"],
        "urgency": doc["urgency"],
        "status": doc["status"],
        "sender_id": doc["sender_id"],
        "sender_name": doc["sender_name"],
        "sender_org": doc["sender_org"],
        "receiver_id": doc["receiver_id"],
        "receiver_name": doc["receiver_name"],
        "receiver_org": doc["receiver_org"],
        "reviewer_name": doc["reviewer_name"],
        "review_comment": doc["review_comment"],
        "reviewed_at": doc["reviewed_at"],
        "sent_at": doc["sent_at"],
        "received_at": doc["received_at"],
        "process_note": doc["process_note"],
        "processed_at": doc["processed_at"],
        "created_at": doc["created_at"],
        "content": plain_bytes.decode("utf-8", errors="replace"),
        "crypto_report": crypto_report,
    }
