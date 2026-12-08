"""Verify remaining intentions without rebinding their historical disposition.

Remote reads happen before the making transaction. GETs compare local snapshots
only; a successful local check is never a substitute for a fresh making check.
"""
from collections import Counter
from decimal import Decimal, InvalidOperation

from django.db import connection
from django.db.models import F, OuterRef, Q, Subquery
from django.utils import timezone

from ..access.permissions import require_task_writer
from ..audit.services import log
from ..bom.calculation_services import _read_active_tree, _source_type, _target
from ..bom.demand_basis import demand_chain
from ..bom.models import BomRun
from ..bom.product_archive_client import ProductArchiveClient
from ..material_sync.queries import resolve_materials
from ..shared.errors import DomainError, require
from ..shared.services import check_version, signature
from .prepurchase_models import PrePurchase

LABELS = {'materialId': '物料身份', 'materialCode': '物料编码', 'materialSpec': '型号',
    'unit': '单位', 'supplyType': '供货类型', 'nodeType': '节点类型',
    'sourceNodeId': '节点身份', 'levelPath': '层级', 'quantity': '单层用量',
    'extendedQuantity': '累计用量', 'productQuantity': '产品数量', 'effectiveDemand': '有效需求'}


def _quantity(value):
    try:
        number = Decimal(str(value))
        if number.is_finite() and number > 0:
            return str(number.normalize())
    except (InvalidOperation, ValueError, TypeError):
        pass
    return None


class SourceTree:
    def __init__(self, source):
        self.source = source
        if 'rows' in source:
            self.rows = source['rows']
        else:
            _, self.rows = _read_active_tree(source.get('treeRows', []))
        paths = source.get('_paths', {})
        self.rows = [{**row, 'levelPath': paths.get(row['sourceNodeId'], row['levelPath'])} for row in self.rows]
        self.by_path = {row['levelPath']: row for row in self.rows}
        self.duplicates = {key for key, count in Counter(row['sourceNodeId'] for row in self.rows).items() if count > 1}

    def chain(self, path):
        result = []
        while path:
            row = self.by_path.get(path)
            if not row or row['sourceNodeId'] in self.duplicates:
                return None
            value = {key: str(row.get(key) or '') for key in LABELS if key in row}
            value['supplyType'] = _source_type(row.get('supplyType'))
            for key in ('quantity', 'extendedQuantity'):
                value[key] = _quantity(row.get(key))
                if value[key] is None:
                    return None
            result.append(value)
            path = path.rpartition('.')[0]
        return result or None


def _scope(row):
    return str(row.task_product_id), row.split_key


def _guard(row):
    return (str(row.row_version), str(row.task.row_version), str(row.task_product.row_version),
        str(row.item.row_version), str(row.disposition_id), row.source_signature,
        row.disposition.bom_run_line_id)


def _latest_runs(rows):
    latest = BomRun.objects.filter(task_product_id=OuterRef('task_product_id'),
        split_key=OuterRef('split_key')).order_by('-run_no')
    scopes = {_scope(row) for row in rows}
    condition = Q(pk__in=[])
    for product_id, split_key in scopes:
        condition |= Q(task_product_id=product_id, split_key=split_key)
    return BomRun.objects.filter(condition, pk=Subquery(latest.values('pk')[:1]))


def source_rows(ids):
    return list(PrePurchase.objects.filter(pk__in=ids).select_related(
        'ledger', 'task__ledger', 'task_product__item', 'item', 'disposition__bom_run_line__run'
    ).defer('disposition__bom_run_line__run__bom_source_snapshot').order_by('pk'))


def fresh_sources(ctx, data):
    """Authorize before issuing bounded, batched product archive requests."""
    rows = source_rows([value['prePurchaseId'] for value in data['items']])
    require(len(rows) == len(data['items']), '预采购记录不存在或重复选择', status=404)
    from ..access.reserve_scope import balances
    require(balances(ctx, PrePurchase.objects.filter(pk__in=[row.pk for row in rows])).count() == len(rows),
            '预采购不存在或无权访问', code='NOT_FOUND', status=404)
    versions = {value['prePurchaseId']: value['expectedVersion'] for value in data['items']}
    targets, guards, scopes, authorized = {}, {}, {}, set()
    from .material_policy import require_balance_operator
    for row in rows:
        if row.task_id not in authorized:
            require_task_writer(ctx, row.task)
            authorized.add(row.task_id)
        require(str(row.ledger_id) == str(data['ledgerId']), '一次制单仅允许同一公司账套', code='CROSS_LEDGER')
        require(row.ledger.enabled, '账套已停用', code='LEDGER_DISABLED', status=409)
        require_balance_operator(ctx, row, buyer=data['buyerUserId'])
        check_version(row, versions[row.pk])
        require(row.status == 'active' and row.task.status not in ('cancelled', 'returned'), '来源预采购或任务已取消', status=409)
        guards[str(row.pk)] = _guard(row)
        if _scope(row) not in targets:
            item, quantity = _target(row.task_product, {'splitKey': row.split_key})
            archive_id = row.task_product.source_product_id if not row.split_key else None
            target = ('id', str(archive_id)) if archive_id else ('code', item.code)
            require(target[1], '任务产品缺少有效来源身份', code='PRODUCT_IDENTITY_REQUIRED', status=409)
            targets[_scope(row)] = target
            scopes[_scope(row)] = {'productQuantity': str(quantity), 'targetCode': item.code}
    guards['__runs'] = {str(run.pk): (str(run.row_version), run.source_signature) for run in _latest_runs(rows).only('pk', 'row_version', 'source_signature')}
    entries = {}
    client = ProductArchiveClient()
    for kind in ('id', 'code'):
        keys = sorted({key for mode, key in targets.values() if mode == kind})
        for start in range(0, len(keys), 100):
            response = client.get_boms(**{
                'product_ids' if kind == 'id' else 'kingdee_codes': keys[start:start + 100]}, fresh_only=True)
            require(not response.stale and response.cache_status == 'fresh', '产品档案来源未能实时核验，请稍后重试', code='STALE_PRODUCT_ARCHIVE_CACHE', status=409)
            for entry in response.payload.get('items', []):
                product, bom = entry.get('product') or {}, entry.get('bom')
                key = str(product.get('id') or '') if kind == 'id' else str(product.get('kingdeeCode') or '').strip()
                if key not in keys[start:start + 100]:
                    continue
                require((kind, key) not in entries, '产品档案返回重复来源，无法自动核验', code='BOM_SOURCE_CHANGED', status=409)
                entries[kind, key] = {'productArchiveId': product.get('id'),
                    'kingdeeCode': str(product.get('kingdeeCode') or '').strip(),
                    'revision': str((bom or {}).get('revision') or ''),
                    'treeRows': (bom or {}).get('treeRows', []), 'cacheStatus': 'fresh'}
    sources = {}
    for scope, target in targets.items():
        require(target in entries, '产品档案中不存在匹配的产品，无法核验来源', code='PRODUCT_ARCHIVE_PRODUCT_NOT_FOUND', status=409)
        sources[scope] = {**entries[target], **scopes[scope]}
    return sources, guards


class VerificationBatch:
    def __init__(self, rows, sources, *, live=True, known_runs=None):
        self.rows, self.sources = list(rows), sources
        self.live = live
        ids = {row.disposition.bom_run_line.run_id for row in self.rows}
        self.runs = {run.pk: run for run in (known_runs or []) if run.pk in ids}
        self.runs.update({run.pk: run for run in BomRun.objects.filter(
            pk__in=ids - self.runs.keys()).prefetch_related('lines')})
        self.old_trees, self.new_trees, self.lines, self.demands = {}, {}, {}, {}
        material_rows = {}
        for row in self.rows:
            run = self.runs[row.disposition.bom_run_line.run_id]
            run.task_product = row.task_product
            if run.pk not in self.old_trees:
                lines = list(run.lines.all())
                for line in lines:
                    line.run = run
                self.lines[run.pk] = {line.pk: line for line in lines}
                self.old_trees[run.pk] = SourceTree({**run.bom_source_snapshot,
                    '_paths': {line.source_node_id: line.source_level_path for line in lines}})
            scope = _scope(row)
            if scope not in self.new_trees:
                self.new_trees[scope] = SourceTree(sources.get(scope, {}))
            tree = self.new_trees[scope]
            chain = tree.chain(row.source_path) or []
            for value in chain:
                raw = tree.by_path[value['levelPath']]
                material_rows[scope, value['levelPath']] = raw
        keys = list(material_rows)
        resolved = resolve_materials(list(material_rows.values()), lock=connection.in_atomic_block)[0] if live else []
        self.materials = dict(zip(keys, resolved))

    def _effective(self, run):
        if run.pk not in self.demands:
            from ..bom.material_requirements import planned_quantities
            from ..bom.supply_rules import outsourcing_state
            state, _ = outsourcing_state(run)
            limits = planned_quantities(run, lines=list(self.lines[run.pk].values()), state=state)
            self.demands[run.pk] = limits, state
        return self.demands[run.pk]

    def check(self, row):
        from ..bom.disposition_services import disposition_source
        from ..bom.supply_rules import arranged_quantity
        run = self.runs[row.disposition.bom_run_line.run_id]
        source = self.sources.get(_scope(row), {})
        before = self.old_trees[run.pk].chain(row.source_path)
        after = self.new_trees[_scope(row)].chain(row.source_path)
        differences = []
        def difference(field, old, new, path=row.source_path):
            differences.append({'field': field, 'label': LABELS.get(field, field),
                'path': path, 'before': old, 'after': new})
        if not before or not after:
            difference('来源节点', '存在且可唯一定位' if before else '原始依据不完整', '存在且可唯一定位' if after else '已删除、重复或数据不完整')
        else:
            for index in range(max(len(before), len(after))):
                old = before[index] if index < len(before) else {}
                new = after[index] if index < len(after) else {}
                for field in sorted(old.keys() | new.keys()):
                    if old.get(field) != new.get(field):
                        difference(field, old.get(field), new.get(field), old.get('levelPath') or new.get('levelPath'))
        if (_quantity(source.get('productQuantity')) != _quantity(run.product_quantity)):
            difference('productQuantity', str(run.product_quantity), source.get('productQuantity'))
        if (str(source.get('productArchiveId') or '') != str(run.source_product_archive_id or '')
                or source.get('kingdeeCode') != run.source_product_code):
            difference('产品身份', run.source_product_code, source.get('kingdeeCode'))
        line = self.lines[run.pk].get(row.disposition.bom_run_line_id)
        chain = demand_chain(line, self.lines[run.pk]) if line else None
        if chain is None:
            difference('原始层级', '完整', '无法核验')
        effective_demand = None
        if self.live and chain is not None and not differences:
            for item_id, code, unit, model, path, _, _ in chain:
                item = self.materials.get((_scope(row), path))
                if not item or (item.pk, item.code, item.unit, item.model) != (item_id, code, unit, model):
                    difference('物料档案', f'{code} / {unit} / {model}', '停用、待同步或身份已变化', path)
            if not differences:
                limits, states = self._effective(run)
                effective_demand = str(limits[line.pk])
                baseline = row.bom_verification.get('registeredEffectiveDemand')
                if baseline is not None and Decimal(baseline) != limits[line.pk]:
                    difference('effectiveDemand', baseline, effective_demand)
                current = states.get(disposition_source(line), {})
                arranged = arranged_quantity({key: value for key, value in current.get('actions', {}).items()
                    if key not in {'hold', 'exception'}}, current, demand=limits[line.pk])
                if arranged > limits[line.pk]:
                    difference('effectiveDemand', str(arranged), str(limits[line.pk]))
        basis = {'scope': [str(row.ledger_id), str(row.task_id), *_scope(row)], 'chain': after,
            'productQuantity': _quantity(source.get('productQuantity')), 'effectiveDemand': effective_demand}
        return {'prePurchaseId': str(row.pk), 'status': 'review' if differences else 'verified',
            'originalRevision': run.source_bom_revision, 'currentRevision': source.get('revision', ''),
            'basisSignature': signature(basis), 'basis': basis, 'differences': differences}


def verify(rows, sources, guards=None, *, live=True, known_runs=None):
    rows = list(rows)
    if guards is not None:
        require(all(guards.get(str(row.pk)) == _guard(row) for row in rows),
            '核验期间任务、物料或余额已变化，请重新预览，草稿已保留', code='MAKING_PREVIEW_CHANGED', status=409)
        require(guards.get('__runs') == {str(run.pk): (str(run.row_version), run.source_signature)
            for run in _latest_runs(rows).only('pk', 'row_version', 'source_signature')},
            '核验期间拆料快照已变化，请重新预览，草稿已保留', code='MAKING_PREVIEW_CHANGED', status=409)
    batch = VerificationBatch(rows, sources, live=live, known_runs=known_runs)
    return {str(row.pk): batch.check(row) for row in rows}


def require_verified(checks):
    changed = [value for value in checks.values() if value['status'] != 'verified']
    if changed:
        raise DomainError('来源待核对：物料或需求已变化，请查看差异后取消受影响的未制单余额，再回备料核对',
            code='BOM_SOURCE_CHANGED', status=409, detail={'items': changed})


def persist(ctx, row, check):
    old = row.bom_verification
    if 'registeredEffectiveDemand' in old:
        check = {**check, 'registeredEffectiveDemand': old['registeredEffectiveDemand']}
    # Repeated calculations do not rewrite metadata/audit merely to advance time.
    if old and {key: value for key, value in old.items() if key != 'checkedAt'} == check:
        return
    row.bom_verification = {**check, 'checkedAt': timezone.now().isoformat()}
    row.save(update_fields=['bom_verification'])
    log(ctx, row, 'pre_purchase_bom_verify', {'before': old, 'after': row.bom_verification})


def reconcile_calculation(ctx, run, source):
    rows = source_rows(PrePurchase.objects.filter(task_product_id=run.task_product_id,
        split_key=run.split_key, status='active').filter(
        task_quantity__gt=F('ordered_task_quantity')-F('extra_quantity')+F('ordered_extra_quantity')).values_list('pk', flat=True))
    if not rows:
        return
    checks = verify(rows, {_scope(rows[0]): source})
    for row in rows:
        persist(ctx, row, checks[str(row.pk)])


def prepare_status(rows):
    """Local snapshot comparison for one page; no network or business writes."""
    rows = list(rows)
    if not rows:
        return
    runs = _latest_runs(rows).prefetch_related('lines')
    latest = {}
    for run in runs:
        latest.setdefault((str(run.task_product_id), run.split_key), run)
    sources = {}
    quantities = {}
    for row in rows:
        run = latest.get(_scope(row))
        if run:
            scope = _scope(row)
            if scope not in quantities:
                targets = list(row.task_product.assembly_targets.all())
                target = next((value for value in targets if value.split_key == row.split_key), None)
                quantities[scope] = (target.required_quantity if target else None) if row.split_key else (
                    None if any(value.split_key for value in targets) else row.task_product.quantity)
            quantity = quantities[scope]
            sources[_scope(row)] = {**run.bom_source_snapshot, 'productQuantity': str(quantity),
                '_paths': {line.source_node_id: line.source_level_path for line in run.lines.all()}}
    # Old snapshots use productArchiveId/kingdeeCode; never rewrite their storage.
    checks = verify(rows, sources, live=False, known_runs=latest.values())
    for row in rows:
        check = checks[str(row.pk)]
        if check['status'] == 'verified' and row.bom_verification.get('status') != 'verified':
            check['status'] = 'pending'
        row.source_check = check
