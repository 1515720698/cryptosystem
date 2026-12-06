"""Commercial Cryptography Module (SM2 / SM3 / HMAC-SM3 / SM4).

Structured after GM/T 0018 (SDF) and GM/T 0016 (SKF) cryptographic module interfaces,
backed by OpenSSL 3.x (or GmSSL) commercial cryptography primitives.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import subprocess
import tempfile
import threading
from pathlib import Path

from .config import DATA_DIR, KEK_PATH, find_gmssl, find_openssl


class CryptoError(RuntimeError):
    """Raised when a cryptographic operation or verification fails."""


class CryptoModule:
    """Thread-safe SM2/SM3/SM4 cryptographic service provider."""

    def __init__(self, openssl_bin: str | None = None, kek_path: Path | None = None) -> None:
        self.openssl_bin = openssl_bin or find_openssl()
        self.gmssl_bin = find_gmssl()
        self.kek_path = kek_path or KEK_PATH
        self._lock = threading.Lock()
        self._kek_enc: bytes | None = None
        self._kek_mac: bytes | None = None
        self._ensure_kek()

    def _run_openssl(self, args: list[str], stdin_bytes: bytes | None = None) -> bytes:
        res = subprocess.run(
            [self.openssl_bin, *args],
            input=stdin_bytes,
            capture_output=True,
            timeout=15,
        )
        if res.returncode != 0:
            err = res.stderr.decode("utf-8", errors="replace").strip()
            raise CryptoError(f"OpenSSL 命令执行失败 ({' '.join(args)}): {err}")
        return res.stdout

    def engine_info(self) -> dict:
        """Return runtime cryptographic engine metadata."""
        ver = self._run_openssl(["version"]).decode("utf-8", errors="replace").strip()
        return {
            "provider": "Software Crypto Module (SDF-Compatible Abstraction)",
            "openssl_bin": self.openssl_bin,
            "openssl_version": ver,
            "gmssl_bin": self.gmssl_bin or "未检测到（当前由 OpenSSL 3.x 提供国密算法）",
            "algorithms": ["SM2 (256-bit)", "SM3", "HMAC-SM3", "SM4-CBC"],
            "kek_storage": str(self.kek_path),
        }

    # ------------------------------------------------------------------
    # Master KEK management (kept outside SQLite DB)
    # ------------------------------------------------------------------
    def _ensure_kek(self) -> None:
        with self._lock:
            self.kek_path.parent.mkdir(parents=True, exist_ok=True)
            if not self.kek_path.exists():
                seed = secrets.token_bytes(32)
                self.kek_path.write_bytes(seed)
                try:
                    os.chmod(self.kek_path, 0o600)
                except OSError:
                    pass
            seed = self.kek_path.read_bytes()
            if len(seed) < 32:
                raise CryptoError("主密钥种子文件格式损坏")
            self._kek_enc = bytes.fromhex(self.sdf_hmac_sm3(seed, b"EDOC-KEK-ENC-V1"))[:16]
            self._kek_mac = bytes.fromhex(self.sdf_hmac_sm3(seed, b"EDOC-KEK-MAC-V1"))

    # ------------------------------------------------------------------
    # SM3 & HMAC-SM3
    # ------------------------------------------------------------------
    def sdf_hash_sm3(self, data: bytes) -> str:
        """Compute SM3 digest and return lowercase 64-char hex string."""
        with tempfile.TemporaryDirectory(prefix="edoc-sm3-") as tmp:
            in_path = Path(tmp) / "in.bin"
            in_path.write_bytes(data)
            out = self._run_openssl(["dgst", "-sm3", "-r", str(in_path)])
        return out.decode("utf-8").strip().split()[0].lower()

    def sdf_hmac_sm3(self, key: bytes, data: bytes) -> str:
        """Compute HMAC-SM3 MAC and return lowercase 64-char hex string."""
        if not key:
            raise CryptoError("HMAC-SM3 密钥不能为空")
        with tempfile.TemporaryDirectory(prefix="edoc-hmac-") as tmp:
            in_path = Path(tmp) / "in.bin"
            in_path.write_bytes(data)
            out = self._run_openssl(
                ["dgst", "-sm3", "-mac", "HMAC", "-macopt", f"hexkey:{key.hex()}", "-r", str(in_path)]
            )
        return out.decode("utf-8").strip().split()[0].lower()

    # ------------------------------------------------------------------
    # Golden Rule 1: Salted SM3 password hashing
    # ------------------------------------------------------------------
    def hash_password_sm3(self, password: str, salt_hex: str | None = None) -> tuple[str, str]:
        """Compute salted SM3 hash: SM3(salt_bytes || password_utf8)."""
        if not password:
            raise CryptoError("口令不能为空")
        salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
        digest = self.sdf_hash_sm3(salt + password.encode("utf-8"))
        return salt.hex(), digest

    def verify_password_sm3(self, password: str, salt_hex: str, expected_hash: str) -> bool:
        """Constant-time verification of a salted SM3 password digest."""
        _, actual = self.hash_password_sm3(password, salt_hex)
        return secrets.compare_digest(actual, expected_hash.lower())

    # ------------------------------------------------------------------
    # SM4-CBC symmetric encryption / decryption
    # ------------------------------------------------------------------
    def sdf_encrypt_sm4(self, key: bytes, plaintext: bytes, iv: bytes | None = None) -> tuple[str, str]:
        """Encrypt bytes with SM4-CBC; return (iv_b64, ciphertext_b64)."""
        if len(key) != 16:
            raise CryptoError("SM4 密钥长度必须为 16 字节")
        iv_bytes = iv if iv is not None else secrets.token_bytes(16)
        if len(iv_bytes) != 16:
            raise CryptoError("SM4 IV 长度必须为 16 字节")
        with tempfile.TemporaryDirectory(prefix="edoc-sm4e-") as tmp:
            in_path = Path(tmp) / "plain.bin"
            out_path = Path(tmp) / "cipher.bin"
            in_path.write_bytes(plaintext)
            self._run_openssl([
                "enc", "-sm4-cbc",
                "-K", key.hex(),
                "-iv", iv_bytes.hex(),
                "-in", str(in_path),
                "-out", str(out_path),
            ])
            cipher = out_path.read_bytes()
        return base64.b64encode(iv_bytes).decode("ascii"), base64.b64encode(cipher).decode("ascii")

    def sdf_decrypt_sm4(self, key: bytes, iv_b64: str, ciphertext_b64: str) -> bytes:
        """Decrypt SM4-CBC ciphertext and return plaintext bytes."""
        if len(key) != 16:
            raise CryptoError("SM4 密钥长度必须为 16 字节")
        iv_bytes = base64.b64decode(iv_b64)
        cipher_bytes = base64.b64decode(ciphertext_b64)
        with tempfile.TemporaryDirectory(prefix="edoc-sm4d-") as tmp:
            in_path = Path(tmp) / "cipher.bin"
            out_path = Path(tmp) / "plain.bin"
            in_path.write_bytes(cipher_bytes)
            self._run_openssl([
                "enc", "-d", "-sm4-cbc",
                "-K", key.hex(),
                "-iv", iv_bytes.hex(),
                "-in", str(in_path),
                "-out", str(out_path),
            ])
            return out_path.read_bytes()

    # ------------------------------------------------------------------
    # Authenticated Key / Secret Wrapping (SM4-CBC + HMAC-SM3)
    # ------------------------------------------------------------------
    def wrap_secret(self, plaintext: bytes) -> str:
        """Encrypt and authenticate sensitive key material using KEK."""
        assert self._kek_enc is not None and self._kek_mac is not None
        iv_b64, ct_b64 = self.sdf_encrypt_sm4(self._kek_enc, plaintext)
        mac_input = base64.b64decode(iv_b64) + base64.b64decode(ct_b64)
        mac_hex = self.sdf_hmac_sm3(self._kek_mac, mac_input)
        return json.dumps(
            {"alg": "SM4-CBC+HMAC-SM3", "iv": iv_b64, "ct": ct_b64, "mac": mac_hex},
            separators=(",", ":"),
        )

    def unwrap_secret(self, wrapped_json: str) -> bytes:
        """Verify HMAC-SM3 tag and decrypt key material with KEK."""
        assert self._kek_enc is not None and self._kek_mac is not None
        obj = json.loads(wrapped_json)
        iv_b64 = obj["iv"]
        ct_b64 = obj["ct"]
        expected_mac = obj["mac"]
        mac_input = base64.b64decode(iv_b64) + base64.b64decode(ct_b64)
        actual_mac = self.sdf_hmac_sm3(self._kek_mac, mac_input)
        if not secrets.compare_digest(actual_mac, expected_mac):
            raise CryptoError("密钥密文完整性校验失败（HMAC-SM3 不匹配，疑似被篡改）")
        return self.sdf_decrypt_sm4(self._kek_enc, iv_b64, ct_b64)

    # ------------------------------------------------------------------
    # SM2 Asymmetric KeyPair, Sign/Verify, Encrypt/Decrypt
    # ------------------------------------------------------------------
    def sdf_generate_keypair_sm2(self) -> tuple[str, str]:
        """Generate an SM2 keypair; return (private_pem, public_pem)."""
        with tempfile.TemporaryDirectory(prefix="edoc-sm2k-") as tmp:
            sk_path = Path(tmp) / "sk.pem"
            pk_path = Path(tmp) / "pk.pem"
            self._run_openssl(["ecparam", "-name", "SM2", "-genkey", "-noout", "-out", str(sk_path)])
            self._run_openssl(["ec", "-in", str(sk_path), "-pubout", "-out", str(pk_path)])
            return sk_path.read_text(encoding="utf-8"), pk_path.read_text(encoding="utf-8")

    def sdf_sign_sm2(self, private_pem: str, data: bytes) -> str:
        """Sign data with SM2 private key and SM3 hash; return base64 signature."""
        with tempfile.TemporaryDirectory(prefix="edoc-sm2s-") as tmp:
            sk_path = Path(tmp) / "sk.pem"
            msg_path = Path(tmp) / "msg.bin"
            sig_path = Path(tmp) / "sig.bin"
            sk_path.write_text(private_pem, encoding="utf-8")
            msg_path.write_bytes(data)
            self._run_openssl(["dgst", "-sm3", "-sign", str(sk_path), "-out", str(sig_path), str(msg_path)])
            return base64.b64encode(sig_path.read_bytes()).decode("ascii")

    def sdf_verify_sm2(self, public_pem: str, data: bytes, signature_b64: str) -> bool:
        """Verify an SM2 signature with SM3 hash."""
        try:
            sig_bytes = base64.b64decode(signature_b64)
        except Exception:
            return False
        with tempfile.TemporaryDirectory(prefix="edoc-sm2v-") as tmp:
            pk_path = Path(tmp) / "pk.pem"
            msg_path = Path(tmp) / "msg.bin"
            sig_path = Path(tmp) / "sig.bin"
            pk_path.write_text(public_pem, encoding="utf-8")
            msg_path.write_bytes(data)
            sig_path.write_bytes(sig_bytes)
            res = subprocess.run(
                [self.openssl_bin, "dgst", "-sm3", "-verify", str(pk_path), "-signature", str(sig_path), str(msg_path)],
                capture_output=True,
                timeout=15,
            )
            return res.returncode == 0 and b"Verified OK" in res.stdout

    def sdf_encrypt_sm2(self, public_pem: str, plaintext: bytes) -> str:
        """Encrypt small secret (e.g., SM4 key) using SM2 public key; return base64."""
        with tempfile.TemporaryDirectory(prefix="edoc-sm2e-") as tmp:
            pk_path = Path(tmp) / "pk.pem"
            in_path = Path(tmp) / "in.bin"
            out_path = Path(tmp) / "out.bin"
            pk_path.write_text(public_pem, encoding="utf-8")
            in_path.write_bytes(plaintext)
            self._run_openssl([
                "pkeyutl", "-encrypt",
                "-inkey", str(pk_path), "-pubin",
                "-in", str(in_path), "-out", str(out_path),
            ])
            return base64.b64encode(out_path.read_bytes()).decode("ascii")

    def sdf_decrypt_sm2(self, private_pem: str, ciphertext_b64: str) -> bytes:
        """Decrypt SM2 ciphertext using SM2 private key."""
        cipher_bytes = base64.b64decode(ciphertext_b64)
        with tempfile.TemporaryDirectory(prefix="edoc-sm2d-") as tmp:
            sk_path = Path(tmp) / "sk.pem"
            in_path = Path(tmp) / "in.bin"
            out_path = Path(tmp) / "out.bin"
            sk_path.write_text(private_pem, encoding="utf-8")
            in_path.write_bytes(cipher_bytes)
            self._run_openssl([
                "pkeyutl", "-decrypt",
                "-inkey", str(sk_path),
                "-in", str(in_path), "-out", str(out_path),
            ])
            return out_path.read_bytes()

    # ------------------------------------------------------------------
    # Signed Digital Envelope Protocol (SM4 + SM2 + SM3/HMAC-SM3)
    # ------------------------------------------------------------------
    def seal_digital_envelope(
        self,
        plaintext: bytes,
        sender_private_pem: str,
        receiver_public_pem: str,
        metadata: dict,
    ) -> dict:
        """Create a signed digital envelope: SM4(DEK, M) || SM2_Enc(PK_recv, DEK) || SM2_Sign(SK_send, ...)."""
        dek = secrets.token_bytes(16)
        iv_b64, cipher_b64 = self.sdf_encrypt_sm4(dek, plaintext)
        plain_sm3 = self.sdf_hash_sm3(plaintext)
        mac_tag = self.sdf_hmac_sm3(dek, base64.b64decode(iv_b64) + base64.b64decode(cipher_b64))
        wrapped_dek_b64 = self.sdf_encrypt_sm2(receiver_public_pem, dek)

        sign_payload = json.dumps(
            {
                "doc_no": metadata.get("doc_no", ""),
                "sender": metadata.get("sender", ""),
                "receiver": metadata.get("receiver", ""),
                "iv": iv_b64,
                "cipher": cipher_b64,
                "wrapped_dek": wrapped_dek_b64,
                "plain_sm3": plain_sm3,
                "hmac_sm3": mac_tag,
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
        signature_b64 = self.sdf_sign_sm2(sender_private_pem, sign_payload)
        return {
            "protocol": "SM2+SM4-CBC+HMAC-SM3+SM2-Sign",
            "iv": iv_b64,
            "cipher": cipher_b64,
            "wrapped_dek": wrapped_dek_b64,
            "plain_sm3": plain_sm3,
            "hmac_sm3": mac_tag,
            "signature": signature_b64,
        }

    def open_digital_envelope(
        self,
        envelope: dict,
        receiver_private_pem: str,
        sender_public_pem: str,
        metadata: dict,
    ) -> tuple[bytes, dict]:
        """Verify sender SM2 signature, unwrap DEK via SM2, verify HMAC-SM3, and decrypt SM4 payload."""
        sign_payload = json.dumps(
            {
                "doc_no": metadata.get("doc_no", ""),
                "sender": metadata.get("sender", ""),
                "receiver": metadata.get("receiver", ""),
                "iv": envelope["iv"],
                "cipher": envelope["cipher"],
                "wrapped_dek": envelope["wrapped_dek"],
                "plain_sm3": envelope["plain_sm3"],
                "hmac_sm3": envelope["hmac_sm3"],
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
        sig_ok = self.sdf_verify_sm2(sender_public_pem, sign_payload, envelope["signature"])
        if not sig_ok:
            raise CryptoError("数字信封发件人 SM2 签名验签失败（公文或信封可能被篡改）")

        dek = self.sdf_decrypt_sm2(receiver_private_pem, envelope["wrapped_dek"])
        actual_mac = self.sdf_hmac_sm3(
            dek,
            base64.b64decode(envelope["iv"]) + base64.b64decode(envelope["cipher"]),
        )
        if not secrets.compare_digest(actual_mac, envelope["hmac_sm3"]):
            raise CryptoError("密文 HMAC-SM3 完整性校验失败")

        plaintext = self.sdf_decrypt_sm4(dek, envelope["iv"], envelope["cipher"])
        actual_sm3 = self.sdf_hash_sm3(plaintext)
        if not secrets.compare_digest(actual_sm3, envelope["plain_sm3"]):
            raise CryptoError("明文 SM3 摘要校验失败")

        return plaintext, {
            "signature_verified": True,
            "hmac_verified": True,
            "sm3_digest_verified": True,
            "plain_sm3": actual_sm3,
        }
