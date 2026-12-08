from django.db import transaction
from ..shared.errors import require
from ..shared.services import touch
from ..audit.services import log
from .storage import store_file, cleanup_files
from .permissions import target


def upload(ctx, data):
    if data['objectType'] == 'payment-draft':
        import hashlib
        from .models import Attachment
        from ..settlement.services import execute
        obj = target(ctx, 'payment-draft', data['objectId'])
        ctx.require_business()
        require(obj.requester_user_id == ctx.user_id and obj.status == 'draft', '只能上传至本人的未提交草稿', status=403)
        require(data.get('operationId'), '付款材料上传必须提供操作 ID')
        from django.conf import settings
        require(0 < data['file'].size <= settings.PROCUREMENT_ATTACHMENT_MAX_BYTES, '附件为空或超过大小限制')
        digest = hashlib.sha256()
        for chunk in data['file'].chunks(): digest.update(chunk)
        data['file'].seek(0)
        result = execute(ctx, obj.ledger_id, data['operationId'], {'kind': 'payment-draft-file',
            'objectId': str(obj.pk), 'sha256': digest.hexdigest(), 'filename': data['file'].name,
            'expectedVersion': data['expectedVersion']}, lambda: {'id': str(_upload(ctx, data).pk)})
        return Attachment.objects.get(pk=result['id'])
    if data['objectType'] == 'invoice':
        import hashlib
        from django.conf import settings
        from .models import Attachment
        from ..settlement.services import execute
        obj = target(ctx, 'invoice', data['objectId'])
        ctx.require_business()
        require(data.get('operationId'), '发票原件上传必须提供操作 ID')
        file = data['file']
        require(0 < file.size <= settings.PROCUREMENT_ATTACHMENT_MAX_BYTES, '附件为空或超过大小限制')
        digest = hashlib.sha256()
        for chunk in file.chunks():
            digest.update(chunk)
        file.seek(0)
        result = execute(ctx, obj.ledger_id, data['operationId'], {'kind': 'invoice-original',
            'objectId': str(obj.pk), 'sha256': digest.hexdigest(), 'filename': file.name,
            'expectedVersion': data['expectedVersion']}, lambda: {'id': str(_upload(ctx, data).pk)})
        return Attachment.objects.get(pk=result['id'])
    if data['objectType'] != 'supplier-agreement':
        return _upload(ctx, data)
    import hashlib
    from django.conf import settings
    from .models import Attachment
    from ..supplier_relations.services import execute
    # Revalidate target access even for an idempotent replay.
    target(ctx, data['objectType'], data['objectId'])
    require(data.get('operationId'), '返还附件上传必须提供操作 ID')
    file = data['file']
    require(0 < file.size <= settings.PROCUREMENT_ATTACHMENT_MAX_BYTES, '附件为空或超过大小限制')
    digest = hashlib.sha256()
    for chunk in file.chunks(): digest.update(chunk)
    file.seek(0)
    result = execute(ctx, None, data['operationId'], {'kind': 'return-attachment',
        'objectId': str(data['objectId']), 'sha256': digest.hexdigest(), 'filename': file.name},
        lambda: {'id': str(_upload(ctx, data).pk)})
    return Attachment.objects.get(pk=result['id'])


def _upload(ctx, data):
    written_paths = []
    try:
        with transaction.atomic():
            obj = target(
                ctx,
                data["objectType"],
                data["objectId"],
                write=True,
                expected=data["expectedVersion"],
            )
            content_type = "application/octet-stream"
            if data["objectType"] == "invoice":
                import hashlib
                from .models import AttachmentLink
                from ..settlement.models import InputInvoice
                digest = hashlib.sha256()
                for chunk in data['file'].chunks(): digest.update(chunk)
                data['file'].seek(0)
                from ..settlement.v3_invoices import identity_lock
                identity_lock('invoice-original', digest.hexdigest())
                duplicates = AttachmentLink.objects.filter(object_type="invoice", attachment__sha256=digest.hexdigest())
                require(not InputInvoice.objects.filter(pk__in=duplicates.values('object_id')).exclude(status='void').exists(), "发票原件已归档，请核对已有发票", code="DUPLICATE_INVOICE_ORIGINAL", status=409)
            if data["objectType"] in {"supplier-agreement", "payment-draft"}:
                header = data['file'].read(8); data['file'].seek(0)
                if header.startswith(b'%PDF-'): content_type = 'application/pdf'
                elif header.startswith(b'\x89PNG\r\n\x1a\n'): content_type = 'image/png'
                elif header.startswith(b'\xff\xd8\xff'): content_type = 'image/jpeg'
            row = store_file(ctx, obj, data["objectType"], data["file"], written_paths, content_type=content_type)
            if data['objectType'] == 'payment-draft':
                material = (obj.payload or {}).get('submissionMaterials') or {}
                obj.payload = {**obj.payload, 'submissionMaterials': {**material,
                    'attachmentIds': list(dict.fromkeys([*material.get('attachmentIds', []), str(row.pk)]))}}
            if data["objectType"] == "invoice":
                # Originals can be supplemented after use in a payment request.
                # Keep existing files and reviews, and require finance to review
                # the new evidence without changing the face or allocations.
                require(obj.status != "void", "作废发票不能补充原件")
                obj.status = "pending"
                obj.verified_face_version = None
            touch(obj, ctx)
            if data["objectType"] == "demand":
                from ..tasks.models import ProcurementTask
                from ..demands.services import invalidate, pending_round

                task = ProcurementTask.objects.select_for_update(no_key=True).get(
                    sources__document=obj
                )
                require(not task.received_at, "已接收来源不能修改附件，请使用任务附件")
                invalidate(task, "来源附件变更")
                task.status = "pending_review"
                touch(task, ctx)
                pending_round(task, ctx)
            log(
                ctx,
                obj,
                "upload_attachment",
                {"attachmentId": str(row.pk), "filename": row.filename},
            )
        return row
    except BaseException:
        cleanup_files(written_paths)
        raise
