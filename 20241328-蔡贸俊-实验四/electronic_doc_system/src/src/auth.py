"""Authentication (salted SM3), session management, and RBAC access control."""
from __future__ import annotations

import datetime as _dt
import secrets
import sqlite3
import time
from typing import TYPE_CHECKING

from .audit import record_audit
from .config import LOCKOUT_SECONDS, MAX_LOGIN_FAILURES, ROLE_LABELS, SESSION_TTL_SECONDS

if TYPE_CHECKING:
    from .crypto_module import CryptoModule


class AuthError(Exception):
    """Authentication failed."""


class PermissionDeniedError(Exception):
    """Caller lacks required RBAC permission."""


def get_role_permissions(conn: sqlite3.Connection, role: str) -> list[str]:
    rows = conn.execute(
        "SELECT perm_code FROM role_permissions WHERE role = ? AND enabled = 1 ORDER BY perm_code",
        (role,),
    ).fetchall()
    return [r["perm_code"] for r in rows]


def authenticate_user(
    conn: sqlite3.Connection,
    crypto: CryptoModule,
    username: str,
    password: str,
    client_ip: str = "127.0.0.1",
) -> dict:
    """Verify user credentials via salted SM3 digest and issue a session token."""
    user = conn.execute(
        """SELECT u.*, o.name AS org_name
           FROM users u JOIN orgs o ON u.org_id = o.id
           WHERE u.username = ?""",
        (username.strip(),),
    ).fetchone()
    if not user:
        record_audit(
            conn, crypto, username or "<empty>", "ANONYMOUS",
            "LOGIN", "USER", username or "-", "FAIL", "用户名不存在", client_ip
        )
        raise AuthError("用户名或口令错误")

    if user["status"] == "DISABLED":
        record_audit(
            conn, crypto, user["username"], user["role"],
            "LOGIN", "USER", str(user["id"]), "DENIED", "账号已被停用", client_ip
        )
        raise AuthError("账号已被停用，请联系系统管理员")

    if user["locked_until"]:
        lock_dt = _dt.datetime.strptime(user["locked_until"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
        now_dt = _dt.datetime.now(_dt.timezone.utc)
        if now_dt < lock_dt:
            record_audit(
                conn, crypto, user["username"], user["role"],
                "LOGIN", "USER", str(user["id"]), "DENIED", "连续失败触发账号临时锁定", client_ip
            )
            raise AuthError(f"账号已锁定，请在 {user['locked_until']} 后重试")
        # Unlock expired lock
        conn.execute("UPDATE users SET failed_attempts = 0, locked_until = NULL, status = 'ACTIVE' WHERE id = ?", (user["id"],))
        conn.commit()

    if not crypto.verify_password_sm3(password, user["password_salt"], user["password_hash"]):
        fails = int(user["failed_attempts"]) + 1
        locked_until = None
        new_status = user["status"]
        if fails >= MAX_LOGIN_FAILURES:
            locked_until = (
                _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(seconds=LOCKOUT_SECONDS)
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
            new_status = "LOCKED"
        conn.execute(
            "UPDATE users SET failed_attempts = ?, locked_until = ?, status = ? WHERE id = ?",
            (fails, locked_until, new_status, user["id"]),
        )
        conn.commit()
        record_audit(
            conn, crypto, user["username"], user["role"],
            "LOGIN", "USER", str(user["id"]), "FAIL",
            f"加盐 SM3 口令校验失败（第 {fails} 次）", client_ip
        )
        raise AuthError("用户名或口令错误")

    # Reset failed attempts and create session
    conn.execute("UPDATE users SET failed_attempts = 0, locked_until = NULL, status = 'ACTIVE' WHERE id = ?", (user["id"],))
    now_ts = int(time.time())
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, user["id"], now_ts, now_ts + SESSION_TTL_SECONDS),
    )
    conn.commit()

    perms = get_role_permissions(conn, user["role"])
    record_audit(
        conn, crypto, user["username"], user["role"],
        "LOGIN", "USER", str(user["id"]), "SUCCESS",
        "加盐 SM3 身份鉴别通过并签发会话令牌", client_ip
    )
    return {
        "token": token,
        "user": {
            "id": user["id"],
            "username": user["username"],
            "real_name": user["real_name"],
            "role": user["role"],
            "role_label": ROLE_LABELS.get(user["role"], user["role"]),
            "org_id": user["org_id"],
            "org_name": user["org_name"],
            "permissions": perms,
        },
    }


def get_session_user(conn: sqlite3.Connection, token: str) -> dict | None:
    if not token:
        return None
    now_ts = int(time.time())
    row = conn.execute(
        """SELECT u.*, o.name AS org_name, s.expires_at
           FROM sessions s
           JOIN users u ON s.user_id = u.id
           JOIN orgs o ON u.org_id = o.id
           WHERE s.token = ?""",
        (token,),
    ).fetchone()
    if not row:
        return None
    if int(row["expires_at"]) < now_ts or row["status"] != "ACTIVE":
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "real_name": row["real_name"],
        "role": row["role"],
        "role_label": ROLE_LABELS.get(row["role"], row["role"]),
        "org_id": row["org_id"],
        "org_name": row["org_name"],
        "permissions": get_role_permissions(conn, row["role"]),
    }


def logout_user(conn: sqlite3.Connection, crypto: CryptoModule, token: str, user: dict | None, client_ip: str = "127.0.0.1") -> None:
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    conn.commit()
    if user:
        record_audit(
            conn, crypto, user["username"], user["role"],
            "LOGOUT", "SESSION", str(user["id"]), "SUCCESS", "用户主动退出登录", client_ip
        )


def require_permission(
    conn: sqlite3.Connection,
    crypto: CryptoModule,
    user: dict,
    perm_code: str,
    target_type: str = "API",
    target_id: str = "-",
    client_ip: str = "127.0.0.1",
) -> None:
    """Enforce RBAC permission and record audit event when access is denied."""
    if perm_code not in user.get("permissions", []):
        record_audit(
            conn, crypto, user["username"], user["role"],
            f"ACCESS_DENIED:{perm_code}", target_type, target_id, "DENIED",
            f"越权操作被拦截：角色 {user['role']} 未被授予权限 {perm_code}", client_ip
        )
        raise PermissionDeniedError(f"权限不足：缺少「{perm_code}」权限")
