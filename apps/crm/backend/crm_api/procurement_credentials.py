from __future__ import annotations

import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken


class ProcurementCredentialError(RuntimeError):
    pass


def _fernet() -> Fernet:
    secret = str(os.getenv("CRM_PROCUREMENT_CREDENTIAL_KEY") or "").strip()
    if not secret:
        raise ProcurementCredentialError("招采接口凭据加密密钥未配置")
    derived_key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(derived_key)


def encrypt_api_key(api_key: str) -> str:
    normalized = str(api_key or "").strip()
    if not normalized:
        raise ProcurementCredentialError("招采接口密钥不能为空")
    return _fernet().encrypt(normalized.encode("utf-8")).decode("ascii")


def decrypt_api_key(ciphertext: str) -> str:
    normalized = str(ciphertext or "").strip()
    if not normalized:
        return ""
    try:
        return _fernet().decrypt(normalized.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError, ValueError) as exc:
        raise ProcurementCredentialError("招采接口密钥无法解密，请在情报设置中重新填写") from exc
