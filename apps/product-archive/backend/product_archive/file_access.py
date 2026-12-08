from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from django.conf import settings
from django.core import signing
from django.core.exceptions import SuspiciousFileOperation
from django.core.signing import BadSignature, SignatureExpired
from django.utils._os import safe_join


PRODUCT_ARCHIVE_FILE_DIR = "product_archive"
PRODUCT_ARCHIVE_FILE_PUBLIC_PREFIX = "/files/product_archive/"
PRODUCT_ARCHIVE_FILE_SIGNATURE_SALT = "product-archive-file-v1"
PRODUCT_ARCHIVE_FILE_SIGNATURE_MAX_AGE = 60 * 60


def product_archive_file_root() -> Path:
    return Path(settings.BASE_DIR) / "files" / PRODUCT_ARCHIVE_FILE_DIR


def local_file_relative_path(value) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    parsed = urlsplit(raw)
    path = unquote(parsed.path or raw)
    if not path.startswith(PRODUCT_ARCHIVE_FILE_PUBLIC_PREFIX):
        return ""
    relative_path = path[len(PRODUCT_ARCHIVE_FILE_PUBLIC_PREFIX):].strip().lstrip("/")
    if not relative_path:
        return ""
    try:
        safe_path = Path(safe_join(product_archive_file_root(), relative_path))
    except SuspiciousFileOperation:
        return ""
    try:
        return safe_path.relative_to(product_archive_file_root()).as_posix()
    except ValueError:
        return ""


def resolve_product_archive_file_path(relative_path: str) -> Path:
    """Resolve a canonical product-archive file path."""
    clean_path = unquote(str(relative_path or "").strip()).lstrip("/")
    root = product_archive_file_root()
    try:
        return Path(safe_join(root, clean_path))
    except SuspiciousFileOperation:
        return root / "__missing__"


def canonical_file_url(value) -> str:
    relative_path = local_file_relative_path(value)
    if not relative_path:
        return str(value or "").strip()
    return f"{PRODUCT_ARCHIVE_FILE_PUBLIC_PREFIX}{quote(relative_path, safe='/')}"


def signed_file_url(value) -> str:
    relative_path = local_file_relative_path(value)
    if not relative_path:
        relative_path = str(value or "").strip().lstrip("/")
    if not relative_path:
        return ""
    token = signing.TimestampSigner(salt=PRODUCT_ARCHIVE_FILE_SIGNATURE_SALT).sign(relative_path)
    return f"{PRODUCT_ARCHIVE_FILE_PUBLIC_PREFIX}{quote(relative_path, safe='/')}?token={quote(token, safe='')}"


def signed_file_request_is_valid(relative_path, token) -> bool:
    relative_path = str(relative_path or "").strip().lstrip("/")
    token = str(token or "").strip()
    if not relative_path or not token:
        return False
    try:
        signed_relative_path = signing.TimestampSigner(
            salt=PRODUCT_ARCHIVE_FILE_SIGNATURE_SALT,
        ).unsign(token, max_age=PRODUCT_ARCHIVE_FILE_SIGNATURE_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return False
    return signed_relative_path == relative_path


def canonicalize_local_file_urls(value):
    if isinstance(value, dict):
        return {key: canonicalize_local_file_urls(item) for key, item in value.items()}
    if isinstance(value, list):
        return [canonicalize_local_file_urls(item) for item in value]
    if isinstance(value, str) and local_file_relative_path(value):
        return canonical_file_url(value)
    return value


def refresh_local_file_urls(value):
    if isinstance(value, dict):
        return {key: refresh_local_file_urls(item) for key, item in value.items()}
    if isinstance(value, list):
        return [refresh_local_file_urls(item) for item in value]
    if isinstance(value, str) and local_file_relative_path(value):
        return signed_file_url(value)
    return value
