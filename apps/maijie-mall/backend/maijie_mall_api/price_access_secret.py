import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


KEY_CONTEXT = b"maijie-mall-price-access-password-v1"


def _cipher():
    secret = str(settings.SECRET_KEY).encode("utf-8")
    key = hashlib.sha256(KEY_CONTEXT + b"\0" + secret).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_price_access_password(password):
    return _cipher().encrypt(str(password).encode("utf-8")).decode("ascii")


def decrypt_price_access_password(encrypted_password):
    if not encrypted_password:
        return ""
    try:
        return _cipher().decrypt(str(encrypted_password).encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError, UnicodeEncodeError):
        return ""
