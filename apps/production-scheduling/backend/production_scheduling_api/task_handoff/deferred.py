"""Explicit planning before routes exist; no warehouse/execution registration."""
from ..shared.errors import require
from ..shared.services import touch
from ..workshops.models import WorkshopTask


def is_deferred(row):
    return bool(row.batch_id and row.batch.payload.get('planningOnly'))


def retire(ctx, row):
    """Archive an untouched planning batch before preparing its real route.

    Old identities remain for audits and published plans. Dates/policy can be
    carried to one unambiguous replacement in the same workshop; draft schemes
    must be rechecked against the new execution identities.
    """
    batch = row.batch
    require(is_deferred(row) and batch.status == 'active' and not row.registration_id,
            '当前批次不能重新配置', status=409)
    tasks = list(WorkshopTask.objects.select_for_update().filter(integration__batch=batch).order_by('pk'))
    require(len(tasks) == 1 and all(t.plan_details.get('preparationPending') and
        not t.reports.exists() and not t.handoffs.exists() and not t.completed_quantity and
        not t.handed_quantity and not t.warehouse_requests.exists() and not t.feeding_lines.exists()
        for t in tasks) and not batch.material_facts,
        '已有执行或材料事实，不能替换待配置任务', code='EXECUTION_LOCKED', status=409)
    old = tasks[0]
    old.status = 'cancelled'
    touch(old, ctx)
    batch.status = 'cancelled'
    batch.cancellation = {'reason': '补齐工艺与耗料归属', 'userId': ctx.user_id}
    touch(batch, ctx)
    if old.assembly_line_id:
        sheet = old.assembly_line.sheet
        sheet.status = 'cancelled'
        touch(sheet, ctx)
    return old


def carry_plan(ctx, old, task_ids):
    from ..workshops.aps.models import APSTaskPolicy
    from ..production_bridge.execution import emit
    if old is None:
        return
    replacements = list(WorkshopTask.objects.filter(pk__in=task_ids, workshop_id=old.workshop_id))
    if len(replacements) != 1:
        return
    task = replacements[0]
    for key in ('plannedStart', 'plannedEnd', 'manualStart', 'manualEnd'):
        if key in old.plan_details:
            task.plan_details[key] = old.plan_details[key]
    if task.plan_details.get('plannedStart') and task.plan_details.get('plannedEnd'):
        task.status = 'scheduled'
    policy = APSTaskPolicy.objects.filter(task=old).first()
    if policy:
        APSTaskPolicy.objects.create(task=task, priority=policy.priority, locked=policy.locked,
                                     created_by_user_id=ctx.user_id)
    touch(task, ctx)
    emit(task, ctx)
