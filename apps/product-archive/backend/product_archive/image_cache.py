import base64
import hashlib
import logging
import os
import re
import uuid
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urlparse

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.utils._os import safe_join

from .file_access import resolve_product_archive_file_path, signed_file_url


logger = logging.getLogger(__name__)

PRODUCT_ARCHIVE_FILE_DIR = "product_archive"
PRODUCT_ARCHIVE_FILE_PUBLIC_PREFIX = "/files/product_archive/"
THUMB_RELATIVE_DIR = Path("product_thumbs")
THUMB_SIZE = (128, 128)
MAX_IMAGE_BYTES = 30 * 1024 * 1024
IMAGE_VARIANT_RELATIVE_DIR = Path("product_image_variants")
IMAGE_VARIANT_THUMBNAIL_SPECS = {
    "cover": {"size": (1280, 960), "max_bytes": 500 * 1024},
    "size": {"size": (960, 720), "max_bytes": 200 * 1024},
    "detail-1": {"size": (960, 720), "max_bytes": 200 * 1024},
    "detail-2": {"size": (960, 720), "max_bytes": 200 * 1024},
    "detail-3": {"size": (960, 720), "max_bytes": 200 * 1024},
    "detail-4": {"size": (960, 720), "max_bytes": 200 * 1024},
    "other-1": {"size": (640, 480), "max_bytes": 100 * 1024},
}
# The preview is for an in-app viewer, not for original-file download. A
# 1600px bound is enough for the current dialog while keeping first render
# and transfer time predictable.
IMAGE_VARIANT_PREVIEW_SPEC = {"size": (1600, 1600), "max_bytes": 1024 * 1024}
IMAGE_VARIANT_PREVIEW_CACHE_VERSION = "v2"
IMAGE_VARIANT_NAMES = {"thumbnail", "preview"}
MAX_RENDERED_IMAGE_PIXELS = 50_000_000
_DETAIL_SLOT_PATTERN = re.compile(r"^detail-(?P<index>[1-4])$")
_OTHER_SLOT_PATTERN = re.compile(r"^other-(?P<index>[1-9][0-9]*)$")


def product_archive_file_root():
    return Path(settings.BASE_DIR) / "files" / PRODUCT_ARCHIVE_FILE_DIR


def product_image_url(product) -> str:
    payload = getattr(product, "payload", None) or {}
    return str(payload.get("imageData") or "").strip()


def normalize_product_image_slot(slot: str) -> str:
    value = str(slot or "").strip().lower().replace("_", "-")
    if value in {"cover", "image", "imagedata"}:
        return "cover"
    if value in {"size", "size-image", "sizeimage", "dimension-image"}:
        return "size"
    detail_match = _DETAIL_SLOT_PATTERN.match(value)
    if detail_match:
        return f"detail-{int(detail_match.group('index'))}"
    other_match = _OTHER_SLOT_PATTERN.match(value)
    if other_match:
        return f"other-{int(other_match.group('index'))}"
    return ""


def product_image_slot_url(product, slot: str) -> str:
    normalized_slot = normalize_product_image_slot(slot)
    if not normalized_slot:
        return ""
    payload = getattr(product, "payload", None) or {}
    if normalized_slot == "cover":
        return str(payload.get("imageData") or "").strip()
    if normalized_slot == "size":
        return str(payload.get("sizeImage") or "").strip()
    detail_match = _DETAIL_SLOT_PATTERN.match(normalized_slot)
    if detail_match:
        index = int(detail_match.group("index")) - 1
        detail_images = payload.get("detailImages") if isinstance(payload.get("detailImages"), list) else []
        return str(detail_images[index] if index < len(detail_images) else "").strip()
    other_match = _OTHER_SLOT_PATTERN.match(normalized_slot)
    if other_match:
        index = int(other_match.group("index")) - 1
        other_images = payload.get("otherImages") if isinstance(payload.get("otherImages"), list) else []
        return str(other_images[index] if index < len(other_images) else "").strip()
    return ""


def product_image_slots(product) -> list[str]:
    payload = getattr(product, "payload", None) or {}
    slots = ["cover"]
    detail_images = payload.get("detailImages") if isinstance(payload.get("detailImages"), list) else []
    slots.extend(f"detail-{index}" for index, _ in enumerate(detail_images[:4], start=1))
    other_images = payload.get("otherImages") if isinstance(payload.get("otherImages"), list) else []
    slots.extend(f"other-{index}" for index, _ in enumerate(other_images, start=1))
    slots.append("size")
    return [slot for slot in slots if product_image_slot_url(product, slot)]


def normalize_product_image_variant(variant: str) -> str:
    value = str(variant or "").strip().lower()
    if value in {"thumb", "thumbnail"}:
        return "thumbnail"
    if value in {"preview", "large"}:
        return "preview"
    return ""


def product_image_variant_spec(slot: str, variant: str) -> dict:
    normalized_slot = normalize_product_image_slot(slot)
    normalized_variant = normalize_product_image_variant(variant)
    if not normalized_slot or not normalized_variant:
        return {}
    if normalized_variant == "preview":
        return dict(IMAGE_VARIANT_PREVIEW_SPEC)
    if normalized_slot == "size":
        return dict(IMAGE_VARIANT_THUMBNAIL_SPECS["size"])
    if normalized_slot.startswith("detail-"):
        return dict(IMAGE_VARIANT_THUMBNAIL_SPECS["detail-1"])
    if normalized_slot.startswith("other-"):
        return dict(IMAGE_VARIANT_THUMBNAIL_SPECS["other-1"])
    return dict(IMAGE_VARIANT_THUMBNAIL_SPECS["cover"])


def _safe_product_identifier(product) -> str:
    source_id = str(getattr(product, "pk", "") or "product")
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", source_id).strip("._") or "product"


def _source_variant_fingerprint(image_url: str) -> str:
    local_path = local_product_archive_image_path(image_url)
    if local_path is not None:
        try:
            stat = local_path.stat()
            return f"{image_url}|{stat.st_mtime_ns}|{stat.st_size}"
        except OSError:
            pass
    return image_url


def product_image_variant_relative_path(product, slot: str, variant: str) -> str:
    normalized_slot = normalize_product_image_slot(slot)
    normalized_variant = normalize_product_image_variant(variant)
    image_url = product_image_slot_url(product, normalized_slot)
    if not normalized_slot or not normalized_variant or not image_url:
        return ""
    cache_version = IMAGE_VARIANT_PREVIEW_CACHE_VERSION if normalized_variant == "preview" else "v1"
    cache_key = hashlib.sha1(
        f"{cache_version}|{normalized_slot}|{normalized_variant}|{_source_variant_fingerprint(image_url)}".encode("utf-8")
    ).hexdigest()[:20]
    return (
        f"{IMAGE_VARIANT_RELATIVE_DIR.as_posix()}/"
        f"{_safe_product_identifier(product)}/{normalized_slot}-{normalized_variant}-{cache_key}.jpg"
    )


def product_image_variant_path(product, slot: str, variant: str):
    relative_path = product_image_variant_relative_path(product, slot, variant)
    if not relative_path:
        return None
    return product_archive_file_root() / relative_path


def product_thumb_relative_path(product) -> str:
    image_url = product_image_url(product)
    if not image_url:
        return ""
    source_id = str(getattr(product, "pk", "") or "product")
    source_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", source_id).strip("._") or "product"
    cache_key = hashlib.sha1(image_url.encode("utf-8")).hexdigest()[:16]
    return f"{THUMB_RELATIVE_DIR.as_posix()}/{source_id}-{cache_key}.jpg"


def product_thumb_path(product):
    relative_path = product_thumb_relative_path(product)
    if not relative_path:
        return None
    return product_archive_file_root() / relative_path


def product_thumb_url(product) -> str:
    thumb_path = product_thumb_path(product)
    if not thumb_path or not thumb_path.exists():
        return ""
    return signed_file_url(product_thumb_relative_path(product))


@lru_cache(maxsize=1024)
def _thumbnail_data_url(relative_path: str, modified_ns: int, file_size: int) -> str:
    try:
        thumb_path = Path(safe_join(product_archive_file_root(), relative_path))
    except SuspiciousFileOperation:
        return ""
    if not thumb_path.exists() or not thumb_path.is_file():
        return ""
    try:
        encoded = base64.b64encode(thumb_path.read_bytes()).decode("ascii")
    except OSError:
        return ""
    return f"data:image/jpeg;base64,{encoded}"


def product_thumb_data_url(product) -> str:
    relative_path = product_thumb_relative_path(product)
    if not relative_path:
        return ""
    try:
        thumb_path = Path(safe_join(product_archive_file_root(), relative_path))
        stat = thumb_path.stat()
    except (OSError, SuspiciousFileOperation):
        return ""
    if not thumb_path.is_file():
        return ""
    return _thumbnail_data_url(relative_path, stat.st_mtime_ns, stat.st_size)


def local_product_archive_image_path(image_url: str):
    raw_url = str(image_url or "").strip()
    if not raw_url:
        return None
    # Signed local URLs are relative and carry a query string. Always parse
    # the URL first so the token never becomes part of the filesystem path.
    parsed = urlparse(raw_url)
    parsed_path = unquote(parsed.path or raw_url)
    if not parsed_path.startswith(PRODUCT_ARCHIVE_FILE_PUBLIC_PREFIX):
        return None
    relative_path = parsed_path[len(PRODUCT_ARCHIVE_FILE_PUBLIC_PREFIX):].lstrip("/")
    if not relative_path:
        return None
    try:
        return resolve_product_archive_file_path(relative_path)
    except (OSError, SuspiciousFileOperation):
        return None


def read_image_bytes(image_url: str) -> bytes:
    local_path = local_product_archive_image_path(image_url)
    if local_path is not None:
        if not local_path.exists() or not local_path.is_file():
            raise FileNotFoundError(str(local_path))
        with local_path.open("rb") as source:
            return source.read(MAX_IMAGE_BYTES + 1)

    raw_url = str(image_url or "").strip()
    allowed_data_prefixes = (
        "data:image/png;base64,",
        "data:image/jpeg;base64,",
        "data:image/gif;base64,",
        "data:image/webp;base64,",
        "data:image/bmp;base64,",
    )
    if raw_url.lower().startswith(allowed_data_prefixes):
        try:
            encoded = raw_url.split(",", 1)[1]
            # Reject an oversized data URL before decoding it. Slicing after
            # b64decode would still allocate the complete attacker-controlled
            # payload in memory.
            if len(encoded) > ((MAX_IMAGE_BYTES + 2) // 3) * 4 + 4:
                raise ValueError("image data is too large")
            return base64.b64decode(encoded, validate=True)[:MAX_IMAGE_BYTES + 1]
        except (ValueError, TypeError) as exc:
            raise ValueError("invalid image data") from exc

    # Remote and file:// sources are rendered by the client only. Fetching them
    # from the application server would expose the internal network and files.
    raise ValueError("only uploaded or inline raster images can be thumbnailed")


def _render_jpeg_variant(image_url: str, *, max_size: tuple[int, int], max_bytes: int) -> bytes:
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
    except ImportError as exc:
        raise ValueError("Pillow is unavailable") from exc

    raw = read_image_bytes(image_url)
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("source image is too large")

    try:
        with Image.open(BytesIO(raw)) as opened:
            if int(opened.width or 0) * int(opened.height or 0) > MAX_RENDERED_IMAGE_PIXELS:
                raise ValueError("image dimensions are too large")
            if getattr(opened, "is_animated", False):
                opened.seek(0)
            image = ImageOps.exif_transpose(opened)
            if image.mode != "RGB":
                if "A" in image.getbands():
                    canvas = Image.new("RGB", image.size, "white")
                    canvas.paste(image, mask=image.getchannel("A"))
                    image = canvas
                else:
                    image = image.convert("RGB")
            original = image.copy()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("invalid image data") from exc

    # Most images fit on the first or second attempt. The old implementation
    # tried roughly 90 size/quality combinations, which made a cache miss block
    # the request for seconds on large PNGs.
    quality_steps = (82, 72, 62, 52)
    scales = (1.0, 0.82, 0.66, 0.5)
    last_encoded = b""
    for scale in scales:
        target_size = (
            max(1, int(max_size[0] * scale)),
            max(1, int(max_size[1] * scale)),
        )
        candidate = original.copy()
        candidate.thumbnail(target_size, Image.Resampling.LANCZOS)
        for quality in quality_steps:
            output = BytesIO()
            candidate.save(output, format="JPEG", quality=quality, optimize=False, progressive=False)
            encoded = output.getvalue()
            last_encoded = encoded
            if len(encoded) <= max_bytes:
                return encoded

    # A JPEG can always be made smaller by reducing both dimensions. Keep the
    # final branch defensive so an unusually noisy source never exceeds the API contract.
    candidate = original.copy()
    while candidate.width > 1 or candidate.height > 1:
        candidate.thumbnail(
            (max(1, int(candidate.width * 0.72)), max(1, int(candidate.height * 0.72))),
            Image.Resampling.LANCZOS,
        )
        output = BytesIO()
        candidate.save(output, format="JPEG", quality=35, optimize=False, progressive=False)
        last_encoded = output.getvalue()
        if len(last_encoded) <= max_bytes:
            return last_encoded
        if candidate.width == 1 and candidate.height == 1:
            break
    if last_encoded and len(last_encoded) <= max_bytes:
        return last_encoded
    raise ValueError("image cannot be compressed below the configured size")


def _variant_file_is_valid(variant_path: Path, max_bytes: int) -> bool:
    try:
        return variant_path.is_file() and 0 < variant_path.stat().st_size <= max_bytes
    except OSError:
        return False


def _persist_variant_bytes(variant_path: Path, rendered: bytes) -> None:
    variant_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = variant_path.with_name(f".{variant_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary_path.write_bytes(rendered)
        os.replace(temporary_path, variant_path)
    finally:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass


def render_product_image_variant_bytes(image_url: str, slot: str, variant: str) -> bytes:
    """Render one bounded JPEG without requiring a persisted Product instance."""
    spec = product_image_variant_spec(slot, variant)
    if not spec or not str(image_url or "").strip():
        raise ValueError("invalid image variant")
    return _render_jpeg_variant(
        image_url,
        max_size=tuple(spec["size"]),
        max_bytes=int(spec["max_bytes"]),
    )


def ensure_product_image_variant(product, slot: str, variant: str, *, force: bool = False) -> bool:
    normalized_slot = normalize_product_image_slot(slot)
    normalized_variant = normalize_product_image_variant(variant)
    image_url = product_image_slot_url(product, normalized_slot)
    variant_path = product_image_variant_path(product, normalized_slot, normalized_variant)
    spec = product_image_variant_spec(normalized_slot, normalized_variant)
    if not image_url or variant_path is None or not spec:
        return False
    if variant_path.exists() and not force:
        if _variant_file_is_valid(variant_path, int(spec["max_bytes"])):
            return False
        try:
            variant_path.unlink()
        except OSError:
            pass
    try:
        # The gallery requests the thumbnail before the viewer in normal use.
        # Reusing that bounded derivative avoids decoding a multi-megabyte PNG
        # again on the first preview request. It is already within the preview
        # byte contract and is large enough for the in-app dialog.
        if normalized_variant == "preview" and not force:
            thumbnail_path = product_image_variant_path(product, normalized_slot, "thumbnail")
            thumbnail_spec = product_image_variant_spec(normalized_slot, "thumbnail")
            thumbnail_limit = int(thumbnail_spec.get("max_bytes") or 0)
            if thumbnail_path is not None and _variant_file_is_valid(thumbnail_path, thumbnail_limit):
                with thumbnail_path.open("rb") as source:
                    rendered = source.read(thumbnail_limit + 1)
                if len(rendered) <= thumbnail_limit:
                    _persist_variant_bytes(variant_path, rendered)
                    return True
        rendered = render_product_image_variant_bytes(image_url, normalized_slot, normalized_variant)
        _persist_variant_bytes(variant_path, rendered)
        return True
    except (OSError, ValueError, FileNotFoundError) as exc:
        logger.warning(
            "Failed to generate product archive image variant product_id=%s slot=%s variant=%s: %s",
            getattr(product, "pk", ""),
            normalized_slot,
            normalized_variant,
            exc,
        )
        return False


def read_product_image_variant(product, slot: str, variant: str) -> bytes:
    normalized_slot = normalize_product_image_slot(slot)
    normalized_variant = normalize_product_image_variant(variant)
    variant_path = product_image_variant_path(product, normalized_slot, normalized_variant)
    if variant_path is None:
        raise FileNotFoundError("product image not found")
    spec = product_image_variant_spec(normalized_slot, normalized_variant)
    if not _variant_file_is_valid(variant_path, int(spec.get("max_bytes") or 0)):
        if not ensure_product_image_variant(product, normalized_slot, normalized_variant):
            raise FileNotFoundError("product image variant not found")
    try:
        max_bytes = int(spec.get("max_bytes") or 0)
        with variant_path.open("rb") as source:
            body = source.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise OSError("product image variant exceeds its size limit")
        return body
    except OSError as exc:
        raise FileNotFoundError("product image variant not found") from exc


def cleanup_stale_product_image_variants(product):
    variant_dir = product_archive_file_root() / IMAGE_VARIANT_RELATIVE_DIR / _safe_product_identifier(product)
    if not variant_dir.is_dir():
        return
    expected = {
        product_image_variant_path(product, slot, variant)
        for slot in product_image_slots(product)
        for variant in IMAGE_VARIANT_NAMES
    }
    for path in variant_dir.glob("*.jpg"):
        if path in expected:
            continue
        try:
            path.unlink()
        except OSError:
            continue
    try:
        variant_dir.rmdir()
    except OSError:
        pass


def ensure_product_thumbnail(product, *, force: bool = False) -> bool:
    image_url = product_image_url(product)
    thumb_path = product_thumb_path(product)
    if not image_url or thumb_path is None:
        return False
    if thumb_path.exists() and not force:
        return False

    try:
        rendered = _render_jpeg_variant(
            image_url,
            max_size=THUMB_SIZE,
            max_bytes=100 * 1024,
        )
        thumb_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = thumb_path.with_name(f".{thumb_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temporary_path.write_bytes(rendered)
            os.replace(temporary_path, thumb_path)
        finally:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
        return True
    except (OSError, ValueError, FileNotFoundError) as exc:
        logger.warning(
            "Failed to generate product archive thumbnail product_id=%s: %s",
            getattr(product, "pk", ""),
            exc,
        )
        return False


def ensure_product_thumbnails(products, *, force: bool = False) -> dict:
    created = 0
    existing = 0
    skipped = 0
    failed = 0
    for product in products:
        thumb_path = product_thumb_path(product)
        if thumb_path is None:
            skipped += 1
            continue
        if thumb_path.exists() and not force:
            existing += 1
            continue
        if ensure_product_thumbnail(product, force=force):
            created += 1
        else:
            failed += 1
    return {
        "created": created,
        "existing": existing,
        "skipped": skipped,
        "failed": failed,
    }
