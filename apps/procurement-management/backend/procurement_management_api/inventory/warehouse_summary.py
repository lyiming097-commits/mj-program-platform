"""Read-only inventory display API. Remote refresh is an explicit async command."""
import csv
import io
from uuid import UUID
from django.db import connection, transaction
from django.http import StreamingHttpResponse
from rest_framework.response import Response
from rest_framework.views import APIView
from ..access.queries import context
from ..audit.services import log
from ..shared.errors import require
from .stock_query import read_stock, options, predicates, query, hydrate, metadata
from .stock_models import WarehouseStockState, WarehouseStockSnapshot
from .stock_refresh import request_refresh
from .stock_retention import readable


def summary():
    result = read_stock({}, legacy=True)
    result.pop('results', None)
    return result


class WarehouseSummaryView(APIView):
    def get(self, request):
        context(request).require_business()
        result = read_stock(request.query_params, legacy=not ('page' in request.query_params or 'pageSize' in request.query_params))
        if 'page' not in request.query_params and 'pageSize' not in request.query_params:
            result.pop('results', None)
        return Response(result)


class WarehouseStockDetailView(APIView):
    def get(self, request, material_id):
        context(request).require_business()
        params = request.query_params.dict()
        # A detail deep link is independent of company/list filters.
        params.update(materialId=material_id, companyId='all', filters='{}', search='', metric='', page=1)
        result = read_stock(params)
        require(result['snapshotId'], '库存尚在准备，请稍后重试', code='STOCK_PREPARING', status=503)
        require(result['results'], '物料不在当前库存快照中', code='NOT_FOUND', status=404)
        return Response({**{key:result[key] for key in ['snapshotId','asOf','refresh','companies']}, 'ok':True,
                         'item':result['results'][0], 'source':result['items'][0]})


class WarehouseStockRefreshView(APIView):
    def post(self, request):
        ctx = context(request)
        ctx.require_business()
        with transaction.atomic():
            job = request_refresh(ctx=ctx)
            log(ctx, job, 'warehouse_stock_refresh_requested', {'jobId':str(job.pk)})
        return Response({'ok':True,'refresh':{'id':str(job.pk),'status':job.status,'error':job.error}}, status=202)


EXPORT_COLUMNS = [('code','物料编码'),('name','物料名称'),('model','规格型号'),('unit','基本单位'),
                  ('category','类别'),('status','状态'),('qualified','合格在库'),('occupied','仓储锁定'),
                  ('planned','采购计划占用'),('available','可分配库存'),('safety','安全库存'),
                  ('gap','周期缺口（全公司）'),('suggested','建议备库（全公司）'),
                  ('inTransit','采购在途'),('productionIncoming','生产待入库')]


def export_stock(params):
    # The generator owns the read transaction throughout export; page requests
    # cannot accidentally change its snapshot or live procurement calculations.
    values = options(params)
    where = predicates(params, values)
    with transaction.atomic():
        with connection.cursor() as c:
            c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            c.execute('SET LOCAL jit=off')
        state = WarehouseStockState.objects.select_related('snapshot').filter(pk=1).first()
        meta = metadata(state)
        require(meta['snapshotId'], '库存尚在准备，请稍后导出', code='STOCK_PREPARING', status=503)
        if params.get('snapshotId'):
            requested=WarehouseStockSnapshot.objects.filter(pk=UUID(str(params['snapshotId']))).first()
            require(readable(requested),'库存快照已过期，请刷新后导出',code='STOCK_SNAPSHOT_EXPIRED',status=409)
            state.snapshot=requested;meta=metadata(state)
        values['snapshot'] = str(state.snapshot.content_owner_id or state.snapshot.pk)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(['库存公司范围','快照编号','库存更新时间']+[label for _,label in EXPORT_COLUMNS])
        after = ''
        first = True
        while True:
            values.update(after=after, after_material=values.get('last_material',''), limit=1000)
            with connection.cursor() as c:
                calculated = query(c, 'SELECT * FROM result WHERE '+where+" AND (code,material_id)>(%(after)s,%(after_material)s) ORDER BY code,material_id LIMIT %(limit)s", values)
            if not calculated:
                if first:
                    yield '\ufeff'+buffer.getvalue()
                break
            _, rows = hydrate(calculated,ledger=values['ledger'],as_of=meta['asOf'])
            company = next((co['name'] for co in meta['companies'] if co['id']==values['company']), '全部公司')
            if not first:
                buffer.seek(0); buffer.truncate(0)
            for row in rows:
                cells = [row.get('warehouseExact',{}).get(key,row.get(key,'')) for key,_ in EXPORT_COLUMNS]
                # Spreadsheet formulas in external names/codes must remain text.
                cells = ["'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v for v in cells]
                writer.writerow([company,meta['snapshotId'],meta['asOf']]+cells)
            yield ('\ufeff' if first else '')+buffer.getvalue()
            first = False
            after, values['last_material'] = calculated[-1]['code'], calculated[-1]['material_id']


class WarehouseStockExportView(APIView):
    def get(self, request):
        context(request).require_business()
        options(request.query_params)
        if request.query_params.get('snapshotId'):
            try:
                UUID(str(request.query_params['snapshotId']))
            except ValueError:
                require(False,'快照编号无效')
        predicates(request.query_params,{})
        # Start the repeatable-read transaction and first data block before
        # committing HTTP headers. Django closes this owner on disconnect too.
        stream = PrefetchedExport(export_stock(request.query_params))
        response = StreamingHttpResponse(stream,content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="warehouse-inventory.csv"'
        return response


class PrefetchedExport:
    def __init__(self, source):
        self.source = source
        try:
            self.first = next(source)
        except BaseException:
            source.close()
            raise
    def __iter__(self):
        return self
    def __next__(self):
        if self.first is not None:
            result, self.first = self.first, None
            return result
        return next(self.source)
    def close(self):
        self.source.close()


class WarehouseCompaniesView(APIView):
    def get(self, request):
        context(request).require_business()
        state = WarehouseStockState.objects.select_related('snapshot').filter(pk=1).first()
        return Response({'ok':True, **metadata(state)})
