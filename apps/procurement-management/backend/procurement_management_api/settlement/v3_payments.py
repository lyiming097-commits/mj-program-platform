from ..shared.money import precise
"""V3 payment state machine; callers run under execute's ledger lock/transaction."""
from collections import defaultdict
from decimal import Decimal, ROUND_DOWN
from django.db.models import Sum, Q, F
from django.utils import timezone
from ..audit.services import log
from ..attachments.models import AttachmentLink
from ..shared.errors import require
from ..shared.serializers import record, wire
from ..shared.services import check_version, same_ledger, touch
from ..catalogs.models import Ledger
from ..purchases.models import PurchaseAllocation
from ..tasks.mutation_guards import require_mutable
from .models import (PaymentRequest, PaymentRequestLine, PaymentDraft, PaymentApproval,
                     EmployeeAdvance, PaymentInvoiceUsage, InvoiceAllocation, SettlementAccount)

ZERO = Decimal('0.000000')
INACTIVE = ('withdrawn', 'returned', 'cancelled')


def lock_sources(items):
    """All settlement writers acquire source rows in the same model/ID order."""
    from ..purchases.models import PurchaseOrder
    from .models import PurchaseExpense
    for model, key in ((PurchaseOrder, 'purchaseOrderId'), (PurchaseExpense, 'expenseId'), (EmployeeAdvance, 'employeeAdvanceId')):
        ids = {x[key] for x in items if x.get(key)}
        list(model.objects.select_for_update().filter(pk__in=ids).order_by('pk').values_list('pk', flat=True))


def money(value):
    from .services import money as quantize
    return quantize(value)


def require_v3(data):
    require(data.get('flowVersion') == 3, '结算流程已升级，请刷新并使用配套客户端', code='SETTLEMENT_CLIENT_UPDATE_REQUIRED', status=409)


def source_conditions(obj):
    # Canonical fields let goods and fees share a document only when their
    # actual settlement conditions coincide. IDs, audit dates and notes differ
    # by source and must never decide grouping.
    values = dict(settlementText='', monthlyDays=None, monthlyRule='month_end_days', monthlyDay=None,
        monthlyBaseDate=None, maturityBasis='accepted', contractDueDate=None, prepayAmount=None,
        prepayPercent='0.00', retentionPercent='0.00', retentionReleaseDate=None,
        settlementPeriod='', fundingMethod='company')
    if hasattr(obj, 'settlement_policies'):
        from .services import policy_for, policy_result
        terms = policy_result(policy_for(obj))
        values.update({key:terms[key] for key in values if key in terms})
        values['settlementText'] = terms['effectiveSettlementText']
    else:
        values.update(settlementText=getattr(obj, 'settlement_text', ''), monthlyDays=getattr(obj, 'monthly_days', None),
            settlementPeriod=getattr(obj, 'settlement_period', ''), fundingMethod=getattr(obj, 'funding_method', 'company'),
            monthlyRule=getattr(obj, 'monthly_rule', 'month_end_days'), monthlyDay=getattr(obj, 'monthly_day', None))
        mode = getattr(obj, 'settlement_mode', 'immediate')
        if mode != 'immediate':
            values['maturityBasis'] = 'monthly' if mode == 'monthly' else 'contract'
            values['contractDueDate'] = obj.planned_date.isoformat() if obj.planned_date else None
    return values


def split_cents(total, weights):
    """Stable largest-remainder allocation. Keys must already have stable order."""
    from ..shared.money import allocate
    try:
        return allocate(total, weights)
    except ValueError as error:
        require(False, str(error))


def finance(ctx):
    ctx.require_finance()


def advance_balance(advance):
    from .payment_balances import balance
    lines = PaymentRequestLine.objects.filter(employee_advance=advance).select_related('request')
    paid = reserved = ZERO
    for line in lines.prefetch_related('transaction_lines__transaction'):
        actual = sum((x.amount for x in line.transaction_lines.all() if not x.transaction.is_void), ZERO)
        paid += actual
        if line.request.status not in INACTIVE:
            reserved += max(ZERO, line.amount-actual)
    return {'amount': str(advance.amount), 'paid': str(paid), 'reserved': str(reserved),
            'available': str(max(ZERO, advance.amount-paid-reserved))}


def source(ctx, item, *, scenario='payable'):
    from .services import order_for, expense_for, summary, expense_available, settlement_ledgers
    order_id, expense_id, advance_id = item.get('purchaseOrderId'), item.get('expenseId'), item.get('employeeAdvanceId')
    require(sum(bool(x) for x in (order_id, expense_id, advance_id)) <= 1, '申请行只能有一种款项来源')
    if order_id:
        obj = order_for(ctx, order_id)
        require_mutable(order=obj)
        require(obj.ordered_contract_id, '付款来源必须已确认下单', code='ORDER_NOT_PLACED')
        values = summary(obj)
        available = money(values['available'])
        if scenario == 'prepay':
            from .services import policy_for
            policy = policy_for(obj)
            cap = min(money(values['netTotal'])-money(values['retention']), money(policy.prepay_amount) if policy.prepay_amount is not None else money(values['netTotal'])*policy.prepay_percent/100)
            require(cap > 0, '预付必须先维护明确比例或额度', code='PREPAY_POLICY_REQUIRED')
            available = min(available, max(ZERO, money(cap)-money(values['paid'])-money(values['reserved'])))
        supplier = obj.supplier_profile.supplier
        profile = obj.supplier_profile.settlement_snapshot or {}
        contract_header = (obj.ordered_contract.header_snapshot or {}).get('header', {})
        return obj, available, (supplier.name, contract_header.get('supplierAccount') or profile.get('bankAccount', ''), obj.supplier_profile.supplier_id)
    if expense_id:
        obj = expense_for(ctx, expense_id)
        require(obj.status == 'registered', '费用已作废')
        require_mutable(expense=obj)
        return obj, expense_available(obj), (obj.payee_name, obj.bank_account, obj.payee_supplier_id)
    if advance_id:
        obj = EmployeeAdvance.objects.select_for_update().filter(pk=advance_id, ledger_id__in=settlement_ledgers(ctx)).first()
        require(obj is not None, '垫付事实不存在或无权访问', code='NOT_FOUND', status=404)
        employee=ctx.employee(obj.employee_user_id)
        return obj, money(advance_balance(obj)['available']), (employee.get('rawName') or employee.get('name') or obj.employee_user_id, '', None)
    return None, None, None


def validate_document(ctx, data, *, submitting):
    require_v3(data)
    ctx.require_business()
    require(data.get('scenario') in (None, 'prepay', 'payable') and not data.get('installment'),
            '分期付款已移除，请选择应付货款或预付货款', code='PAYMENT_SCENARIO_REMOVED')
    require(data.get('currency', 'CNY') == 'CNY' and Decimal(str(data.get('exchangeRate', 1))) == 1,
            '本轮实际结算仅支持人民币、汇率 1', code='CURRENCY_NOT_SUPPORTED')
    require(data.get('kind') in ('goods', 'expense', 'non_order', 'reimbursement'), '款项类型无效')
    if data.get('kind') == 'non_order' and data.get('supplierId'):
        from ..supplier_relations.company_scope import enabled as company_directory_enabled
        if company_directory_enabled():
            from uuid import UUID
            from ..settings.policy import require_supplier
            try:
                supplier_id = UUID(str(data['supplierId']))
            except ValueError:
                require(False, '请选择当前公司供应商', code='SUPPLIER_COMPANY_MISMATCH', status=409)
            require_supplier(data['ledgerId'], supplier_id)
    lines = data.get('lines') or []
    require(0 < len(lines) <= 500, '请填写 1 至 500 条付款明细')
    require(sum((money(x.get('amount')) for x in lines), ZERO) == money(data.get('amount')), '明细合计与申请金额不一致')
    require(all(money(x.get('amount')) > 0 for x in lines), '明细金额必须大于零')
    prepay = data.get('scenario') == 'prepay'
    require(bool(data.get('documentType', 'payment') == 'prepay') == prepay, '付款单类型和付款场景不一致')
    require(not prepay or data['kind']=='goods','预付单须引用已维护明确预付额度的采购合同')
    if submitting:
        supervisor = data.get('supervisorUserId') or ''
        require(supervisor, '请指定有审批资格的主管；无人可选时请保存草稿', code='SUPERVISOR_REQUIRED')
        require(supervisor != ctx.user_id, '申请人不能审核自己的付款申请', code='SELF_APPROVAL_FORBIDDEN')
        ctx.employee(supervisor, approval=True)
        require(data.get('bankAccount', '').strip() and data.get('payeeName', '').strip(), '请填写真实收款主体和账户')
        require(data.get('expectedPaymentDate'), '请选择期望付款日期')
        require(data.get('accountingSubject'), '请选择会计科目')
    if data.get('accountingSubject'):
        require(SettlementAccount.objects.filter(code=data['accountingSubject'], kind='current', enabled=True).filter(Q(ledger__isnull=True)|Q(ledger_id=data['ledgerId'])).exists(), '往来科目未维护或已停用')
    from .payment_form import validate_form
    validate_form(ctx, data, submitting=submitting)
    if data.get('invoiceRequiredLater') and (submitting or not data.get('paymentFormVersion')):
        require(data.get('invoiceLaterReason', '').strip() and data.get('invoiceDueDate') and data.get('invoiceOwnerUserId'), '先付后票须填写原因、责任人和补票日')
        ctx.employee(data['invoiceOwnerUserId'], business=True)
    return lines


@precise
def create(ctx, data):
    from .services import _validate_invoice_usages, now_date
    lines = validate_document(ctx, data, submitting=True)
    ledger_id = data['ledgerId']
    sources = []
    totals = defaultdict(lambda: ZERO)
    lock_sources(lines)
    for item in lines:
        scenario = 'prepay' if data.get('documentType')=='prepay' else data.get('scenario')
        obj, available, payee = source(ctx, item, scenario=scenario)
        if obj:
            require(data['kind'] == 'reimbursement' if isinstance(obj, EmployeeAdvance) else data['kind'] in ('goods','expense'), '款项类型与正式来源不一致')
            same_ledger(obj, ledger_id)
            expected = item.get('expectedVersion')
            require(expected is not None, '来源版本缺失，请刷新后重试', code='VERSION_REQUIRED', status=409)
            check_version(obj, expected)
            key = (obj._meta.model_name, obj.pk)
            totals[key] += money(item['amount'])
            require(totals[key] <= available, '申请金额超过当前场景可申请额度', code='PAYABLE_EXCEEDED', status=409)
            if isinstance(obj, EmployeeAdvance):
                require(data['kind'] == 'reimbursement' and data['payeeName'] == payee[0], '报销必须支付给对应垫付员工')
            else:
                require(data['kind'] != 'reimbursement', '员工报销不可与对外付款混用')
                require(data['payeeName'].strip() == payee[0].strip(), '收款主体与正式来源不一致')
                if payee[1]:
                    require(data['bankAccount'].strip() == payee[1].strip(), '收款账户与正式来源不一致，请先维护来源账户')
        else:
            require(data['kind'] == 'non_order' and item.get('subject', '').strip(), '申请行缺少有效业务来源')
        sources.append(obj)
    from ..shared.services import signature
    conditions = {signature(source_conditions(obj)) for obj in sources if obj is not None}
    require(len(conditions) <= 1, '单张付款单来源结算条件不一致，请预览分组后分别制作')
    product_keys = [(str(item.get('purchaseOrderId')), str(item['taskProductId'])) for item in lines if item.get('taskProductId')]
    require(len(product_keys) == len(set(product_keys)), '同一正式产品来源不可重复填写')
    resubmission = None
    if data.get('resubmissionOf'):
        resubmission = PaymentRequest.objects.select_for_update().filter(pk=data['resubmissionOf'], ledger_id=ledger_id).first()
        require(resubmission and resubmission.status in ('returned', 'withdrawn') and resubmission.requester_user_id == ctx.user_id, '只能重提本人退回或撤回的申请')
        require(not resubmission.resubmissions.exists(), '该申请已重提', code='ALREADY_RESUBMITTED', status=409)
    prefix = 'YFD' if data.get('documentType') == 'prepay' else 'FKD'
    number = f'MJ-{prefix}-{now_date():%Y%m%d}-{PaymentRequest.objects.filter(ledger_id=ledger_id).count()+1:05d}'
    fields = {field: data.get(key, default) for field, key, default in (
        ('payment_form_version', 'paymentFormVersion', 0), ('suggested_cash_account_id', 'suggestedCashAccountId', None),
        ('supplier_id', 'supplierId', ''), ('supplier_name', 'supplierName', ''), ('payee_name', 'payeeName', ''),
        ('bank_name', 'bankName', ''), ('bank_account', 'bankAccount', ''), ('payment_method', 'paymentMethod', '银行转账'),
        ('settlement_text', 'settlementText', ''), ('monthly_days', 'monthlyDays', None), ('note', 'note', ''),
        ('scenario', 'scenario', None), ('document_type', 'documentType', 'payment'),
        ('document_date', 'documentDate', now_date()), ('accounting_unit', 'accountingUnit', ''),
        ('exchange_type', 'exchangeType', 'fixed'),
        ('accounting_subject', 'accountingSubject', ''), ('project', 'project', ''), ('purpose', 'purpose', ''),
        ('supervisor_user_id', 'supervisorUserId', ''), ('invoice_required_later', 'invoiceRequiredLater', False),
        ('invoice_later_reason', 'invoiceLaterReason', ''), ('invoice_due_date', 'invoiceDueDate', None), ('invoice_owner_user_id', 'invoiceOwnerUserId', ''),
    )}
    if data['kind'] == 'goods' and sources and sources[0] is not None:
        fields['settlement_text'] = source_conditions(sources[0])['settlementText']
    row = PaymentRequest.objects.create(ledger_id=ledger_id, number=number, kind=data['kind'], amount=money(data['amount']),
        requested_date=now_date(), expected_payment_date=data['expectedPaymentDate'], requester_user_id=ctx.user_id,
        status='supervisor', flow_version=3, resubmission_of=resubmission, created_by_user_id=ctx.user_id, **fields)
    # Compute each order's frozen source amounts once for all product lines.
    from ..purchases.source_amounts import source_amounts
    order_ids = {x.get('purchaseOrderId') for x in lines if x.get('taskProductId')}
    allocations = list(PurchaseAllocation.objects.filter(order_id__in=order_ids)
        .select_related('order_line', 'task_product', 'task').order_by('id'))
    allocation_by_id = {str(x.pk): x for x in allocations}
    grouped = defaultdict(list)
    for allocation_row in allocations:
        grouped[allocation_row.order_id].append(allocation_row)
    product_amounts = defaultdict(lambda: ZERO)
    for order_id, entries in grouped.items():
        amounts = source_amounts(None, entries)
        for entry in entries:
            product_amounts[(str(order_id), str(entry.task_product_id))] += amounts[str(entry.pk)]
    prior_amounts = {(str(x['purchase_order_id']), str(x['task_product_id'])): x['value']
        for x in PaymentRequestLine.objects.filter(purchase_order_id__in=order_ids)
        .exclude(request=row).exclude(request__status__in=INACTIVE)
        .values('purchase_order_id', 'task_product_id').annotate(value=Sum(F('amount')+F('discount')))}
    created = []
    for index, (item, obj) in enumerate(zip(lines, sources), 1):
        allocation = None
        product_id = item.get('taskProductId')
        if item.get('purchaseAllocationId'):
            allocation = allocation_by_id.get(str(item['purchaseAllocationId']))
            require(not allocation or (str(allocation.order_id) == str(item.get('purchaseOrderId')) and str(allocation.ledger_id) == str(ledger_id)), '产品来源账套或采购单不一致')
            require(allocation and allocation.task_product_id and str(allocation.task_product_id) == str(product_id), '产品与正式采购来源分配不一致')
        elif product_id:
            require(False, '产品身份必须引用正式来源分配，不可自由填写')
        require(not allocation or (item.get('settlementQuantity') is not None and Decimal(str(item['settlementQuantity'])) > 0
            and Decimal(str(item['settlementQuantity'])) <= allocation.task_product.quantity), '结算数量超过正式来源产品数量或未填写')
        if allocation:
            key = (str(item['purchaseOrderId']), str(product_id))
            value = product_amounts[key]
            prior = prior_amounts.get(key) or ZERO
            require(prior + money(item['amount']) + money(item.get('discount')) <= money(value), '该来源产品的累计申请金额与折扣超过来源分配金额', code='PRODUCT_PAYABLE_EXCEEDED', status=409)
            require(money(item['amount']) + money(item.get('discount')) <= money(Decimal(str(item['settlementQuantity'])) * value / allocation.task_product.quantity),
                '产品结算金额与折扣超过正式来源金额')
        account = item.get('currentAccount') or row.accounting_subject
        require(SettlementAccount.objects.filter(code=account, kind='current', enabled=True).filter(Q(ledger__isnull=True)|Q(ledger_id=ledger_id)).exists(), '明细往来科目未维护或不属于当前账套')
        snapshot = wire({'source': record(obj) if obj else {}, 'product': record(allocation.task_product) if allocation else {},
            'taskNumber': allocation.task.number if allocation else '', 'line': item})
        created.append(PaymentRequestLine.objects.create(ledger_id=ledger_id, request=row, line_no=index,
            purchase_order_id=item.get('purchaseOrderId'), expense_id=item.get('expenseId'), employee_advance_id=item.get('employeeAdvanceId'),
            contract_version_id=getattr(obj, 'ordered_contract_id', None), task_product_id=product_id,
            purchase_allocation=allocation, settlement_quantity=item.get('settlementQuantity'), discount=money(item.get('discount')),
            current_account=item.get('currentAccount') or row.accounting_subject, non_order_subject=item.get('subject', ''),
            amount=money(item['amount']), source_snapshot=snapshot, created_by_user_id=ctx.user_id))
    _validate_invoice_usages(ctx, data, row, created)
    if not row.invoice_required_later:
        for line in created:
            require(sum((u.amount for u in line.invoice_usages.all()), ZERO) >= line.amount, '申请须附足额原件完整发票，或填写先付后票申请', code='INVOICE_EVIDENCE_REQUIRED')
    from .payment_form import freeze_materials
    freeze_materials(ctx, row, data, sources)
    PaymentApproval.objects.create(ledger_id=ledger_id, request=row, action='submit', user_id=ctx.user_id,
        evidence={'supervisorUserId': row.supervisor_user_id}, created_by_user_id=ctx.user_id)
    log(ctx, row, 'submit_payment_v3', {'lines': len(created), 'sourceVersions': [str(x.row_version) if x else None for x in sources]})
    return record(row)


def save_draft(ctx, data, row=None):
    validate_document(ctx, data, submitting=False)
    from .services import now_date
    if row:
        check_version(row, data['expectedVersion'])
        require(row.status == 'draft' and row.requester_user_id == ctx.user_id, '只能修改本人的未提交草稿', status=403)
    else:
        row = PaymentDraft(ledger_id=data['ledgerId'], number=f'MJ-CG-{now_date():%Y%m%d}-{PaymentDraft.objects.filter(ledger_id=data["ledgerId"]).count()+1:05d}', requester_user_id=ctx.user_id, created_by_user_id=ctx.user_id)
    for field, key, default in (('supplier_id','supplierId',''), ('supplier_name','supplierName',''), ('payee_name','payeeName',''),
                               ('bank_name','bankName',''), ('bank_account','bankAccount',''), ('payment_method','paymentMethod','银行转账'),
                               ('settlement_text','settlementText',''), ('note','note',''), ('expected_payment_date','expectedPaymentDate',now_date())):
        setattr(row, field, data.get(key, default))
    row.amount = money(data['amount']); row.flow_version = 3; row.kind = data['kind']
    row.payload = wire(data); row.lines_snapshot = wire(data['lines']); touch(row, ctx)
    log(ctx, row, 'save_payment_draft_v3')
    return record(row)


def draft_action(ctx, row, data):
    ctx.require_business(); require_v3(data); check_version(row, data['expectedVersion'])
    require(row.status == 'draft' and row.requester_user_id == ctx.user_id, '只能办理本人的未提交草稿', status=403)
    if data['action'] == 'cancel':
        require(data.get('reason', '').strip(), '取消须填写原因')
        row.status = 'cancelled'; row.cancel_reason = data['reason']; row.cancelled_at = timezone.now(); row.cancelled_by_user_id = ctx.user_id
    else:
        from .serializers import RequestInput
        payload = {**row.payload, 'operationId': str(data['operationId']), 'supervisorUserId': data.get('supervisorUserId') or row.payload.get('supervisorUserId', '')}
        serializer = RequestInput(data=payload); serializer.is_valid(raise_exception=True)
        result = create(ctx, serializer.validated_data)
        row.status = 'submitted'; row.submitted_request_id = result['id']
    touch(row, ctx); log(ctx, row, 'payment_draft_'+data['action'])
    return record(row)


def transition(ctx, row, data):
    require_v3(data); check_version(row, data['expectedVersion'])
    require(row.flow_version == 3, '历史申请需核对流程版本后办理', code='SETTLEMENT_LEGACY_REVIEW_REQUIRED', status=409)
    require_mutable(request=row)
    action = data['action']
    if action in ('approve', 'reject'):
        require(row.status == 'supervisor', '申请不在主管审核节点', status=409)
        ctx.require_approve()
        require(row.supervisor_user_id == ctx.user_id and row.requester_user_id != ctx.user_id, '仅指定主管可审核，禁止申请人自审', status=403)
        ctx.employee(ctx.user_id, approval=True)
        if action == 'approve':
            row.status = 'pool'; row.supervisor_approved_at = timezone.now()
        else:
            require(data.get('reason', '').strip(), '退回须填写原因')
            row.status = 'returned'; row.return_reason = data['reason']; row.returned_at = timezone.now()
    elif action == 'withdraw':
        require(row.requester_user_id == ctx.user_id, '只能撤回本人申请', status=403)
        require(row.status in ('supervisor', 'pool'), '财务受理后不能撤回')
        require(not row.transactions.filter(is_void=False).exists(), '已有付款不可撤回')
        row.status = 'withdrawn'; row.withdrawn_at = timezone.now()
    else:
        finance(ctx)
        if action == 'confirm-invoice-later':
            require(row.status == 'pool' and row.supervisor_approved_at and row.invoice_required_later, '先付后票须先完成主管审核')
            row.invoice_later_confirmed_at = timezone.now(); row.invoice_later_confirmed_by = ctx.user_id
        elif action == 'accept':
            require(row.status == 'pool' and row.supervisor_approved_at, '须先完成主管审核')
            require_payable(row)
            row.status = 'running'; row.accepted_at = timezone.now(); row.accepted_by_user_id = ctx.user_id
        elif action == 'return':
            require(row.status in ('pool', 'running') and not row.transactions.filter(is_void=False).exists(), '已有付款不得退回抹除')
            require(data.get('reason', '').strip(), '退回须填写原因')
            row.status = 'returned'; row.return_reason = data['reason']; row.returned_at = timezone.now()
        else:
            require(False, '不支持的办理动作')
    touch(row, ctx)
    PaymentApproval.objects.create(ledger_id=row.ledger_id, request=row, action=action, reason=data.get('reason', ''), user_id=ctx.user_id, evidence={'version': row.row_version}, created_by_user_id=ctx.user_id)
    log(ctx, row, 'payment_v3_'+action, data)
    return record(row)


def require_payable(row):
    require(row.supervisor_approved_at, '须先完成主管审核')
    require(row.currency == 'CNY' and row.exchange_rate == 1, '仅支持人民币、汇率 1')
    if row.invoice_required_later:
        require(row.invoice_later_confirmed_at and row.invoice_later_reason and row.invoice_owner_user_id and row.invoice_due_date, '先付后票尚未完成财务确认')
    from .services import summary, expense_available
    grouped = defaultdict(list)
    lines = list(row.lines.select_related('purchase_order', 'expense', 'employee_advance').prefetch_related('transaction_lines__transaction'))
    lock_sources([{'purchaseOrderId':x.purchase_order_id,'expenseId':x.expense_id,'employeeAdvanceId':x.employee_advance_id} for x in lines])
    for line in lines:
        if line.purchase_order_id:
            require(line.purchase_order.ordered_contract_id == line.contract_version_id, '合同版本已变化，请重新申请', code='CONTRACT_VERSION_CHANGED')
            grouped[('order', line.purchase_order)].append(line)
        elif line.expense_id:
            require(line.expense.status == 'registered', '费用已作废')
            grouped[('expense', line.expense)].append(line)
        elif line.employee_advance_id:
            grouped[('advance', line.employee_advance)].append(line)
        if not row.invoice_required_later:
            evidence = ZERO
            for usage in line.invoice_usages.select_related('invoice'):
                invoice = usage.invoice
                require(invoice.status == 'verified' and invoice.verified_face_version == invoice.face_version and invoice.currency == 'CNY' and invoice.face_status == 'valid', '付款前须完成有效人民币发票核验', code='INVOICE_EVIDENCE_REQUIRED')
                require(AttachmentLink.objects.filter(object_type='invoice', object_id=invoice.pk).exists(), '发票原件缺失')
                evidence += usage.amount
            require(evidence >= line.amount, '申请行缺少足额已核验发票')
    for (kind, obj), lines in grouped.items():
        unpaid = sum((line.amount-sum((x.amount for x in line.transaction_lines.all() if not x.transaction.is_void), ZERO) for line in lines), ZERO)
        if kind == 'order':
            values = summary(obj)
            require(money(values['paid'])+money(values['reserved']) <= money(values['matured']), '来源额度已变化，请重新核对', code='PAYABLE_CHANGED')
            if row.document_type == 'prepay':
                from .services import policy_for
                policy = policy_for(obj)
                cap = min(money(values['netTotal'])-money(values['retention']), money(policy.prepay_amount) if policy.prepay_amount is not None else money(values['netTotal'])*policy.prepay_percent/100)
                require(cap > 0 and money(values['paid'])+money(values['reserved']) <= money(cap), '预付额度不足或已变更', code='PAYABLE_CHANGED')
        elif kind == 'expense':
            from .payment_balances import balance
            paid, reserved = balance(expense=obj)
            require(paid+reserved <= obj.amount, '费用余额已变化', code='PAYABLE_CHANGED')
        elif kind == 'advance':
            values = advance_balance(obj)
            require(money(values['paid'])+money(values['reserved']) <= obj.amount, '员工报销余额已变化', code='PAYABLE_CHANGED')


def register_advance(ctx, data, *, evidence=None, written_paths=None):
    ctx.require_business(); require_v3(data)
    require(data.get('paidDate') <= timezone.localdate(), '垫付日期不能晚于今天')
    ctx.employee(data['employeeUserId'], business=True)
    lock_sources([data])
    obj, available, payee = source(ctx, data, scenario='payable')
    require(obj is not None and not isinstance(obj, EmployeeAdvance), '请选择采购单或辅费')
    same_ledger(obj, data['ledgerId']); check_version(obj, data['expectedVersion'])
    require(money(data['amount']) <= available, '垫付超过当前可付余额')
    if evidence is None:
        require(AttachmentLink.objects.filter(object_type='purchase' if data.get('purchaseOrderId') else 'expense', object_id=obj.pk, attachment_id=data['attachmentId'],ledger_id=obj.ledger_id).exists(), '垫付须提供该来源的真实付款凭据')
    row = EmployeeAdvance.objects.create(ledger_id=obj.ledger_id, number=f'MJ-DF-{timezone.localdate():%Y%m%d}-{EmployeeAdvance.objects.filter(ledger_id=obj.ledger_id).count()+1:05d}',
        purchase_order_id=data.get('purchaseOrderId'), expense_id=data.get('expenseId'), employee_user_id=data['employeeUserId'],
        supplier_name=payee[0], amount=money(data['amount']), paid_date=data['paidDate'], voucher=data.get('voucher',''), note=data.get('note', ''),
        bank_account=data.get('bankAccount',''), bank_name=data.get('bankName',''),
        source_snapshot=wire({'source': record(obj), **({'attachmentId': str(data['attachmentId'])} if evidence is None else {'evidenceMode':'uploaded-files'})}), created_by_user_id=ctx.user_id)
    if evidence is not None:
        from ..attachments.storage import store_file
        attachments=[]
        for file, proof in evidence:
            attachment=store_file(ctx,row,'employee-advance',file,written_paths,content_type=proof['contentType'])
            require(attachment.sha256 == proof['sha256'] and attachment.size == proof['size'], '支付凭证内容已变化，请重新选择文件', code='ADVANCE_EVIDENCE_CHANGED', status=409)
            attachments.append({**proof,'id':str(attachment.pk)})
        row.source_snapshot={**row.source_snapshot,'attachments':attachments}
        row.save(update_fields=['source_snapshot'])
    log(ctx, row, 'employee_advance', data)
    from .v3_advances import advance_record
    return advance_record(row)
