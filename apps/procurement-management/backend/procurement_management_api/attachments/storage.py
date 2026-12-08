"""File storage shared by ordinary uploads and atomic reminder batches."""
import hashlib
import uuid
from pathlib import Path
from django.conf import settings
from ..shared.errors import require
from .models import Attachment, AttachmentLink


def store_file(ctx, obj, kind, file, written_paths, *, content_type="application/octet-stream"):
    require(0 < file.size <= settings.PROCUREMENT_ATTACHMENT_MAX_BYTES, "附件为空或超过大小限制")
    key = f"{uuid.uuid4().hex}/content"
    destination = Path(settings.MEDIA_ROOT) / key
    written_paths.append(destination)
    destination.parent.mkdir(parents=True, exist_ok=False)
    digest, actual = hashlib.sha256(), 0
    with destination.open("xb") as output:
        for chunk in file.chunks():
            actual += len(chunk)
            require(actual <= settings.PROCUREMENT_ATTACHMENT_MAX_BYTES, "附件超过大小限制")
            digest.update(chunk)
            output.write(chunk)
    require(actual > 0, "附件不能为空")
    row = Attachment.objects.create(
        ledger_id=obj.ledger_id, storage_key=key,
        filename=Path(file.name.replace("\\", "/")).name[:255], size=actual,
        sha256=digest.hexdigest(), content_type=content_type, created_by_user_id=ctx.user_id,
    )
    AttachmentLink.objects.create(ledger_id=obj.ledger_id, attachment=row, object_type=kind,
                                  object_id=obj.pk, created_by_user_id=ctx.user_id)
    return row


def cleanup_files(paths):
    for destination in paths:
        destination.unlink(missing_ok=True)
        if destination.parent.exists():
            destination.parent.rmdir()
