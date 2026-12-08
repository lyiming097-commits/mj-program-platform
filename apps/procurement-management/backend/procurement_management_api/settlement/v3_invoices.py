from ..shared.money import precise
"""Invoice face review, incremental associations and immutable paid evidence."""
from decimal import Decimal
from django.db.models import Sum, Q
from ..attachments.models import AttachmentLink
from ..audit.services import log
from ..shared.errors import require
from ..shared.serializers import record, wire
from ..shared.services import check_version, touch
from .models import InputInvoice, InvoiceAllocation, InvoiceProductLine, InvoiceReview
from .v3_payments import money, ZERO, INACTIVE


def identity_lock(namespace, value):
    """Serialize cross-ledger duplicate checks without depending on ledger locks."""
    import hashlib
    from django.db import connection
    if connection.vendor == 'postgresql':
        key = int.from_bytes(hashlib.sha256(f'{namespace}:{value}'.encode()).digest()[:8], 'big', signed=True)
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s)', [key])


def require_unique_identity(data, excluding=None):
    number = data['invoiceNumber'].strip()
    issuer = data['issuerName'].strip()
    tax = data.get('issuerTaxNumber', '').strip()
    # Global number lock also covers a supplier renamed while keeping its tax ID.
    identity_lock('invoice-number', number)
    query = InputInvoice.objects.filter(invoice_number=number).exclude(status='void').exclude(pk=excluding)
    match = Q(issuer_name=issuer)
    if tax:
        match |= Q(issuer_tax_number=tax)
    require(not query.filter(match).exists(), '有效发票号码与开票方已归档，请核对已有发票', code='DUPLICATE_INVOICE', status=409)


def direct_usage_amount(row):
    return row.payment_usages.filter(invoice_allocation__isnull=True).exclude(request__status__in=INACTIVE).aggregate(total=Sum('amount'))['total'] or ZERO

FACE_FIELDS = [('buyerName', 'buyer_name'), ('buyerTaxNumber', 'buyer_tax_number'), ('currency', 'currency'),
               ('uppercaseAmount', 'uppercase_amount'), ('issuerPerson', 'issuer_person'), ('faceStatus', 'face_status')]


@precise
def save_face(ctx, row, data):
    if 'businessCategory' in data:
        row.business_category = data['businessCategory']
    for key, field in FACE_FIELDS:
        if key in data:
            setattr(row, field, data[key])
    if 'productLines' in data:
        entries = data['productLines']
        require(len(entries) <= 5000, '发票明细超过上限')
        prepared = []
        for i, item in enumerate(entries, 1):
            net, tax, total = (money(item[x]) for x in ('netAmount', 'taxAmount', 'totalAmount'))
            require(net >= 0 and tax >= 0 and net+tax == total, '发票明细净额、税额与总额不一致')
            rate = Decimal(str(item['taxRate']))
            require(0 <= rate <= 100, '税率无效')
            require(item.get('name', '').strip(), '发票明细名称不能为空')
            prepared.append(InvoiceProductLine(ledger_id=row.ledger_id, invoice=row, line_no=i, name=item['name'],
                specification=item.get('specification', ''), unit=item.get('unit', ''), quantity=item.get('quantity'),
                unit_price=item.get('unitPrice'), tax_rate=rate, net_amount=net, tax_amount=tax,
                total_amount=total, created_by_user_id=ctx.user_id))
        if prepared:
            require(sum((x.total_amount for x in prepared), ZERO) == money(row.total_amount), '发票明细合计与票面合计不一致')
            row.base_amount = sum((x.net_amount for x in prepared), ZERO)
            row.tax_amount = sum((x.tax_amount for x in prepared), ZERO)
            row.tax_rate = prepared[0].tax_rate if len({x.tax_rate for x in prepared}) == 1 else None
        row.product_lines.all().delete()
        InvoiceProductLine.objects.bulk_create(prepared)
    if row.base_amount is not None and row.tax_amount is not None:
        require(row.base_amount+row.tax_amount == money(row.total_amount), '发票净额、税额与总额不一致')
    row.save()


def used(link):
    return link.payment_usages.exclude(request__status__in=INACTIVE).exists() or link.payment_usages.exclude(evidence_snapshot={}).exists()


@precise
def reconcile(ctx, row, entries):
    from .services import allocate_invoice
    existing = list(row.allocations.select_for_update().order_by('id'))
    before = [record(x) for x in existing]
    require(len(entries) <= 500, '发票关联超过上限')
    key = lambda x: (str(x.get('purchaseOrderId') or ''), str(x.get('expenseId') or ''))
    require(len({key(x) for x in entries}) == len(entries), '同一来源请合并为一条发票关联')
    require(sum((money(x['amount']) for x in entries), ZERO) + direct_usage_amount(row) <= row.total_amount, '关联合计及独立款项占用超过票面金额')
    desired = {key(x):x for x in entries}
    groups = {}
    for link in existing:
        groups.setdefault((str(link.purchase_order_id or ''), str(link.expense_id or '')), []).append(link)
    for source_key, links in groups.items():
        item = desired.get(source_key)
        target = money(item['amount']) if item else ZERO
        protected = {link.pk: sum((x.amount for x in link.payment_usages.select_related('request') if x.request.status not in INACTIVE or x.evidence_snapshot), ZERO) for link in links}
        required = sum(protected.values(), ZERO)
        require(target >= required, '已申请或已支付的发票归属不可修改', code='INVOICE_ALLOCATION_LOCKED', status=409)
        prior = sum((link.amount for link in links), ZERO)
        if target > prior:
            from .allocation_services import validate_invoice_match
            validate_invoice_match(row, links[0].purchase_order, links[0].expense, {'amount': target-prior})
        remainder = target-required
        for index, link in enumerate(links):
            value = protected[link.pk] + (remainder if index == 0 else ZERO)
            if value:
                link.amount = value; touch(link, ctx)
            else:
                # Released applications retain a frozen copy of the former
                # association. Their request/source records are not deleted.
                for usage in link.payment_usages.all():
                    require(usage.request.status in INACTIVE and not usage.evidence_snapshot, '已使用发票归属受保护')
                    usage.association_snapshot = usage.association_snapshot or record(link)
                    usage.invoice_allocation = None
                    usage.save(update_fields=['invoice_allocation', 'association_snapshot'])
                link.delete()
    for item in entries:
        if key(item) not in groups:
            row.refresh_from_db(fields=['row_version'])
            allocate_invoice(ctx, {**item, 'invoiceId': row.pk, 'expectedVersion': row.row_version})
    row.refresh_from_db(); row.allocation_version += 1; touch(row, ctx)
    log(ctx, row, 'invoice_business_association', {'before': before, 'after': entries, 'allocationVersion': row.allocation_version})


def review(ctx, row, data):
    ctx.require_finance(); check_version(row, data['expectedVersion'])
    require(row.status != 'void', '作废发票不可核验')
    require(not row.payment_usages.filter(request__transactions__is_void=False).exists() or data['result'] == 'verified', '已有付款证据不得退回抹除')
    if data['result'] == 'verified':
        require(row.invoice_number.strip() and row.issuer_name.strip() and row.buyer_name.strip() and row.buyer_tax_number.strip() and row.issuer_tax_number.strip(), '核验前请补齐购销双方、税号及发票号码')
        require(row.face_status == 'valid', '票面已作废或异常，不能通过核验')
        require(AttachmentLink.objects.filter(object_type='invoice', object_id=row.pk).exists(), '请先上传发票原件')
        require(row.base_amount is not None and row.tax_amount is not None and row.base_amount+row.tax_amount == row.total_amount, '票面金额不完整或不一致')
        row.verified_face_version = row.face_version
    else:
        require(data.get('reason', '').strip(), '退回须填写原因')
        row.verified_face_version = None
    InvoiceReview.objects.create(ledger_id=row.ledger_id, invoice=row, result=data['result'], reason=data.get('reason', ''), reviewed_by_user_id=ctx.user_id,
        invoice_snapshot=wire({'face': record(row), 'lines': [record(x) for x in row.product_lines.all()]}), created_by_user_id=ctx.user_id)
    row.status = data['result']; touch(row, ctx)
    log(ctx, row, 'finance_invoice_review', {'faceVersion': row.face_version, 'result': row.status})
    return record(row)


def submit_review(ctx,row,data):
    ctx.require_business();check_version(row,data['expectedVersion'])
    require(row.status not in ('void','verified'), '当前发票无需提交财务核验')
    require(AttachmentLink.objects.filter(object_type='invoice',object_id=row.pk).exists(),'请先上传发票原件')
    InvoiceReview.objects.create(ledger_id=row.ledger_id,invoice=row,result='submitted',reason=data.get('reason',''),reviewed_by_user_id=ctx.user_id,
        invoice_snapshot=wire({'faceVersion':row.face_version,'face':record(row)}),created_by_user_id=ctx.user_id)
    touch(row,ctx);log(ctx,row,'submit_invoice_review',{'faceVersion':row.face_version})
    return record(row)


def freeze_paid_evidence(row,tx=None):
    snapshots=[]
    for usage in row.invoice_usages.select_related('invoice', 'invoice_allocation'):
        invoice = usage.invoice
        evidence = wire({'invoice': record(invoice), 'productLines': [record(x) for x in invoice.product_lines.all()],
            'allocation': record(usage.invoice_allocation) if usage.invoice_allocation_id else None, 'amount': usage.amount,
            'originals': [{'attachmentId': str(x.attachment_id), 'sha256': x.attachment.sha256, 'filename': x.attachment.filename} for x in AttachmentLink.objects.filter(object_type='invoice', object_id=invoice.pk).select_related('attachment')]})
        snapshots.append(evidence)
        if not usage.evidence_snapshot:
            usage.evidence_snapshot=evidence;usage.save(update_fields=['evidence_snapshot'])
    if tx:
        tx.payer_snapshot={**tx.payer_snapshot,'invoiceEvidence':snapshots,'requestVersion':row.row_version}
        tx.save(update_fields=['payer_snapshot'])


@precise
def matching_candidates(ctx, row, query):
    """Recommend only; never infer a business identity from a fuzzy name."""
    from difflib import SequenceMatcher
    from .services import settlement_orders
    from .models import PurchaseExpense
    lines = list(row.product_lines.all())
    candidates = []
    orders = settlement_orders(ctx).filter(ledger_id=row.ledger_id, supplier_profile__supplier__name=row.issuer_name).filter(Q(generated_contract__isnull=False)|Q(ordered_contract__isnull=False))
    if query:
        orders = orders.filter(Q(number__icontains=query) | Q(lines__item_name__icontains=query)).distinct()
    for order in orders.prefetch_related('lines').order_by('-created_at', 'id')[:100]:
        total = sum((x.line_amount for x in order.lines.all()), ZERO)
        amount_score = max(0, 1-float(abs(total-row.total_amount)/max(row.total_amount, Decimal('.01'))))
        name_score = max((SequenceMatcher(None, a.name, b.item_name).ratio() for a in lines for b in order.lines.all()), default=0)
        price_score = max((1-min(1, float(abs(a.unit_price-b.unit_price)/max(b.unit_price, Decimal('.000001')))) for a in lines for b in order.lines.all() if a.unit_price is not None), default=0)
        candidates.append({'purchaseOrderId': str(order.pk), 'number': order.number, 'total': str(total), 'score': round(55+25*name_score+10*price_score+10*amount_score),
            'supplierScore': 100, 'nameScore': round(name_score*100), 'priceScore': round(price_score*100), 'amountScore': round(amount_score*100),
            'reason': '开票方与正式供应商一致；名称、单价及金额按票面与采购明细比对，仅供人工确认', 'requiresConfirmation': True})
    for expense in PurchaseExpense.objects.filter(ledger_id=row.ledger_id, issuer_name=row.issuer_name, status='registered').filter(Q(number__icontains=query) | Q(category__icontains=query)).order_by('-created_at', 'id')[:100]:
        amount_score = max(0, 1-float(abs(expense.amount-row.total_amount)/max(row.total_amount, Decimal('.01'))))
        name_score = max((SequenceMatcher(None, line.name, expense.category).ratio() for line in lines), default=0)
        candidates.append({'expenseId': str(expense.pk), 'number': expense.number, 'total': str(expense.amount), 'score': round(55+25*name_score+10*amount_score),
            'supplierScore': 100, 'nameScore': round(name_score*100), 'priceScore': 0, 'amountScore': round(amount_score*100),
            'reason': '开票方与正式服务商一致；费用没有产品单价，单价分记为 0，仅供人工确认', 'requiresConfirmation': True})
    return sorted(candidates, key=lambda x: (-x['score'], x['number']))
