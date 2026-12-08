"""One-time, manifest-bound cleanup of the six reviewed workflow test orders."""
import json
from decimal import Decimal
from uuid import UUID, uuid5

from django.apps import apps
from django.core.management.base import CommandError
from django.db import connection, transaction

from ..access.queries import AccessContext
from ..audit.models import BusinessAction
from ..catalogs.models import Ledger
from ..master_tasks.models import ProductionMasterSource
from ..master_tasks.services import refresh
from ..org_client import get_auth_organization_snapshot
from ..production_bridge.delivery import enqueue
from ..production_bridge.transport import call
from ..purchases.material_policy import policy_transaction
from ..purchases.prepurchase_services import cancel_order
from ..shared.services import touch
from ..task_handoff.models import ProductionSheetClaim, ProductionSheetDispatch
from ..task_handoff.withdrawal import command as sheet_command
from ..tasks.models import ProcurementTask
from .prepurchase_cutover import digest, retained_manifest

APP = 'procurement_management_api'
ACTOR = 'service:procurement-flow-test-cleanup'
REASON = '定向撤回采购流程节点测试订单'
DELETE_TASKS = {
    '884048b2-f20f-4bd8-a5ae-d870eaad8e31': 'CG-BF8591BD60204880A7C46109BEFFC30A',
    'a1ae5398-235c-4faa-a7cb-29e8a679018e': 'CG-7830934ACE4E456DA778BCE89BF171CE',
    'a75ee007-4a5c-4d8c-857f-111a7074e59b': 'CG-2E77C9D0B8224DB8A22ABEFA96FE99F7',
}
WITHDRAW_TASK = '59c1a91a-c520-440e-9459-1273271d2493'
WITHDRAW_NUMBER = 'CG-F198B4ACB7F145E3A961FA79D7F95D0B'
PRESERVE = {
    '59a24bca-efab-4cc6-9de5-a340888acd62': 'CG-F4C7BEC88804485098F0FD54340D2CD5',
    '5443027c-5c55-4840-a56e-0ddd65828fd5': 'CG-D6834C1F3925490FAF0D7159B236876D',
}
SHEET_DISPATCH = '3f54a597-6821-4e93-b883-5040c0702309'
PURCHASE = '8601e783-fe5d-42eb-872d-4628593dd96f'
DIRECT = ('tasksource', 'taskproduct', 'taskproductsource', 'intakereview', 'taskassignment')
GUARDED = ('supplier', 'supplierledgerprofile', 'suppliersupply', 'supplieragreement',
           'agreementreceipt', 'returncontrolmaterial', 'returncontrolfollowup', 'ledger',
           'purchaseexpense', 'inputinvoice', 'paymentrequest', 'paymenttransaction',
           'commercesource')


def require(condition, message):
    if not condition:
        raise CommandError(message)


def model(name):
    return apps.get_model(APP, name)


def rows(query):
    return json.loads(json.dumps(list(query.order_by('pk').values()), default=str))


def select(name, **filters):
    return rows(model(name).objects.filter(**filters))


def ids(records):
    return [row['id'] for row in records]


def assert_no_inbound(deleting):
    """Reject references outside the exact deletion set, including nullable FKs."""
    by_model = {model(name): ids(records) for name, records in deleting.items() if records}
    for child in apps.get_app_config(APP).get_models(include_auto_created=True):
        for field in child._meta.concrete_fields:
            parent = field.remote_field.model if field.is_relation else None
            if parent not in by_model:
                continue
            outside = child.objects.filter(**{field.attname + '__in': by_model[parent]})
            if child in by_model:
                outside = outside.exclude(pk__in=by_model[child])
            require(not outside.exists(), f'仍有引用 {child._meta.db_table}.{field.column}')


def related_attachments(records):
    # Each selected object ID is a UUID. Unknown polymorphic links are blockers too.
    targets = {pk for group in records.values() for pk in ids(group)}
    links = select('attachmentlink', object_id__in=targets)
    attachments = select('attachment', pk__in={row['attachment_id'] for row in links})
    return links, attachments


def hard_delete_scope(task_id):
    task = select('procurementtask', pk=task_id)
    require(len(task) == 1 and task[0]['number'] == DELETE_TASKS[task_id], '目标订单身份变化')
    data = {'procurementtask': task}
    for name in DIRECT:
        data[name] = select(name, task_id=task_id)
    require(len(data['tasksource']) == 1, '订单来源不是独占的单一需求')
    document = data['tasksource'][0]['document_id']
    data.update(demanddocument=select('demanddocument', pk=document),
                demandline=select('demandline', document_id=document))
    require(len(data['demanddocument']) == 1 and data['demanddocument'][0]['source_app']
            in ('manual-upload', 'manual-entry'), '需求有外部来源')
    require(all(row['document_id'] == document for row in data['taskproductsource']), '存在其他需求来源')
    links, attachments = related_attachments(data)
    require(all(row['object_type'] == 'demand' and row['object_id'] == document for row in links),
            '发现非需求附件关联')
    assert_no_external({key for group in data.values() for key in ids(group)})
    data['attachmentlink'] = links
    assert_no_inbound(data)
    return {'delete': data, 'attachments': attachments}


def withdrawal_scope(dispatch_status='received'):
    task = select('procurementtask', pk=WITHDRAW_TASK)
    require(len(task) == 1 and task[0]['number'] == WITHDRAW_NUMBER
            and task[0]['status'] == 'running', '辽宁理工任务状态变化')
    sheets = select('productiontasksheet', task_id=WITHDRAW_TASK)
    sheet_lines = select('productiontasksheetline', sheet_id__in=ids(sheets))
    freezes = select('productionsheetfreeze', sheet_id__in=ids(sheets))
    dispatches = select('productionsheetdispatch', freeze_id__in=ids(freezes))
    require(len(dispatches) == 1 and dispatches[0]['id'] == SHEET_DISPATCH
            and dispatches[0]['status'] == dispatch_status, '生产投递清单变化')
    claims = select('productionsheetclaim', dispatch_id=SHEET_DISPATCH)
    require(len(claims) == 1 and claims[0]['active'] == (dispatch_status == 'received')
            and not claims[0]['batch_id'], '生产投递已有本地下达或占用状态变化')
    orders = select('productionorder', task_id=WITHDRAW_TASK)
    lines = select('productionline', order_id__in=ids(orders))
    require(all(row['status'] == 'draft' and row['external_revision'] is None
                and not row['progress_snapshot'].get('demandDeliveryId') for row in orders), '生产草稿状态变化')
    require(all(not any(Decimal(row[key]) for key in (
        'completed_quantity', 'qualified_quantity', 'manual_completed_quantity')) for row in lines), '生产已有执行数量')
    sheet_line_ids = {row['production_line_id'] for row in sheet_lines}
    kept_orders = {row['order_id'] for row in lines if row['id'] in sheet_line_ids}
    allocations = select('purchaseallocation', task_id=WITHDRAW_TASK)
    purchase = select('purchaseorder', pk=PURCHASE)
    require(len(allocations) == 1 and allocations[0]['order_id'] == PURCHASE
            and select('purchaseallocation', order_id=PURCHASE) == allocations
            and len(purchase) == 1 and purchase[0]['status'] == 'draft'
            and not purchase[0]['ordered_at'], '采购草稿归属或状态变化')
    registrations = select('prepurchase', task_id=WITHDRAW_TASK)
    linked_regs = {row['pre_purchase_id'] for row in allocations}
    require(linked_regs <= set(ids(registrations)), '登记余额归属异常')
    require(all(row['status'] == 'active' for row in registrations), '登记状态变化')
    deleting = {
        'productionline': [row for row in lines if row['order_id'] not in kept_orders],
        'productionorder': [row for row in orders if row['id'] not in kept_orders],
        'prepurchase': [row for row in registrations if row['id'] not in linked_regs],
    }
    assert_no_inbound(deleting)
    task_sources = select('tasksource', task_id=WITHDRAW_TASK)
    products = select('taskproduct', task_id=WITHDRAW_TASK)
    documents = select('demanddocument', pk__in=[row['document_id'] for row in task_sources])
    masters = select('productionmastersource', product_id__in=ids(products))
    require(len(masters) == 2, '生产总任务清单变化')
    require(not model('warehousereservationowner').objects.filter(task_id=WITHDRAW_TASK).exists()
            and not model('warehousereservationcommand').objects.filter(task_id=WITHDRAW_TASK).exists()
            and not model('productionreleasebatch').objects.filter(intent__product__task_id=WITHDRAW_TASK).exists(),
            '任务存在仓储占用或本地生产下达记录')
    stable = {
        'procurementtask': task, 'demanddocument': documents, 'tasksource': task_sources,
        'taskproduct': products, 'purchaseorder': purchase, 'purchaseallocation': allocations,
        'purchaseorderline': select('purchaseorderline', order_id=PURCHASE),
        'productionorder': orders, 'productionline': lines, 'prepurchase': registrations,
        'productiontasksheet': sheets, 'productiontasksheetline': sheet_lines,
        'productionsheetfreeze': freezes,
    }
    links, attachments = related_attachments(stable)
    targets = {key for group in stable.values() for key in ids(group)}
    assert_no_external(targets)
    require(not any(row['object_id'] in {key for group in deleting.values() for key in ids(group)}
                    for row in links), '待清理草稿有附件引用')
    stable['attachmentlink'] = links
    return {'stable': stable, 'delete': deleting, 'keepProduction': sorted(kept_orders),
            'keepPrepurchase': sorted(linked_regs), 'attachments': attachments,
            'masters': masters, 'dispatch': dispatches[0], 'claims': claims,
            'delivery': select('productionbridgedelivery', pk=dispatches[0]['delivery_id'])}


def assert_no_external(targets):
    for name in ('warehouseobjectbinding', 'warehouseexternalfact'):
        require(not model(name).objects.filter(target_id__in=targets).exists(),
                f'存在外部业务记录 {model(name)._meta.db_table}')


def assert_withdrawal_scope(frozen, dispatch_status):
    current = withdrawal_scope(dispatch_status)
    for section in ('stable', 'delete', 'keepProduction', 'keepPrepurchase', 'attachments'):
        require(current[section] == frozen[section], '订单明细、引用或附件在清理期间发生变化')


def guarded():
    return {name: retained_manifest(model(name).objects.all()) for name in GUARDED}


@transaction.atomic
def manifest(operation):
    with connection.cursor() as cursor:
        cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
    preserved = select('procurementtask', pk__in=PRESERVE)
    require({row['id']: row['number'] for row in preserved} == PRESERVE, '保留订单清单变化')
    data = {'schema': 1, 'operation': str(operation), 'preserve': preserved,
            'delete': {key: hard_delete_scope(key) for key in DELETE_TASKS},
            'withdraw': withdrawal_scope(), 'guarded': guarded()}
    return {**data, 'sha256': digest(data)}


def checkpoint(operation, task_id, stage):
    return uuid5(operation, f'{task_id}:{stage}')


def existing(operation, task_id, stage, sha):
    row = BusinessAction.objects.filter(pk=checkpoint(operation, task_id, stage)).first()
    if row:
        require(row.detail['sha256'] == sha, '操作号已绑定另一份清单')
        return row.detail


def audit(operation, task, stage, sha, **detail):
    detail = {'sha256': sha, 'stage': stage, 'taskId': str(task.pk), 'number': task.number, **detail}
    BusinessAction.objects.create(pk=checkpoint(operation, task.pk, stage), ledger_id=task.ledger_id,
        object_type='procurementtask', object_id=task.pk, action='workflow_test_cleanup',
        effective_user_id=ACTOR, actor_user_id=ACTOR, created_by_user_id=ACTOR, detail=detail)
    return detail


def lock_task(task_id, original):
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = '3s'")
    Ledger.objects.select_for_update().get(pk=original['ledger_id'])
    task = ProcurementTask.objects.select_for_update().get(pk=task_id)
    require(task.number == original['number'] and str(task.ledger_id) == original['ledger_id']
            and task.row_version == original['row_version'], '任务账套或版本变化')
    return task


def delete_exact(deleting):
    assert_no_inbound(deleting)
    counts = {}
    with connection.cursor() as cursor:
        cursor.execute('SET CONSTRAINTS ALL DEFERRED')
        for name, group in deleting.items():
            if not group:
                continue
            info = model(name)._meta
            quote = connection.ops.quote_name
            cursor.execute(f'DELETE FROM {quote(info.db_table)} WHERE {quote(info.pk.column)} = ANY(%s)',
                           [[info.pk.to_python(pk) for pk in ids(group)]])
            require(cursor.rowcount == len(group), f'{info.db_table} 删除行数变化')
            counts[info.db_table] = cursor.rowcount
        cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
    return counts


@transaction.atomic
def delete_task(operation, key, frozen, sha):
    previous = existing(operation, key, 'deleted', sha)
    if previous:
        return previous
    task = lock_task(key, frozen['delete']['procurementtask'][0])
    require(hard_delete_scope(key) == frozen, '订单明细、外部引用或附件发生变化')
    counts = delete_exact(frozen['delete'])
    return audit(operation, task, 'deleted', sha, deleted=counts)


def ctx_for_maintenance(*, directory=False):
    departments, employees, revision = get_auth_organization_snapshot() if directory else ([], [], 0)
    return AccessContext(ACTOR, ACTOR, False, False, frozenset({'purchaser'}),
                         departments, employees, revision)


@transaction.atomic
def enqueue_withdrawal(operation, frozen, sha, remote):
    previous = existing(operation, WITHDRAW_TASK, 'withdrawal_requested', sha)
    if previous:
        return previous
    task = lock_task(WITHDRAW_TASK, frozen['stable']['procurementtask'][0])
    sheet_id = next(row['sheet_id'] for row in frozen['stable']['productionsheetfreeze']
                    if row['id'] == frozen['dispatch']['freeze_id'])
    sheet = model('productiontasksheet').objects.get(pk=sheet_id)
    outgoing = ProductionSheetDispatch.objects.select_for_update().get(pk=SHEET_DISPATCH)
    assert_withdrawal_scope(frozen, 'received')
    require(outgoing.row_version == frozen['dispatch']['row_version']
            and select('productionsheetclaim', dispatch_id=SHEET_DISPATCH) == frozen['claims'],
            '生产任务单或采购来源发生变化')
    require(remote['dispatchId'] == SHEET_DISPATCH and remote['status'] == 'received'
            and remote['sheetId'] == str(outgoing.remote_sheet_id)
            and not remote['batches'] and remote['lineVersions'], '生产端已有下达或回执不完整')
    ctx = ctx_for_maintenance()
    key = uuid5(operation, 'production-sheet-withdrawal')
    sheet_command(ctx, 'production', sheet, {'dispatchId': SHEET_DISPATCH,
        'expectedVersion': outgoing.row_version, 'operationId': key, 'reason': REASON}, 'withdraw')
    outgoing.refresh_from_db()
    # Pin the verified remote state. The receiver refuses if a batch appeared after inspection.
    delivery = enqueue('sheet-withdraw-prepare', {'dispatchId': SHEET_DISPATCH,
        'expectedState': remote, 'reason': REASON, 'actor': outgoing.withdrawal['actor']},
        ident=uuid5(key, 'prepare'))
    outgoing.withdrawal = {**outgoing.withdrawal, 'phase': 'freeze', 'deliveryId': str(delivery.pk)}
    touch(outgoing, ctx)
    return audit(operation, task, 'withdrawal_requested', sha, remote=remote, deliveryId=str(delivery.pk))


@policy_transaction
def finish(operation, frozen, sha, ctx):
    previous = existing(operation, WITHDRAW_TASK, 'cancelled', sha)
    if previous:
        return previous
    task = lock_task(WITHDRAW_TASK, frozen['stable']['procurementtask'][0])
    outgoing = ProductionSheetDispatch.objects.select_for_update().get(pk=SHEET_DISPATCH)
    receipt_id = outgoing.withdrawal.get('deliveryId')
    require(outgoing.status == 'withdrawn' and outgoing.withdrawal.get('phase') == 'complete'
            and outgoing.withdrawal.get('operationId') == str(uuid5(operation, 'production-sheet-withdrawal'))
            and receipt_id and not ProductionSheetClaim.objects.filter(dispatch=outgoing, active=True).exists(),
            '正在等待生产撤回回执')
    assert_withdrawal_scope(frozen, 'withdrawn')
    receipt = model('productionbridgedelivery').objects.get(pk=receipt_id, status='sent',
                                                            action='sheet-withdraw-finalize')
    require(receipt.result.get('status') == 'withdrawn' and receipt.result.get('dispatchId') == SHEET_DISPATCH
            and not receipt.result.get('batches'), '生产端撤回回执不匹配')
    require(select('purchaseallocation', order_id=PURCHASE) == frozen['stable']['purchaseallocation'],
            '采购单出现其他来源分配')
    cancel_order(ctx, UUID(PURCHASE), {
        'expectedVersion': frozen['stable']['purchaseorder'][0]['row_version'],
        'operationId': uuid5(operation, 'void-purchase-draft'), 'note': REASON,
    })
    balances = list(model('prepurchase').objects.select_for_update().filter(task=task))
    require(all(not row.ordered_task_quantity and not row.ordered_extra_quantity for row in balances),
            '采购登记余额尚未完全释放')
    counts = delete_exact(frozen['delete'])
    for row in balances:
        if str(row.pk) in frozen['keepPrepurchase']:
            row.status = 'cancelled'
            touch(row, ctx)
    for row in model('productionorder').objects.select_for_update().filter(pk__in=frozen['keepProduction']):
        row.status = 'cancelled'
        touch(row, ctx)
    task.status = 'cancelled'
    touch(task, ctx)
    master_ids = list(ProductionMasterSource.objects.filter(product__task=task).order_by('pk').values_list('pk', flat=True))
    require({str(pk) for pk in master_ids} == set(ids(frozen['masters'])), '生产总任务清单变化')
    publications = [refresh(pk) for pk in master_ids]
    return audit(operation, task, 'cancelled', sha, deleted=counts, receipt=receipt.result,
                 purchaseId=PURCHASE, retainedProduction=frozen['keepProduction'],
                 retainedPrepurchase=frozen['keepPrepurchase'], masters=publications)


@transaction.atomic
def prune_unissued(operation, frozen, sha):
    previous = existing(operation, WITHDRAW_TASK, 'pruned_unissued', sha)
    if previous:
        return previous
    require(existing(operation, WITHDRAW_TASK, 'cancelled', sha), '请先完成订单撤回')
    stable = frozen['stable']
    task_original = stable['procurementtask'][0]
    task = lock_task(WITHDRAW_TASK, {**task_original, 'row_version': task_original['row_version'] + 1})
    require(task.status == 'cancelled', '历史订单状态变化')
    issued = {row['sheet_id'] for row in stable['productionsheetfreeze']}
    sheets = [row for row in stable['productiontasksheet'] if row['id'] not in issued]
    sheet_ids = ids(sheets)
    sheet_lines = [row for row in stable['productiontasksheetline'] if row['sheet_id'] in sheet_ids]
    require(len(sheets) == 1 and len(sheet_lines) == 1, '未投递任务单清单变化')
    require(not model('productionsheetfreeze').objects.filter(sheet_id__in=sheet_ids).exists()
            and not model('productionbridgedelivery').objects.filter(
                action='task-sheets', payload__sheetId__in=sheet_ids).exists(), '任务单存在投递历史')
    lines = [row for row in stable['productionline'] if row['id'] in
             {line['production_line_id'] for line in sheet_lines}]
    require(len(lines) == 1, '生产来源明细变化')
    order_id = lines[0]['order_id']
    original = next(row for row in stable['productionorder'] if row['id'] == order_id)
    orders = select('productionorder', pk=order_id, task_id=WITHDRAW_TASK)
    require(len(orders) == 1, '待清理生产来源不存在')
    expected = {**original, 'status': 'cancelled', 'row_version': original['row_version'] + 1,
                'updated_at': orders[0]['updated_at'], 'updated_by_user_id': ACTOR}
    require(orders == [expected] and select('productionline', order_id=order_id) == lines
            and select('productiontasksheet', pk__in=sheet_ids, task_id=WITHDRAW_TASK) == sheets
            and select('productiontasksheetline', sheet_id__in=sheet_ids) == sheet_lines,
            '未投递任务单或生产来源变化')
    deleting = {'productiontasksheetline': sheet_lines, 'productiontasksheet': sheets,
                'productionline': lines, 'productionorder': orders}
    require(not related_attachments(deleting)[0], '未投递任务单或草稿已有附件引用')
    assert_no_external({key for group in deleting.values() for key in ids(group)})
    return audit(operation, task, 'pruned_unissued', sha, deleted=delete_exact(deleting))


def apply(data, expected_sha, operation, stage):
    require(connection.vendor == 'postgresql', '该维护命令需要 PostgreSQL')
    calculated = digest({key: value for key, value in data.items() if key != 'sha256'})
    require(data.get('schema') == 1 and calculated == data.get('sha256') == expected_sha
            and data.get('operation') == str(operation)
            and set(data['delete']) == set(DELETE_TASKS), '操作号或清单摘要不匹配')
    if stage == 'delete':
        return [delete_task(operation, key, data['delete'][key], expected_sha) for key in DELETE_TASKS]
    if stage == 'prune-unissued':
        return prune_unissued(operation, data['withdraw'], expected_sha)
    if stage == 'withdraw':
        previous = existing(operation, WITHDRAW_TASK, 'withdrawal_requested', expected_sha)
        if previous:
            return previous
        remote = call('sheet-status', {'dispatchId': SHEET_DISPATCH,
            'operationId': str(uuid5(operation, 'initial-sheet-status'))})
        return enqueue_withdrawal(operation, data['withdraw'], expected_sha, remote)
    previous = existing(operation, WITHDRAW_TASK, 'cancelled', expected_sha)
    if previous:
        return previous
    return finish(operation, data['withdraw'], expected_sha, ctx_for_maintenance(directory=True))
