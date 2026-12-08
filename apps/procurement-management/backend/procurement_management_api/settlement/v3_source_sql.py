"""PostgreSQL batch aggregation for payment sources; one statement per page."""
from datetime import date
import re
from django.db.models import F,Q,Exists,OuterRef
from django.utils import timezone
from ..shared.errors import require
from ..purchases.models import PurchaseOrderLine
from .models import PurchaseExpense
from .services import settlement_orders,settlement_ledgers


def filter_scope(query,params,fields,default_date):
    ledger=params.get('ledgerId')
    if ledger and ledger!='all':query=query.filter(ledger_id=ledger)
    search=params.get('search','').strip()
    if search:
        condition=Q()
        for field in fields:condition|=Q(**{field+'__icontains':search})
        if query.model._meta.model_name=='purchaseorder':
            query=query.annotate(_material_match=Exists(PurchaseOrderLine.objects.filter(order_id=OuterRef('pk'),item_name__icontains=search)))
            condition|=Q(_material_match=True)
        query=query.filter(condition)
    date_field=params.get('dateType') or default_date
    allowed={'created_at','ordered_at','required_date'} if default_date=='created_at' else {'created_at','registered_date','occurred_date','planned_date'}
    require(date_field in allowed,'所选日期类型不适用于来源列表')
    month=params.get('month')
    if month:
        require(re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month),'月份格式无效')
        query=query.filter(**{date_field+'__year':int(month[:4]),date_field+'__month':int(month[5:])})
    for key,suffix in [('dateFrom','__gte'),('dateTo','__lte')]:
        if params.get(key):
            try:value=date.fromisoformat(params[key])
            except ValueError:require(False,'日期格式无效')
            from django.db.models import DateTimeField
            field = date_field+'__date' if isinstance(query.model._meta.get_field(date_field), DateTimeField) else date_field
            query=query.filter(**{field+suffix:value})
    return query


def statement(ctx,params,missing=False):
    from .terms import annotate_terms
    ctx.require_settlement()
    order_params = {key:value for key,value in params.items()}
    if params.get('dateType') in ('registered_date','occurred_date','planned_date'):
        order_params['dateType'] = 'created_at'
    contract_scope=Q(ordered_contract__isnull=False)
    if missing or params.get('invoiceCandidates')=='1':
        contract_scope|=Q(generated_contract__isnull=False)
    order=filter_scope(settlement_orders(ctx).filter(contract_scope),order_params,['number','supplier_profile__supplier__name'],'created_at')
    expense_params={k:v for k,v in params.items() if k!='dateType'}
    if params.get('dateType') in ('created_at','registered_date','occurred_date','planned_date'):expense_params['dateType']=params['dateType']
    expense=filter_scope(PurchaseExpense.objects.filter(ledger_id__in=settlement_ledgers(ctx),status='registered'),expense_params,['number','category','payee_name','issuer_name','note'],'registered_date')
    for key,field in [('payee','supplier_profile__supplier__name'),('issuer','supplier_profile__supplier__name')]:
        if params.get(key):order=order.filter(**{field:params[key]})
    if params.get('payee'):expense=expense.filter(payee_name=params['payee'])
    if params.get('issuer'):expense=expense.filter(issuer_name=params['issuer'])
    if params.get('category'):expense=expense.filter(category=params['category']);order=order.filter(pk__isnull=True)
    # Preserve both arms even for no matches; Django's empty compiler has no SQL.
    if params.get('sourceType')=='expense':order=order.filter(pk__isnull=True)
    if params.get('sourceType')=='goods':expense=expense.filter(pk__isnull=True)
    if params.get('status'):order=order.filter(status=params['status']);expense=expense.filter(status=params['status'])
    order=annotate_terms(order).annotate(_supplier=F('supplier_profile__supplier__name'),_bank=F('supplier_profile__settlement_snapshot'),_ledger_name=F('ledger__name')).select_related(None).order_by().values('id','ledger_id','number','status','kind','purpose','header','ordered_contract_id','generated_contract_id','buyer_user_id','row_version','created_at','_supplier','_bank','_ledger_name','_effective_settlement_text','_settlement_source')
    expense=expense.annotate(_ledger_name=F('ledger__name')).order_by().values('id','ledger_id','number','status','category','payee_name','issuer_name','owner_user_id','bank_name','bank_account','amount','row_version','created_at','_ledger_name')
    orders_sql,orders_args=order.query.sql_with_params();expenses_sql,expenses_args=expense.query.sql_with_params()
    today=timezone.localdate()
    condition='_missing>0' if missing else 'TRUE' if params.get('showAll')=='1' else '_business>0'
    from .v3_filters import source_sql
    header_sql, header_args = source_sql(params)
    sql='''WITH scope_orders AS MATERIALIZED ('''+orders_sql+'''), scope_expenses AS MATERIALIZED ('''+expenses_sql+'''),
    source_ids AS MATERIALIZED (SELECT id FROM scope_orders UNION ALL SELECT id FROM scope_expenses),
    nominal AS (SELECT order_id,SUM(line_amount) amount,SUM(line_amount) raw_amount FROM purchase_order_lines WHERE order_id IN(SELECT id FROM scope_orders) GROUP BY order_id),
    paid_lines AS MATERIALIZED (SELECT request_line_id,SUM(amount) amount FROM (
      SELECT tl.request_line_id,SUM(tl.amount) amount FROM payment_transaction_lines tl JOIN payment_transactions t ON t.id=tl.transaction_id WHERE NOT t.is_void GROUP BY tl.request_line_id
      UNION ALL SELECT l.id,SUM(t.amount) FROM payment_transactions t JOIN payment_request_lines l ON l.request_id=t.request_id
      WHERE NOT t.is_void AND NOT EXISTS(SELECT 1 FROM payment_transaction_lines x WHERE x.transaction_id=t.id)
        AND (SELECT COUNT(*) FROM payment_request_lines x WHERE x.request_id=t.request_id)=1 GROUP BY l.id
    ) posted GROUP BY request_line_id),
    balances AS MATERIALIZED (SELECT COALESCE(l.purchase_order_id,l.expense_id) source,SUM(COALESCE(p.amount,0)) paid,
        SUM(CASE WHEN r.status NOT IN('returned','withdrawn','cancelled') THEN GREATEST(0,l.amount-COALESCE(p.amount,0)) ELSE 0 END) reserved
        FROM payment_request_lines l JOIN payment_requests r ON r.id=l.request_id LEFT JOIN paid_lines p ON p.request_line_id=l.id
        WHERE COALESCE(l.purchase_order_id,l.expense_id) IN(SELECT id FROM source_ids) GROUP BY COALESCE(l.purchase_order_id,l.expense_id)),
    legacy_paid AS (SELECT request_id,SUM(amount) amount FROM payment_transactions WHERE NOT is_void GROUP BY request_id),
    legacy_balances AS (SELECT COALESCE(r.purchase_order_id,r.expense_id) source,SUM(COALESCE(p.amount,0)) paid,
        SUM(CASE WHEN r.status NOT IN('returned','withdrawn','cancelled') THEN GREATEST(0,r.amount-COALESCE(p.amount,0)) ELSE 0 END) reserved
        FROM payment_requests r LEFT JOIN legacy_paid p ON p.request_id=r.id WHERE NOT EXISTS(SELECT 1 FROM payment_request_lines l WHERE l.request_id=r.id)
        AND COALESCE(r.purchase_order_id,r.expense_id) IN(SELECT id FROM source_ids) GROUP BY COALESCE(r.purchase_order_id,r.expense_id)),
    advances AS (SELECT COALESCE(purchase_order_id,expense_id) source,SUM(amount) amount FROM employee_advances WHERE COALESCE(purchase_order_id,expense_id) IN(SELECT id FROM source_ids) GROUP BY COALESCE(purchase_order_id,expense_id)),
    adjustments AS (SELECT purchase_order_id,SUM(amount) amount,SUM(amount) FILTER(WHERE kind='return_deduction') returns FROM payable_adjustments WHERE purchase_order_id IN(SELECT id FROM scope_orders) GROUP BY purchase_order_id),
    refunds AS (SELECT purchase_order_id,SUM(amount) amount FROM supplier_refunds WHERE purchase_order_id IN(SELECT id FROM scope_orders) GROUP BY purchase_order_id),
    originals AS (SELECT COALESCE(a.purchase_order_id,a.expense_id) source,SUM(a.amount) amount FROM invoice_allocations a JOIN input_invoices i ON i.id=a.invoice_id
        WHERE i.status NOT IN('void','rejected') AND i.currency='CNY' AND i.face_status='valid'
        AND EXISTS(SELECT 1 FROM attachment_links f WHERE f.object_type='invoice' AND f.object_id=i.id)
        AND COALESCE(a.purchase_order_id,a.expense_id) IN(SELECT id FROM source_ids) GROUP BY COALESCE(a.purchase_order_id,a.expense_id)),
    posted AS (SELECT order_line_id,SUM(qualified_quantity) quantity FROM warehouse_feedbacks WHERE is_current AND kind='purchase_receipt' GROUP BY order_line_id),
    direct AS (SELECT a.order_line_id,a.order_id,LEAST(l.quantity,SUM(a.quantity)) quantity,l.quantity line_quantity,l.line_amount FROM purchase_allocations a JOIN task_products p ON p.id=a.task_product_id
        JOIN purchase_order_lines l ON l.id=a.order_line_id WHERE a.allocation_kind='task' AND p.execution_mode='direct_purchase' AND a.order_id IN(SELECT id FROM scope_orders)
        GROUP BY a.order_line_id,a.order_id,l.id),
    direct_amounts AS (SELECT d.order_id,SUM(d.quantity*d.line_amount/d.line_quantity) nominal,SUM(LEAST(d.quantity,GREATEST(0,COALESCE(p.quantity,0))*d.quantity/d.line_quantity)*d.line_amount/d.line_quantity) received FROM direct d LEFT JOIN posted p ON p.order_line_id=d.order_line_id GROUP BY d.order_id),
    order_base AS MATERIALIZED (SELECT o.*,COALESCE(c.total_amount,n.amount,0) total,
        COALESCE(b.paid,0)+COALESCE(lb.paid,0)+COALESCE(a.amount,0) paid,COALESCE(b.reserved,0)+COALESCE(lb.reserved,0) reserved,
        COALESCE(ad.amount,0) adjusted,COALESCE(ad.returns,0) returned,COALESCE(r.amount,0) refunded,COALESCE(i.amount,0) original,
        COALESCE(p.prepay_percent,0) prepay_percent,p.prepay_amount,COALESCE(p.retention_percent,0) retention_percent,p.retention_release_date,p.maturity_basis,p.contract_due_date,
        o._effective_settlement_text terms,COALESCE(c.header_snapshot->'header','{}'::jsonb) contract_header,
        CASE WHEN COALESCE(o.header->>'qualifiedAmount',o.header->>'receivedAmount') ~ '^[0-9]+([.][0-9]+)?$'
        THEN COALESCE(o.header->>'qualifiedAmount',o.header->>'receivedAmount')::numeric
        WHEN o.header->>'arrivalStatus' IN('qualified','合格入库','stored') THEN COALESCE(c.total_amount,n.amount,0) ELSE 0 END legacy,
        COALESCE(n.raw_amount,0) nominal,COALESCE(d.nominal,0) direct_nominal,COALESCE(d.received,0) direct_received
        FROM scope_orders o LEFT JOIN purchase_contract_versions c ON c.id=COALESCE(o.ordered_contract_id,o.generated_contract_id)
        LEFT JOIN nominal n ON n.order_id=o.id LEFT JOIN balances b ON b.source=o.id LEFT JOIN legacy_balances lb ON lb.source=o.id
        LEFT JOIN advances a ON a.source=o.id LEFT JOIN adjustments ad ON ad.purchase_order_id=o.id LEFT JOIN refunds r ON r.purchase_order_id=o.id
        LEFT JOIN originals i ON i.source=o.id LEFT JOIN settlement_policies p ON p.purchase_order_id=o.id LEFT JOIN direct_amounts d ON d.order_id=o.id),
    order_net AS (SELECT b.*,GREATEST(0,total-adjusted) net,GREATEST(0,total-returned) after_returns,
        CASE WHEN purpose='task' AND direct_nominal>0 AND nominal>0 THEN direct_received+legacy*(nominal-direct_nominal)/nominal ELSE legacy END accepted_raw FROM order_base b),
    order_caps AS (SELECT b.*,CASE WHEN retention_release_date IS NULL OR retention_release_date>%s THEN ROUND(net*retention_percent/100,6) ELSE 0 END retention,
        LEAST(net,COALESCE(prepay_amount,ROUND(net*prepay_percent/100,6))) prepay,
        CASE WHEN after_returns>0 THEN LEAST(net,ROUND(LEAST(after_returns,accepted_raw)*net/after_returns,6)) ELSE 0 END accepted FROM order_net b),
    order_matured AS (SELECT b.*,LEAST(GREATEST(0,net-retention),CASE WHEN maturity_basis IN('contract','monthly') THEN CASE WHEN contract_due_date<=%s THEN net ELSE prepay END ELSE GREATEST(accepted,prepay) END) matured FROM order_caps b),
    combined AS MATERIALIZED (
      SELECT o.id,o.ledger_id,o.number,o.row_version,o.created_at,o._ledger_name ledger_name,'goods' kind,o.status,o._supplier party,o._supplier issuer,
        COALESCE(NULLIF(o.contract_header->>'supplierBank',''),o._bank->>'bankName','') bank_name,COALESCE(NULLIF(o.contract_header->>'supplierAccount',''),o._bank->>'bankAccount','') bank_account,o.buyer_user_id owner,CASE WHEN o.kind='outsource' THEN '委外合同' ELSE '采购合同' END origin,o.terms,o._settlement_source terms_source,
        net amount,paid,reserved,GREATEST(0,matured-paid-reserved) available,GREATEST(0,net-paid-reserved) _business,GREATEST(0,paid-net-refunded) refund,GREATEST(0,net-original) _missing FROM order_matured o
      UNION ALL
      SELECT e.id,e.ledger_id,e.number,e.row_version,e.created_at,e._ledger_name,'expense',e.status,e.payee_name,e.issuer_name,e.bank_name,e.bank_account,e.owner_user_id,e.category,'','none',e.amount,
        COALESCE(b.paid,0)+COALESCE(lb.paid,0)+COALESCE(a.amount,0),COALESCE(b.reserved,0)+COALESCE(lb.reserved,0),
        GREATEST(0,e.amount-COALESCE(b.paid,0)-COALESCE(lb.paid,0)-COALESCE(a.amount,0)-COALESCE(b.reserved,0)-COALESCE(lb.reserved,0)),
        GREATEST(0,e.amount-COALESCE(b.paid,0)-COALESCE(lb.paid,0)-COALESCE(a.amount,0)-COALESCE(b.reserved,0)-COALESCE(lb.reserved,0)),0,GREATEST(0,e.amount-COALESCE(i.amount,0))
        FROM scope_expenses e LEFT JOIN balances b ON b.source=e.id LEFT JOIN legacy_balances lb ON lb.source=e.id LEFT JOIN advances a ON a.source=e.id LEFT JOIN originals i ON i.source=e.id),
    source_rows AS MATERIALIZED (SELECT id::text _vid,created_at _vcreated,party _vparty,amount _vamount,paid _vpaid,reserved _vreserved,available _vavailable,_business _vbusiness,refund _vrefund,
        jsonb_build_object('id',id::text,'ledgerId',ledger_id::text,'ledgerName',ledger_name,'number',number,'version',row_version::text,'sourceType',kind,'status',status,
        'supplierName',party,'payeeName',party,'issuerName',issuer,'bankName',bank_name,'bankAccount',bank_account,'buyerUserId',owner,'origin',origin,'terms',terms,'effectiveSettlementText',terms,'settlementSource',terms_source,
        'amount',ROUND(amount,6)::text,'netTotal',ROUND(amount,6)::text,'paid',ROUND(paid,6)::text,'reserved',ROUND(reserved,6)::text,'available',ROUND(available,6)::text,'businessBalance',ROUND(_business,6)::text,'refund',ROUND(refund,6)::text,
        'missingInvoice',ROUND(_missing,6)::text,'invoiceStatus',CASE WHEN _missing>0 THEN '待补原件' ELSE '原件完整' END) _vdata FROM combined WHERE '''+condition+header_sql+''')'''
    return sql,(*orders_args,*expenses_args,today,today,*header_args)
