"""Real voucher candidates and immutable submission materials; no accounting writes."""
from django.db.models import Q, F, Value, CharField
from django.db.models.functions import Coalesce
from ..shared.errors import require
from ..shared.serializers import record, wire
from ..attachments.models import AttachmentLink
from .models import PaymentDraft, PaymentRequest, SettlementAccount


def parties(ctx, params):
    from .services import settlement_ledgers, settlement_orders
    from .models import PurchaseExpense
    from ..catalogs.models import Supplier
    ctx.require_business()
    scope = settlement_ledgers(ctx)
    ledger = params.get('ledgerId')
    if ledger:
        from uuid import UUID
        try:
            ledger = UUID(str(ledger))
        except (TypeError, ValueError):
            require(False, '请选择具体公司账套')
        require(scope.filter(pk=ledger).exists(), '公司账套不存在或无权访问', status=403)
        scope = [ledger]
    category = params.get('category', 'supplier')
    require(category in ('supplier', 'outsource', 'expense', 'non_order'), '核算项目类别无效')
    search = params.get('search', '').strip()
    try:
        page, size = int(params.get('page', 1)), int(params.get('pageSize', 50))
    except (TypeError, ValueError):
        require(False, '分页参数无效')
    require(page >= 1 and size in (20, 50, 100), '分页参数无效')
    if category == 'expense':
        query = PurchaseExpense.objects.filter(ledger_id__in=scope, status='registered')
        if search:
            query = query.filter(Q(payee_name__icontains=search) | Q(payee_supplier__code__icontains=search))
        query = query.order_by().annotate(name=F('payee_name'), code=Coalesce(F('payee_supplier__code'), Value('')),
            bank=F('bank_name'), account=F('bank_account')).values('name', 'code', 'bank', 'account').distinct()
    else:
        orders = settlement_orders(ctx).filter(ledger_id__in=scope, ordered_contract__isnull=False)
        orders = orders.filter(kind='outsource') if category == 'outsource' else orders.exclude(kind='outsource')
        from ..supplier_relations.company_scope import eligible_suppliers
        query = eligible_suppliers(scope) if category == 'non_order' else Supplier.objects.filter(pk__in=orders.values('supplier_profile__supplier_id'))
        if search:
            query = query.filter(Q(name__icontains=search) | Q(code__icontains=search))
        # Shared supplier profiles contain actual maintained banking data.
        from ..catalogs.models import SupplierLedgerProfile
        from django.db.models import OuterRef, Subquery
        profiles = SupplierLedgerProfile.objects.filter(supplier_id=OuterRef('pk'))
        query = query.annotate(bank=Subquery(profiles.values('settlement_snapshot__bankName')[:1]),
            account=Subquery(profiles.values('settlement_snapshot__bankAccount')[:1])).values('name', 'code', 'bank', 'account')
    total = query.count()
    items = list(query.order_by('name', 'code', 'bank', 'account')[(page-1)*size:page*size])
    return {'ok': True, 'items': items, 'total': total, 'page': page, 'pageSize': size, 'hasMore': page*size < total}


def source_materials(obj):
    """Read only local formal documents. Never request warehouse on form load."""
    from .read_models import files
    from ..warehouse.models import WarehouseFeedback
    from .models import PurchaseExpense, EmployeeAdvance
    if isinstance(obj, EmployeeAdvance):
        from .v3_advances import advance_record
        evidence = advance_record(obj)
        return {**source_materials(obj.purchase_order or obj.expense), 'employeeAdvance': {
            key:evidence[key] for key in ('id','number','bankAccount','bankName','paidDate','amount','files')}}
    if isinstance(obj, PurchaseExpense):
        return {'sourceId': str(obj.pk), 'sourceType': 'expense', 'number': obj.number,
                'files': files('expense', obj.pk), 'contracts': [], 'receipts': []}
    receipts = WarehouseFeedback.objects.filter(order_line__order=obj, kind='purchase_receipt', is_current=True).order_by('id')
    contracts = []
    if obj.ordered_contract_id:
        contract = obj.ordered_contract
        originals = files('contract', contract.pk)
        if contract.original_attachment_id and not any(str(x['id']) == str(contract.original_attachment_id) for x in originals):
            originals.append(record(contract.original_attachment, exclude=('storage_key',)))
        contracts.append({'id': str(contract.pk), 'number': obj.contract_number,
            'headerSnapshot': contract.header_snapshot, 'linesSnapshot': contract.lines_snapshot, 'files': originals})
    return {'sourceId': str(obj.pk), 'sourceType': 'goods', 'number': obj.number,
            'files': files('purchase', obj.pk),
            'contracts': contracts,
            'receipts': [{**record(row), 'documentNumber':
                (row.source_snapshot or {}).get('documentNumber') or
                (row.source_snapshot or {}).get('warehouseDocumentNumber') or
                (row.source_snapshot or {}).get('receiptNumber') or row.external_id}
                for row in receipts]}


def material_links(ctx, data):
    """Re-submission can reuse only the applicant's returned/withdrawn evidence."""
    ids = (data.get('submissionMaterials') or {}).get('attachmentIds', [])
    scope = Q(pk__in=[])
    draft = PaymentDraft.objects.select_for_update().filter(pk=data.get('attachmentDraftId'),
        ledger_id=data['ledgerId'], requester_user_id=ctx.user_id, status='draft').first()
    if draft:
        scope |= Q(object_type='payment-draft', object_id=draft.pk)
    original = PaymentRequest.objects.select_for_update().filter(pk=data.get('resubmissionOf'),
        ledger_id=data['ledgerId'], requester_user_id=ctx.user_id, status__in=('returned', 'withdrawn')).first()
    if original:
        scope |= Q(object_type='payment', object_id=original.pk)
    return AttachmentLink.objects.filter(scope, attachment_id__in=ids, ledger_id=data['ledgerId'])


def validate_form(ctx, data, *, submitting):
    if not data.get('paymentFormVersion'):
        return
    require(data['paymentFormVersion'] == 1, '请刷新并使用配套付款表单', status=409)
    account_id = data.get('suggestedCashAccountId')
    if submitting:
        require(data.get('purpose', '').strip(), '请填写付款摘要')
        require(account_id, '请选择现金类科目；未维护时请保存草稿')
    if account_id:
        accounts = SettlementAccount.objects.filter(pk=account_id, kind='cash', enabled=True).filter(
            Q(ledger__isnull=True) | Q(ledger_id=data['ledgerId']))
        require((accounts.select_for_update() if submitting else accounts).first(),
            '现金类科目未维护、已停用或属于其他账套')
    material = data.get('submissionMaterials') or {}
    ids = material.get('attachmentIds', [])
    require(len(ids) == len(set(ids)), '附件不可重复关联')
    if ids:
        require(material_links(ctx, data).values('attachment_id').distinct().count() == len(ids),
            '付款材料未完成上传或无权引用，请先保存到本人同账套草稿', status=409)


def freeze_materials(ctx, row, data, sources):
    """Called in the same transaction as the application and capacity reservation."""
    if not data.get('paymentFormVersion'):
        return
    material = data.get('submissionMaterials') or {}
    links = list({link.attachment_id: link for link in material_links(ctx, data)
        .select_related('attachment').order_by('attachment_id')}.values())
    unique = {str(obj.pk): obj for obj in sources if obj is not None}
    snapshot = {**material, 'attachments': [record(link.attachment, exclude=('storage_key',)) for link in links],
                'sources': [source_materials(obj) for obj in unique.values()]}
    if row.suggested_cash_account_id:
        snapshot['suggestedCashAccount'] = record(row.suggested_cash_account)
    row.submission_materials = wire(snapshot)
    row.save(update_fields=['submission_materials'])
    for link in links:
        AttachmentLink.objects.get_or_create(attachment_id=link.attachment_id, object_type='payment', object_id=row.pk,
            defaults={'ledger_id': row.ledger_id, 'created_by_user_id': ctx.user_id})
