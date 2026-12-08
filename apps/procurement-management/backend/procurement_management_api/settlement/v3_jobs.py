"""Bounded local recognition and consistent offline exports on a dedicated worker."""
import csv
import hashlib
import html
import io
import json
import multiprocessing
import re
import time
import uuid
import zipfile
from datetime import timedelta
from pathlib import Path
from django.conf import settings
from django.db import transaction, connection, close_old_connections
from django.db.models import Q
from django.utils import timezone
from ..attachments.models import AttachmentLink
from ..audit.services import log
from ..shared.errors import require
from ..shared.serializers import record, wire
from ..shared.services import check_version
from .models import SettlementJob


ALIASES = {
    'invoiceNumber': ('发票号码', 'InvoiceNumber', 'InvoiceNo', 'Fphm'),
    'invoiceCode': ('发票代码', 'InvoiceCode', 'Fpdm'),
    'invoiceDate': ('开票日期', 'IssueDate', 'InvoiceDate', 'Kprq'),
    'buyerName': ('购买方名称', 'BuyerName', 'PurchaserName'),
    'buyerTaxNumber': ('购买方纳税人识别号', 'BuyerTaxID', 'BuyerTaxNumber'),
    'issuerName': ('销售方名称', 'SellerName', 'SalerName'),
    'issuerTaxNumber': ('销售方纳税人识别号', 'SellerTaxID', 'SellerTaxNumber'),
    'baseAmount': ('合计金额', 'TotalAmountWithoutTax', 'TaxExclusiveAmount'),
    'taxAmount': ('合计税额', 'TotalTaxAmount', 'TaxAmount'),
    'totalAmount': ('价税合计', 'TotalAmount', 'TaxInclusiveAmount'),
    'uppercaseAmount': ('价税合计大写', 'AmountInWords'),
    'issuerPerson': ('开票人', 'Drawer', 'Issuer'),
    'currency': ('币种', 'Currency'),
}


def output_path(key):
    root=Path(settings.MEDIA_ROOT).resolve()
    path=(root/key).resolve()
    require(path.is_relative_to(root) and not path.is_symlink(),'非法文件路径')
    return path


def enqueue_recognition(ctx,row,data):
    check_version(row,data['expectedVersion'])
    link=AttachmentLink.objects.select_related('attachment').filter(object_type='invoice',object_id=row.pk,attachment_id=data['attachmentId']).first()
    require(link is not None,'原件不属于当前发票')
    active=row.recognition_jobs.filter(status__in=['queued','running'],payload__attachmentId=str(link.attachment_id)).first()
    if active:return record(active)
    job=SettlementJob.objects.create(ledger_id=row.ledger_id,kind='recognition',invoice=row,requester_user_id=ctx.user_id,
        source_version=row.row_version,payload={'attachmentId':str(link.attachment_id),'storageKey':link.attachment.storage_key,'filename':link.attachment.filename},created_by_user_id=ctx.user_id)
    log(ctx,row,'enqueue_invoice_recognition',{'jobId':str(job.pk),'attachmentId':str(link.attachment_id)})
    return record(job)


def link_staged_originals(ctx, row, ids):
    jobs = list(SettlementJob.objects.select_for_update().filter(pk__in=ids,kind='recognition',ledger_id=row.ledger_id,requester_user_id=ctx.user_id).order_by('id'))
    require(len(jobs)==len(set(ids)), '识别原件不存在或不属于当前用户、账套')
    from .models import InputInvoice
    for job in jobs:
        require(job.invoice_id in (None,row.pk), '原件已关联其他发票')
        link = AttachmentLink.objects.select_related('attachment').filter(object_type='settlement-job',object_id=job.pk).first()
        require(link is not None, '识别原件缺失')
        from .v3_invoices import identity_lock
        identity_lock('invoice-original', link.attachment.sha256)
        duplicate = AttachmentLink.objects.filter(object_type='invoice',attachment__sha256=link.attachment.sha256).exclude(object_id=row.pk)
        require(not InputInvoice.objects.filter(pk__in=duplicate.values('object_id')).exclude(status='void').exists(), '发票原件已归档',code='DUPLICATE_INVOICE_ORIGINAL',status=409)
        AttachmentLink.objects.get_or_create(object_type='invoice',object_id=row.pk,attachment=link.attachment,defaults={'ledger_id':row.ledger_id,'created_by_user_id':ctx.user_id})
        job.invoice = row;job.save(update_fields=['invoice'])


def parse_xml(content):
    # Reject declarations before parsing, including UTF-16/32 encoded DTDs.
    from xml.etree import ElementTree
    normalized=content.replace(b'\x00',b'').upper()
    require(b'<!DOCTYPE' not in normalized and b'<!ENTITY' not in normalized,'XML 不允许 DTD 或外部实体')
    root=ElementTree.fromstring(content)
    values={}; count=0
    for node in root.iter():
        count+=1;require(count<=100000,'XML 节点超过上限')
        tag=node.tag.rsplit('}',1)[-1]
        if node.text and len(node.text.strip())<=4000:values.setdefault(tag,node.text.strip())
    result={}
    for key, aliases in ALIASES.items():
        value=next((values[x] for x in aliases if x in values),None)
        if value is not None:result[key]=value
    line_aliases = {
        'name': ('ItemName', 'GoodsName', '商品名称', '项目名称'),
        'specification': ('Specification', 'SpecificationModel', '规格型号'),
        'unit': ('Unit', '单位'), 'quantity': ('Quantity', '数量'),
        'unitPrice': ('UnitPrice', 'Price', '单价'), 'taxRate': ('TaxRate', '税率'),
        'netAmount': ('Amount', 'TaxExclusiveAmount', '金额'), 'taxAmount': ('TaxAmount', '税额'),
        'totalAmount': ('TaxInclusiveAmount', '价税合计'),
    }
    lines = []
    for node in root.iter():
        leaves = {child.tag.rsplit('}',1)[-1]:child.text.strip() for child in node if child.text and not list(child)}
        item = {key:next((leaves[name] for name in names if name in leaves), None) for key,names in line_aliases.items()}
        if item.get('name') and item.get('netAmount') is not None and item.get('taxAmount') is not None:
            from decimal import Decimal, InvalidOperation
            try:
                net, tax = Decimal(item['netAmount']), Decimal(item['taxAmount'])
                rate = Decimal((item.get('taxRate') or '0').rstrip('%'))
                if item.get('taxRate') and '%' not in item['taxRate'] and 0 < rate <= 1:
                    rate *= 100
                item['taxRate'] = str(rate)
                item['totalAmount'] = item.get('totalAmount') or str(net + tax)
                lines.append({key:value for key,value in item.items() if value is not None})
            except InvalidOperation:
                continue
    require(len(lines) <= 5000, 'XML 发票明细超过上限')
    if lines:
        result['productLines'] = lines
    return {'fields':result,'text':'\n'.join(f'{key}: {value}' for key,value in values.items())[:200000],'method':'xml'}


def recognize(payload):
    path=output_path(payload['storageKey']);require(path.is_file(),'发票原件不存在')
    require(path.stat().st_size<=settings.PROCUREMENT_ATTACHMENT_MAX_BYTES,'原件超过容量限制')
    content=path.read_bytes();extension=Path(payload['filename']).suffix.lower()
    if extension=='.xml':result=parse_xml(content)
    else:
        from ..documents.recognition import validated_document, _ocr_images
        from django.core.files.uploadedfile import SimpleUploadedFile
        import pymupdf
        if extension=='.pdf':
            with pymupdf.open(stream=content,filetype='pdf') as document:
                require(not document.is_encrypted and 0<document.page_count<=10,'发票 PDF 最多 10 页且不可加密')
                text='\n'.join(page.get_text() for page in document)
        else:text=''
        _,content_type=validated_document(SimpleUploadedFile(payload['filename'],content))
        method='pdf-text'
        if len(re.sub(r'\s','',text))<20:
            text='\n'.join(x['text'] for x in _ocr_images(content,content_type));method='local-ocr'
        require(len(text)<=1000000,'识别文字超过上限')
        numbers = set(re.findall(r'(?:发票号码|Invoice\s*(?:Number|No))[：:\s]*([0-9]{8,20})', text, flags=re.I))
        require(len(numbers) <= 1, '原件疑似包含多张发票，请拆分后分别登记')
        fields={}
        for key,aliases in ALIASES.items():
            for alias in aliases:
                match=re.search(re.escape(alias)+r'\s*[:：]?\s*([^\n]{1,255})',text)
                if match:fields[key]=match.group(1).strip();break
        result={'fields':fields,'text':text[:200000],'method':method}
    result.update(requiresManualReview=True,automaticallyVerified=False)
    return result


def recognition_child(payload,pipe):
    try:
        import os,resource
        os.environ['OMP_NUM_THREADS']='2';os.environ['OPENBLAS_NUM_THREADS']='2'
        resource.setrlimit(resource.RLIMIT_CPU,(100,110))
        resource.setrlimit(resource.RLIMIT_AS,(6*1024**3,6*1024**3))
        pipe.send({'ok':True,'value':recognize(payload)})
    except BaseException as exc:
        pipe.send({'ok':False,'error':str(exc)[:4000]})
    finally:pipe.close()


def run_recognition(payload):
    ctx=multiprocessing.get_context('fork')
    receiver,sender=ctx.Pipe(duplex=False)
    process=ctx.Process(target=recognition_child,args=(payload,sender));process.start();sender.close()
    try:
        require(receiver.poll(120),'识别超过 120 秒，请手工填写或压缩原件')
        result=receiver.recv();require(result['ok'],result.get('error','识别失败'))
        return result['value']
    finally:
        if process.is_alive():process.terminate()
        process.join(timeout=5)
        if process.is_alive():process.kill();process.join(timeout=5)
        receiver.close()


def export_context(job):
    from ..access.queries import AccessContext, roles_for
    from ..org_client import get_auth_organization_snapshot
    departments,employees,revision=get_auth_organization_snapshot()
    system=job.payload.get('_systemAdmin') is True
    ctx=AccessContext(job.requester_user_id,job.requester_user_id,False,system,
        frozenset({'admin'}) if system else roles_for(job.requester_user_id,departments,employees),departments,employees,revision)
    ctx.require_settlement()
    if job.kind=='handoff':ctx.require_finance()
    return ctx


EXPORT_COLUMNS={
    'requests':[('number','单据编号'),('ledgerName','公司账套'),('documentDate','单据日期'),('documentType','单据类型'),('payeeName','收款方'),('bankAccount','收款账户'),('amount','申请金额'),('paid','实际已付'),('status','状态'),('supervisorUserId','审核主管'),('purpose','用途'),('project','所属项目'),('accountingUnit','核算单位'),('accountingSubject','会计科目'),('currency','币种'),('exchangeRate','汇率'),('expectedPaymentDate','期望付款日'),('note','备注'),('productLines','产品及来源明细')],
    'sources':[('number','采购单编号'),('ledgerName','公司账套'),('supplierName','供应商'),('netTotal','业务总额'),('businessBalance','待申请业务余额'),('available','当前可申请'),('reserved','申请占用'),('paid','实际已付'),('refund','退款待到账')],
    'expenses':[('number','费用编号'),('ledgerName','公司账套'),('category','费用类别'),('payeeName','实际收款方'),('issuerName','服务商'),('amount','金额'),('ownerUserId','负责人'),('occurredDate','发生日期'),('fundingMethod','资金方式'),('batchName','批次'),('settlementPeriod','结算期间'),('plannedDate','计划日期'),('includeInCost','计入成本'),('costStatus','成本分摊'),('paid','已付'),('beneficiaries','受益产品'),('costVersions','产品成本分摊'),('employeeAdvances','员工垫付')],
    'invoices':[('invoiceNumber','发票号码'),('issuerName','销售方'),('issuerTaxNumber','销售方税号'),('buyerName','购买方'),('buyerTaxNumber','购买方税号'),('invoiceDate','开票日期'),('currency','币种'),('baseAmount','净额'),('taxAmount','税额'),('totalAmount','价税合计'),('status','核验状态'),('businessCategory','业务类别'),('faceStatus','票面状态'),('uppercaseAmount','金额大写'),('issuerPerson','开票人')],
    'drafts':[('number','草稿编号'),('payeeName','收款方'),('amount','金额'),('status','状态')],
}
EXPORT_COLUMNS['expenses'].extend([('businessTypes','关联业务'),('sourceNumbers','业务单编号'),('businessLinks','业务与来源产品'),('invoiceRegistrationStatus','发票登记状态'),('invoiceStatus','实际发票原件'),('allocatedAmount','当前已分摊'),('pendingCostAmount','待分摊金额')])
EXPORT_COLUMNS['advances']=[('number','垫付编号'),('ledgerName','公司账套'),('employeeUserId','垫付人'),('supplierName','原收款方'),('paidDate','垫付日期'),('amount','垫付金额'),('paid','已报销'),('reserved','申请占用'),('available','待报销余额')]
EXPORT_COLUMNS['requests'].append(('invoiceStatus','发票状态'))
EXPORT_COLUMNS['invoices'].extend([('purpose','项目用途'),('sourceNumbers','来源单据编号'),('productLines','票面产品明细')])
EXPORT_COLUMNS['purchases']=EXPORT_COLUMNS['sources']
EXPORT_COLUMNS['sources'].append(('terms','结算约定'))
EXPORT_COLUMNS['missing-invoices']=[('number','来源单据'),('ledgerName','公司账套'),('issuerName','开票方'),('sourceType','来源类型'),('amount','应收票金额'),('missingInvoice','缺原件完整金额'),('buyerUserId','负责人')]


def safe_cell(value):
    text=str(value if value is not None else '')
    return "'"+text if text.lstrip().startswith(('=','+','-','@')) else text


def handoff_evidence(row):
    """Include both employee and supplier sides without recounting payment facts."""
    types = [('payment', row.pk)] + [('invoice', x.invoice_id) for x in row.invoice_usages.all()]
    orders, expenses, advances = {}, {}, {}
    for line in row.lines.select_related('purchase_order', 'expense', 'employee_advance__purchase_order', 'employee_advance__expense'):
        order, expense = line.purchase_order, line.expense
        if line.employee_advance_id:
            advance = line.employee_advance
            advances[advance.pk] = advance
            types.append(('employee-advance',advance.pk))
            order, expense = advance.purchase_order, advance.expense
        if order:
            orders[order.pk] = order
            types.extend([('purchase', order.pk), ('contract', line.contract_version_id or order.ordered_contract_id)])
        if expense:
            expenses[expense.pk] = expense
            types.append(('expense', expense.pk))
    facts = {
        'approvals': [record(x) for x in row.approvals.all()],
        'lines': [record(x) for x in row.lines.all()],
        'transactions': [{**record(x), 'allocations': [record(y) for y in x.lines.all()]} for x in row.transactions.prefetch_related('lines')],
        'paidEvidence': [x.evidence_snapshot for x in row.invoice_usages.all() if x.evidence_snapshot],
        'employeeAdvances': [record(x) for x in advances.values()],
        'payableAdjustments': [record(x) for order in orders.values() for x in order.payable_adjustments.all()],
        'supplierRefunds': [record(x) for order in orders.values() for x in order.supplier_refunds.all()],
        'expenseCosts': [{**record(x), 'versions': [{**record(v), 'lines': [record(y) for y in v.lines.all()]} for v in x.cost_versions.prefetch_related('lines')]} for x in expenses.values()],
    }
    from .models import SettlementReminder
    facts['reminders'] = [record(x) for x in SettlementReminder.objects.filter(object_type='request', object_id=row.pk).order_by('created_at', 'id')]
    return facts, types


def bounded_rows(query, ordering, size=200):
    """Keyset pages keep each SQL statement bounded inside one read snapshot."""
    last = None
    while True:
        scope = query
        if last is not None:
            after, prefix = Q(), {}
            for field in ordering:
                name = field.lstrip('-')
                after |= Q(**prefix, **{name+('__lt' if field.startswith('-') else '__gt'): last[name]})
                prefix[name] = last[name]
            scope = scope.filter(after)
        batch = list(scope.order_by(*ordering)[:size])
        if not batch:
            return
        yield from batch
        last = {field.lstrip('-'): getattr(batch[-1], field.lstrip('-')) for field in ordering}


def export(job):
    from . import v3_reads
    ctx=export_context(job);kind=job.payload['view'];filters=job.payload.get('filters',{})
    key=f'settlement-jobs/{job.pk}/{job.lease_token or "local"}/'+('handoff.zip' if job.kind=='handoff' else 'records.csv')
    path=output_path(key);path.parent.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();count=0
    try:
        with transaction.atomic():
            if connection.vendor=='postgresql':
                with connection.cursor() as cursor:
                    cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                    cursor.execute("SET LOCAL statement_timeout = '5000ms'")
                    cursor.execute("SET LOCAL idle_in_transaction_session_timeout = '10000ms'")
            if kind=='cost-history':
                from .models import ExpenseCostVersion
                query=ExpenseCostVersion.objects.filter(ledger_id__in=__import__(__package__+'.services',fromlist=['settlement_ledgers']).settlement_ledgers(ctx)).prefetch_related('lines')
                if filters.get('ledgerId'):query=query.filter(ledger_id=filters['ledgerId'])
                if filters.get('expenseId'):query=query.filter(expense_id=filters['expenseId'])
                if filters.get('search'):query=query.filter(Q(expense__number__icontains=filters['search'])|Q(reason__icontains=filters['search']))
                for filter_key, suffix in [('dateFrom','__gte'),('dateTo','__lte')]:
                    if filters.get(filter_key):query=query.filter(**{'created_at__date'+suffix:filters[filter_key]})
                query=bounded_rows(query, ['-created_at','id'])
                columns=[('number','分摊单号'),('expenseId','费用ID'),('createdByUserId','确认人'),('version','分摊版本'),('method','方式'),('reason','原因'),('createdAt','记录时间'),('basisSnapshot','分摊明细'),('previousSnapshot','调整前明细')]
                serialize=lambda x:{**record(x),'number':f'FP-{x.pk.hex.upper()}'}
            else:
                if kind in ('sources','missing-invoices'):
                    from .v3_source_reads import iterate
                    query=iterate(ctx,filters,kind=='missing-invoices');serialize=lambda x:x
                else:
                    query=v3_reads.filtered(ctx,kind,filters)
                    if kind == 'requests': query=query.prefetch_related('lines')
                    if kind == 'invoices': query=query.prefetch_related('allocations__purchase_order','allocations__expense','product_lines')
                    if kind == 'expenses': query=query.prefetch_related('beneficiaries__task_product__task','business_links','cost_versions__lines','employee_advances')
                    query=bounded_rows(query, ['issuer_name','-created_at','id'] if kind=='invoices' else ['-created_at','id'])
                    def serialize(x):
                        value=v3_reads.serialize(kind,x)
                        if kind == 'requests': value['productLines']=[record(line) for line in x.lines.all()]
                        if kind == 'invoices': value['productLines']=[record(line) for line in x.product_lines.all()]
                        if kind == 'expenses':
                            value.update(beneficiaries=[record(line) for line in x.beneficiaries.all()],
                                costVersions=[{**record(version),'lines':[record(line) for line in version.lines.all()]} for version in x.cost_versions.all()],
                                employeeAdvances=[record(line) for line in x.employee_advances.all()])
                        return value
                columns=EXPORT_COLUMNS[kind]
            csvpath=path.with_suffix('.csv') if job.kind=='handoff' else path
            targets=[]
            with csvpath.open('w',encoding='utf-8-sig',newline='') as output:
                writer=csv.writer(output);writer.writerow([label for _,label in columns])
                for row in query:
                    require(time.monotonic()-started<120,'导出超过预算，请缩小筛选范围')
                    values=wire(serialize(row));writer.writerow([safe_cell(json.dumps(values.get(key),ensure_ascii=False) if isinstance(values.get(key),(dict,list)) else values.get(key,'')) for key,_ in columns]);count+=1
                    if job.kind=='handoff':
                        require(count<=500,'交接包每次最多 500 笔，请按账套、月份筛选')
                        targets.append(row)
            if job.kind=='handoff':
                size=0
                with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as archive:
                    archive.write(csvpath,'结算台账.csv')
                    sections=[]
                    from .v3_print import payment_html
                    for row in targets:
                        require(time.monotonic()-started<120, '交接包生成超过预算，请缩小筛选范围')
                        if kind=='requests':
                            sections.append(payment_html(ctx,row))
                            facts, types = handoff_evidence(row)
                            sections.append('<h2>来源及付款证据快照</h2><pre>'+html.escape(json.dumps(wire(facts),ensure_ascii=False,indent=2))+'</pre>')
                        else:
                            sections.append('<pre>'+html.escape(json.dumps(wire(serialize(row)),ensure_ascii=False,indent=2))+'</pre>')
                            if isinstance(row,dict):types=[('purchase' if row['sourceType']=='goods' else 'expense',row['id'])]
                            else:types=[({'invoices':'invoice','expenses':'expense','purchases':'purchase','advances':'employee-advance'}.get(kind,''),row.pk)]
                        for typ,pk in set(types):
                            for link in AttachmentLink.objects.filter(object_type=typ,object_id=pk).select_related('attachment'):
                                file=output_path(link.attachment.storage_key);require(file.is_file(),'交接附件缺失，请核对原件')
                                name=f'附件/{link.attachment_id}/{Path(link.attachment.filename).name}'
                                if name not in archive.namelist():
                                    size+=file.stat().st_size;require(size<=200*1024**2,'交接附件超过 200 MB，请缩小范围')
                                    archive.write(file,name)
                                    sections.append('<p>附件：<a href="'+html.escape(name,quote=True)+'">'+html.escape(link.attachment.filename)+'</a> · SHA-256 '+link.attachment.sha256+'</p>')
                    archive.writestr('财务交接.html','<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>采购结算财务交接</title><style>body{font:14px system-ui;padding:24px;color:#172334}table{width:100%;border-collapse:collapse}td,th{border:1px solid #64748b;padding:6px}pre{white-space:pre-wrap;overflow-wrap:anywhere}.payment-ticket{break-after:page}h1{text-align:center}@media print{@page{size:A4 landscape;margin:10mm}}</style><h1>采购结算财务交接</h1><p>本地证据快照；不执行付款。</p>'+''.join(sections)+'</html>')
                csvpath.unlink(missing_ok=True)
        return {'storageKey':key,'filename':'财务交接.zip' if job.kind=='handoff' else '结算导出.csv','count':count,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'generatedAt':timezone.now().isoformat()}
    except BaseException:
        path.unlink(missing_ok=True);path.with_suffix('.csv').unlink(missing_ok=True);raise


def claim():
    with transaction.atomic():
        now=timezone.now()
        job=SettlementJob.objects.select_for_update(skip_locked=True).filter(Q(status='queued')|Q(status='running',lease_until__lt=now)).order_by('created_at','id').first()
        if not job:return None
        if job.attempts>=3:
            job.status='failed';job.error='任务重试次数已达上限';job.finished_at=now;job.save();return None
        job.status='running';job.attempts+=1;job.lease_token=uuid.uuid4();job.lease_until=now+timedelta(minutes=5);job.save()
        return job


def step():
    close_old_connections();job=claim()
    if not job:return False
    try:
        result=run_recognition(job.payload) if job.kind=='recognition' else export(job)
        if job.kind=='recognition' and job.invoice_id:
            from .models import InputInvoice
            current_version = InputInvoice.objects.values_list('row_version',flat=True).get(pk=job.invoice_id)
            result['sourceVersion']=job.source_version
            result['currentVersion']=current_version
            result['stale']=current_version!=job.source_version
        values={'status':'done','result':wire(result),'error':''}
    except Exception as exc:
        values={'status':'failed','error':str(exc)[:4000]}
    SettlementJob.objects.filter(pk=job.pk,lease_token=job.lease_token,status='running').update(**values,finished_at=timezone.now(),lease_until=None)
    close_old_connections();return True
