from ..shared.money import precise, text as money_text
"""Indexed server-side settlement projections. No warehouse RPCs or writes."""
from decimal import Decimal
from django.db import models
from django.db import connection
from django.db.models import (Q, F, Value as V, Sum, Count, OuterRef, Subquery, Exists, Case, When, DecimalField, ExpressionWrapper)
from django.db.models.functions import Coalesce, Greatest, Least, Cast
from django.db.models.fields.json import KeyTextTransform
from django.utils import timezone
from rest_framework.response import Response
from ..attachments.models import AttachmentLink
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseAllocation
from ..shared.errors import require
from ..shared.serializers import record, wire
from .models import (PaymentRequest, PaymentRequestLine, PaymentTransaction, PaymentTransactionLine, EmployeeAdvance,
    ExpenseCostLine, PurchaseExpense, PayableAdjustment, SupplierRefund, SettlementPolicy, InvoiceAllocation, InputInvoice, PaymentDraft, PaymentInvoiceUsage)

D = DecimalField(max_digits=24, decimal_places=6)
ZERO = V(Decimal('0'), output_field=D)
INACTIVE = ('withdrawn', 'returned', 'cancelled')


def decimal(expr):
    return ExpressionWrapper(expr, output_field=D)


def total(query, field, group):
    return Coalesce(Subquery(query.order_by().values(group).annotate(n=Sum(field)).values('n')[:1], output_field=D), ZERO)


def financial(query, field):
    active = PaymentRequestLine.objects.filter(**{field: OuterRef('pk')}).exclude(request__status__in=INACTIVE)
    paid = PaymentTransactionLine.objects.filter(**{'request_line__'+field: OuterRef('pk')}, transaction__is_void=False)
    active_paid = paid.exclude(request__status__in=INACTIVE)
    advances = EmployeeAdvance.objects.filter(**{field: OuterRef('pk')})
    # Preserve older single-target facts without request/transaction allocations.
    legacy = PaymentRequest.objects.filter(**{field: OuterRef('pk')}, lines__isnull=True)
    legacy_tx = PaymentTransaction.objects.filter(request_id=OuterRef('pk'), is_void=False)
    legacy = legacy.annotate(_actual=total(legacy_tx, 'amount', 'request_id'))
    legacy = legacy.annotate(_held=Case(When(status__in=INACTIVE, then=ZERO), default=Greatest(ZERO, F('amount')-F('_actual')), output_field=D))
    single_tx = PaymentTransaction.objects.filter(**{'request__lines__'+field: OuterRef('pk')}, is_void=False, lines__isnull=True).annotate(
        _request_lines=Subquery(PaymentRequestLine.objects.filter(request_id=OuterRef('request_id')).order_by().values('request_id').annotate(n=Count('pk')).values('n')[:1])).filter(_request_lines=1)
    single_paid = total(single_tx, 'amount', 'request__lines__'+field)
    single_active_paid = total(single_tx.exclude(request__status__in=INACTIVE), 'amount', 'request__lines__'+field)
    return query.annotate(_paid=total(paid, 'amount', 'request_line__'+field)+single_paid+total(legacy, '_actual', field)+total(advances, 'amount', field),
        _reserved=Greatest(ZERO, total(active, 'amount', field)-total(active_paid, 'amount', 'request_line__'+field)-single_active_paid)+total(legacy, '_held', field))


def orders(ctx):
    from .services import settlement_orders
    from .terms import annotate_terms
    from ..warehouse.models import WarehouseFeedback
    query = financial(annotate_terms(settlement_orders(ctx)), 'purchase_order_id')
    policy = SettlementPolicy.objects.filter(purchase_order_id=OuterRef('pk'))
    def pv(field, default=0, output=None):
        return Coalesce(Subquery(policy.values(field)[:1], output_field=output or D), V(default, output_field=output or D))
    nominal = total(PurchaseOrderLine.objects.filter(order_id=OuterRef('pk')), 'line_amount', 'order_id')
    feedback = WarehouseFeedback.objects.filter(order_line_id=OuterRef('order_line_id'), is_current=True, kind='purchase_receipt')
    direct = PurchaseAllocation.objects.filter(order_id=OuterRef('pk'), allocation_kind='task', task_product__execution_mode='direct_purchase')
    direct = direct.annotate(_posted=total(feedback, 'qualified_quantity', 'order_line_id'))
    direct_value = total(direct, decimal(F('quantity')*F('order_line__line_amount')/F('order_line__quantity')), 'order_id')
    direct_received = total(direct, decimal(Least(F('quantity'), Greatest(ZERO, F('_posted'))*F('quantity')/F('order_line__quantity'))*F('order_line__line_amount')/F('order_line__quantity')), 'order_id')
    query = query.annotate(_total=Coalesce(F('ordered_contract__total_amount'), F('generated_contract__total_amount'), nominal, output_field=D),
        _adjustment=total(PayableAdjustment.objects.filter(purchase_order_id=OuterRef('pk')), 'amount', 'purchase_order_id'),
        _return_adjustment=total(PayableAdjustment.objects.filter(purchase_order_id=OuterRef('pk'), kind='return_deduction'), 'amount', 'purchase_order_id'),
        _refund_received=total(SupplierRefund.objects.filter(purchase_order_id=OuterRef('pk')), 'amount', 'purchase_order_id'),
        _invoice_received=total(InvoiceAllocation.objects.filter(purchase_order_id=OuterRef('pk')).exclude(invoice__status='void'), 'amount', 'purchase_order_id'),
        _prepay_percent=pv('prepay_percent'), _prepay_amount=Subquery(policy.values('prepay_amount')[:1]),
        _retention_percent=pv('retention_percent'), _release_date=Subquery(policy.values('retention_release_date')[:1]),
        _basis=pv('maturity_basis', 'accepted', models.CharField()), _due_date=Subquery(policy.values('contract_due_date')[:1]),
        _direct_value=direct_value, _direct_received=direct_received, _nominal=nominal)
    # Legacy header values are accepted only if numeric; corrupt text never becomes a zero fact.
    raw = Coalesce(KeyTextTransform('qualifiedAmount', 'header'), KeyTextTransform('receivedAmount', 'header'))
    query = query.annotate(_raw=raw)
    valid = Q(_raw__regex=r'^\d+(\.\d+)?$')
    query = query.annotate(_legacy=Case(When(valid, then=Cast(F('_raw'), D)), When(header__arrivalStatus__in=['合格入库','qualified','stored'], then=F('_total')), default=ZERO, output_field=D))
    query = query.annotate(_accepted_raw=Case(When(purpose='task', _direct_value__gt=0, _nominal__gt=0, then=decimal(F('_direct_received')+F('_legacy')*(F('_nominal')-F('_direct_value'))/F('_nominal'))), default=F('_legacy'), output_field=D),
        _net=Greatest(ZERO, F('_total')-F('_adjustment')),
        _after_returns=Greatest(ZERO, F('_total')-F('_return_adjustment')))
    query = query.annotate(
        _accepted=Case(
            When(_after_returns__gt=0, then=Least(F('_net'), decimal(Least(F('_after_returns'), F('_accepted_raw'))*F('_net')/F('_after_returns')))),
            default=ZERO, output_field=D),
        _retention=Case(
            When(Q(_release_date__isnull=True)|Q(_release_date__gt=timezone.localdate()), then=decimal(F('_net')*F('_retention_percent')/100)),
            default=ZERO, output_field=D),
        _prepay=Least(F('_net'), Coalesce(F('_prepay_amount'), decimal(F('_net')*F('_prepay_percent')/100))))
    query = query.annotate(_maturity=Least(Greatest(ZERO,F('_net')-F('_retention')),Case(
        When(_basis__in=['contract','monthly'], _due_date__lte=timezone.localdate(),then=F('_net')),
        When(_basis__in=['contract','monthly'],then=F('_prepay')),default=Greatest(F('_accepted'),F('_prepay')), output_field=D)))
    return query.annotate(_available=Greatest(ZERO,F('_maturity')-F('_paid')-F('_reserved')),
        _unpaid=Greatest(ZERO,F('_net')-F('_paid')), _business_balance=Greatest(ZERO,F('_net')-F('_paid')-F('_reserved')),
        _refund=Greatest(ZERO,F('_paid')-F('_net')-F('_refund_received')), _missing_invoice=Greatest(ZERO,F('_net')-F('_invoice_received')))


def expenses(ctx):
    from .services import settlement_ledgers
    query = financial(PurchaseExpense.objects.filter(ledger_id__in=settlement_ledgers(ctx)), 'expense_id')
    originals=InvoiceAllocation.objects.filter(expense_id=OuterRef('pk'),invoice__currency='CNY',invoice__face_status='valid').exclude(invoice__status__in=('void','rejected')).annotate(
        _original=Exists(AttachmentLink.objects.filter(object_type='invoice',object_id=OuterRef('invoice_id')))).filter(_original=True)
    query = query.annotate(_invoice_received=total(originals, 'amount', 'expense_id'))
    query = query.annotate(_allocated_cost=total(ExpenseCostLine.objects.filter(cost_version__expense_id=OuterRef('pk'), cost_version__version=OuterRef('cost_version')), 'amount', 'cost_version__expense_id'))
    return query.annotate(_available=Greatest(ZERO,F('amount')-F('_paid')-F('_reserved')), _unpaid=Greatest(ZERO,F('amount')-F('_paid')),
        _cost_status=Case(When(include_in_cost=False, then=V('excluded')),When(_allocated_cost__gte=F('amount'),then=V('confirmed')),When(_allocated_cost__gt=0,then=V('partial')),default=V('pending'),output_field=models.CharField()),
        _missing_invoice=Greatest(ZERO,F('amount')-F('_invoice_received'))).annotate(
        _invoice_status=Case(When(_missing_invoice__gt=0,then=V('待补原件')),default=V('原件完整'),output_field=models.CharField()))


def requests(ctx):
    from .services import requests_for
    query = requests_for(ctx).annotate(_paid=total(PaymentTransaction.objects.filter(request_id=OuterRef('pk'),is_void=False), 'amount','request_id'),
        _lines=Subquery(PaymentRequestLine.objects.filter(request_id=OuterRef('pk')).order_by().values('request_id').annotate(n=Count('pk')).values('n')[:1]))
    evidence=PaymentInvoiceUsage.objects.filter(request_id=OuterRef('pk'),invoice__currency='CNY',invoice__face_status='valid').exclude(invoice__status__in=('void','rejected')).annotate(
        _original=Exists(AttachmentLink.objects.filter(object_type='invoice',object_id=OuterRef('invoice_id')))).filter(_original=True)
    query=query.annotate(_evidence=total(evidence,'amount','request_id'),_verified_evidence=total(evidence.filter(invoice__status='verified'),'amount','request_id'))
    return query.annotate(_remaining=Greatest(ZERO,F('amount')-F('_paid')),
        _invoice_status=Case(When(_verified_evidence__gte=F('amount'),then=V('已核验')),When(_evidence__gte=F('amount'),then=V('待财务核验')),When(invoice_required_later=True,then=V('先付后票 · 待补齐')),default=V('证据待补充'),output_field=models.CharField()))


def invoices(ctx):
    from .services import settlement_ledgers
    return InputInvoice.objects.filter(ledger_id__in=settlement_ledgers(ctx)).annotate(
        _allocated=total(InvoiceAllocation.objects.filter(invoice_id=OuterRef('pk')), 'amount','invoice_id'),
        _direct_used=total(PaymentInvoiceUsage.objects.filter(invoice_id=OuterRef('pk'), invoice_allocation__isnull=True).exclude(request__status__in=INACTIVE), 'amount', 'invoice_id'),
        _original=Exists(AttachmentLink.objects.filter(object_type='invoice',object_id=OuterRef('pk'))))


def advances(ctx):
    from .services import settlement_ledgers
    active=PaymentRequestLine.objects.filter(employee_advance_id=OuterRef('pk')).exclude(request__status__in=INACTIVE)
    paid=PaymentTransactionLine.objects.filter(request_line__employee_advance_id=OuterRef('pk'),transaction__is_void=False)
    query=EmployeeAdvance.objects.filter(ledger_id__in=settlement_ledgers(ctx)).annotate(_paid=total(paid,'amount','request_line__employee_advance_id'),
        _reserved=Greatest(ZERO,total(active,'amount','employee_advance_id')-total(paid.exclude(request__status__in=INACTIVE),'amount','request_line__employee_advance_id')))
    return query.annotate(_available=Greatest(ZERO,F('amount')-F('_paid')-F('_reserved')))


SPECS = {
    'advances':(advances,['number','employee_user_id','supplier_name','voucher'],'paid_date','amount'),
    'purchases': (orders, ['number','supplier_profile__supplier__name','lines__item_name'], 'created_at', '_net'),
    'sources': (orders, ['number','supplier_profile__supplier__name','lines__item_name'], 'created_at', '_net'),
    'expenses': (expenses, ['number','category','payee_name','issuer_name','note','business_links__purchase_order__number','business_links__task_product__item_name','beneficiaries__task_product__task__number'], 'registered_date', 'amount'),
    'requests': (requests, ['number','payee_name','supplier_name','purpose','project','requester_user_id'], 'document_date', 'amount'),
    'invoices': (invoices, ['invoice_number','issuer_name','buyer_name','note'], 'invoice_date', 'total_amount'),
    'drafts': (lambda ctx: PaymentDraft.objects.filter(ledger__enabled=True, requester_user_id=ctx.user_id), ['number','payee_name','note'], 'created_at','amount'),
    'missing-invoices': (requests, ['number','payee_name','supplier_name'], 'invoice_due_date','amount'),
}


def filtered(ctx, kind, params):
    ctx.require_settlement(); require(kind in SPECS,'列表类型无效')
    factory, search_fields, date_field, _ = SPECS[kind]
    query = factory(ctx).select_related('ledger')
    ledger = params.get('ledgerId')
    if ledger and ledger != 'all': query = query.filter(ledger_id=ledger)
    if kind in ('sources','purchases'):
        query = query.filter(ordered_contract__isnull=False)
    if kind == 'sources' and params.get('showAll') != '1': query = query.filter(_available__gt=0)
    if kind == 'missing-invoices':
        covered = total(__import__(__package__+'.models',fromlist=['PaymentInvoiceUsage']).PaymentInvoiceUsage.objects.filter(request_id=OuterRef('pk'),invoice__status='verified'),'amount','request_id')
        query = query.exclude(status__in=INACTIVE).annotate(_covered=covered).filter(_covered__lt=F('amount'))
    text = params.get('search','').strip()
    if text:
        condition = Q()
        for field in search_fields: condition |= Q(**{field+'__icontains':text})
        query = query.filter(condition)
        if any('__' in field for field in search_fields):
            query = query.distinct()
    for key, field in [('status','status'),('payee','payee_name'),('issuer','issuer_name'),('category','category')]:
        if params.get(key):
            require(field in {x.name for x in query.model._meta.fields}, '筛选字段不适用于当前列表')
            query = query.filter(**{field: params[key]})
    queue = params.get('queue','')
    if kind == 'requests':
        if queue == 'mine': query = query.filter(requester_user_id=ctx.user_id)
        elif queue == 'approval': query = query.filter(status='supervisor',supervisor_user_id=ctx.user_id)
        elif queue == 'finance': query = query.filter(status__in=('pool','running','partial'))
        elif queue == 'returned': query = query.filter(status='returned')
        elif queue == 'overdue': query = query.exclude(status__in=INACTIVE+('done',)).filter(expected_payment_date__lt=timezone.localdate())
    selected_date = params.get('dateType','')
    allowed_dates = {'created_at','document_date','requested_date','expected_payment_date','registered_date','occurred_date','planned_date','paid_date','invoice_date','invoice_due_date'}
    if selected_date:
        require(selected_date in allowed_dates and selected_date in {x.name for x in query.model._meta.fields},'日期类型无效')
        date_field = selected_date
    month = params.get('month','')
    if month:
        import re
        require(re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month),'月份格式无效')
        query = query.filter(**{date_field+'__year':int(month[:4]),date_field+'__month':int(month[5:])})
    for key, suffix in [('dateFrom','__gte'),('dateTo','__lte')]:
        if params.get(key):
            from datetime import date
            try: value = date.fromisoformat(params[key])
            except ValueError: require(False,'日期格式无效')
            field = date_field+'__date' if isinstance(query.model._meta.get_field(date_field), models.DateTimeField) else date_field
            query=query.filter(**{field+suffix:value})
    from .v3_filters import apply
    if kind == 'invoices':
        from .v3_filters import parse
        import json
        headers=parse(params)
        if 'sourceNumbers' in headers:
            value=headers.pop('sourceNumbers')
            require(isinstance(value,str) and len(value)<=255,'来源单据筛选文字无效')
            links=InvoiceAllocation.objects.filter(invoice_id=OuterRef('pk')).filter(Q(purchase_order__number__icontains=value)|Q(expense__number__icontains=value))
            query=query.filter(Exists(links))
            params={**{key:value for key,value in params.items()},'headerFilters':json.dumps(headers)}
    base = {'ledgerName':'ledger__name', 'number':'number', 'status':'status'}
    maps = {
        'requests': {'documentType':'document_type','kind':'kind','payeeName':'payee_name','amount':'amount','purpose':'purpose','project':'project','note':'note','requesterUserId':'requester_user_id','paid':'_paid','remainingAmount':'_remaining','documentDate':'document_date','expectedPaymentDate':'expected_payment_date','sourceNumbers':'lines__source_snapshot__source__number','invoiceStatus':'_invoice_status'},
        'expenses': {'category':'category','payeeName':'payee_name','issuerName':'issuer_name','ownerUserId':'owner_user_id','occurredDate':'occurred_date','registeredDate':'registered_date','paymentMethod':'payment_method','settlementText':'settlement_text','fundingMethod':'funding_method','batchName':'batch_name','settlementPeriod':'settlement_period','amount':'amount','paid':'_paid','note':'note','costStatus':'_cost_status','invoiceStatus':'_invoice_status','businessTypes':'business_links__purchase_order__kind','sourceNumbers':'business_links__purchase_order__number','productNames':'beneficiaries__task_product__item_name'},
        'invoices': {'invoiceNumber':'invoice_number','issuerName':'issuer_name','buyerName':'buyer_name','invoiceDate':'invoice_date','invoiceType':'invoice_type','currency':'currency','baseAmount':'base_amount','taxAmount':'tax_amount','totalAmount':'total_amount','allocationTotal':'_allocated','originalComplete':'_original','businessCategory':'business_category','purpose':'purpose','sourceNumbers':'allocations__purchase_order__number'},
        'drafts': {'kind':'kind','payeeName':'payee_name','amount':'amount','expectedPaymentDate':'expected_payment_date'},
        'advances': {'supplierName':'supplier_name','paidDate':'paid_date','amount':'amount','paid':'_paid','reserved':'_reserved','available':'_available'},
    }
    if kind in maps:
        query = apply(query, params, {**base, **maps[kind]})
        from .v3_filters import parse
        if any('__' in maps[kind].get(key, '') for key in parse(params)):
            query = query.distinct()
    return query


@precise
def serialize(kind, row):
    result = record(row)
    result['ledgerName'] = row.ledger.name
    number = money_text
    if kind in ('purchases','sources'):
        from .terms import effective_terms
        result = {key:value for key,value in result.items() if key not in ('header',)}
        terms = effective_terms(row)
        result.update(terms, settlementText=terms['effectiveSettlementText'], terms=terms['effectiveSettlementText'])
        result.update({key:number(getattr(row,'_'+field)) for key,field in [('total','total'),('netTotal','net'),('paid','paid'),('reserved','reserved'),('available','available'),('businessBalance','business_balance'),('unpaid','unpaid'),('refund','refund'),('missingInvoice','missing_invoice'),('matured','maturity'),('retention','retention')]})
        supplier = row.supplier_profile.supplier if row.supplier_profile_id else None
        profile = row.supplier_profile.settlement_snapshot or {} if row.supplier_profile_id else {}
        contract = (row.ordered_contract.header_snapshot or {}).get('header', {}) if row.ordered_contract_id else {}
        result.update(supplierName=supplier.name if supplier else '',payeeName=supplier.name if supplier else '',bankName=contract.get('supplierBank') or profile.get('bankName',''),bankAccount=contract.get('supplierAccount') or profile.get('bankAccount',''))
    elif kind in ('expenses','advances'):
        result.update({key:number(getattr(row,'_'+field)) for key,field in [('paid','paid'),('reserved','reserved'),('available','available'),('missingInvoice','missing_invoice')] if hasattr(row,'_'+field)})
        if kind=='expenses':
            result['costStatus']=row._cost_status
            result['allocatedAmount']=number(row._allocated_cost)
            result['pendingCostAmount']=number(max(Decimal(0),row.amount-row._allocated_cost) if row.include_in_cost else Decimal(0))
            result['invoiceStatus']=row._invoice_status
            if hasattr(row, '_prefetched_objects_cache') and 'beneficiaries' in row._prefetched_objects_cache:
                result['sourceTaskNumbers']='、'.join(dict.fromkeys(x.task_product.task.number for x in row.beneficiaries.all()))
                from .expense_workspace import link_projection
                result['businessLinks']=link_projection(row)
                result['sourceNumbers']='、'.join(dict.fromkeys(x['businessNumber'] for x in result['businessLinks']))
                result['businessTypes']='、'.join(dict.fromkeys('委外' if x['businessType']=='outsource' else '采购' for x in result['businessLinks'])) or '待关联'
                result['productNames']='、'.join(dict.fromkeys(x.task_product.item_name for x in row.beneficiaries.all()))
    elif kind in ('requests','missing-invoices'):
        result.update(paid=number(row._paid), remainingAmount=number(max(Decimal(0),row.amount-row._paid)),lineCount=row._lines or 0,invoiceStatus=row._invoice_status)
        if hasattr(row, '_prefetched_objects_cache') and 'lines' in row._prefetched_objects_cache:
            result['sourceNumbers']='、'.join(dict.fromkeys((x.source_snapshot or {}).get('source',{}).get('number') or x.non_order_subject or '独立款项' for x in row.lines.all()))
    elif kind == 'invoices':
        result.update(allocationTotal=number(row._allocated),originalComplete=row._original,allocationAvailable=number(max(Decimal(0),row.total_amount-row._allocated-row._direct_used)))
        if hasattr(row, '_prefetched_objects_cache') and 'allocations' in row._prefetched_objects_cache:
            result['sourceNumbers']='、'.join(dict.fromkeys(x.purchase_order.number if x.purchase_order_id else x.expense.number for x in row.allocations.all()))
    return result


def expense_totals(query):
    """Aggregate once per source, instead of repeating correlated sums per row.

    The ID scope retains every list filter. It never loads source objects or
    their JSON payloads; current-page projection remains a separate bounded read.
    """
    sql, args = query.select_related(None).order_by().values('id', 'amount').distinct().query.sql_with_params()
    with connection.cursor() as cursor:
        cursor.execute('''WITH scope AS MATERIALIZED ('''+sql+'''),
          posted AS MATERIALIZED (SELECT request_line_id,SUM(amount) amount FROM (
            SELECT l.request_line_id,SUM(l.amount) amount FROM payment_transaction_lines l
            JOIN payment_transactions t ON t.id=l.transaction_id WHERE NOT t.is_void GROUP BY l.request_line_id
            UNION ALL SELECT l.id,SUM(t.amount) FROM payment_transactions t JOIN payment_request_lines l ON l.request_id=t.request_id
            WHERE NOT t.is_void AND NOT EXISTS(SELECT 1 FROM payment_transaction_lines x WHERE x.transaction_id=t.id)
              AND (SELECT COUNT(*) FROM payment_request_lines x WHERE x.request_id=t.request_id)=1 GROUP BY l.id
          ) entries GROUP BY request_line_id),
          balances AS (
            SELECT l.expense_id,SUM(COALESCE(p.amount,0)) paid,
              SUM(CASE WHEN r.status NOT IN ('withdrawn','returned','cancelled')
                THEN GREATEST(0,l.amount-COALESCE(p.amount,0)) ELSE 0 END) reserved
            FROM payment_request_lines l JOIN payment_requests r ON r.id=l.request_id
            LEFT JOIN posted p ON p.request_line_id=l.id WHERE l.expense_id IN (SELECT id FROM scope) GROUP BY l.expense_id),
          advances AS (SELECT expense_id,SUM(amount) paid FROM employee_advances WHERE expense_id IN (SELECT id FROM scope) GROUP BY expense_id),
          legacy AS (SELECT r.expense_id,SUM(COALESCE(p.amount,0)) paid,
            SUM(CASE WHEN r.status NOT IN ('withdrawn','returned','cancelled') THEN GREATEST(0,r.amount-COALESCE(p.amount,0)) ELSE 0 END) reserved
            FROM payment_requests r LEFT JOIN (SELECT request_id,SUM(amount) amount FROM payment_transactions WHERE NOT is_void GROUP BY request_id) p ON p.request_id=r.id
            WHERE r.expense_id IN (SELECT id FROM scope) AND NOT EXISTS(SELECT 1 FROM payment_request_lines x WHERE x.request_id=r.id) GROUP BY r.expense_id),
          facts AS (SELECT s.id,s.amount,COALESCE(b.paid,0)+COALESCE(a.paid,0)+COALESCE(l.paid,0) paid,COALESCE(b.reserved,0)+COALESCE(l.reserved,0) reserved
            FROM scope s LEFT JOIN balances b ON b.expense_id=s.id LEFT JOIN advances a ON a.expense_id=s.id LEFT JOIN legacy l ON l.expense_id=s.id)
          SELECT COUNT(*),COALESCE(SUM(amount),0),COALESCE(SUM(paid),0),COALESCE(SUM(reserved),0),
            COALESCE(SUM(GREATEST(0,amount-paid-reserved)),0),COALESCE(SUM(GREATEST(0,amount-paid)),0) FROM facts''',args)
        return dict(zip(('count','amount','paid','reserved','available','unpaid'),cursor.fetchone()))


def page(ctx, kind, params):
    if kind in ('sources','missing-invoices'):
        from .v3_source_reads import page as source_page
        return source_page(ctx,params,missing=kind=='missing-invoices')
    query = filtered(ctx,kind,params)
    try: page_no=int(params.get('page',1)); size=int(params.get('pageSize',20))
    except (TypeError,ValueError): require(False,'分页参数无效')
    require(page_no>=1 and size in (20,50,100),'每页数量须为 20、50 或 100')
    amount_field=SPECS[kind][3]
    aggregates={'count':Count('pk',distinct=True),'amount':Sum(amount_field)}
    if kind == 'invoices':
        aggregates.update(
            unassociatedCount=Count('pk', filter=Q(_allocated=0), distinct=True),
            missingOriginalCount=Count('pk', filter=Q(_original=False), distinct=True))
    for name in ('_paid','_reserved','_available','_unpaid','_refund'):
        if name in query.query.annotations: aggregates[name[1:]]=Sum(name)
    stats=expense_totals(query) if kind=='expenses' and connection.vendor=='postgresql' else query.aggregate(**aggregates)
    count=stats.pop('count')
    fields={x.name for x in query.model._meta.fields}
    candidates={}
    for key,field in [('status','status'),('payee','payee_name'),('issuer','issuer_name'),('category','category')]:
        if field in fields:
            candidates[key]=list(query.order_by(field).values_list(field,flat=True).distinct()[:500])
    if kind == 'requests': query=query.prefetch_related('lines')
    if kind == 'invoices': query=query.prefetch_related('allocations__purchase_order','allocations__expense')
    if kind == 'expenses': query=query.prefetch_related('beneficiaries__task_product__task','business_links')
    rows=list(query.order_by(*(['issuer_name','-created_at','id'] if kind=='invoices' else ['-created_at','id']))[(page_no-1)*size:page_no*size])
    items=[serialize(kind,x) for x in rows]
    if kind=='advances':
        from ..permissions import _employee_directory
        people=_employee_directory(ctx.employees)
        for item in items:
            employee=people.get(item['employeeUserId'],{})
            item['employeeName']=employee.get('rawName') or employee.get('name') or item['employeeUserId']
            item['payeeName']=item['employeeName']
    if kind == 'expenses':
        stats['pendingCost'] = query.filter(include_in_cost=True).aggregate(value=Sum(Greatest(ZERO,F('amount')-F('_allocated_cost'))))['value'] or Decimal(0)
    from ..permissions import _employee_directory
    people = _employee_directory(ctx.employees)
    for item in items:
        for key in ('ownerUserId','requesterUserId','supervisorUserId','buyerUserId','invoiceOwnerUserId'):
            if item.get(key):
                person = people.get(item[key], {})
                item[key.removesuffix('UserId')+'Name'] = person.get('rawName') or person.get('name') or '人员资料待核对'
    return Response({'ok':True,'flowVersion':3,'items':items,
        'total':count,'totalPages':max(1,(count+size-1)//size),'page':page_no,'pageSize':size,
        'summary':wire({'count':count,**{key:money_text(value) if isinstance(value,Decimal) or key in ('amount','paid','reserved','available','unpaid','refund','pendingCost') else value for key,value in stats.items()}}),'candidates':candidates,'statisticsAt':timezone.now().isoformat()})


def payment_metrics(ctx, params):
    scope = {key: value for key, value in params.items() if key in ('ledgerId','month','search')}
    query = filtered(ctx, 'requests', scope)
    result = query.aggregate(
        processingCount=Count('pk', filter=Q(status__in=('supervisor','pool','running','partial')), distinct=True),
        supervisorCount=Count('pk', filter=Q(status='supervisor'), distinct=True),
        returnedCount=Count('pk', filter=Q(status='returned'), distinct=True),
        processing=Sum(Case(When(status__in=('supervisor','pool','running','partial'), then=F('amount')-F('_paid')), default=ZERO, output_field=D)),
        returned=Sum(Case(When(status='returned', then=F('amount')), default=ZERO, output_field=D)))
    result['pendingReimbursement'] = filtered(ctx, 'advances', scope).aggregate(value=Sum('_available'))['value'] or Decimal(0)
    return wire({key:money_text(value) if key in ('processing','returned','pendingReimbursement') else value or 0 for key,value in result.items()})
