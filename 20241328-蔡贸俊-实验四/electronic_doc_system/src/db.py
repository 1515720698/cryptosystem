"""SQLite database schema and initial bootstrap for the Electronic Document System."""
from __future__ import annotations

import datetime as _dt
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

from .config import (
    ALL_PERMISSIONS,
    BACKUP_DIR,
    DATA_DIR,
    DB_PATH,
    DEFAULT_ROLE_PERMISSIONS,
    ROLE_AUDITADMIN,
    ROLE_OPERATOR,
    ROLE_REVIEWER,
    ROLE_SECADMIN,
    ROLE_SYSADMIN,
)

if TYPE_CHECKING:
    from .crypto_module import CryptoModule


def utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def future_iso(days: int = 365) -> str:
    return (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS orgs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    parent_id INTEGER DEFAULT NULL,
    contact TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    real_name TEXT NOT NULL,
    role TEXT NOT NULL,
    org_id INTEGER NOT NULL REFERENCES orgs(id),
    password_salt TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT DEFAULT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role TEXT NOT NULL,
    perm_code TEXT NOT NULL,
    perm_name TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    updated_by TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (role, perm_code)
);

CREATE TABLE IF NOT EXISTS crypto_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_uid TEXT NOT NULL UNIQUE,
    owner_user_id INTEGER DEFAULT NULL REFERENCES users(id),
    key_type TEXT NOT NULL,
    algorithm TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    public_key_pem TEXT DEFAULT '',
    wrapped_secret TEXT NOT NULL,
    usage_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_used_at TEXT DEFAULT NULL,
    revoked_at TEXT DEFAULT NULL,
    destroyed_at TEXT DEFAULT NULL,
    remark TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS key_lifecycle_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_uid TEXT NOT NULL,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_no TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    doc_type TEXT NOT NULL DEFAULT '通知',
    security_level TEXT NOT NULL DEFAULT '内部',
    urgency TEXT NOT NULL DEFAULT '普通',
    sender_id INTEGER NOT NULL REFERENCES users(id),
    sender_org_id INTEGER NOT NULL REFERENCES orgs(id),
    receiver_id INTEGER NOT NULL REFERENCES users(id),
    receiver_org_id INTEGER NOT NULL REFERENCES orgs(id),
    status TEXT NOT NULL,
    storage_key_uid TEXT NOT NULL,
    storage_iv TEXT NOT NULL,
    storage_cipher TEXT NOT NULL,
    storage_hmac TEXT NOT NULL,
    content_sm3 TEXT NOT NULL,
    reviewer_id INTEGER DEFAULT NULL REFERENCES users(id),
    review_comment TEXT DEFAULT '',
    reviewed_at TEXT DEFAULT NULL,
    review_sig TEXT DEFAULT '',
    review_key_uid TEXT DEFAULT '',
    envelope_json TEXT DEFAULT '',
    sender_key_uid TEXT DEFAULT '',
    receiver_key_uid TEXT DEFAULT '',
    sent_at TEXT DEFAULT NULL,
    received_at TEXT DEFAULT NULL,
    receipt_sig TEXT DEFAULT '',
    receipt_key_uid TEXT DEFAULT '',
    process_note TEXT DEFAULT '',
    processed_at TEXT DEFAULT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seq INTEGER NOT NULL UNIQUE,
    timestamp TEXT NOT NULL,
    actor_username TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    action TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    result TEXT NOT NULL,
    detail TEXT NOT NULL,
    client_ip TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS data_dicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dict_type TEXT NOT NULL,
    dict_key TEXT NOT NULL,
    dict_label TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 1,
    enabled INTEGER NOT NULL DEFAULT 1,
    UNIQUE (dict_type, dict_key)
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
"""


def init_db(conn: sqlite3.Connection, crypto: CryptoModule) -> None:
    """Create schema and seed initial data if database is empty."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    conn.executescript(SCHEMA_SQL)

    row = conn.execute("SELECT COUNT(*) AS cnt FROM orgs").fetchone()
    if row["cnt"] > 0:
        conn.commit()
        return

    now = utc_now_iso()
    exp = future_iso(365)

    # 1. Seed organizations
    orgs = [
        ("ORG-001", "总办公厅", None, "010-80000001"),
        ("ORG-002", "信息安全处", 1, "010-80000002"),
        ("ORG-003", "政务机要科", 1, "010-80000003"),
    ]
    for code, name, parent_id, contact in orgs:
        conn.execute(
            "INSERT INTO orgs (code, name, parent_id, contact, created_at) VALUES (?, ?, ?, ?, ?)",
            (code, name, parent_id, contact, now),
        )

    # 2. Seed permissions matrix
    for role, enabled_codes in DEFAULT_ROLE_PERMISSIONS.items():
        enabled_set = set(enabled_codes)
        for perm_code, perm_name in ALL_PERMISSIONS:
            conn.execute(
                """INSERT INTO role_permissions
                   (role, perm_code, perm_name, enabled, updated_by, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (role, perm_code, perm_name, 1 if perm_code in enabled_set else 0, "system_init", now),
            )

    # 3. Seed users (passwords stored ONLY as salted SM3 hash)
    seed_users = [
        ("sysadmin", "系统管理员", ROLE_SYSADMIN, 1, "SysAdmin@2026"),
        ("secadmin", "安全保密管理员", ROLE_SECADMIN, 1, "SecAdmin@2026"),
        ("auditadmin", "安全审计员", ROLE_AUDITADMIN, 1, "AuditAdmin@2026"),
        ("reviewer1", "张科长（审核员）", ROLE_REVIEWER, 2, "Reviewer@2026"),
        ("operator1", "李科员（信息安全处）", ROLE_OPERATOR, 2, "Operator@2026"),
        ("operator2", "王科员（政务机要科）", ROLE_OPERATOR, 3, "Operator@2026"),
    ]
    user_ids: dict[str, int] = {}
    for username, real_name, role, org_id, raw_pwd in seed_users:
        salt_hex, sm3_hash = crypto.hash_password_sm3(raw_pwd)
        cur = conn.execute(
            """INSERT INTO users
               (username, real_name, role, org_id, password_salt, password_hash, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE', ?)""",
            (username, real_name, role, org_id, salt_hex, sm3_hash, now),
        )
        user_ids[username] = int(cur.lastrowid)

    # 4. Seed system SM4 storage key (wrapped with KEK, never plaintext)
    import secrets

    storage_sm4 = secrets.token_bytes(16)
    wrapped_sm4 = crypto.wrap_secret(storage_sm4.hex().encode("ascii"))
    storage_uid = "SM4-STORAGE-V1"
    conn.execute(
        """INSERT INTO crypto_keys
           (key_uid, owner_user_id, key_type, algorithm, version, status,
            public_key_pem, wrapped_secret, created_at, expires_at, remark)
           VALUES (?, NULL, 'SM4_STORAGE', 'SM4-CBC+HMAC-SM3', 1, 'ACTIVE', '', ?, ?, ?, ?)""",
        (storage_uid, wrapped_sm4, now, exp, "系统公文静态存储主工作密钥"),
    )
    conn.execute(
        "INSERT INTO key_lifecycle_logs (key_uid, action, actor, detail, created_at) VALUES (?, 'GENERATE', 'system_init', ?, ?)",
        (storage_uid, "初始化生成系统 SM4 存储工作密钥（KEK 封装存储）", now),
    )

    # 5. Seed SM2 keypairs for business users (operator1, operator2, reviewer1)
    for uname in ("operator1", "operator2", "reviewer1"):
        uid = user_ids[uname]
        sk_pem, pk_pem = crypto.sdf_generate_keypair_sm2()
        wrapped_sk = crypto.wrap_secret(sk_pem.encode("utf-8"))
        k_uid = f"SM2-U{uid}-V1"
        conn.execute(
            """INSERT INTO crypto_keys
               (key_uid, owner_user_id, key_type, algorithm, version, status,
                public_key_pem, wrapped_secret, created_at, expires_at, remark)
               VALUES (?, ?, 'SM2_KEYPAIR', 'SM2-256', 1, 'ACTIVE', ?, ?, ?, ?, ?)""",
            (k_uid, uid, pk_pem, wrapped_sk, now, exp, f"用户 {uname} 的 SM2 签名与数字信封密钥对"),
        )
        conn.execute(
            "INSERT INTO key_lifecycle_logs (key_uid, action, actor, detail, created_at) VALUES (?, 'GENERATE', 'system_init', ?, ?)",
            (k_uid, f"初始化生成用户 {uname} SM2 密钥对（私钥经 KEK+SM4 加密存储）", now),
        )

    # 6. Seed data dictionary (optional item included)
    dicts = [
        ("doc_type", "notice", "通知", 1),
        ("doc_type", "report", "请示", 2),
        ("doc_type", "bulletin", "通报", 3),
        ("doc_type", "letter", "函件", 4),
        ("security_level", "public", "公开", 1),
        ("security_level", "internal", "内部", 2),
        ("security_level", "secret", "秘密", 3),
        ("security_level", "confidential", "机密", 4),
        ("urgency", "normal", "普通", 1),
        ("urgency", "urgent", "加急", 2),
        ("urgency", "top_urgent", "特急", 3),
    ]
    for dtype, dkey, dlabel, sort_ord in dicts:
        conn.execute(
            "INSERT INTO data_dicts (dict_type, dict_key, dict_label, sort_order, enabled) VALUES (?, ?, ?, ?, 1)",
            (dtype, dkey, dlabel, sort_ord),
        )

    # 7. Seed initial genesis audit log entry
    genesis_prev = "0" * 64
    payload = f"1|{now}|system_init|SYSTEM|SYSTEM_INIT|SYSTEM|0|SUCCESS|系统初始化完成（三员分立、SM3加盐认证、SM2/SM4密钥封装就绪）"
    entry_hash = crypto.sdf_hash_sm3((genesis_prev + "|" + payload).encode("utf-8"))
    conn.execute(
        """INSERT INTO audit_logs
           (seq, timestamp, actor_username, actor_role, action, target_type, target_id,
            result, detail, client_ip, prev_hash, entry_hash)
           VALUES (1, ?, 'system_init', 'SYSTEM', 'SYSTEM_INIT', 'SYSTEM', '0', 'SUCCESS', ?, '127.0.0.1', ?, ?)""",
        (now, "系统初始化完成（三员分立、SM3加盐认证、SM2/SM4密钥封装就绪）", genesis_prev, entry_hash),
    )
    conn.commit()
