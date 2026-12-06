"""End-to-end automated verification for the Electronic Document System."""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.crypto_module import CryptoModule
from src.server import AppContext, make_handler


class EdocE2ETest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="edoc-e2e-")
        cls.tmp_path = Path(cls.tmp.name)
        cls.db_path = cls.tmp_path / "test_edoc.db"
        cls.kek_path = cls.tmp_path / "test_kek.seed"
        cls.crypto = CryptoModule(kek_path=cls.kek_path)
        cls.ctx = AppContext(db_path=cls.db_path, crypto=cls.crypto)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.ctx))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        # Close thread-local connection if open in main thread
        c = getattr(cls.ctx._local, "conn", None)
        if c is not None:
            c.close()
        try:
            cls.tmp.cleanup()
        except Exception:
            pass

    def request(self, method: str, path: str, body: dict | None = None, token: str = "") -> tuple[int, dict]:
        url = f"http://127.0.0.1:{self.port}{path}"
        headers = {}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def login(self, username: str, password: str) -> str:
        code, res = self.request("POST", "/api/auth/login", {"username": username, "password": password})
        self.assertEqual(code, 200, f"Login failed for {username}: {res}")
        return res["token"]

    def test_01_golden_rule_password_and_key_not_plaintext_in_db(self) -> None:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        users = conn.execute("SELECT username, password_salt, password_hash FROM users").fetchall()
        self.assertGreaterEqual(len(users), 6)
        for u in users:
            self.assertEqual(len(u["password_salt"]), 32)
            self.assertEqual(len(u["password_hash"]), 64)
            self.assertNotIn("2026", u["password_hash"])

        keys = conn.execute("SELECT key_uid, key_type, wrapped_secret FROM crypto_keys").fetchall()
        self.assertGreaterEqual(len(keys), 4)
        for k in keys:
            self.assertNotIn("BEGIN EC PRIVATE KEY", k["wrapped_secret"])
            obj = json.loads(k["wrapped_secret"])
            self.assertEqual(obj["alg"], "SM4-CBC+HMAC-SM3")
        conn.close()

        # Wrong password must return 401
        code, _ = self.request("POST", "/api/auth/login", {"username": "operator1", "password": "wrong"})
        self.assertEqual(code, 401)

    def test_02_three_admin_separation(self) -> None:
        tok_sys = self.login("sysadmin", "SysAdmin@2026")
        tok_sec = self.login("secadmin", "SecAdmin@2026")
        tok_aud = self.login("auditadmin", "AuditAdmin@2026")
        tok_op1 = self.login("operator1", "Operator@2026")

        # SysAdmin cannot manage keys, permissions, audit logs, or draft docs
        self.assertEqual(self.request("GET", "/api/keys", token=tok_sys)[0], 403)
        self.assertEqual(self.request("GET", "/api/permissions", token=tok_sys)[0], 403)
        self.assertEqual(self.request("GET", "/api/audit/logs", token=tok_sys)[0], 403)
        self.assertEqual(self.request("POST", "/api/docs", {"title": "x"}, token=tok_sys)[0], 403)

        # SecAdmin cannot manage users, orgs, audit logs, or draft docs
        self.assertEqual(self.request("POST", "/api/users", {"username": "x"}, token=tok_sec)[0], 403)
        self.assertEqual(self.request("GET", "/api/orgs", token=tok_sec)[0], 403)
        self.assertEqual(self.request("GET", "/api/audit/logs", token=tok_sec)[0], 403)

        # AuditAdmin cannot manage users, keys, permissions, or draft docs
        self.assertEqual(self.request("POST", "/api/users", {"username": "x"}, token=tok_aud)[0], 403)
        self.assertEqual(self.request("GET", "/api/keys", token=tok_aud)[0], 403)
        self.assertEqual(self.request("GET", "/api/permissions", token=tok_aud)[0], 403)

        # Operator cannot review docs
        self.assertEqual(self.request("POST", "/api/docs/1/review", {"approved": True}, token=tok_op1)[0], 403)

        # Verify denied attempts were recorded in audit log
        code, logs = self.request("GET", "/api/audit/logs?result=DENIED", token=tok_aud)
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(logs["items"]), 8)

    def test_03_full_document_exchange_and_tamper_detection(self) -> None:
        tok_op1 = self.login("operator1", "Operator@2026")
        tok_rev = self.login("reviewer1", "Reviewer@2026")
        tok_op2 = self.login("operator2", "Operator@2026")

        secret_body = "【机密公文正文】请各单位于周五前完成国密 SM2/SM3/SM4 改造自查，学号 20241328。"
        # Find operator2 id
        tok_sys = self.login("sysadmin", "SysAdmin@2026")
        _, ures = self.request("GET", "/api/users", token=tok_sys)
        op2_id = next(u["id"] for u in ures["items"] if u["username"] == "operator2")

        # 1. Draft + submit review
        code, created = self.request("POST", "/api/docs", {
            "title": "关于开展商用密码自查的通知",
            "receiver_id": op2_id,
            "doc_type": "通知",
            "security_level": "秘密",
            "urgency": "加急",
            "content": secret_body,
            "submit_review": True,
        }, token=tok_op1)
        self.assertEqual(code, 201, created)
        doc_id = created["id"]
        self.assertEqual(created["status"], "PENDING_REVIEW")

        # Verify plaintext is NOT stored in DB
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT storage_cipher, envelope_json FROM documents WHERE id = ?", (doc_id,)).fetchone()
        self.assertNotIn("20241328", row["storage_cipher"])
        self.assertNotIn("国密", row["storage_cipher"])
        conn.close()

        # 2. Reviewer approves (SM2 signature)
        code, rev = self.request("POST", f"/api/docs/{doc_id}/review", {"approved": True, "comment": "同意印发"}, token=tok_rev)
        self.assertEqual(code, 200, rev)
        self.assertEqual(rev["status"], "APPROVED")

        # 3. Operator1 sends (seals SM2+SM4 signed digital envelope)
        code, sent = self.request("POST", f"/api/docs/{doc_id}/send", {}, token=tok_op1)
        self.assertEqual(code, 200, sent)
        self.assertEqual(sent["status"], "SENT")

        # 4. Operator2 receives (verifies SM2 signature + unseals digital envelope + signs receipt)
        code, rec = self.request("POST", f"/api/docs/{doc_id}/receive", {}, token=tok_op2)
        self.assertEqual(code, 200, rec)
        self.assertEqual(rec["status"], "RECEIVED")
        self.assertTrue(rec["verification"]["signature_verified"])
        self.assertTrue(rec["verification"]["hmac_verified"])
        self.assertTrue(rec["verification"]["sm3_digest_verified"])

        # 5. Operator2 views full detail and processes document
        code, detail = self.request("GET", f"/api/docs/{doc_id}", token=tok_op2)
        self.assertEqual(code, 200, detail)
        self.assertEqual(detail["content"], secret_body)
        self.assertTrue(detail["crypto_report"]["review_sig_verified"])
        self.assertTrue(detail["crypto_report"]["receipt_sig_verified"])
        self.assertTrue(detail["crypto_report"]["envelope_verified"]["signature_verified"])

        code, proc = self.request("POST", f"/api/docs/{doc_id}/process", {"process_note": "已落实并归档"}, token=tok_op2)
        self.assertEqual(code, 200, proc)
        self.assertEqual(proc["status"], "PROCESSED")

    def test_04_key_lifecycle_and_audit_chain(self) -> None:
        tok_sec = self.login("secadmin", "SecAdmin@2026")
        tok_aud = self.login("auditadmin", "AuditAdmin@2026")
        tok_sys = self.login("sysadmin", "SysAdmin@2026")

        # Rotate SM4 storage key V1 -> V2
        code, rot = self.request("POST", "/api/keys/sm4/rotate", {"remark": "定期轮换测试"}, token=tok_sec)
        self.assertEqual(code, 201, rot)
        self.assertEqual(rot["key_uid"], "SM4-STORAGE-V2")

        # Export SM2 public key
        code, exp = self.request("GET", "/api/keys/SM2-U5-V1/export_public", token=tok_sec)
        self.assertEqual(code, 200, exp)
        self.assertIn("BEGIN PUBLIC KEY", exp["public_key_pem"])

        # Rotate operator1 SM2 keypair V1 -> V2, then revoke and destroy V1
        code, kgen = self.request("POST", "/api/keys/sm2", {"user_id": 5, "remark": "轮换 SM2"}, token=tok_sec)
        self.assertEqual(code, 201, kgen)
        self.assertEqual(self.request("POST", "/api/keys/SM2-U5-V1/revoke", {"reason": "测试吊销"}, token=tok_sec)[0], 200)
        self.assertEqual(self.request("POST", "/api/keys/SM2-U5-V1/destroy", {}, token=tok_sec)[0], 200)

        # Confirm V1 wrapped_secret is overwritten with DESTROYED
        conn = sqlite3.connect(str(self.db_path))
        ws = conn.execute("SELECT wrapped_secret, status FROM crypto_keys WHERE key_uid = 'SM2-U5-V1'").fetchone()
        self.assertEqual(ws[0], "DESTROYED")
        self.assertEqual(ws[1], "DESTROYED")
        conn.close()

        # SysAdmin creates DB backup
        code, bkp = self.request("POST", "/api/system/backup", {}, token=tok_sys)
        self.assertEqual(code, 200, bkp)
        self.assertEqual(len(bkp["sm3"]), 64)

        # Verify SM3 audit log chain is completely intact
        code, ver = self.request("GET", "/api/audit/verify", token=tok_aud)
        self.assertEqual(code, 200, ver)
        self.assertTrue(ver["intact"])
        self.assertEqual(ver["tampered_seqs"], [])

    def test_05_tamper_detection(self) -> None:
        tok_op2 = self.login("operator2", "Operator@2026")
        tok_aud = self.login("auditadmin", "AuditAdmin@2026")

        # Tamper with document storage_hmac in DB -> viewing must fail
        conn = sqlite3.connect(str(self.db_path))
        row = conn.execute("SELECT id, envelope_json FROM documents LIMIT 1").fetchone()
        doc_id = row[0]
        env = json.loads(row[1])
        env["plain_sm3"] = "f" * 64
        conn.execute("UPDATE documents SET envelope_json = ? WHERE id = ?", (json.dumps(env), doc_id))
        conn.commit()
        code, res = self.request("GET", f"/api/docs/{doc_id}", token=tok_op2)
        self.assertEqual(code, 400)
        self.assertIn("验签失败", res["error"])

        # Tamper with audit_logs detail -> SM3 chain verify must catch seq=2
        conn.execute("UPDATE audit_logs SET detail = 'TAMPERED_DETAIL' WHERE seq = 2")
        conn.commit()
        conn.close()

        code, ver = self.request("GET", "/api/audit/verify", token=tok_aud)
        self.assertEqual(code, 200)
        self.assertFalse(ver["intact"])
        self.assertIn(2, ver["tampered_seqs"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
