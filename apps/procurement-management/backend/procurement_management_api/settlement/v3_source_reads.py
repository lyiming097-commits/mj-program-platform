from ..shared.money import text as money_text
"""One SQL union for goods/expense sources and missing-original invoices.

Both arms filter locally; the outer query aggregates and slices in PostgreSQL.
No materialisation or warehouse calls are used to produce a page.
"""
import json
from decimal import Decimal
from django.db import connection, transaction, models
from django.db.models import F, Value as V, Sum, Q, OuterRef, Exists
from django.db.models.functions import JSONObject, Cast, Coalesce, Greatest
from django.contrib.postgres.aggregates import StringAgg
from django.utils import timezone
from rest_framework.response import Response
from ..shared.errors import require
from ..shared.serializers import wire
from ..attachments.models import AttachmentLink
from . import v3_reads as reads
from .models import InvoiceAllocation


TEXT = models.CharField()

def text(field):return Cast(F(field),TEXT)

def query(ctx,params,missing=False):
    ctx.require_settlement()
    order_params={key:value for key,value in params.items() if key not in ('payee','issuer','category','headerFilters')}
    order=reads.filtered(ctx,'purchases',order_params)
    if params.get('payee'):order=order.filter(supplier_profile__supplier__name=params['payee'])
    if params.get('issuer'):order=order.filter(supplier_profile__supplier__name=params['issuer'])
    expense_params={key:value for key,value in params.items() if key not in ('dateType','headerFilters')}
    if params.get('dateType') in ('created_at','registered_date'):expense_params['dateType']=params['dateType']
    expense=reads.filtered(ctx,'expenses',expense_params).filter(status='registered')
    original=InvoiceAllocation.objects.filter(invoice__currency='CNY',invoice__face_status='valid').exclude(invoice__status__in=['void','rejected']).annotate(
        has_original=Exists(AttachmentLink.objects.filter(object_type='invoice',object_id=OuterRef('invoice_id')))).filter(has_original=True)
    order=order.annotate(_original_amount=reads.total(original.filter(purchase_order_id=OuterRef('pk')),'amount','purchase_order_id'))
    expense=expense.annotate(_original_amount=reads.total(original.filter(expense_id=OuterRef('pk')),'amount','expense_id'))
    order=order.annotate(_source_missing=Greatest(reads.ZERO,F('_net')-F('_original_amount')))
    expense=expense.annotate(_source_missing=Greatest(reads.ZERO,F('amount')-F('_original_amount')))
    if missing:
        order=order.filter(_source_missing__gt=0);expense=expense.filter(_source_missing__gt=0)
    elif params.get('showAll')!='1':
        order=order.filter(_business_balance__gt=0);expense=expense.filter(_available__gt=0)
    source_type=params.get('sourceType')
    if source_type=='goods':expense=expense.none()
    if source_type=='expense':order=order.none()
    arms=[]
    for kind,qs,amount,party,issuer in [('goods',order,'_net','supplier_profile__supplier__name','supplier_profile__supplier__name'),('expense',expense,'amount','payee_name','issuer_name')]:
        business='_business_balance' if kind=='goods' else '_available'
        from django.db.models import Case, When
        from .v3_filters import apply
        qs=qs.annotate(_source_origin=Case(When(kind='outsource',then=V('委外合同')),default=V('采购合同')) if kind=='goods' else F('category'),
            _source_terms=F('_effective_settlement_text') if kind=='goods' else V(''), _source_kind=V(kind),
            _source_refund=F('_refund') if kind=='goods' else reads.ZERO,
            _source_invoice_status=Case(When(_source_missing__gt=0,then=V('待补原件')),default=V('原件完整')))
        qs=apply(qs,params,{'number':'number','ledgerName':'ledger__name','origin':'_source_origin','supplierName':party,'issuerName':issuer,
            'buyerUserId':'buyer_user_id' if kind=='goods' else 'owner_user_id','netTotal':amount,'amount':amount,'reserved':'_reserved',
            'businessBalance':business,'available':'_available','paid':'_paid','refund':'_source_refund','missingInvoice':'_source_missing',
            'terms':'_source_terms','sourceType':'_source_kind','status':'status','invoiceStatus':'_source_invoice_status'})
        fields={
            'id':text('id'),'ledgerId':text('ledger_id'),'ledgerName':F('ledger__name'),'sourceType':V(kind),
            'number':F('number'),'version':text('row_version'),'status':F('status'),'supplierName':F(party),
            'payeeName':F(party),'issuerName':F(issuer),'netTotal':text(amount),'amount':text(amount),
            'available':text('_available'),'businessBalance':text(business),'paid':text('_paid'),'reserved':text('_reserved'),
            'missingInvoice':text('_source_missing'),'bankName':Coalesce(F('supplier_profile__settlement_snapshot__bankName'),V('',output_field=models.JSONField())) if kind=='goods' else F('bank_name'),
            'bankAccount':Coalesce(F('supplier_profile__settlement_snapshot__bankAccount'),V('',output_field=models.JSONField())) if kind=='goods' else F('bank_account'),
            'origin':F('_source_origin'),'terms':F('_source_terms'),
            'effectiveSettlementText':F('_source_terms'),'settlementSource':F('_settlement_source') if kind=='goods' else V('none'),
            'buyerUserId':F('buyer_user_id') if kind=='goods' else F('owner_user_id'),
            'refund':text('_refund') if kind=='goods' else V('0.000000'),
            'invoiceStatus':V('待补原件') if missing else V('按详情核对'),
        }
        qs=qs.annotate(_vdata=JSONObject(**fields),_vamount=F(amount),_vpaid=F('_paid'),_vreserved=F('_reserved'),
            _vavailable=F('_available'),_vbusiness=F(business),_vrefund=F('_refund') if kind=='goods' else reads.ZERO,
            _vcreated=F('created_at'),_vid=text('id'),_vparty=F(party))
        arms.append(qs.order_by().values('_vdata','_vamount','_vpaid','_vreserved','_vavailable','_vbusiness','_vrefund','_vcreated','_vid','_vparty'))
    return arms[0].union(arms[1],all=True)


def statement(ctx,params,missing=False):
    if connection.vendor=='postgresql':
        from .v3_source_sql import statement as pg_statement
        prefix,args=pg_statement(ctx,params,missing)
        return prefix+' SELECT * FROM source_rows',args
    return query(ctx,params,missing).query.sql_with_params()


def row_data(value):return json.loads(value) if isinstance(value,str) else value


def iterate(ctx,params,missing=False):
    sql,args=statement(ctx,params,missing)
    with connection.cursor() as cursor:
        cursor.execute('SELECT _vdata FROM ('+sql+') source_rows ORDER BY _vcreated DESC,_vid',args)
        while True:
            rows=cursor.fetchmany(500)
            if not rows:break
            for row in rows:yield row_data(row[0])


def page(ctx,params,missing=False):
    try:number=int(params.get('page',1));size=int(params.get('pageSize',20))
    except (TypeError,ValueError):require(False,'分页参数无效')
    require(number>=1 and size in (20,50,100),'分页数量须为 20、50 或 100')
    if connection.vendor=='postgresql':
        from .v3_source_sql import statement as pg_statement
        prefix,args=pg_statement(ctx,params,missing)
        sql=prefix+''' SELECT
          (SELECT jsonb_build_object('count',COUNT(*),'amount',COALESCE(SUM(_vamount),0)::text,'paid',COALESCE(SUM(_vpaid),0)::text,
            'reserved',COALESCE(SUM(_vreserved),0)::text,'available',COALESCE(SUM(_vavailable),0)::text,'businessBalance',COALESCE(SUM(_vbusiness),0)::text,'refund',COALESCE(SUM(_vrefund),0)::text) FROM source_rows),
          (SELECT COALESCE(jsonb_agg(_vdata),'[]'::jsonb) FROM (SELECT _vdata FROM source_rows ORDER BY _vcreated DESC,_vid LIMIT %s OFFSET %s) current_page),
          (SELECT COALESCE(jsonb_agg(_vparty),'[]'::jsonb) FROM (SELECT DISTINCT _vparty FROM source_rows WHERE _vparty IS NOT NULL ORDER BY _vparty LIMIT 500) parties)'''
        with connection.cursor() as cursor:
            cursor.execute(sql,(*args,size,(number-1)*size));stats,rows,parties=(row_data(x) for x in cursor.fetchone())
        count=stats['count']
        stats.update(reads.payment_metrics(ctx, params))
        return Response({'ok':True,'flowVersion':3,'items':rows,'total':count,'totalPages':max(1,(count+size-1)//size),'page':number,'pageSize':size,
            'summary':stats,'candidates':{'payee':parties},'statisticsAt':timezone.now().isoformat()})
    sql,args=statement(ctx,params,missing)
    own_transaction=not connection.in_atomic_block
    with transaction.atomic():
        if own_transaction and connection.vendor=='postgresql':
            with connection.cursor() as cursor:cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        with connection.cursor() as cursor:
            cursor.execute('SELECT COUNT(*),SUM(_vamount),SUM(_vpaid),SUM(_vreserved),SUM(_vavailable),SUM(_vbusiness),SUM(_vrefund) FROM ('+sql+') source_rows',args)
            values=cursor.fetchone();total=values[0]
            cursor.execute('SELECT _vdata FROM ('+sql+') source_rows ORDER BY _vcreated DESC,_vid LIMIT %s OFFSET %s',(*args,size,(number-1)*size))
            rows=[row_data(x[0]) for x in cursor.fetchall()]
            cursor.execute('SELECT DISTINCT _vparty FROM ('+sql+') source_rows ORDER BY _vparty LIMIT 500',args)
            parties=[x[0] for x in cursor.fetchall() if x[0]]
    summary={'count':total,**{key:money_text(value) for key,value in zip(('amount','paid','reserved','available','businessBalance','refund'),values[1:])}}
    summary.update(reads.payment_metrics(ctx, params))
    return Response({'ok':True,'flowVersion':3,'items':rows,'total':total,'totalPages':max(1,(total+size-1)//size),'page':number,'pageSize':size,
        'summary':summary,'candidates':{'payee':parties},'statisticsAt':timezone.now().isoformat()})
