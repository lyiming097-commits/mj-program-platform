"""Display historical membership without updating permissions or handing over data."""

from django.http import JsonResponse
from django.views.decorators.http import require_GET

from ..auth.org_client import AuthOrgClientError, fetch_departure_history
from ..models import CrmSalesDepartureHandoverPlan, Employee
from ..org.queries import employee_search_metadata
from .permissions import get_crm_sales_org_setting_items


def _text(value):
    return str(value or "").strip()


def _iso(value):
    return value.isoformat() if value else ""


def departed_members_payload():
    plans = {
        plan.employee_user_id: plan
        for plan in CrmSalesDepartureHandoverPlan.objects.filter(
            employee_user_id__in=Employee.objects.filter(status=Employee.STATUS_INACTIVE).values("user_id"),
        )
        if plan.department_ids or plan.department_names
    }
    members = {}
    for region in get_crm_sales_org_setting_items():
        for department in region.get("departments", []):
            for member in department.get("historicalMembers", []):
                if not isinstance(member, dict):
                    continue
                user_id, name = _text(member.get("userId")), _text(member.get("name"))
                if user_id or name:
                    members[user_id or f"legacy:{name}"] = {"userId": user_id, "name": name}
    for user_id, plan in plans.items():
        members.setdefault(user_id, {"userId": user_id, "name": plan.employee_name})
    auth_members = {row["userId"]: row for row in fetch_departure_history(
        row["userId"] for row in members.values() if row["userId"]
    )}
    search_metadata = employee_search_metadata(row["userId"] for row in members.values())
    items, active_members = [], []
    for key, member in members.items():
        user_id = member["userId"]
        auth = auth_members.get(user_id, {})
        if auth.get("status") == Employee.STATUS_ACTIVE:
            active_members.append({**member, "name": auth.get("name") or member["name"]})
            continue
        plan = plans.get(user_id)
        items.append({
            "key": key,
            **member,
            **search_metadata.get(user_id, {}),
            **{field: auth[field] for field in ("pinyin", "pinyinInitials") if auth.get(field)},
            "name": auth.get("name") or member["name"],
            "status": "离职" if auth.get("status") == Employee.STATUS_INACTIVE else "待核实",
            "formerSystemDepartments": auth.get("formerDingTalkDepartments") or [],
            "formerCrmDepartments": plan.department_names if plan else [],
            "departureRecordedAt": auth.get("formerOrganizationRecordedAt") or _iso(plan.departure_detected_at if plan else None),
            "handoverToName": plan.leader_name if plan else "",
            "handoverState": plan.state if plan else "",
            "handoverStateLabel": plan.get_state_display() if plan else "未记录",
            "handoverReason": plan.reason if plan else "",
            "handoverCompletedAt": _iso(plan.completed_at if plan else None),
        })
    items.sort(key=lambda item: (item["departureRecordedAt"], item["name"], item["key"]), reverse=True)
    return {"items": items, "excludedActiveMembers": active_members}


@require_GET
def crm_departed_members(request):
    from .views import _ensure_crm_admin

    denied = _ensure_crm_admin(request)
    if denied is not None:
        return denied
    try:
        return JsonResponse(departed_members_payload())
    except AuthOrgClientError:
        return JsonResponse({"error": "离职成员的系统组织记录暂时无法读取，请重试"}, status=503)
