"""Durable page staging and lease ownership. Promote only after every feed was read."""
from datetime import timedelta
from uuid import uuid4

from django.db import transaction, IntegrityError, DataError
from django.core.exceptions import ValidationError
from django.utils import timezone
from ..catalogs.models import Ledger
from ..shared.errors import DomainError, require
from ..shared.services import signature
from .client import WarehouseClient
from .handlers import ACTOR, apply_message
from .models import ACTIVE, WarehouseSyncRun, WarehouseSyncPage, WarehouseSyncBinding
from .associations import materials_from_bindings
from .unbound import UnboundMaterialCheck

RESOURCES = ('bindings', 'inventory', 'receipts', 'issues', 'returns')
LEASE = timedelta(seconds=120)


@transaction.atomic
def request_sync(ledger_id, *, ctx=None, trigger='scheduled'):
    ledger = Ledger.objects.select_for_update(no_key=True).filter(pk=ledger_id, enabled=True).first()
    require(ledger is not None, '请选择具体有效账套')
    existing = WarehouseSyncRun.objects.filter(ledger=ledger, status__in=ACTIVE).first()
    run = existing or WarehouseSyncRun.objects.create(ledger=ledger, trigger=trigger,
        requested_by_user_id=ctx.user_id if ctx else '', actor_user_id=ctx.actor_user_id if ctx else '',
        is_proxy=ctx.is_proxy if ctx else False, created_by_user_id=ACTOR)
    if ctx:
        from ..audit.models import BusinessAction
        BusinessAction.objects.create(ledger_id=ledger.pk, object_type='warehouse_sync', object_id=run.pk,
            action='request_sync', effective_user_id=ctx.user_id, actor_user_id=ctx.actor_user_id,
            is_proxy=ctx.is_proxy, detail={'reused': bool(existing)}, created_by_user_id=ACTOR)
    return run


@transaction.atomic
def retry_sync(run_id):
    original = WarehouseSyncRun.objects.filter(pk=run_id).values('ledger_id').first()
    require(original is not None, '同步任务不存在', status=404)
    Ledger.objects.select_for_update(no_key=True).get(pk=original['ledger_id'])
    run = WarehouseSyncRun.objects.select_for_update().get(pk=run_id)
    require(run.status == 'failed', '仅支持重试失败任务')
    require(not WarehouseSyncRun.objects.filter(ledger_id=run.ledger_id, status__in=ACTIVE).exists(), '该账套已有同步任务')
    if run.pages_purge_started_at is not None or run.pages_purged_at is not None:
        return WarehouseSyncRun.objects.create(ledger_id=run.ledger_id, trigger='retry',
            requested_by_user_id=run.requested_by_user_id, actor_user_id=run.actor_user_id,
            is_proxy=run.is_proxy, created_by_user_id=ACTOR)
    run.status, run.attempts, run.finished_at = 'queued', 0, None
    run.lease_token, run.lease_until, run.next_attempt_at = '', None, None
    run.save()
    return run


@transaction.atomic
def claim(run_id):
    run = WarehouseSyncRun.objects.select_for_update().get(pk=run_id)
    now = timezone.now()
    if run.status not in ACTIVE or run.status == 'running' and run.lease_until and run.lease_until > now or run.next_attempt_at and run.next_attempt_at > now:
        return None
    run.status, run.lease_token, run.lease_until = 'running', uuid4().hex, now+LEASE
    run.started_at = run.started_at or now
    run.next_attempt_at = None
    run.attempts += 1
    run.save()
    return run


def locked_run(run):
    row = WarehouseSyncRun.objects.select_for_update().get(pk=run.pk)
    require(row.status == 'running' and row.lease_token == run.lease_token and row.lease_until > timezone.now(),
            '同步租约已失效', code='SYNC_LEASE_LOST', status=409)
    return row


@transaction.atomic
def stage(run, resource, page):
    row = locked_run(run)
    require(len(page['items']) <= 500, '仓储分页超过上限', status=502)
    scope = page['scopeSignature']
    require(not row.scopes or scope in row.scopes.values(), '读取期间绑定范围变化，请重新同步', code='BINDING_CHANGED', status=409)
    keys = [item.get('key') for item in page['items'] if isinstance(item, dict)]
    require(len(keys) == len(page['items']) and all(isinstance(x, str) for x in keys) and len(keys) == len(set(keys)), '仓储分页存在无效或重复身份')
    previous_keys = {item['key'] for previous in row.pages.filter(resource=resource) for item in previous.items}
    require(not previous_keys.intersection(keys), '仓储分页存在重复记录')
    require(not page.get('nextCursor') or page['nextCursor'] != row.cursor, '仓储分页游标未前进')
    WarehouseSyncPage.objects.create(run=row, resource=resource, page_key=signature(row.cursor), items=page['items'])
    row.scopes = {**row.scopes, resource: scope}
    row.cursor = page.get('nextCursor') or ''
    if not row.cursor:
        row.resource_index += 1
    row.lease_until = timezone.now()+LEASE
    row.save()
    run.resource_index, run.cursor, run.scopes = row.resource_index, row.cursor, row.scopes


def rows_for(run, resource):
    return [item for page in run.pages.filter(resource=resource).order_by('id') for item in page.items]


@transaction.atomic
def promote(run):
    # All push/pull writes use this ledger lock; metadata changes are committed together.
    Ledger.objects.select_for_update(no_key=True).get(pk=run.ledger_id)
    row = locked_run(run)
    require(row.resource_index == len(RESOURCES), '仓储分页尚未读取完整')
    bindings = rows_for(row, 'bindings')
    connections = [x['payload'] for x in bindings if x.get('payload', {}).get('type') == 'connection']
    require(len(connections) == 1, '仓储未返回唯一有效公司绑定', status=409)
    connection = connections[0]
    require(str(connection['ledgerId']) == str(row.ledger_id) and str(connection['companyId']).isdigit(), '仓储公司绑定无效')
    company_id = str(connection['companyId'])
    warehouses = {str(x) for x in connection['warehouseIds']}
    require(bool(warehouses), '仓储允许范围为空', status=409)
    current = WarehouseSyncBinding.objects.filter(ledger_id=row.ledger_id).first()
    require(not current or current.company_id == company_id, '账套原公司绑定不可自动覆盖', code='BINDING_CONFLICT', status=409)
    materials = materials_from_bindings(row.ledger_id, company_id, bindings)
    referenced_materials = {str(entry.get('payload', {}).get('materialId')) for entry in bindings
                            if entry.get('payload', {}).get('type') == 'source'}
    unbound_check = UnboundMaterialCheck(row.ledger_id, company_id, materials, warehouses, referenced_materials)
    success, unchanged, skipped, errors, unbound = 0, 0, 0, [], []
    # Do not convert missing facts into zero. Warehouse sends explicit zero snapshots.
    for resource in RESOURCES:
        for message in rows_for(row, resource):
            if resource == 'bindings' and message.get('kind') not in ('ack', 'production_ack'):
                continue
            try:
                if unbound_check.check(message):
                    skipped += 1
                    continue
                with transaction.atomic():
                    result = apply_message(row.ledger_id, company_id, message, materials, warehouses)
                if result == 'applied':
                    success += 1
                else:
                    unchanged += 1
            except (DomainError, ValueError, KeyError, TypeError, ValidationError, IntegrityError, DataError) as exc:
                report = {'resource': resource, 'key': message.get('key'), 'code': getattr(exc, 'code', 'INVALID_FACT'),
                          'error': str(exc)[:500] if isinstance(exc, DomainError) else '仓储事实格式、关联或约束校验失败'}
                errors.append(report)
                if report['code'] == 'UNBOUND_RECORD':
                    unbound.append(report)
    row.status = 'partial' if errors else 'succeeded'
    row.success_count, row.failure_count, row.unchanged_count = success, len(errors), unchanged
    row.skipped_count = skipped
    row.errors, row.unbound_records = errors[:500], unbound[:500]
    row.finished_at, row.lease_until, row.lease_token = timezone.now(), None, ''
    row.save()
    WarehouseSyncBinding.objects.update_or_create(ledger_id=row.ledger_id, defaults={
        'company_id': company_id, 'warehouse_ids': sorted(warehouses), 'scope_signature': row.scopes['bindings'],
        'last_success_at': row.finished_at, 'created_by_user_id': ACTOR, 'updated_by_user_id': ACTOR})
    from ..inventory.models import InventorySnapshot
    InventorySnapshot.objects.filter(ledger_id=row.ledger_id, source_app='warehouse-management', is_current=True).exclude(
        warehouse_external_id__in=warehouses).update(is_current=False)
    return row


def execute(run_id, client=None, heartbeat=lambda: None):
    run = claim(run_id)
    if not run:
        return WarehouseSyncRun.objects.get(pk=run_id)
    client = client or WarehouseClient()
    try:
        while run.resource_index < len(RESOURCES):
            resource = RESOURCES[run.resource_index]
            heartbeat()
            page = client.page(resource, run.ledger_id, run.cursor or None)
            stage(run, resource, page)
        # A connection edited between endpoints/pages invalidates the entire promotion.
        verify = client.page('bindings', run.ledger_id)
        require(verify['scopeSignature'] == run.scopes['bindings'], '读取期间公司或仓库范围变化', code='BINDING_CHANGED', status=409)
        return promote(run)
    except Exception as exc:
        with transaction.atomic():
            row = WarehouseSyncRun.objects.select_for_update().get(pk=run.pk)
            if row.lease_token != run.lease_token:
                return row
            code = getattr(exc, 'code', 'WAREHOUSE_SYNC_FAILED')
            if code in ('BINDING_CHANGED', 'SNAPSHOT_EXPIRED', 'INVALID_QUERY'):
                row.pages.all().delete()
                row.resource_index, row.cursor, row.scopes = 0, '', {}
            row.status = 'retry_wait' if row.attempts < 3 else 'failed'
            row.errors = [{'code': code, 'error': str(exc)[:500]}]
            row.failure_count = 1
            row.lease_token, row.lease_until = '', None
            row.next_attempt_at = timezone.now()+timedelta(seconds=60) if row.status == 'retry_wait' else None
            row.finished_at = timezone.now() if row.status == 'failed' else None
            row.save()
            return row


def tick(*, scheduled=False, client=None, heartbeat=lambda: None, reservation_client=None):
    from ..warehouse.finished_inbounds.worker import tick as finished_inbound_tick
    finished_inbound_tick(heartbeat=heartbeat)
    from .reservations.worker import tick as reservation_tick
    reservation_tick(client=reservation_client, heartbeat=heartbeat)
    if scheduled:
        schedule()
    for ident in WarehouseSyncRun.objects.filter(status__in=ACTIVE).values_list('pk', flat=True):
        heartbeat()
        execute(ident, client=client, heartbeat=heartbeat)


def schedule():
    for ledger_id in Ledger.objects.filter(enabled=True).values_list('pk', flat=True):
        recent = WarehouseSyncRun.objects.filter(ledger_id=ledger_id, created_at__gt=timezone.now()-timedelta(seconds=60)).exists()
        if not recent:
            request_sync(ledger_id)
