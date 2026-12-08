"""Versioned project roles; canonical snapshots remain on the early-approval node."""
from .models import ProjectNode, ServiceProject
from .org_client import get_auth_organization_snapshot
from .services import DomainValidationError, record_project_event, touch_audit

ROLES = ("design", "solution", "tender", "commercial")


def update_project_personnel(request, project, payload):
    if project.service_type != ServiceProject.TYPE_PRESALES:
        raise DomainValidationError("仅售前项目支持人员配置", code="PRESALES_PROJECT_REQUIRED")
    if project.deleted_at:
        raise DomainValidationError("已删除项目不能修改人员", code="PROJECT_DELETED", status=409)
    incoming = payload["presalesProjectPersonnel"]
    if not isinstance(incoming, dict) or not incoming or set(incoming) - set(ROLES):
        raise DomainValidationError("无效的项目人员配置", code="INVALID_PROJECT_PERSONNEL")
    node = ProjectNode.objects.select_for_update().filter(project=project, node_key="early-approval").first()
    if node is None:
        raise DomainValidationError("项目缺少前期立项节点，请核对项目流程", code="PROJECT_LEADS_NODE_REQUIRED", status=409)
    if payload.get("expectedPersonnelVersion") != node.updated_at.isoformat():
        raise DomainValidationError("项目人员已变化，请重新读取后核对；当前选择已保留", code="PROJECT_PERSONNEL_CONFLICT", status=409)
    # Resolve server-side names and reject inactive/disabled or fabricated identities.
    _, employees, _ = get_auth_organization_snapshot()
    directory = {str(p.get("userId", "")): p for p in employees if isinstance(p, dict)
                 and str(p.get("status", "active")).lower() in {"active", "在职", ""}
                 and str(p.get("accountStatus", p.get("account_status", "enabled"))).lower() in {"enabled", "启用", ""}}
    previous = (node.business_data or {}).get("projectLeads") or {}
    leads = dict(previous)
    for role, uid in incoming.items():
        if not isinstance(uid, str) or len(uid) > 128:
            raise DomainValidationError("请选择有效员工", code="INVALID_EMPLOYEE")
        uid = uid.strip()
        if uid and uid not in directory:
            raise DomainValidationError("请选择有效在职钉钉员工", code="INVALID_EMPLOYEE")
        leads[role] = {"userId": uid, "name": (directory[uid].get("name") or uid) if uid else ""}
    if leads == previous:
        return
    node.business_data = {**(node.business_data or {}), "projectLeads": leads}
    touch_audit(node, request)
    node.save(update_fields=["business_data", "updated_by", "updated_actor_id", "updated_at"])
    record_project_event(request, project, node=node, event_type="project_personnel_updated", title="更新项目人员配置",
                         before={"projectLeads": previous}, after={"projectLeads": leads})
