from ..shared.errors import require
from ..shared.services import check_version, touch
from ..shared.serializers import record
from ..audit.services import log
from .models import WorkshopResource
from .foundation import NAMES


def configure(ctx, workshop, data):
    ctx.require_business()
    check_version(workshop, data["expectedVersion"])
    require(data["maxPercent"] > data["minPercent"], "完成比例上限必须大于下限")
    require(data["minPercent"] == 100, "完成下限须为 100%；比例设置不能增加生产额度")
    names = [x["name"] for x in data["resources"]]
    require(len(names) == len(set(names)), "小组名称重复")
    for key, field in [("staff", "staff"), ("dailyHours", "daily_hours"), ("continuationDays", "continuation_days"), ("shortProcessName", "short_process_name"), ("minPercent", "min_percent"), ("maxPercent", "max_percent")]:
        setattr(workshop, field, data[key])
    seen = set()
    for row in data["resources"]:
        resource = workshop.resources.filter(pk=row.get("id")).first() if row.get("id") else None
        require(not row.get("id") or resource, "小组不属于当前车间")
        if resource:
            require(str(resource.pk) not in seen, "小组重复")
            seen.add(str(resource.pk))
        resource = resource or WorkshopResource(ledger_id=workshop.ledger_id, workshop=workshop, created_by_user_id=ctx.user_id)
        require(workshop.code == 'assembly', '仅装配车间维护任务分工小组')
        resource.name, resource.staff, resource.enabled = row['name'], row['staff'], row['enabled']
        if resource.pk and not resource._state.adding:
            touch(resource, ctx)
        else:
            resource.save()
        seen.add(str(resource.pk))
    removed = workshop.resources.exclude(pk__in=seen)
    from django.db.models.deletion import ProtectedError
    try:
        removed.delete()
    except ProtectedError:
        require(False, '小组已关联装配任务单，不能删除；请保留并按需停用', status=409)
    if 'issueDefaults' in data:
        from ..production_bridge.models import ProductionIssueDefaults
        defaults = data['issueDefaults']
        if not defaults['leaderUserId']:
            ProductionIssueDefaults.objects.filter(workshop=workshop).delete()
        else:
            employee = ctx.employee(defaults['leaderUserId'], business=True)
            group = WorkshopResource.objects.filter(pk=defaults['groupId'], workshop=workshop, enabled=True).first() if defaults['groupId'] else None
            require(not defaults['groupId'] or (workshop.code == 'assembly' and group), '默认装配小组须为当前车间的启用小组')
            ProductionIssueDefaults.objects.update_or_create(workshop=workshop, defaults={'leader_user_id':defaults['leaderUserId'], 'leader_name':employee.get('rawName') or employee['name'], 'group':group, 'created_by_user_id':ctx.user_id})
    touch(workshop, ctx)
    log(ctx, workshop, "configure")
    return record(workshop)
