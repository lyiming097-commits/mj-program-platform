"""Bounded mall derivatives; the archive's image processing stays unchanged."""

from contextlib import contextmanager
from io import BytesIO

from PIL import Image, ImageOps

try:
    import fcntl
except ImportError:  # Windows development; production uses a shared Linux media volume.
    fcntl = None

PRODUCT_LIST_IMAGE_WIDTH = 480
PRODUCT_IMAGE_CACHE_VERSION = "detail-v2"
PRODUCT_IMAGE_DERIVATIVES = {
    "detail": (1600, 750 * 1024),
    "preview": (2560, 1600 * 1024),
}


@contextmanager
def product_image_cache_lock(path):
    """Coalesce detail/zoom generation for the same image across workers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _bounded_detail_jpeg(image, max_bytes):
    while True:
        for quality in (94, 90, 86, 82):
            output = BytesIO()
            # Preserve small text and coloured edges without chroma subsampling.
            image.save(output, "JPEG", quality=quality, subsampling=0)
            data = output.getvalue()
            if len(data) <= max_bytes:
                return data
        image = image.resize(
            (max(1, int(image.width * 0.85)), max(1, int(image.height * 0.85))),
            Image.Resampling.LANCZOS,
        )


def product_image_derivatives(body):
    """Decode once and produce both sizes, never enlarging a small original."""
    with Image.open(BytesIO(body)) as original:
        if original.width * original.height > 40_000_000:
            raise ValueError("Product original exceeds the processing pixel budget")
        largest = max(edge for edge, _ in PRODUCT_IMAGE_DERIVATIVES.values())
        original.draft("RGB", (largest, largest))
        # Reduce before copying, rotating or compositing a large transparent PNG.
        original.thumbnail((largest, largest), Image.Resampling.LANCZOS)
        image = ImageOps.exif_transpose(original)
        if "A" in image.getbands() or "transparency" in image.info:
            rgba = image.convert("RGBA")
            image = Image.new("RGB", rgba.size, "white")
            image.paste(rgba, mask=rgba.getchannel("A"))
        elif image.mode != "RGB":
            image = image.convert("RGB")
        derivatives = {}
        for variant, (edge, max_bytes) in PRODUCT_IMAGE_DERIVATIVES.items():
            resized = image.copy()
            resized.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            derivatives[variant] = _bounded_detail_jpeg(resized, max_bytes)
        return derivatives
