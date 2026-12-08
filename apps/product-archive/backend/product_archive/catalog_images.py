"""Original images for the mall; existing thumbnail/preview behavior is unchanged."""

from io import BytesIO

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from PIL import Image

from .image_cache import MAX_IMAGE_BYTES, normalize_product_image_slot, product_image_slot_url, read_image_bytes
from .internal_catalog import _require_catalog_access
from .models import ProductArchiveProduct


@csrf_exempt
def product_catalog_original_image(request, product_id):
    if request.method not in {"GET", "HEAD"}:
        return JsonResponse({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request, allowed_services=("maijie-mall-backend",))
    if denied is not None:
        return denied
    slot = normalize_product_image_slot(request.GET.get("slot") or "cover")
    if not slot:
        return JsonResponse({"ok": False, "error": "Invalid image slot"}, status=400)
    product = ProductArchiveProduct.objects.filter(pk=product_id, deleted_at__isnull=True).first()
    image_url = product_image_slot_url(product, slot) if product else ""
    if not image_url:
        return JsonResponse({"ok": False, "error": "Product image not found"}, status=404)
    try:
        raw = read_image_bytes(image_url)
        if not raw or len(raw) > MAX_IMAGE_BYTES:
            raise ValueError("Image exceeds the upload limit")
        with Image.open(BytesIO(raw)) as image:
            content_type = Image.MIME.get(image.format)
        if content_type not in {"image/jpeg", "image/png", "image/webp", "image/gif", "image/bmp"}:
            raise ValueError("Unsupported image format")
    except (FileNotFoundError, OSError, ValueError, Image.DecompressionBombError):
        return JsonResponse({"ok": False, "error": "Product image not found"}, status=404)
    response = HttpResponse(b"" if request.method == "HEAD" else raw, content_type=content_type)
    response["Content-Length"] = str(len(raw))
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response
