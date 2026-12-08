"""Order people are selected from this App's effective business posts."""
from ..org_client import AuthOrgClientError, get_auth_organization_snapshot
from ..permissions import _employee_directory
from ..services import DomainError
from .business_role_permissions import business_role_member_ids


def order_role_candidates():
    try:
        snapshot = get_auth_organization_snapshot()
        employees = _employee_directory(snapshot[1])
        candidates = {}
        for key, role in (("sales", "sales"), ("handlers", "handler")):
            member_ids = business_role_member_ids(role, organization_snapshot=snapshot)
            candidates[key] = [{
                "id": user_id,
                "userId": user_id,
                "name": str(employee.get("rawName") or employee.get("name") or user_id),
                "departments": [str(row.get("name") or "") for row in employee.get("departments") or [] if isinstance(row, dict)],
                "pinyin": str(employee.get("pinyin") or ""),
                "pinyinInitials": str(employee.get("pinyinInitials") or ""),
            } for user_id, employee in employees.items() if user_id in member_ids]
        return {**candidates, "orgRevision": snapshot[2]}
    except AuthOrgClientError as exc:
        raise DomainError("岗位人员目录暂不可用，请稍后重试", status=503, code="AUTH_ORG_UNAVAILABLE") from exc


def validate_order_people(payload, previous=None):
    """Validate changed selections; preserve unchanged historical snapshots."""
    previous = previous if isinstance(previous, dict) else {}
    selected_names = {}
    directory = None
    fields = (
        ("ownerUserId", "owner", "sales", "业务员", "ORDER_SALESPERSON_INVALID"),
        ("businessUserId", "businessUserName", "handlers", "商务", "ORDER_HANDLER_INVALID"),
    )
    for field, name_field, group, label, code in fields:
        if field not in payload:
            if name_field in payload:
                selected_names[name_field] = str(previous.get(name_field) or "")
            continue
        user_id = str(payload[field] or "").strip()
        if user_id == str(previous.get(field) or "").strip():
            selected_names[name_field] = str(previous.get(name_field) or "")
            continue
        if not user_id:
            selected_names[name_field] = ""
            continue
        if directory is None:
            directory = order_role_candidates()
        person = next((row for row in directory[group] if row["userId"] == user_id), None)
        if person is None:
            raise DomainError(f"请选择本系统已配置{label}岗位的在职人员", code=code)
        selected_names[name_field] = person["name"]
    return selected_names
