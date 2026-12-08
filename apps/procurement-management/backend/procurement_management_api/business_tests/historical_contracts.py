"""Historical originals for isolated tests; never restores an upload endpoint."""
from io import BytesIO

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile

from ..attachments.storage import store_file
from ..purchases.contract_services import generate_contract


def historical_original(ctx, order, *, color="white", filename="supplier-original.png", number="SUP-HISTORY"):
    stream = BytesIO()
    Image.new("RGB", (120, 80), color).save(stream, format="PNG")
    file = SimpleUploadedFile(filename, stream.getvalue(), content_type="image/png")
    attachment = store_file(ctx, order, "purchase", file, [], content_type="image/png")
    order.contract_source = "supplier_upload"
    order.supplier_contract_number = number
    order.supplier_contract_original = attachment
    order.supplier_contract_snapshot = {"file": {"filename": filename, "sha256": attachment.sha256},
                                        "corrected": {"number": number}}
    order.save(update_fields=["contract_source", "supplier_contract_number", "supplier_contract_original", "supplier_contract_snapshot"])
    generate_contract(ctx, order.pk, {"expectedVersion": order.row_version})
    order.refresh_from_db()
    return attachment, stream.getvalue()
