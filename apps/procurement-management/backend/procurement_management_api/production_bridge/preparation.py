"""Saved preparation produces drafts for explicit, manual production issue."""
from types import SimpleNamespace

from django.db import transaction
from django.utils import timezone

from ..bom.models import BomRun
from ..catalogs.models import Ledger
from ..purchases.material_policy import policy_transaction
from ..shared.errors import require
from ..shared.services import touch
from ..tasks.models import ProcurementTask, TaskProduct, TaskArchive
from .models import ProductionReleaseIntent


def state(row):
    return {'intentId': str(row.pk), 'version': str(row.row_version),
            'status': row.status, 'confirmed': bool(row.config.get('confirmed')),
            'pendingEvaluation': 'pendingPreparation' in row.route_context,
            'error': row.error}


def pending_reference(ctx, run, operation_id):
    return {'operationId': str(operation_id), 'runId': str(run.pk),
            'runVersion': str(run.row_version), 'sourceSignature': run.source_signature,
            'productQuantity': str(run.product_quantity), 'userId': ctx.user_id,
            'actorUserId': getattr(ctx, 'actor_user_id', ctx.user_id),
            'recordedAt': timezone.now().isoformat()}


@transaction.atomic
def queue_preparation(ctx, task, data):
    # Called under the registration's ledger/task locks. No production config
    # validation, network request or production-demand writes belong here.
    product = TaskProduct.objects.get(pk=data['productId'], task=task)
    from ..master_tasks.services import mark
    mark(product, ctx.user_id)
    if product.supply != 'make':
        return None
    run = BomRun.objects.get(pk=data['runId'], task_product=product)
    row, _ = ProductionReleaseIntent.objects.select_for_update().get_or_create(
        product=product, split_key=run.split_key, defaults={
            'ledger_id': task.ledger_id, 'run': run,
            'config': {'confirmed': False},
            'status': 'draft', 'error': '',
            'created_by_user_id': ctx.user_id})
    if row.config.get('demandDispatch'):
        require(row.run.source_signature == run.source_signature and
                row.run.product_quantity == run.product_quantity,
                '需求已下发，不能替换已下发的 BOM 或数量，请在生产端核对',
                code='RELEASE_BOM_LOCKED', status=409)
        return state(row)
    if not row.config.get('confirmed') and not row.batches.exists():
        row.run = run
    row.route_context = {**row.route_context,
                         'pendingPreparation': pending_reference(ctx, run, data['operationId'])}
    touch(row, ctx)
    return state(row)


@policy_transaction
def consume_pending(ident):
    """Only clear a durable reference after all local production work commits."""
    from .planner import ensure_production_demands, historical_binding
    ledger_id = ProductionReleaseIntent.objects.values_list('ledger_id', flat=True).get(pk=ident)
    Ledger.objects.select_for_update().get(pk=ledger_id)
    task_id = ProductionReleaseIntent.objects.values_list('product__task_id', flat=True).get(pk=ident)
    task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=task_id)
    row = ProductionReleaseIntent.objects.select_for_update().select_related('run', 'product').get(pk=ident)
    if row.config.get('demandDispatch'):
        return
    pending = row.route_context.get('pendingPreparation')
    if not pending:
        return
    require(task.status in {'received', 'running', 'partially_received'} and
            not TaskArchive.objects.filter(task=task, status='completed').exists(),
            '任务已结束，生产草稿同步暂停', status=409)
    run = BomRun.objects.get(pk=pending['runId'], task_product=row.product, split_key=row.split_key)
    require(run.confirmed_at, '备料尚未保存', status=409)
    # A later legitimate registration can advance the same run. Never consume
    # an older physical version or silently switch a confirmed source.
    require(run.row_version >= int(pending['runVersion']), '备料版本不一致', status=409)
    require(run.source_signature == pending['sourceSignature'], '登记的 BOM 来源已变化，请重新核对', code='RELEASE_BOM_LOCKED', status=409)
    require(str(run.product_quantity) == pending['productQuantity'], '登记的产品需求已变化，请重新核对', code='RELEASE_BOM_LOCKED', status=409)
    # Keep previously issued batches bound to their original BOM. New work is
    # prepared as a local draft and can only be issued by an explicit user action.
    if row.batches.exists():
        run = historical_binding(row, run)
    ensure_production_demands(SimpleNamespace(user_id=pending['userId']), run)
    if not row.batches.exists():
        row.status, row.error = 'draft', ''
    row.run = run
    row.route_context = {**row.route_context, 'lastPreparation': pending}
    row.route_context.pop('pendingPreparation', None)
    touch(row, SimpleNamespace(user_id=pending['userId']))


@policy_transaction
def restore_manual_draft(ident):
    """Use the same ledger/task locks as manual issue; leave executions intact."""
    from ..production.models import ProductionOrder
    basis = ProductionOrder.objects.values('ledger_id', 'task_id').get(pk=ident)
    Ledger.objects.select_for_update().get(pk=basis['ledger_id'])
    ProcurementTask.objects.select_for_update().get(pk=basis['task_id'])
    order = ProductionOrder.objects.select_for_update().get(pk=ident)
    if (order.progress_authority == 'scheduling' and order.status == 'draft'
            and order.external_revision is None and not order.lines.filter(
                release_batches__isnull=False).exists()
            and not order.lines.filter(workshop_tasks__isnull=False).exists()):
        order.progress_authority = 'external'
        touch(order, SimpleNamespace(user_id='service:production-bridge'))


def sync_pending_preparations(limit=10):
    """Materialize saved preparation as local drafts; never release batches."""
    import logging
    import time
    started = time.monotonic()
    from ..production.models import ProductionOrder
    # Older evaluation may have claimed a draft without creating a batch. Only
    # untouched drafts with no execution/history can return to manual issue.
    drafts = ProductionOrder.objects.filter(progress_authority='scheduling', status='draft',
        external_revision__isnull=True).exclude(lines__release_batches__isnull=False).exclude(
        lines__workshop_tasks__isnull=False).order_by('pk').values_list('pk', flat=True)[:limit]
    for ident in drafts:
        restore_manual_draft(ident)
    ids = ProductionReleaseIntent.objects.filter(
        route_context__has_key='pendingPreparation').order_by('updated_at').values_list('pk', flat=True)[:limit]
    for ident in ids:
        if time.monotonic() - started >= 25:
            break
        try:
            consume_pending(ident)
        except Exception as exc:
            logging.getLogger(__name__).warning('生产草稿同步 %s: %s', ident, exc)
