"""Audited maintenance: withdraw the remote source before restoring local drafts."""
from types import SimpleNamespace
from uuid import UUID, uuid5

from django.apps import apps
from django.db import transaction

from ..audit.services import log
from ..bom.models import BomRunLine
from ..catalogs.models import Ledger
from ..production.models import ProductionOrder, ProductionLine
from ..purchases.material_policy import policy_transaction
from ..shared.errors import require
from ..shared.serializers import record
from ..shared.services import signature, touch
from ..tasks.models import ProcurementTask, TaskFlowCommand
from ..tasks.mutation_guards import require_mutable
from ..workshops.production_sheets.models import ProductionTaskSheet, ProductionTaskSheetLine
from .models import ProductionBridgeDelivery, ProductionReleaseIntent
from .transport import call


def source_request(delivery, operation_id):
    payload = delivery.payload
    return {'operationId': str(operation_id), 'sourceApp': payload['sourceApp'],
            'externalId': payload['externalId'], 'sourceRevision': payload['sourceRevision'],
            'sourceSignature': payload['sourceSignature']}


def inspect_local(delivery_id, expected_count):
    delivery = ProductionBridgeDelivery.objects.get(pk=delivery_id)
    require(delivery.action == 'source-context' and delivery.status == 'sent',
            '仅支持已确认送达的生产需求', code='WITHDRAWAL_SCOPE_INVALID', status=409)
    external_id = delivery.payload.get('externalId', '')
    require(external_id.startswith('demand:'), '投递不是独立生产需求', status=409)
    intent = ProductionReleaseIntent.objects.select_related('product__task', 'run').get(
        pk=external_id.removeprefix('demand:'))
    require(intent.config.get('demandDispatch', {}).get('deliveryId') == str(delivery.pk),
            '需求执行归属已变化', code='VERSION_CONFLICT', status=409)
    task = intent.product.task
    orders = list(ProductionOrder.objects.filter(
        progress_snapshot__demandDeliveryId=str(delivery.pk)).order_by('pk'))
    require(len(orders) == expected_count and all(
        row.task_id == task.pk and row.ledger_id == task.ledger_id and row.status == 'issued'
        and row.progress_authority == 'external' and row.external_revision is None for row in orders),
        '目标单据数量、状态或归属已变化', code='VERSION_CONFLICT', status=409)
    ids = [row.pk for row in orders]
    lines = list(ProductionLine.objects.filter(order_id__in=ids).order_by('pk'))
    require(lines and all(not row.completed_quantity and not row.qualified_quantity
                          and not row.manual_completed_quantity for row in lines),
            '已有生产数量，不能恢复为草稿', code='EXECUTION_LOCKED', status=409)
    # Task sheets are printable compilation documents, not release/execution
    # records. Preserve their contents and pin their versions in the manifest.
    sheet_ids = ProductionTaskSheetLine.objects.filter(
        production_line_id__in=[row.pk for row in lines]).values_list('sheet_id', flat=True)
    sheets = list(ProductionTaskSheet.objects.filter(pk__in=sheet_ids).order_by('pk'))
    sheet_lines = list(ProductionTaskSheetLine.objects.filter(
        sheet_id__in=[row.pk for row in sheets]).order_by('pk'))
    require(all(row.task_id == task.pk and row.ledger_id == task.ledger_id for row in sheets)
            and all(row.ledger_id == task.ledger_id for row in sheet_lines),
            '任务单编制记录归属异常，请核对', code='EXECUTION_LOCKED', status=409)
    targets = {ProductionOrder: ids, ProductionLine: [row.pk for row in lines],
               ProductionTaskSheet: [row.pk for row in sheets],
               ProductionTaskSheetLine: [row.pk for row in sheet_lines]}
    references = {}
    for model in apps.get_app_config('procurement_management_api').get_models():
        for field in model._meta.concrete_fields:
            target = field.remote_field.model if field.is_relation else None
            if target not in targets or model in (ProductionLine, ProductionTaskSheetLine):
                continue
            query = model.objects.filter(**{field.attname + '__in': targets[target]})
            if query.exists():
                references[model._meta.model_name + '.' + field.name] = {
                    'count': query.count(), 'ids': [str(x) for x in query.order_by('pk').values_list('pk', flat=True)[:101]]}
    require(not references, '目标单据已有任务单、执行或业务引用，不能恢复', code='EXECUTION_LOCKED', status=409)
    snapshot = {'task': record(task), 'intent': record(intent), 'delivery': record(delivery),
                'product': record(intent.product), 'run': record(intent.run),
                'bomLines': [record(x) for x in BomRunLine.objects.filter(run=intent.run).order_by('pk')],
                'orders': [record(x) for x in orders], 'lines': [record(x) for x in lines],
                'taskSheets': [record(x) for x in sheets],
                'taskSheetLines': [record(x) for x in sheet_lines],
                'references': references}
    return {'deliveryId': str(delivery.pk), 'intentId': str(intent.pk), 'taskId': str(task.pk),
            'ledgerId': str(task.ledger_id), 'count': len(orders),
            'fingerprint': signature(snapshot), 'snapshot': snapshot}


def build_manifest(delivery_id, expected_count, operation_id, actor_id, reason, *, sender=None):
    with transaction.atomic():
        local = inspect_local(delivery_id, expected_count)
    delivery = ProductionBridgeDelivery.objects.get(pk=delivery_id)
    remote = (sender or call)('source-status', source_request(delivery, uuid5(operation_id, 'status')))
    require(remote.get('canWithdraw') is True, '生产端已有业务或来源不可撤回，请核对来源清单',
            code='EXECUTION_LOCKED', status=409)
    manifest = {'schemaVersion': 1, 'operationId': str(operation_id), 'actorId': actor_id,
                'reason': reason, 'expectedCount': expected_count, 'local': local, 'remote': remote}
    return {**manifest, 'manifestHash': signature(manifest)}


def validate_manifest(manifest):
    require(manifest.get('schemaVersion') == 1 and manifest.get('manifestHash') == signature(
        {k: v for k, v in manifest.items() if k != 'manifestHash'}), '维护清单摘要不一致', status=409)
    require(manifest.get('actorId') and manifest.get('reason') and 0 < manifest['expectedCount'] <= 1000,
            '维护操作者、原因或范围无效')


def command_digest(manifest):
    return signature(['production-demand-withdraw', manifest['manifestHash']])


def previous_result(manifest):
    previous = TaskFlowCommand.objects.filter(task_id=manifest['local']['taskId'],
        operation_id=manifest['operationId']).first()
    if previous:
        require(previous.signature == command_digest(manifest), '操作 ID 已用于其他维护内容',
                code='IDEMPOTENCY_CONFLICT', status=409)
        return previous.result


@policy_transaction
def preflight(manifest):
    local = manifest['local']
    Ledger.objects.select_for_update().get(pk=local['ledgerId'])
    task = ProcurementTask.objects.select_for_update().get(pk=local['taskId'])
    previous = previous_result(manifest)
    if previous:
        return previous
    require_mutable(task=task)
    current = inspect_local(local['deliveryId'], manifest['expectedCount'])
    require(current['fingerprint'] == local['fingerprint'], '采购来源版本已变化，请重新核验',
            code='VERSION_CONFLICT', status=409)


@policy_transaction
def restore_local(manifest, receipt):
    local = manifest['local']
    Ledger.objects.select_for_update().get(pk=local['ledgerId'])
    task = ProcurementTask.objects.select_for_update().get(pk=local['taskId'])
    previous = previous_result(manifest)
    if previous:
        return previous
    intent = ProductionReleaseIntent.objects.select_for_update().get(pk=local['intentId'])
    ProductionBridgeDelivery.objects.select_for_update().get(pk=local['deliveryId'])
    ids = [row['id'] for row in local['snapshot']['orders']]
    orders = list(ProductionOrder.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
    list(ProductionLine.objects.select_for_update().filter(order_id__in=ids).order_by('pk'))
    list(ProductionTaskSheet.objects.select_for_update().filter(
        pk__in=[row['id'] for row in local['snapshot']['taskSheets']]).order_by('pk'))
    list(ProductionTaskSheetLine.objects.select_for_update().filter(
        pk__in=[row['id'] for row in local['snapshot']['taskSheetLines']]).order_by('pk'))
    require_mutable(task=task)
    current = inspect_local(local['deliveryId'], manifest['expectedCount'])
    require(current['fingerprint'] == local['fingerprint'],
            '采购来源已变化；生产端已撤回，采购暂保留保护，请使用原清单核对',
            code='VERSION_CONFLICT', status=409)
    remote = manifest['remote']
    require(receipt.get('status') == 'cancelled' and receipt.get('operationId') == manifest['operationId']
            and receipt.get('externalId') == remote['externalId']
            and receipt.get('sourceRevision') == remote['sourceRevision']
            and receipt.get('sourceSignature') == remote['sourceSignature']
            and receipt.get('beforeFingerprint') == remote['fingerprint'],
            '生产端撤回回执不匹配，采购保留原保护', code='WITHDRAWAL_RECEIPT_INVALID', status=409)
    ctx = SimpleNamespace(user_id=manifest['actorId'], actor_user_id=manifest['actorId'], is_proxy=False)
    changes = []
    for order in orders:
        before = record(order)
        order.status = 'draft'
        order.progress_snapshot = {k: v for k, v in order.progress_snapshot.items() if k != 'demandDeliveryId'}
        touch(order, ctx)
        changes.append({'before': before, 'after': record(order)})
    before_intent = record(intent)
    intent.config = {k: v for k, v in intent.config.items() if k != 'demandDispatch'}
    intent.status = 'draft'
    touch(intent, ctx)
    touch(task, ctx)
    result = {'operationId': manifest['operationId'], 'deliveryId': local['deliveryId'],
              'restored': len(orders), 'conflicts': 0, 'status': 'draft', 'receipt': receipt,
              'changes': changes, 'intentBefore': before_intent, 'intentAfter': record(intent),
              'taskVersion': str(task.row_version), 'manifestHash': manifest['manifestHash']}
    log(ctx, intent, 'production_demand_withdraw', {'reason': manifest['reason'], **result})
    TaskFlowCommand.objects.create(ledger_id=task.ledger_id, task=task,
        operation_id=manifest['operationId'], signature=command_digest(manifest),
        result=result, created_by_user_id=ctx.user_id)
    return result


def apply_manifest(manifest, *, sender=None):
    validate_manifest(manifest)
    previous = preflight(manifest)
    if previous:
        return previous
    local = manifest['local']
    delivery = ProductionBridgeDelivery.objects.get(pk=local['deliveryId'])
    data = {**source_request(delivery, manifest['operationId']),
            'expectedFingerprint': manifest['remote']['fingerprint'], 'reason': manifest['reason'],
            'actor': {'userId': manifest['actorId'], 'actorUserId': manifest['actorId']}}
    receipt = (sender or call)('source-withdraw', data)
    return restore_local(manifest, receipt)
