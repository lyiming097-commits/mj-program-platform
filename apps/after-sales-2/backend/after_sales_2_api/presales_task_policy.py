"""Task roles use the effective identity, never actor or broad project abilities."""
from zoneinfo import ZoneInfo
from django.utils import timezone
from . import access

URGENCY_RULE_VERSION = "shanghai-remaining-days-v1"


def urgency_suggestion(end_date):
    today = timezone.localtime(timezone.now(), ZoneInfo("Asia/Shanghai")).date()
    remaining = (end_date - today).days if end_date else None
    level = None if remaining is None else "非常紧急" if remaining <= 0 else "紧急" if remaining == 1 else "一般"
    return {"level": level, "remainingDays": remaining, "today": today.isoformat(),
            "ruleVersion": URGENCY_RULE_VERSION,
            "reason": "未设计划截止日期，请手动选择" if remaining is None else
                      f"按上海自然日，计划截止{end_date.isoformat()}，剩余{remaining}天"}


def abilities(request, row):
    uid = getattr(request, "auth_user_id", "") if request else ""
    active = bool(uid and access.can_use_management(request) and not row.project.deleted_at
                  and row.project.status not in {"completed", "cancelled"} and not row.deleted_at)
    owner = active and uid == row.assignee_user_id
    manager = active and (uid == row.created_by or access.manages_service(request))
    editable = row.status not in {"pending_review", "completed", "cancelled"}
    review = row.current_review if row.current_review_id else None
    reviewer = bool(active and row.status == "pending_review" and review
                    and review.result == "pending" and review.submitted_revision == row.revision
                    and uid == review.reviewer_user_id)
    no_children = not row.children.filter(deleted_at__isnull=True).exclude(status__in=["completed", "cancelled"]).exists()
    result = {"canEdit": bool(manager and editable), "canDelete": bool(manager and editable),
        "canStart": bool(owner and row.status == "not_started"),
        "canPause": bool(owner and row.status == "in_progress"),
        "canResume": bool(owner and row.status == "paused"),
        "canSaveDraft": bool(owner and editable), "canReply": bool(active and editable),
        "canWorkLog": bool(active and editable), "canAddAttachment": bool(active and editable),
        "canRemind": bool(active and row.status not in {"completed", "cancelled"}),
        "canSubmit": bool(owner and row.status == "in_progress" and row.requires_review and no_children),
        "canComplete": bool(owner and row.status == "in_progress" and not row.requires_review and no_children),
        "canApprove": reviewer, "canReject": reviewer,
        "canWithdraw": bool(active and row.status == "pending_review" and review and uid == review.submitted_by),
        "canCancel": bool(manager and editable), "canReopen": bool(manager and row.status in {"completed", "cancelled"})}
    result["canTransition"] = any(result[key] for key in ("canStart", "canPause", "canResume", "canSubmit", "canComplete", "canApprove", "canReject", "canWithdraw", "canCancel", "canReopen"))
    result["submitDisabledReason"] = ("" if result["canSubmit"] or result["canComplete"] else
        "仅任务负责人可以提交成果，管理员不能代提交" if not owner else
        "请先开始任务" if row.status == "not_started" else
        "请先完成子任务" if not no_children else "当前状态不能提交，请先继续、撤回或重新打开任务")
    return result


def require(request, row, ability):
    if not abilities(request, row).get(ability):
        access.deny("当前身份或任务状态不允许此操作；执行由负责人办理，维护由发布者或管理员办理，审核仅指定审核人", "TASK_ACTION_FORBIDDEN")


def require_action_role(request, row, action):
    uid = request.auth_user_id
    if action in {"start", "pause", "resume", "submit", "complete"} and uid != row.assignee_user_id:
        access.deny("仅任务负责人可以执行或提交，管理员不能代提交", "TASK_ACTION_FORBIDDEN")
    if action in {"cancel", "reopen"} and uid != row.created_by and not access.manages_service(request):
        access.deny("仅任务发布者、系统管理员或服务管理员可以维护", "TASK_ACTION_FORBIDDEN")
