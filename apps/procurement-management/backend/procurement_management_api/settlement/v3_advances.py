"""Atomic employee advances with payment evidence, independent of source uploads."""
import hashlib
import json
from pathlib import Path

from django.conf import settings
from rest_framework.exceptions import ValidationError

from ..attachments.storage import cleanup_files
from ..shared.errors import require
from ..shared.serializers import record
from .services import execute, order_for, expense_for
from .v3_inputs import AdvanceUploadInput

MAX_FILES = 10
MAX_TOTAL_BYTES = 48 * 1024**2


def advance_record(row):
    from .read_models import files
    originals=files('employee-advance',row.pk)
    if not originals and row.source_snapshot.get('attachmentId'):
        # Legacy originals stay on their original business object.
        kind,pk=('purchase',row.purchase_order_id) if row.purchase_order_id else ('expense',row.expense_id)
        originals=[file for file in files(kind,pk) if file['id']==row.source_snapshot['attachmentId']]
    return {**record(row),'files':originals}


def parse_upload(request):
    require(set(request.data)<= {'payload','files'} and len(request.data.getlist('payload'))==1,'垫付上传参数无效')
    try:
        payload=json.loads(request.data['payload'])
    except (ValueError,TypeError):
        raise ValidationError({'payload':'垫付表单格式无效'})
    serializer=AdvanceUploadInput(data=payload)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data,request.FILES.getlist('files')


def evidence_bundle(files):
    require(1<=len(files)<=MAX_FILES,'请选择 1 至 10 个支付凭证文件')
    evidence=[];total=0
    for file in files:
        require(0<file.size<=min(settings.PROCUREMENT_ATTACHMENT_MAX_BYTES,MAX_TOTAL_BYTES),'支付凭证为空或超过大小限制')
        suffix=Path(file.name).suffix.lower()
        head=file.read(16);file.seek(0)
        kinds={'.pdf':('application/pdf',head.startswith(b'%PDF-')),
               '.png':('image/png',head.startswith(b'\x89PNG\r\n\x1a\n')),
               '.jpg':('image/jpeg',head.startswith(b'\xff\xd8\xff')),
               '.jpeg':('image/jpeg',head.startswith(b'\xff\xd8\xff')),
               '.webp':('image/webp',head.startswith(b'RIFF') and head[8:12]==b'WEBP')}
        require(suffix in kinds and kinds[suffix][1],'请选择内容与扩展名一致的 PDF、PNG、JPG、JPEG 或 WebP 支付凭证')
        digest=hashlib.sha256();size=0
        for chunk in file.chunks():
            size+=len(chunk);total+=len(chunk)
            require(size<=settings.PROCUREMENT_ATTACHMENT_MAX_BYTES and total<=MAX_TOTAL_BYTES,'支付凭证合计不得超过 48MiB，单文件须符合附件上限')
            digest.update(chunk)
        file.seek(0)
        require(size>0,'支付凭证不能为空')
        evidence.append((file,{'filename':Path(file.name.replace('\\','/')).name[:255], 'size':size,
                               'sha256':digest.hexdigest(),'contentType':kinds[suffix][0]}))
    return evidence


def create_uploaded(ctx,data,files):
    from .v3_payments import register_advance, require_v3
    ctx.require_business();require_v3(data)
    # Recheck scope even when execute returns an earlier idempotent result.
    obj=order_for(ctx,data['purchaseOrderId']) if data.get('purchaseOrderId') else expense_for(ctx,data['expenseId'])
    require(str(obj.ledger_id)==str(data['ledgerId']),'来源与公司账套不一致')
    evidence=evidence_bundle(files)
    fingerprint={**data,'files':[proof for _,proof in evidence]}
    paths=[]
    try:
        return execute(ctx,data['ledgerId'],data['operationId'],fingerprint,
                       lambda:register_advance(ctx,data,evidence=evidence,written_paths=paths))
    except BaseException:
        cleanup_files(paths)
        raise
