"""Configuration and cryptographic engine discovery for the Electronic Document System."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
WEB_DIR = BASE_DIR / "web"
DATA_DIR = Path(os.environ.get("EDOC_DATA_DIR", BASE_DIR / "data"))
DB_PATH = DATA_DIR / "edoc_system.db"
BACKUP_DIR = DATA_DIR / "backups"
KEK_PATH = DATA_DIR / "kek.seed"

DEFAULT_HOST = os.environ.get("EDOC_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("EDOC_PORT", "8080"))

SESSION_TTL_SECONDS = 3600
MAX_LOGIN_FAILURES = 5
LOCKOUT_SECONDS = 300

# Roles: 2 business roles + 3 security roles ("Three-Admin Separation")
ROLE_OPERATOR = "operator"
ROLE_REVIEWER = "reviewer"
ROLE_SYSADMIN = "sysadmin"
ROLE_SECADMIN = "secadmin"
ROLE_AUDITADMIN = "auditadmin"

ROLE_LABELS = {
    ROLE_OPERATOR: "操作员（科员）",
    ROLE_REVIEWER: "审核员（科长/处长）",
    ROLE_SYSADMIN: "系统管理员",
    ROLE_SECADMIN: "安全保密管理员",
    ROLE_AUDITADMIN: "安全审计员",
}

ALL_PERMISSIONS = [
    ("doc:draft", "公文起草"),
    ("doc:view_outbox", "发文查看与查询"),
    ("doc:send", "公文发送"),
    ("doc:review", "发文审核"),
    ("doc:receive", "公文签收"),
    ("doc:view_inbox", "收文查看与查询"),
    ("doc:process", "收文处理"),
    ("sys:org_manage", "组织单位管理"),
    ("sys:user_manage", "用户账号管理"),
    ("sys:backup", "系统数据备份"),
    ("sys:dict_manage", "数据字典管理（选做）"),
    ("sec:perm_manage", "权限设置管理"),
    ("sec:key_manage", "密钥全生命周期管理"),
    ("audit:log_view", "系统安全日志查询与校验"),
]

DEFAULT_ROLE_PERMISSIONS = {
    ROLE_OPERATOR: [
        "doc:draft",
        "doc:view_outbox",
        "doc:send",
        "doc:receive",
        "doc:view_inbox",
        "doc:process",
    ],
    ROLE_REVIEWER: [
        "doc:view_outbox",
        "doc:review",
        "doc:view_inbox",
    ],
    ROLE_SYSADMIN: [
        "sys:org_manage",
        "sys:user_manage",
        "sys:backup",
        "sys:dict_manage",
    ],
    ROLE_SECADMIN: [
        "sec:perm_manage",
        "sec:key_manage",
    ],
    ROLE_AUDITADMIN: [
        "audit:log_view",
    ],
}


def _supports_sm3(openssl_bin: str) -> bool:
    try:
        res = subprocess.run(
            [openssl_bin, "dgst", "-sm3"],
            input=b"probe",
            capture_output=True,
            timeout=5,
        )
        return res.returncode == 0
    except Exception:
        return False


def find_openssl() -> str:
    """Locate an OpenSSL binary supporting SM2/SM3/SM4."""
    candidates = []
    env_bin = os.environ.get("EDOC_OPENSSL")
    if env_bin:
        candidates.append(env_bin)
    which_bin = shutil.which("openssl")
    if which_bin:
        candidates.append(which_bin)
    candidates.extend([
        r"C:\Program Files\Git\usr\bin\openssl.exe",
        r"C:\Program Files\OpenSSL-Win64\bin\openssl.exe",
        "/usr/bin/openssl",
        "/usr/local/bin/openssl",
    ])
    seen = set()
    for path in candidates:
        if not path or path in seen:
            continue
        seen.add(path)
        if Path(path).exists() and _supports_sm3(path):
            return path
    raise RuntimeError(
        "未找到支持 SM2/SM3/SM4 的 OpenSSL 可执行文件，请通过 EDOC_OPENSSL 环境变量指定路径。"
    )


def find_gmssl() -> str | None:
    """Detect optional GmSSL CLI binary if installed on the host."""
    env_bin = os.environ.get("EDOC_GMSSL")
    if env_bin and Path(env_bin).exists():
        return env_bin
    return shutil.which("gmssl")
