import csv
import io
from django.db import connection, transaction
from django.db.models import F, Q, Sum
from django.http import StreamingHttpResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from ..access.queries import context
from ..access.reserve_scope import balances, made_orders
from ..shared.views import validated, item_response, page_response
from ..shared.serializers import record
from ..shared.errors import require
from ..shared.read_scopes import related_filters
from .prepurchase_models import PrePurchase
from .prepurchase_serializers import MakingInput, BalanceInput, CancelMadeInput, TransferInput
from . import prepurchase_services as services
from .prepurchase_filters import apply as apply_filters
from .prepurchase_bom import prepare_status


def document_kind(params):
    kind = params.get('kind', 'purchase')
    require(kind in ('purchase', 'outsource'), '无效的制单类型')
    return kind


def query(ctx, params):
    ctx.require_business()
    rows = PrePurchase.objects.filter(kind=document_kind(params)).select_related('ledger', 'task__ledger',
        'task_product__item', 'item', 'disposition__bom_run_line__run').defer(
        'disposition__bom_run_line__run__bom_source_snapshot').prefetch_related('task_product__assembly_targets').annotate(
        registered_quantity=F('task_quantity')+F('extra_quantity'),
        ordered_quantity=F('ordered_task_quantity')+F('ordered_extra_quantity'),
        remaining_quantity=F('task_quantity')+F('extra_quantity')-F('ordered_task_quantity')-F('ordered_extra_quantity'))
    rows = balances(ctx, rows).filter(**related_filters(params, {'ledgerId': 'ledger_id', 'taskId': 'task_id', 'productId': 'task_product_id'}))
    if params.get('history') != 'all':
        rows = rows.filter(status='active', remaining_quantity__gt=0)
    if params.get('purchaserUserId'):
        rows = rows.filter(purchaser_user_id=ctx.user_id if params['purchaserUserId'] == 'me' else params['purchaserUserId'])
    if params.get('handlerUserId'):
        rows = rows.filter(handler_user_id=params['handlerUserId'])
    if params.get('q'):
        term = params['q'][:200]
        rows = rows.filter(Q(task__number__icontains=term) | Q(task_product__item_name__icontains=term)
            | Q(item_snapshot__item_code__icontains=term) | Q(item_snapshot__item_name__icontains=term) | Q(item_snapshot__model__icontains=term))
    for param, lookup in [('requiredFrom', 'required_date__gte'), ('requiredTo', 'required_date__lte')]:
        if params.get(param):
            from rest_framework import serializers
            rows = rows.filter(**{lookup: serializers.DateField().run_validation(params[param])})
    return apply_filters(rows, params).order_by('required_date', 'created_at', 'id')


def detail(row, ctx=None):
    from .material_policy import capabilities, policy
    return {**record(row), 'sourceCheck': getattr(row, 'source_check', None), **({'capabilities': capabilities(ctx, row), 'allowedPurchaserUserIds': policy()[0].get(str(row.item_id), []), 'assignmentSource': row.purchasing_assignment_snapshot.get('source', 'registrant')} if ctx else {}), 'ledgerName': row.ledger.name, 'orderNumber': row.task.number,
        'productName': row.task_product.item_name, 'registeredQuantity': str(row.task_quantity+row.extra_quantity),
        'orderedQuantity': str(row.ordered_task_quantity+row.ordered_extra_quantity), 'remainingQuantity': str(services.remaining(row))}


class PrePurchases(APIView):
    def get(self, request, pk=None):
        ctx = context(request)
        rows = query(ctx, {**request.query_params.dict(), **({'history': 'all'} if pk else {})})
        if pk:
            row = rows.filter(pk=pk).first()
            require(row, '预采购不存在', status=404)
            prepare_status([row])
            return item_response(detail(row, ctx))
        return page_response(request, rows, lambda row: detail(row, ctx), prepare=prepare_status)

    def post(self, request, pk):
        return item_response(services.adjust(context(request), pk, validated(BalanceInput, request)))


class TransferBalance(APIView):
    def post(self, request, pk):
        return item_response(services.transfer(context(request), pk, validated(TransferInput, request)))


class MakingPreview(APIView):
    def post(self, request):
        return item_response(services.preview(context(request), validated(MakingInput, request)))


class MakePurchase(APIView):
    def post(self, request):
        return item_response(services.make(context(request), validated(MakingInput, request)))


class CancelMadePurchase(APIView):
    def get(self, request, pk):
        return item_response(services.release_options(context(request), pk))

    def post(self, request, pk):
        return item_response(services.cancel_order(context(request), pk, validated(CancelMadeInput, request)))


def made_query(ctx, params):
    ctx.require_business()
    from .models import PurchaseOrder, PurchaseAllocation
    rows = PurchaseOrder.objects.filter(document_origin='pre_purchase', kind=document_kind(params)).select_related('ledger', 'supplier_profile__supplier').annotate(
        total_quantity=Sum('lines__quantity'), total_amount=Sum('lines__line_amount'))
    rows = made_orders(ctx, rows).filter(**related_filters(params, {'ledgerId': 'ledger_id'}))
    if params.get('taskId'):
        sources = PurchaseAllocation.objects.filter(**related_filters(params, {'taskId': 'task_id'}))
        rows = rows.filter(pk__in=sources.values('order_id'))
    if params.get('q'):
        term = params['q'][:200]
        rows = rows.filter(Q(number__icontains=term) | Q(contract_number__icontains=term)
            | Q(supplier_profile__supplier__name__icontains=term))
    return apply_filters(rows, params, made=True).order_by('-created_at', '-id')


def made_detail(row):
    return {**record(row), 'ledgerName': row.ledger.name,
        'supplierName': row.supplier_profile.supplier.name if row.supplier_profile_id else '',
        'totalQuantity': str(row.total_quantity), 'totalAmount': str(row.total_amount)}


class MadePurchases(APIView):
    def get(self, request):
        return page_response(request, made_query(context(request), request.query_params), made_detail)


class MadePurchaseExport(APIView):
    def get(self, request):
        ctx = context(request)
        ctx.require_business()
        params = request.query_params.dict()
        rows = made_query(ctx, params)
        def stream():
            with transaction.atomic():
                if connection.vendor == 'postgresql':
                    with connection.cursor() as cursor:
                        cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                yield '\ufeff'
                buffer = io.StringIO()
                writer = csv.writer(buffer)
                outsourcing = document_kind(params) == 'outsource'
                writer.writerow(['公司账套', '委外单号' if outsourcing else '采购单号', '合同号', '加工商' if outsourcing else '供应商', '加工数量' if outsourcing else '采购数量', '金额', '状态'])
                yield buffer.getvalue()
                for row in rows.iterator(chunk_size=500):
                    buffer.seek(0)
                    buffer.truncate(0)
                    values = [row.ledger.name, row.number, row.contract_number, row.supplier_profile.supplier.name,
                        row.total_quantity, row.total_amount, row.status]
                    writer.writerow(["'"+str(value) if str(value).startswith(('=', '+', '-', '@', '\t', '\r')) else value for value in values])
                    yield buffer.getvalue()
        response = StreamingHttpResponse(stream(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="outsource-orders.csv"' if document_kind(params) == 'outsource' else 'attachment; filename="purchase-orders.csv"'
        return response


class PrePurchaseExport(APIView):
    def get(self, request):
        ctx = context(request)
        ctx.require_business()
        params = request.query_params.dict()
        rows = query(ctx, params)
        owners = {str(person.get('userId') or person.get('id')): person.get('rawName') or person.get('name') for person in ctx.employees}
        def stream():
            with transaction.atomic():
                if connection.vendor == 'postgresql':
                    with connection.cursor() as cursor:
                        cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                yield '\ufeff'
                buffer = io.StringIO()
                writer = csv.writer(buffer)
                writer.writerow(['公司账套', '来源订单', '产品', '物料编码', '物料名称', '规格', '单位', '需求日期', '登记数量', '已制单数量', '剩余数量', '登记人', '采购负责人', '来源路径'])
                yield buffer.getvalue()
                for row in rows.iterator(chunk_size=500):
                    snap = row.item_snapshot
                    values = [row.ledger.name, row.task.number, row.task_product.item_name, snap['item_code'], snap['item_name'], snap['model'], snap['unit'], row.required_date,
                        row.task_quantity+row.extra_quantity, row.ordered_task_quantity+row.ordered_extra_quantity, services.remaining(row), owners.get(row.handler_user_id) or row.handler_user_id, owners.get(row.purchaser_user_id) or row.purchaser_user_id, row.source_path]
                    buffer.seek(0)
                    buffer.truncate(0)
                    writer.writerow(["'"+str(value) if str(value).startswith(('=', '+', '-', '@', '\t', '\r')) else value for value in values])
                    yield buffer.getvalue()
        response = StreamingHttpResponse(stream(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="pre-purchases.csv"'
        return response
