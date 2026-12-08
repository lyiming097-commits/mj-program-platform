"""Set based projections. Only selected rows' JSON payloads enter Python."""
import json
import math
from decimal import Decimal, InvalidOperation
from uuid import UUID
from django.db import connection, transaction
from ..catalogs.models import Ledger
from ..shared.errors import require
from .stock_retention import readable
from .stock_models import WarehouseStockState, WarehouseStockRefresh, WarehouseStockRow, WarehouseStockPosition, WarehouseStockSnapshot

# Keep plans live (and global), even though warehouse quantities are immutable.
BASE = """
WITH plans AS (
 SELECT warehouse_fact_id, sum(quantity) quantity FROM (
  SELECT warehouse_fact_id, quantity FROM inventory_reservations WHERE status='planned' AND warehouse_reservation_id IS NULL
  UNION ALL
  SELECT warehouse_fact_id, quantity FROM inventory_transfer_requests WHERE status='planned' AND warehouse_reservation_id IS NULL
 ) x GROUP BY warehouse_fact_id
), unresolved AS (
 SELECT s.item_id FROM inventory_reservations p JOIN inventory_snapshots s ON s.id=p.inventory_snapshot_id WHERE p.status='planned' AND p.warehouse_fact_id IS NULL
 UNION
 SELECT s.item_id FROM inventory_transfer_requests p JOIN inventory_snapshots s ON s.id=p.source_snapshot_id WHERE p.status='planned' AND p.warehouse_fact_id IS NULL
), bindings AS (
 SELECT external_id,count(DISTINCT target_id) n,min(target_id::text) target
 FROM warehouse_object_bindings WHERE kind='material' GROUP BY external_id
), receipt AS (
 SELECT DISTINCT ON(order_line_id) order_line_id, qualified_quantity FROM warehouse_feedbacks
 WHERE is_current AND order_line_id IS NOT NULL ORDER BY order_line_id, created_at, id
), running_stock AS (
 SELECT DISTINCT l.item_id FROM purchase_order_lines l
 JOIN purchase_orders o ON o.id=l.order_id LEFT JOIN receipt f ON f.order_line_id=l.id
 WHERE (%(ledger)s::uuid IS NULL OR o.ledger_id=%(ledger)s::uuid) AND o.status='ordered'
 AND l.quantity>coalesce(f.qualified_quantity,0)
 AND (l.extra_stock_quantity>0 OR o.purpose='stock' OR EXISTS (
   SELECT 1 FROM purchase_allocations a JOIN task_sources s ON s.task_id=a.task_id
   JOIN demand_documents d ON d.id=s.document_id JOIN procurement_tasks t ON t.id=s.task_id
   WHERE a.order_line_id=l.id AND d.kind='stock' AND t.status<>'cancelled'))
 UNION
 SELECT l.item_id FROM production_lines l JOIN production_orders o ON o.id=l.order_id
 JOIN procurement_tasks t ON t.id=o.task_id JOIN material_dispositions m ON m.id=o.disposition_id
 WHERE (%(ledger)s::uuid IS NULL OR o.ledger_id=%(ledger)s::uuid)
 AND o.status NOT IN ('draft','cancelled','completed') AND t.status<>'cancelled'
 AND l.quantity>l.qualified_quantity AND (m.extra_stock_quantity>0 OR EXISTS (
   SELECT 1 FROM task_sources s JOIN demand_documents d ON d.id=s.document_id
   WHERE s.task_id=t.id AND d.kind='stock'))
), incoming AS (
 SELECT l.item_id, sum(greatest(0,l.quantity-coalesce(f.qualified_quantity,0))) quantity
 FROM purchase_order_lines l JOIN purchase_orders o ON o.id=l.order_id LEFT JOIN receipt f ON f.order_line_id=l.id
 WHERE o.ledger_id=%(ledger)s::uuid AND o.status='ordered' GROUP BY l.item_id
), production AS (
 SELECT l.item_id, sum(greatest(0,l.quantity-l.qualified_quantity)) quantity
 FROM production_lines l JOIN production_orders o ON o.id=l.order_id
 WHERE o.ledger_id=%(ledger)s::uuid AND o.status NOT IN ('draft','cancelled','completed') GROUP BY l.item_id
), positions AS (
 SELECT p.row_id, sum(coalesce(n.quantity,0)) planned,
 sum(greatest(0,p.allocatable-coalesce(n.quantity,0))) free,
 sum(p.qualified) FILTER(WHERE p.company_id=%(company)s) cq,
 sum(p.occupied) FILTER(WHERE p.company_id=%(company)s) co,
 sum(p.pending) FILTER(WHERE p.company_id=%(company)s) cp,
 sum(coalesce(n.quantity,0)) FILTER(WHERE p.company_id=%(company)s) cl,
 sum(greatest(0,p.allocatable-coalesce(n.quantity,0))) FILTER(WHERE p.company_id=%(company)s) cf,
 bool_or(p.company_id=%(company)s) has_company
 FROM warehouse_stock_positions p JOIN warehouse_stock_rows r ON r.id=p.row_id
 LEFT JOIN plans n ON n.warehouse_fact_id=p.fact_id WHERE r.snapshot_id=%(snapshot)s::uuid GROUP BY p.row_id
), base AS (
 SELECT r.id, r.material_id, r.code, r.name, r.model, r.unit, r.status material_status, r.safety,
 CASE WHEN i.enabled THEN i.id ELSE NULL END item_id,
 CASE i.kind WHEN 'finished' THEN '成品' WHEN 'semi_finished' THEN '半成品' ELSE '物料' END category,
 CASE WHEN i.id IS NOT NULL AND (binding.n>1 OR binding.target<>i.id::text)
 THEN '历史物料映射与编码、单位匹配冲突，请核对'
 WHEN u.item_id IS NOT NULL THEN '存在无法确认归属的历史库存计划，请先核对' ELSE '' END blocked,
 r.qualified gq, r.occupied go, r.pending gp, coalesce(p.planned,0) gl, coalesce(p.free,0) gf,
 CASE WHEN %(company)s='' THEN r.qualified ELSE coalesce(p.cq,0) END qualified,
 CASE WHEN %(company)s='' THEN r.occupied ELSE coalesce(p.co,0) END occupied,
 CASE WHEN %(company)s='' THEN r.pending ELSE coalesce(p.cp,0) END pending,
 CASE WHEN %(company)s='' THEN coalesce(p.planned,0) ELSE coalesce(p.cl,0) END planned,
 CASE WHEN %(company)s='' THEN coalesce(p.free,0) ELSE coalesce(p.cf,0) END raw_free,
 pol.id policy_id, pol.row_version policy_version, pol.target_quantity target, coalesce(pol.replenishment_days,0) cycle,
 coalesce(pol.daily_consumption,0) daily, coalesce(pol.default_supply,i.default_supply,'buy') supply,
 running.item_id IS NOT NULL running,
 CASE WHEN pol.id IS NOT NULL THEN coalesce(inc.quantity,0) ELSE 0 END in_transit,
 CASE WHEN pol.id IS NOT NULL THEN coalesce(prod.quantity,0) ELSE 0 END production_incoming
 FROM warehouse_stock_rows r LEFT JOIN items i ON i.code=r.code AND i.unit=r.unit
 LEFT JOIN bindings binding ON binding.external_id=r.material_id
 LEFT JOIN unresolved u ON u.item_id=i.id LEFT JOIN positions p ON p.row_id=r.id
 LEFT JOIN inventory_policies pol ON pol.item_id=i.id AND i.enabled AND pol.ledger_id=%(ledger)s::uuid
 LEFT JOIN incoming inc ON inc.item_id=i.id LEFT JOIN production prod ON prod.item_id=i.id
 LEFT JOIN running_stock running ON running.item_id=i.id
 WHERE r.snapshot_id=%(snapshot)s::uuid AND (%(company)s='' OR p.has_company)
), amounts AS (
 SELECT *, CASE WHEN blocked='' THEN raw_free ELSE 0 END available,
 CASE WHEN blocked='' THEN gf ELSE 0 END global_free,
 greatest(safety,coalesce(target,safety)) effective_target FROM base
), projections AS (
 SELECT *, global_free+in_transit+production_incoming-cycle*daily projected FROM amounts
), flags AS (
 SELECT *, greatest(0,safety-projected) gap, greatest(0,effective_target-projected) suggested,
 global_free<safety low, (policy_id IS NOT NULL AND safety>projected) risk,
 (policy_id IS NOT NULL AND effective_target>0 AND global_free>effective_target) high FROM projections
), result AS (
 SELECT *, CASE WHEN blocked<>'' THEN '历史计划待核对' WHEN item_id IS NULL THEN '采购物料未匹配'
 WHEN material_status<>'启用' THEN '仓储物料已停用' WHEN low THEN '低于安全线' WHEN risk THEN '周期内有缺口'
 WHEN high THEN '库存偏高' ELSE '库存正常' END status FROM flags
)
"""


def options(params):
    ledger = params.get('ledgerId')
    if not ledger or ledger == 'all':
        ledger = None
    else:
        try:
            ledger = str(UUID(str(ledger)))
        except ValueError:
            require(False, '账套标识无效')
        require(Ledger.objects.filter(pk=ledger, enabled=True).exists(), '账套不存在或已停用', status=404)
    return {'ledger': ledger, 'company': '' if params.get('companyId', 'all') == 'all' else str(params.get('companyId') or '')}


def predicates(params, values):
    clauses = []
    search = str(params.get('search') or params.get('q') or '').strip()
    if search:
        values['search'] = '%' + search.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        clauses.append("(code ILIKE %(search)s OR name ILIKE %(search)s OR model ILIKE %(search)s)")
    filters = params.get('filters') or '{}'
    if isinstance(filters, str):
        try:
            filters = json.loads(filters)
        except ValueError:
            require(False, '筛选参数无效')
    require(isinstance(filters, dict), '筛选参数无效')
    # Match the same global/ledger display used by the list and CSV.
    ledger_scoped = bool(params.get('ledgerId') and params.get('ledgerId') != 'all')
    # A fixed allowlist is the only source of SQL identifiers.
    fields = {'code':"concat_ws(' ',code,name,model)", 'name':'name', 'model':'model', 'category':'category', 'status':'status',
              'qualified':'qualified', 'occupied':'occupied', 'available':'available', 'gap':'gap',
              'inTransit':'in_transit', 'productionIncoming':'production_incoming', 'suggested':'suggested',
              'planned':'planned', 'parameters':"(safety::text || ' / ' || " + ("coalesce(target::text,'待设置')" if ledger_scoped else "'—'") + ")",
              'cycleUse':"(cycle::text || ' 天 ' || CASE WHEN daily>0 THEN '日均 ' || daily::text ELSE '日均耗用未设置' END)" if ledger_scoped else "'—'"}
    for key, val in filters.items():
        if not val or key not in fields:
            continue
        column, bind = fields[key], 'f_' + key
        if isinstance(val, dict):
            for side, operator in [('min','>='), ('max','<=')]:
                if val.get(side) not in ('', None):
                    require(key in ['qualified','occupied','available','gap','inTransit','productionIncoming','suggested','planned'], '筛选范围无效')
                    try:
                        number = Decimal(str(val[side]))
                        require(number.is_finite(), '筛选数值无效')
                    except (InvalidOperation, ValueError):
                        require(False, '筛选数值无效')
                    values[bind+side] = number
                    clauses.append(f'{column} {operator} %({bind+side})s')
        elif isinstance(val, list) or key in ['category','status']:
            require(not isinstance(val, list) or len(val) <= 100, '筛选数量过多')
            values[bind] = [str(x) for x in val] if isinstance(val, list) else [str(val)]
            clauses.append(f'{column} = ANY(%({bind})s)')
        else:
            values[bind] = '%' + str(val).replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
            clauses.append(f'{column} ILIKE %({bind})s')
    metric = params.get('metric')
    if metric in ('low', 'high', 'gap', 'running'):
        clauses.append({'low':'low','high':'high','gap':'(cycle>0 AND gap>0)','running':'running'}[metric])
    if params.get('materialId'):
        values['material_id'] = str(params['materialId']).removeprefix('warehouse:')
        clauses.append('material_id=%(material_id)s')
    if params.get('itemIds'):
        ids = str(params['itemIds']).split(',')
        require(len(ids) <= 200, '单次最多查询200个物料')
        try:
            values['item_ids'] = [str(UUID(x)) for x in ids]
        except ValueError:
            require(False, '物料标识无效')
        clauses.append('item_id=ANY(%(item_ids)s::uuid[])')
    return ' AND '.join(clauses) or 'TRUE'


def query(cursor, sql, values):
    cursor.execute(BASE + sql, values)
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def refresh_status():
    job = WarehouseStockRefresh.objects.order_by('-created_at').first()
    return {'id': str(job.pk), 'status': job.status, 'requestedAt': job.created_at.isoformat(),
            'error': job.error, 'snapshotId': str(job.snapshot_id) if job.snapshot_id else None} if job else {'status': 'idle'}


def metadata(state):
    snap = state.snapshot if state and state.snapshot_id else None
    return {'ok': True, 'scope': 'all-companies', 'scopeSignature': snap.scope_signature if snap else '',
            'contentSignature': snap.content_signature if snap else '', 'snapshotId': str(snap.pk) if snap else None,
            'asOf': snap.as_of.isoformat() if snap else None, 'companies': snap.companies if snap else [],
            'refresh': refresh_status(), 'preparing': snap is None}


def hydrate(calculated, *, ledger, as_of):
    ids = [r['id'] for r in calculated]
    raw = {r.pk: r.payload for r in WarehouseStockRow.objects.filter(pk__in=ids).only('id', 'payload')}
    positions = {}
    # Plans are read once in SQL, instead of once per position/material.
    with connection.cursor() as c:
        c.execute("""WITH plans AS (SELECT warehouse_fact_id, sum(quantity) quantity FROM (
          SELECT warehouse_fact_id,quantity FROM inventory_reservations WHERE status='planned' AND warehouse_reservation_id IS NULL
          UNION ALL SELECT warehouse_fact_id,quantity FROM inventory_transfer_requests WHERE status='planned' AND warehouse_reservation_id IS NULL
        ) x GROUP BY warehouse_fact_id)
        SELECT p.row_id,p.fact_id,p.payload,coalesce(n.quantity,0),p.allocatable
        FROM warehouse_stock_positions p LEFT JOIN plans n ON n.warehouse_fact_id=p.fact_id WHERE p.row_id=ANY(%s::uuid[])
        ORDER BY p.company_id,p.id""", [ids])
        for row_id, fact_id, payload, planned, allocatable in c.fetchall():
            payload = json.loads(payload) if isinstance(payload, str) else payload
            positions.setdefault(row_id, []).append({**payload, 'id': str(fact_id), 'plannedQuantity': exact(planned),
                                                     'freeQuantity': exact(max(Decimal(0), allocatable-planned))})
    items, results = [], []
    for r in calculated:
        ps = positions.get(r['id'], [])
        if r['blocked']:
            ps = [{**p, 'freeQuantity':'0.000000'} for p in ps]
        item_id = str(r['item_id']) if r['item_id'] else None
        item = {**raw[r['id']], 'itemId': item_id, 'planningBlockedReason': r['blocked'], 'positions': ps,
                'plannedQuantity':exact(r['gl']), 'freeQuantity':exact(r['global_free'])}
        items.append(item)
        wx = {key:exact(r[source]) for key, source in [('qualified','qualified'),('onHand','qualified'),('occupied','occupied'),('pending','pending'),('planned','planned'),('available','available'),('safety','safety')]}
        global_wx = {**wx, 'qualified':exact(r['gq']), 'onHand':exact(r['gq']), 'occupied':exact(r['go']), 'pending':exact(r['gp']), 'planned':exact(r['gl']), 'available':exact(r['global_free'])}
        results.append({'id':'warehouse:'+r['material_id'], 'materialId': r['material_id'], 'itemId':item_id,
            'accountId':ledger or 'all', 'globalStock':True, 'code':r['code'], 'name':r['name'], 'model':r['model'],
            'unit':r['unit'], 'category':r['category'], 'status':r['status'], 'planningBlockedReason':r['blocked'],
            **{k:float(v) for k,v in wx.items()}, 'stock':{}, 'target':float(r['target']) if r['target'] is not None and ledger else None,
            'effectiveTarget':float(r['effective_target']) if ledger else None, 'hasTarget':r['target'] is not None,
            'cycle':r['cycle'] if ledger else None, 'daily':float(r['daily']) if ledger else None, 'supply':r['supply'],
            'inTransit':float(r['in_transit']) if ledger else None, 'productionIncoming':float(r['production_incoming']) if ledger else None,
            'incoming':float(r['in_transit']+r['production_incoming']) if ledger else None,
            'projected':float(r['projected']) if ledger else None, 'gap':float(r['gap']) if ledger else None,
            'suggested':float(r['suggested']) if ledger else None, 'parameters':f"{exact(r['safety'])} / {exact(r['target']) if r['target'] is not None else '待设置'}" if ledger else f"{exact(r['safety'])} / —",
            'cycleUse':f"{r['cycle']} 天 " + (f"日均 {r['daily']}" if r['daily'] > 0 else '日均耗用未设置') if ledger else '—', 'low':r['low'], 'risk':r['risk'], 'high':r['high'], 'daysLeft':None,
            'warehouseExact':wx, 'globalWarehouseExact':global_wx, 'warehouseAsOf':as_of,
            'positions':ps, 'server':{'id':str(r['policy_id']), 'itemId':item_id, 'version':r['policy_version']} if r['policy_id'] else None})
    return items, results


def exact(value):
    return format(Decimal(value), '.6f')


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
            require(readable(requested),'库存快照已过期，请刷新列表',code='STOCK_SNAPSHOT_EXPIRED',status=409)
            state.snapshot=requested
            result.update(metadata(state))
        if not result['snapshotId']:
            return {**result, 'items':[], 'results':[], 'page':1, 'pageSize':size, 'total':0, 'totalPages':1,
                    'statistics':{'total':0,'low':0,'gap':0,'high':0,'running':0}, 'filterCandidates':{'category':[], 'status':[]}}
        values['snapshot'] = str(state.snapshot.content_owner_id or state.snapshot.pk)
        with connection.cursor() as c:
            # result is referenced by both aggregates and page, so PostgreSQL
            # materializes the expensive collection once for this statement.
            values.update(limit=size,offset=(page-1)*size)
            limit = '' if legacy else ' LIMIT %(limit)s OFFSET (LEAST(%(offset)s / %(limit)s, GREATEST(0,(stats.matching-1) / %(limit)s)) * %(limit)s)'
            combined = query(c, f""", stats AS (
                SELECT count(*) total, count(*) FILTER(WHERE {where}) matching, count(*) FILTER(WHERE low) low,
                count(*) FILTER(WHERE cycle>0 AND gap>0) gap, count(*) FILTER(WHERE high) high, count(*) FILTER(WHERE running) running,
                array_agg(DISTINCT category) categories,array_agg(DISTINCT status) statuses FROM result
            ) SELECT stats.*, page.rows FROM stats CROSS JOIN LATERAL (
                SELECT COALESCE(json_agg(selected),'[]'::json)::text rows FROM (
                    SELECT * FROM result WHERE {where} ORDER BY code,material_id {limit}
                ) selected
            ) page""", values)[0]
            stats = combined
            total = stats['matching']; pages = max(1,math.ceil(total/size)); page = min(page,pages)
            # Parse decimal SQL fields exactly before existing page hydration.
            calculated = json.loads(combined['rows'],parse_float=Decimal)
            for row in calculated:
                row['id'] = UUID(row['id'])
        items, rows = hydrate(calculated, ledger=values['ledger'], as_of=result['asOf'])
        return {**result,'items':items,'results':rows,'page':page,'pageSize':size,'total':total,'totalPages':pages,
                'statistics':{k:stats[k] for k in ['total','low','gap','high','running']},
                'filterCandidates':{'category':sorted(stats['categories'] or []),'status':sorted(stats['statuses'] or [])}}
