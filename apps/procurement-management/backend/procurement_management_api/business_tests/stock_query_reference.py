"""Frozen two-collection implementation for PostgreSQL field-parity tests."""
import math
from uuid import UUID
from django.db import connection, transaction
from ..shared.errors import require
from ..inventory.stock_models import WarehouseStockState, WarehouseStockSnapshot
from ..inventory.stock_query import options, predicates, metadata, query, hydrate
def read_stock(params, *, legacy=False):
    values = options(params)
    where = predicates(params, values)
    try:
        size, page = int(params.get('pageSize',20)), max(1,int(params.get('page',1)))
    except (ValueError, TypeError):
        require(False, '分页参数无效')
    require(size in (20,50,100), '每页数量仅支持20、50、100')
    outer = connection.in_atomic_block
    with transaction.atomic():
        if not outer and connection.vendor == 'postgresql':
            with connection.cursor() as c:
                c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                c.execute('SET LOCAL jit=off')
        state = WarehouseStockState.objects.select_related('snapshot').filter(pk=1).first()
        result = metadata(state)
        result['latestSnapshotId'] = result['snapshotId']
        if params.get('snapshotId'):
            try:
                snapshot_id=UUID(str(params['snapshotId']))
            except ValueError:
                require(False,'快照编号无效')
            requested=WarehouseStockSnapshot.objects.filter(pk=snapshot_id).first()
            require(requested,'库存快照已过期，请刷新列表',code='STOCK_SNAPSHOT_EXPIRED',status=409)
            state.snapshot=requested
            result.update(metadata(state))
        if not result['snapshotId']:
            return {**result, 'items':[], 'results':[], 'page':1, 'pageSize':size, 'total':0, 'totalPages':1,
                    'statistics':{'total':0,'low':0,'gap':0,'high':0,'running':0}, 'filterCandidates':{'category':[], 'status':[]}}
        values['snapshot'] = result['snapshotId']
        with connection.cursor() as c:
            stats = query(c, f"""SELECT count(*) total, count(*) FILTER(WHERE {where}) matching, count(*) FILTER(WHERE low) low,
                count(*) FILTER(WHERE cycle>0 AND gap>0) gap, count(*) FILTER(WHERE high) high, count(*) FILTER(WHERE running) running,
                array_agg(DISTINCT category) categories,array_agg(DISTINCT status) statuses FROM result""", values)[0]
            total = stats['matching']
            pages = max(1,math.ceil(total/size)); page = min(page,pages)
            limit = '' if legacy else ' LIMIT %(limit)s OFFSET %(offset)s'
            values.update(limit=size,offset=(page-1)*size)
            calculated = query(c, 'SELECT * FROM result WHERE '+where+' ORDER BY code,material_id'+limit, values)
        items, rows = hydrate(calculated, ledger=values['ledger'], as_of=result['asOf'])
        return {**result,'items':items,'results':rows,'page':page,'pageSize':size,'total':total,'totalPages':pages,
                'statistics':{k:stats[k] for k in ['total','low','gap','high','running']},
                'filterCandidates':{'category':sorted(stats['categories'] or []),'status':sorted(stats['statuses'] or [])}}
