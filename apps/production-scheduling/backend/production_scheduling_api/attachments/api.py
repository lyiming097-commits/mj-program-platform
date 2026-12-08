import hashlib
import uuid
from pathlib import Path
from django.conf import settings
from django.db import transaction
from django.http import FileResponse
from rest_framework.views import APIView
from ..access.queries import context
from ..shared.views import item_response, page_response
from ..shared.serializers import record
from ..shared.errors import require
from ..audit.services import log
from .models import Attachment, AttachmentLink


def target(kind, pk):
    from ..tasks.models import ProductionSource, SourceProduct
    from ..production.models import ProductionLine
    from ..workshops.models import WorkshopTask
    from ..assembly.models import AssemblySheet
    types = {'task': ProductionSource, 'product': SourceProduct, 'production_line': ProductionLine,
             'workshop_task': WorkshopTask, 'assembly_sheet': AssemblySheet}
    require(kind in types, '附件所属对象类型无效')
    row = types[kind].objects.filter(pk=pk, ledger__enabled=True).first()
    require(row, '附件所属对象不存在', status=404)
    return row


class Attachments(APIView):
    def get(self, request, pk=None):
        context(request)
        if pk:
            row = Attachment.objects.filter(pk=pk, ledger__enabled=True).first()
            require(row and row.links.exists(), '附件不存在或无权访问', status=404)
            file = Path(settings.MEDIA_ROOT) / row.storage_key
            require(file.is_file(), '附件内容未找到', code='FILE_NOT_FOUND', status=404)
            response = FileResponse(file.open('rb'), as_attachment=True, filename=row.filename,
                                    content_type='application/octet-stream')
            response['X-Content-Type-Options'] = 'nosniff'
            return response
        obj = target(request.query_params.get('objectType'), request.query_params.get('objectId'))
        return page_response(request, Attachment.objects.filter(ledger_id=obj.ledger_id, links__object_id=obj.pk).distinct())

    def post(self, request):
        ctx = context(request)
        obj = target(request.data.get('objectType'), request.data.get('objectId'))
        uploaded = request.FILES.get('file')
        require(uploaded and 0 < uploaded.size <= 25 * 1024 * 1024, '请选择不超过 25 MB 的附件')
        name = Path(uploaded.name.replace('\\', '/')).name[:255]
        key = uuid.uuid4().hex
        root = Path(settings.MEDIA_ROOT)
        root.mkdir(parents=True, exist_ok=True)
        file = root / key
        digest = hashlib.sha256()
        try:
            with file.open('xb') as stream:
                for chunk in uploaded.chunks():
                    digest.update(chunk)
                    stream.write(chunk)
            with transaction.atomic():
                row = Attachment.objects.create(ledger_id=obj.ledger_id, storage_key=key, filename=name,
                    size=uploaded.size, sha256=digest.hexdigest(), content_type=uploaded.content_type or 'application/octet-stream',
                    created_by_user_id=ctx.user_id)
                AttachmentLink.objects.create(ledger_id=obj.ledger_id, attachment=row, object_type=request.data['objectType'],
                    object_id=obj.pk, created_by_user_id=ctx.user_id)
                log(ctx, row, 'attachment.upload')
        except Exception:
            file.unlink(missing_ok=True)
            raise
        return item_response(record(row), status=201)
