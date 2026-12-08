from __future__ import annotations

from django.db import connection
from ..access.models import AppPermissionRule
from ..access.services import CanvasPreferenceService
from ..audit.presentation import AUDIT_ACTION_CHOICES, AUDIT_OBJECT_TYPE_CHOICES
from ..access.permission_service import (
    APP_CAPABILITY_BUSINESS_ACCESS,
    APP_CAPABILITY_PERMISSION_MANAGE,
    APP_PERMISSION_ADMIN,
    APP_ROLE_PROJECT_PARTICIPANT,
    get_request_app_capabilities,
    get_request_app_permission,
    get_request_app_roles,
)
from ..projects.models import DevelopmentProject, ProjectStage
from ..requirements.models import DevelopmentRequirement
from ..software_defects.models import SoftwareDefect
from ..shared.authentication import principal_from_request, raw_request
from ..tasks.models import ProjectTask
from ..tasks.completion import COMPLETED_STATUSES
from ..templates.models import ProjectLifecyclePeriod
from ..versions.models import MaterialDefinition, VersionBranch, VersionLog


REQUIREMENT_GROUPING_CHOICES = (
    ("product", "按产品思维导图"),
    ("priority", "按优先级分栏"),
    ("month", "按执行月份分栏"),
    ("stage", "按硬件需求阶段分栏"),
    ("type", "按硬件需求类型分栏"),
    ("self-made", "按产品系列分栏"),
)
SOFTWARE_DEFECT_GROUPING_CHOICES = (
    ("product", "按产品思维导图"),
    ("partition", "分区视图"),
    ("priority", "按优先级分栏"),
    ("month", "按执行月份分栏"),
    ("stage", "按软件需求阶段分栏"),
    ("type", "按软件需求类型分栏"),
    ("self-made", "按产品系列分栏"),
)
PERMISSION_NOTES = {
    AppPermissionRule.PERMISSION_ADMIN: "可读写全部业务数据，分配应用角色，管理项目成员，并查看审计与系统配置。",
    AppPermissionRule.PERMISSION_PROJECT_ADMIN: "可管理全部硬件需求、软件需求、项目、任务、版本、模板和项目成员，不可分配应用角色、查看审计或管理系统配置。",
    APP_ROLE_PROJECT_PARTICIPANT: "由项目成员关系或未删除任务的人员指派产生，可维护参与项目的业务内容并只读查看相关产品版本，不可管理项目生命周期、成员或全局配置；任务指派解除后自动重新计算权限。",
}


def _options(choices) -> list[dict]:
    return [{"value": value, "label": label} for value, label in choices]


def _same_value_options(values) -> list[dict]:
    return [{"value": value, "label": value} for value in values]


def metadata_snapshot() -> dict:
    permission_roles = [
        {
            "value": value,
            "label": label,
            "note": PERMISSION_NOTES.get(value, ""),
            "assignable": True,
            "source": "permissionRules",
        }
        for value, label in AppPermissionRule.PERMISSION_CHOICES
    ]
    permission_roles.append({
        "value": APP_ROLE_PROJECT_PARTICIPANT,
        "label": "项目参与者",
        "note": PERMISSION_NOTES[APP_ROLE_PROJECT_PARTICIPANT],
        "assignable": False,
        "source": "projectParticipants",
    })
    return {
        "requirements": {
            "priorities": _options(DevelopmentRequirement.PRIORITY_CHOICES),
            "productScopeLevels": _options(DevelopmentRequirement.PRODUCT_SCOPE_CHOICES),
            "stages": _options(DevelopmentRequirement.STAGE_CHOICES),
            "types": _same_value_options(DevelopmentRequirement.REQUIREMENT_TYPE_CHOICES),
            "sources": _same_value_options(DevelopmentRequirement.REQUIREMENT_TYPE_CHOICES),
            "months": _options(DevelopmentRequirement.DEVELOPMENT_MONTH_CHOICES),
            "groupingModes": _options(REQUIREMENT_GROUPING_CHOICES),
            "defaults": {
                "priority": DevelopmentRequirement._meta.get_field("priority").default,
                "stage": DevelopmentRequirement._meta.get_field("stage").default,
            },
            "workflow": {
                "pendingReviewStage": DevelopmentRequirement.STAGE_PENDING_REVIEW,
                "approvalModes": ["approveOnly", "schedule"],
                "rejectedStage": DevelopmentRequirement.STAGE_REJECTED,
                "unscheduledStage": DevelopmentRequirement.STAGE_UNSCHEDULED,
                "discussionStage": DevelopmentRequirement.STAGE_DISCUSSION,
                "manuallyTransitionableStages": [
                    DevelopmentRequirement.STAGE_UNSCHEDULED,
                    DevelopmentRequirement.STAGE_DISCUSSION,
                    DevelopmentRequirement.STAGE_SCHEDULED,
                ],
                "scheduledStage": DevelopmentRequirement.STAGE_SCHEDULED,
                "developingStage": DevelopmentRequirement.STAGE_DEVELOPING,
                "pausedStage": DevelopmentRequirement.STAGE_PAUSED,
                "completedStage": DevelopmentRequirement.STAGE_COMPLETED,
            },
        },
        "softwareDefects": {
            "priorities": _options(SoftwareDefect.PRIORITY_CHOICES),
            "productScopeLevels": _options(SoftwareDefect.PRODUCT_SCOPE_CHOICES),
            "stages": _options(SoftwareDefect.STAGE_CHOICES),
            "types": _options(SoftwareDefect.DEFECT_TYPE_CHOICES),
            "months": _options(SoftwareDefect.DEVELOPMENT_MONTH_CHOICES),
            "groupingModes": _options(SOFTWARE_DEFECT_GROUPING_CHOICES),
            "defaults": {
                "priority": SoftwareDefect._meta.get_field("priority").default,
                "stage": SoftwareDefect._meta.get_field("stage").default,
            },
            "workflow": {
                "unscheduledStage": SoftwareDefect.STAGE_UNSCHEDULED,
                "discussionStage": SoftwareDefect.STAGE_DISCUSSION,
                "manuallyTransitionableStages": [
                    SoftwareDefect.STAGE_UNSCHEDULED,
                    SoftwareDefect.STAGE_SCHEDULED,
                    SoftwareDefect.STAGE_DISCUSSION,
                ],
                "scheduledStage": SoftwareDefect.STAGE_SCHEDULED,
                "developingStage": SoftwareDefect.STAGE_DEVELOPING,
                "pausedStage": SoftwareDefect.STAGE_PAUSED,
                "completedStage": SoftwareDefect.STAGE_COMPLETED,
            },
        },
        "projects": {
            "statuses": _options(DevelopmentProject.STATUS_CHOICES),
            "risks": _options(DevelopmentProject.RISK_CHOICES),
            "defaults": {
                "priority": DevelopmentRequirement._meta.get_field("priority").default,
                "status": DevelopmentProject._meta.get_field("status").default,
                "risk": DevelopmentProject._meta.get_field("risk_level").default,
            },
            "workflow": {
                "initialStatus": DevelopmentProject._meta.get_field("status").default,
                "pausedStatus": "暂停",
                "completedStatuses": ["正式上市", "已完成"],
                "warningStatuses": ["详细设计", "样机验证", "小批中试"],
                "alertRisk": "风险",
                "warningRisks": ["关注"],
            },
        },
        "projectStages": {
            "lifecyclePeriods": _options(ProjectLifecyclePeriod.choices),
            "statuses": _options(ProjectStage.STATUS_CHOICES),
            "gateStatuses": _options(ProjectStage.GATE_CHOICES),
            "defaults": {
                "status": ProjectStage._meta.get_field("status").default,
                "gateStatus": ProjectStage._meta.get_field("gate_status").default,
                "estimatedDays": ProjectStage._meta.get_field("estimated_days").default,
            },
            "workflow": {
                "pendingStatus": ProjectStage._meta.get_field("status").default,
                "activeStatus": "进行中",
                "completedStatus": "已完成",
                "passedGateStatus": "通过",
            },
        },
        "tasks": {
            "statuses": _options(ProjectTask.STATUS_CHOICES),
            "risks": _options(ProjectTask.RISK_CHOICES),
            "defaults": {
                "status": ProjectTask._meta.get_field("status").default,
                "risk": ProjectTask._meta.get_field("risk_level").default,
            },
            "workflow": {
                "activeStatus": "进行中",
                "completedStatus": "完成",
                "completedStatuses": list(COMPLETED_STATUSES),
                "blockedStatus": "阻塞",
            },
        },
        "versions": {
            "materialAreas": {"version": 1, "definitionsVersion": 1, "defaultMains": {area: list(MaterialDefinition.objects.filter(kind="main", material_area=area, deleted_at__isnull=True).values_list("pk", flat=True)) for area in ("production", "development")}},
            "types": _options(VersionLog.TYPE_CHOICES),
            "branchTypes": _options(VersionBranch.TYPE_CHOICES),
            "branchStatuses": _options(VersionBranch.STATUS_CHOICES),
            "defaults": {
                "branchStatus": VersionBranch._meta.get_field("status").default,
            },
            "workflow": {
                "mainBranchType": VersionBranch.TYPE_MAIN,
                "iteratingBranchType": VersionBranch.TYPE_ITERATING,
                "frozenBranchType": VersionBranch.TYPE_FROZEN,
                "activeBranchStatus": VersionBranch.STATUS_ACTIVE,
                "inactiveBranchStatus": VersionBranch.STATUS_INACTIVE,
            },
        },
        "permissions": {
            "roles": permission_roles,
            "scopeTypes": _options(AppPermissionRule.SCOPE_CHOICES),
        },
        "audit": {
            "objectTypes": _options(AUDIT_OBJECT_TYPE_CHOICES),
            "actions": _options(AUDIT_ACTION_CHOICES),
        },
    }


def database_ready() -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return True


def session_snapshot(request) -> dict:
    from ..versions.main_access import main_access
    principal = principal_from_request(request)
    app_roles = get_request_app_roles(raw_request(request))
    app_capabilities = get_request_app_capabilities(raw_request(request))
    app_permission = get_request_app_permission(raw_request(request))
    canvas_preference = CanvasPreferenceService.snapshot(request)
    return {
        "ok": True,
        "user_id": principal.user_id,
        "name": principal.name,
        "actor_user_id": principal.actor_user_id,
        "actor_name": principal.actor_name,
        "is_proxying": principal.is_proxy,
        "can_use_system_admin": principal.can_use_system_admin,
        "app_permission": app_permission,
        "app_roles": app_roles,
        "app_capabilities": app_capabilities,
        "can_manage_app": app_permission == APP_PERMISSION_ADMIN,
        "can_manage_permissions": APP_CAPABILITY_PERMISSION_MANAGE in app_capabilities,
        "can_access_business": APP_CAPABILITY_BUSINESS_ACCESS in app_capabilities,
        "version_main_access": main_access(request),
        "canvas_appearance": canvas_preference["canvasAppearance"],
        "canvas_appearance_revision": canvas_preference["revision"],
    }
