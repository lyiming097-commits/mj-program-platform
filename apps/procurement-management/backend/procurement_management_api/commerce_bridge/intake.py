"""Apply one complete verified release; no HTTP or file downloads under locks."""
import copy
from datetime import date
from decimal import Decimal
from django.db import transaction
from django.db.models import F
from ..audit.services import log
from ..catalogs.models import Ledger
from ..demands.models import DemandDocument, DemandLine
from ..demands.product_matching import validate_product_match
from ..demands.services import invalidate, pending_round
from ..product_sync.models import ProductSyncBinding
from ..shared.services import number, signature as local_signature, touch
from ..shared.errors import DomainError
from ..tasks.models import ProcurementTask, TaskProduct, TaskProductSource, TaskSource
from .models import CommerceSource, CommerceLineMapping, CommerceLedgerMapping, CommerceReturn, CommerceInbox
from .protocol import BridgeError, require, validate_release
from .events import SERVICE, require_unexecuted, receipt, business_event
from .transport import PEER


def intake_block_reason():
    if DemandDocument.objects.filter(source_app=PEER, commerce_source__isnull=True).exists():
        return '存在尚未映射的历史商务来源，请先核实历史归属。新需求接入已暂停。'
    return ''


def ledger_for(subject):
    configured=CommerceLedgerMapping.objects.select_related('ledger').filter(company_subject_id=subject).first()
    if configured: choices=[configured.ledger]
    else: choices=list(Ledger.objects.filter(subject_id=subject).order_by('id')[:2])
    require(len(choices)==1,'公司主体须明确映射到一个采购账套','LEDGER_MAPPING_REQUIRED',409)
    ledger=choices[0]
    require(ledger.subject_id==subject,'账套主体与商务主体不一致','LEDGER_MAPPING_REQUIRED',409)
    require(ledger.enabled,'采购账套已停用','LEDGER_DISABLED',409)
    return ledger


def product_values(row):
    binding=ProductSyncBinding.objects.select_for_update(of=('self',)).select_related('item').filter(pk=int(row['productArchiveId'])).first()
    require(binding and binding.item_id and binding.status=='ready' and not binding.deleted,'产品尚未正确映射到采购','PRODUCT_MAPPING_REQUIRED',409,line=row['sourceLineId'])
    require(binding.item.enabled or binding.obsolete,'产品已停用','PRODUCT_MAPPING_REQUIRED',409,line=row['sourceLineId'])
    adapted={**row,'sourceProductId':int(row['productArchiveId']),'sourceProductRevision':row['productArchiveRevision'],
             'quantity':Decimal(row['quantity']),'matchConfirmation':row['productMatch']}
    try: evidence=validate_product_match(adapted,binding.item)
    except DomainError as exc: raise BridgeError(str(exc),exc.code,exc.status,line=row['sourceLineId']) from exc
    evidence.update({'commerceConfirmation':row['productMatch'],'service':'procurement-management-backend'})
    return binding.item,evidence


def install_stable_lines(source,rows):
    task=source.task;doc=source.document
    existing={m.source_line_id:m for m in source.lines.select_for_update(of=('self',)).select_related('demand_line','task_product')}
    incoming={r['sourceLineId']:r for r in rows}
    for key,mapping in existing.items():
        if not mapping.active and key in incoming:
            raise BridgeError('已删除执行行身份不得再次复用','SOURCE_LINE_REUSED',409,line=key)
        if mapping.active and key not in incoming:
            product=mapping.task_product; line=mapping.demand_line
            # require_unexecuted already rejected all external product references.
            TaskProductSource.objects.filter(task_product=product).delete()
            task.assignments.filter(task_product=product).delete()
            mapping.active=False; mapping.task_product=None; mapping.demand_line=None; mapping.save()
            product.delete(); line.delete()
    # Temporary positive positions prevent uniqueness collisions on reorder.
    task.products.update(line_no=F('line_no')+1000)
    doc.lines.update(line_no=F('line_no')+1000)
    for row in rows:
        item,evidence=product_values(row)
        mapping=existing.get(row['sourceLineId'])
        common={'item':item,'item_code':row['itemCode'],'item_name':row['itemName'],'model':row['model'],'brand':row['brand'],
            'unit':row['unit'],'quantity':Decimal(row['quantity']),'line_no':row['lineNo'],'is_custom':row['isCustom'],
            'custom_requirements':{'description':row['customizationContent']},'supply':item.default_supply,'note':row['note']}
        line_values={**common,'requested_due_date':date.fromisoformat(row['requestedDueDate']),
            'material_attribute':row['materialAttribute'],'sales_type':row['salesType'],'shipping_method':row['shippingMethod'],
            'label_content':row['labelContent'],'customization_content':row['customizationContent'],'item_category':item.kind}
        product_fields={**common,'source_product_id':int(row['productArchiveId']),'source_product_snapshot':evidence,
            'series_id':item.series_id,'required_date':date.fromisoformat(row['requestedDueDate'])}
        if mapping:
            require(mapping.source_contract_line_id==row['sourceContractLineId'],'执行行不能改绑其他合同来源','SOURCE_LINE_REBOUND',409,line=row['sourceLineId'])
            line,product=mapping.demand_line,mapping.task_product
            for key,value in line_values.items():setattr(line,key,value)
            for key,value in product_fields.items():setattr(product,key,value)
            touch(line,SERVICE);touch(product,SERVICE)
        else:
            line=DemandLine.objects.create(ledger=source.ledger,document=doc,created_by_user_id=SERVICE.user_id,**line_values)
            product=TaskProduct.objects.create(ledger=source.ledger,task=task,created_by_user_id=SERVICE.user_id,**product_fields)
            mapping=CommerceLineMapping(source=source,source_line_id=row['sourceLineId'],source_contract_line_id=row['sourceContractLineId'],demand_line=line,task_product=product)
        mapping.snapshot=row;mapping.save()
        TaskProductSource.objects.update_or_create(task_product=product,demand_line=line,defaults={
            'ledger':source.ledger,'task':task,'document':doc,'quantity':Decimal(row['quantity']),'created_by_user_id':SERVICE.user_id})


def attach_archived_files(source,files):
    from ..attachments.models import Attachment, AttachmentLink
    for file in files:
        row,_=Attachment.objects.get_or_create(storage_key=file['storageKey'],defaults={
            'ledger_id':source.ledger_id,'filename':file['filename'],'size':int(file['size']),'sha256':file['sha256'],
            'content_type':file['contentType'],'created_by_user_id':SERVICE.user_id})
        require(row.ledger_id==source.ledger_id and row.sha256==file['sha256'],'原件归档身份不一致','SNAPSHOT_CONFLICT',409)
        AttachmentLink.objects.get_or_create(attachment=row,object_type='demand',object_id=source.document_id,
            defaults={'ledger_id':source.ledger_id,'created_by_user_id':SERVICE.user_id})


def diff(old,new,path=''):
    if isinstance(old,dict) and isinstance(new,dict):
        return [d for key in sorted(set(old)|set(new)) for d in diff(old.get(key),new.get(key),path+'.'+key if path else key)]
    if old==new:return []
    return [{'field':path,'before':old,'after':new}]


def apply_release(release,files=None):
    validate_release(release)
    files=files or []
    if release['action']=='upsert':
        require({x['attachmentId'] for x in files}=={x['attachmentId'] for x in release['payload']['attachments']},'原件未完整归档','ATTACHMENT_INCOMPLETE',409)
    ledger=ledger_for(release['payload']['companySubjectId'])
    with transaction.atomic():
        ledger=Ledger.objects.select_for_update().get(pk=ledger.pk)
        require(ledger.enabled,'账套已停用','LEDGER_DISABLED',409)
        require(ledger_for(release['payload']['companySubjectId']).pk==ledger.pk,'账套映射已变化','LEDGER_MAPPING_REQUIRED',409)
        source,_=CommerceSource.objects.get_or_create(source_order_id=release['sourceOrderId'])
        source=CommerceSource.objects.select_for_update(of=('self',)).select_related('task','document','ledger').get(pk=source.pk)
        require(not source.ledger_id or source.ledger_id==ledger.pk,'已有任务不能跨账套移动','LEDGER_MAPPING_REQUIRED',409)
        source.ledger=ledger
        incoming=int(release['sourceRevision'])
        if incoming<source.applied_revision:return receipt(source,release,'ignored_older')
        if incoming==source.applied_revision:
            require(source.applied_signature==release['contentSignature'],'同版本内容不一致','SNAPSHOT_CONFLICT',409)
            return receipt(source,release,'replayed' if release['action']=='upsert' else 'withdrawn' if release['action']=='withdraw' else 'cancelled')
        if source.task_id:
            source.task=ProcurementTask.objects.select_for_update().get(pk=source.task_id)
            try:require_unexecuted(source.task)
            except BridgeError as exc:
                CommerceInbox.objects.filter(pk=release['releaseId']).update(error={'code':exc.code,'message':str(exc),'differences':diff(source.snapshot.get('payload'),release['payload'])})
                return receipt(source,release,'change_required',[{'code':exc.code,'field':None,'sourceLineId':exc.detail['sourceLineId'],'message':str(exc),'retryable':False}])
        if release['action']!='upsert':
            if source.task_id:
                invalidate(source.task,'商务正式撤回采购需求')
                source.task.status='cancelled';touch(source.task,SERVICE)
                source.document.status='cancelled';touch(source.document,SERVICE)
            for back in source.returns.filter(status__in=['open','resubmitted']):
                back.status='closed';back.version+=1;back.save()
            source.applied_revision=incoming;source.applied_release_id=release['releaseId'];source.applied_signature=release['contentSignature'];source.snapshot=release;source.save()
            return receipt(source,release,'withdrawn' if release['action']=='withdraw' else 'cancelled')
        back=source.returns.select_for_update().filter(pk=source.current_return_id,status__in=['open','resubmitted']).first() if source.current_return_id else None
        resolution=release.get('returnResolution')
        if back:
            require(resolution,'采购已退回，须绑定退回重新提交','RETURN_RESOLUTION_REQUIRED',409)
            require(resolution['returnId']==str(back.pk) and resolution['returnEventId']==str(back.delivery_id) and
                    resolution['returnedReleaseId']==back.original['releaseId'] and resolution['returnedSourceRevision']==back.original['sourceRevision'],
                    '退回处理关联已失效','RETURN_SUPERSEDED',409)
        else:require(not resolution,'当前无有效退回','RETURN_SUPERSEDED',409)
        payload=release['payload']
        doc=source.document if source.document_id else DemandDocument(ledger=ledger,number=number('NQ'),kind='sales',source_app=PEER,external_document_id=str(source.pk),created_by_user_id=SERVICE.user_id)
        mapping={'title':'title','customerName':'customer_name','contractNumber':'contract_number','projectName':'project_name',
            'packagingMethod':'packaging_method','orderType':'order_type','warrantyPeriod':'warranty_period','note':'note',
            'requesterUserId':'requester_user_id','salesUserId':'sales_user_id','businessUserId':'business_user_id'}
        for key,field in mapping.items():setattr(doc,field,payload[key])
        doc.document_date=date.fromisoformat(payload['documentDate']);doc.requested_due_date=date.fromisoformat(payload['requestedDueDate'])
        doc.external_revision=incoming;doc.source_snapshot=release;doc.status='submitted'
        doc.change_note=resolution['resolutionNote'] if resolution else ''
        touch(doc,SERVICE) if source.document_id else doc.save()
        task=source.task if source.task_id else ProcurementTask(ledger=ledger,number=number('CG'),created_by_user_id=SERVICE.user_id)
        task.title=doc.title;task.required_delivery_date=doc.requested_due_date;task.status='pending_review'
        from ..settings.timing import freeze_target
        freeze_target(task,'sales',doc.requested_due_date)
        touch(task,SERVICE) if source.task_id else task.save()
        source.task=task;source.document=doc
        source.applied_revision=incoming;source.applied_release_id=release['releaseId'];source.applied_signature=release['contentSignature'];source.snapshot=release;source.save()
        invalidate(task,'商务发布新版本')
        install_stable_lines(source,payload['lines'])
        attach_archived_files(source,files)
        TaskSource.objects.update_or_create(task=task,document=doc,defaults={'ledger':ledger,'source_signature':local_signature({'document':str(doc.pk),'version':doc.row_version}),'created_by_user_id':SERVICE.user_id})
        task.source_changes.filter(status='pending').update(status='resubmitted',response_note=doc.change_note)
        pending_round(task,SERVICE)
        if back:
            back.status='resubmitted';back.version+=1
            back.resubmissions=[*back.resubmissions,{'releaseId':release['releaseId'],'sourceRevision':release['sourceRevision'],
                'resolutionNote':resolution['resolutionNote'],'publishedBy':release['publishedBy']}];back.save()
        log(SERVICE,doc,'commerce_release_applied',{'releaseId':release['releaseId'],'sourceRevision':release['sourceRevision'],'publishedBy':release['publishedBy']})
        delivered=receipt(source,release,'applied')
        business_event(source,'intake_reopened')
        return delivered
