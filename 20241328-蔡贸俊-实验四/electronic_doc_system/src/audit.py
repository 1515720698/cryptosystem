"""Tamper-evident SM3 hash-chained security audit logging (Golden Rule 3)."""
from __future__ import annotations

import sqlite3
import threading
from typing import TYPE_CHECKING

from .db import utc_now_iso

if TYPE_CHECKING:
    from .crypto_module import CryptoModule

_AUDIT_LOCK = threading.Lock()


def _format_payload(
    seq: int,
    timestamp: str,
    actor_username: str,
    actor_role: str,
    action: str,
    target_type: str,
    target_id: str,
    result: str,
    detail: str,
) -> str:
    return f"{seq}|{timestamp}|{actor_username}|{actor_role}|{action}|{target_type}|{target_id}|{result}|{detail}"


def record_audit(
    conn: sqlite3.Connection,
    crypto: CryptoModule,
    actor_username: str,
    actor_role: str,
    action: str,
    target_type: str,
    target_id: str,
    result: str,
    detail: str,
    client_ip: str = "127.0.0.1",
) -> None:
    """Append an audit log entry chained by SM3 hash to the previous entry."""
    with _AUDIT_LOCK:
        last = conn.execute("SELECT seq, entry_hash FROM audit_logs ORDER BY seq DESC LIMIT 1").fetchone()
        next_seq = (int(last["seq"]) + 1) if last else 1
        prev_hash = last["entry_hash"] if last else ("0" * 64)
        ts = utc_now_iso()
        payload = _format_payload(
            next_seq, ts, actor_username, actor_role, action, target_type, str(target_id), result, detail
        )
        entry_hash = crypto.sdf_hash_sm3(f"{prev_hash}|{payload}".encode("utf-8"))
        conn.execute(
            """INSERT INTO audit_logs
               (seq, timestamp, actor_username, actor_role, action, target_type, target_id,
                result, detail, client_ip, prev_hash, entry_hash)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                next_seq,
                ts,
                actor_username,
                actor_role,
                action,
                target_type,
                str(target_id),
                result,
                detail,
                client_ip,
                prev_hash,
                entry_hash,
            ),
        )
        conn.commit()


def verify_audit_chain(conn: sqlite3.Connection, crypto: CryptoModule) -> dict:
    """Recompute the SM3 hash chain across all audit logs to detect tampering."""
    rows = conn.execute("SELECT * FROM audit_logs ORDER BY seq ASC").fetchall()
    expected_prev = "0" * 64
    tampered_seqs: list[int] = []
    for r in rows:
        payload = _format_payload(
            int(r["seq"]),
            r["timestamp"],
            r["actor_username"],
            r["actor_role"],
            r["action"],
            r["target_type"],
            r["target_id"],
            r["result"],
            r["detail"],
        )
        expected_hash = crypto.sdf_hash_sm3(f"{expected_prev}|{payload}".encode("utf-8"))
        if r["prev_hash"] != expected_prev or r["entry_hash"] != expected_hash:
            tampered_seqs.append(int(r["seq"]))
        expected_prev = r["entry_hash"]
    return {
        "total_entries": len(rows),
        "intact": len(tampered_seqs) == 0,
        "tampered_seqs": tampered_seqs,
        "latest_hash": expected_prev,
    }


def query_audit_logs(
    conn: sqlite3.Connection,
    actor: str = "",
    action: str = "",
    result: str = "",
    keyword: str = "",
    limit: int = 200,
) -> list[dict]:
    """Search security audit logs by actor, action, result, or keyword."""
    clauses = []
    params: list = []
    if actor:
        clauses.append("actor_username LIKE ?")
        params.append(f"%{actor}%")
    if action:
        clauses.append("action = ?")
        params.append(action)
    if result:
        clauses.append("result = ?")
        params.append(result)
    if keyword:
        clauses.append("(detail LIKE ? OR target_id LIKE ? OR actor_username LIKE ?)")
        params.extend([f"%{keyword}%", f"%{keyword}%", f"%{keyword}%"])
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(max(1, min(int(limit), 500)))
    rows = conn.execute(
        f"SELECT * FROM audit_logs {where_sql} ORDER BY seq DESC LIMIT ?",
        params,
    ).fetchall()
    return [dict(r) for r in rows]
