"""Append-only reminder replies, with a receipt on the exact inbox event."""
import hashlib
import html
import json
import uuid

from django.db import transaction
from django.utils import timezone

from .models import TaskItem, TaskProcessRecord, TaskReminder, TaskWorkspace
from .task_permissions import TaskDomainError, can_accept_task
from .task_reminder_schedule import SCHEDULE_KINDS
from .task_timeline_periods import TERMINAL_STAGES


def can_respond(api, request, workspace, task):
    return (task.record_origin == "local" and task.is_task and not task.is_deleted
            and task.workflow_stage not in TERMINAL_STAGES
            and api.can_view_task(request, task, workspace)
            and can_accept_task(request, task, workspace)
            and api._task_process_action_authorized(task, request, TaskProcessRecord.ACTION_PROGRESS))


def respond(api, request, workspace, payload, org_revision):
    from .task_reminders import positive_id

    reminder_id = positive_id(payload.get("id"))
    try:
        request_id = str(uuid.UUID(str(payload.get("requestId", ""))))
    except (ValueError, TypeError, AttributeError):
        raise TaskDomainError("回应编号无效，请重新打开提醒", code="INVALID_REMINDER_REQUEST") from None
    choice, content = payload.get("response"), payload.get("content", "")
    if (choice not in ("on_time", "progress") or not isinstance(content, str) or len(content) > 10000
            or any(char == "\x00" or 0xD800 <= ord(char) <= 0xDFFF for char in content)):
        raise TaskDomainError("请选择回应方式，说明不超过 10000 字", code="INVALID_REMINDER_RESPONSE")
    content = content.strip()
    fingerprint = hashlib.sha256(json.dumps([choice, content], ensure_ascii=False).encode()).hexdigest()
    viewer, actor = api.request_user_id(request), api.request_actor_id(request)
    with transaction.atomic():
        workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
        api._refresh_directory_mutation(request, {"orgRevision": org_revision}, org_revision)
        # Existing content writes lock workspace -> task. Keep the same order.
        candidate = TaskReminder.objects.filter(pk=reminder_id, recipient_user_id=viewer).first()
        if not candidate:
            raise TaskDomainError("提醒不存在或已失效", code="REMINDER_NOT_FOUND", status=404)
        task = api._task_queryset().select_for_update(of=("self",)).filter(pk=candidate.task_id).first()
        if not task or not api.can_view_task(request, task, workspace):
            raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
        reminder = TaskReminder.objects.select_for_update().get(pk=candidate.pk)
        prior = reminder.response_data
        if prior:
            if (prior.get("requestId") != request_id or prior.get("fingerprint") != fingerprint
                    or prior.get("actorId") != actor):
                raise TaskDomainError("此提醒已经回应，请刷新查看", code="REMINDER_ALREADY_RESPONDED", status=409)
            return {"ok": True, "changed": False, "recordId": prior.get("recordId"), "replayed": True}
        if reminder.kind not in SCHEDULE_KINDS or reminder.scheduled_role != "assignee" or not can_respond(api, request, workspace, task):
            raise TaskDomainError("当前任务不允许登记进度", code="REMINDER_RESPONSE_FORBIDDEN", status=403)
        from .task_reminders import active_reminders
        if not active_reminders(viewer).filter(pk=reminder.pk).exists():
            raise TaskDomainError("任务期限、负责人或提醒已变化，请刷新", code="REMINDER_STALE", status=409)
        from .task_reminder_schedule import reminder_requires_progress
        if reminder_requires_progress(reminder) and not content:
            raise TaskDomainError("请填写当前进展及能否按时完成的说明", code="REMINDER_PROGRESS_REQUIRED")
        # The unified progress dialog may submit no explanation at optional
        # checkpoints. Retain the original payload fingerprint for old retries.
        response_choice = "progress" if content else "on_time"
        remaining = (reminder.deadline_date - reminder.milestone_date).days
        timing = f"{remaining} 天节点" if remaining > 0 else "到期节点" if remaining == 0 else f"逾期 {-remaining} 天节点"
        heading = timing + "：" + (("确认可按时完成" if remaining > 0 else "确认当前进展")
            if response_choice == "on_time" else "登记进展")
        if reminder.deadline_date != task.estimated_completion_date:
            heading += (f"\n触发时要求完成日期：{reminder.deadline_date.isoformat()}；"
                        f"当前要求完成日期：{task.estimated_completion_date.isoformat() if task.estimated_completion_date else '未设置'}")
        text = heading + ("\n" + content if content else "")
        task.version += 1
        task.actor_user_id = actor
        task.save(update_fields=["version", "actor_user_id", "updated_at"])
        current_state = api._task_workflow_state(task)
        record = api._create_task_process_record(task, request, action=TaskProcessRecord.ACTION_PROGRESS,
            from_stage=current_state, to_stage=current_state,
            content_html="<p>" + html.escape(text).replace("\n", "<br>") + "</p>", content_text=text)
        now = timezone.now()
        reminder.dismissed_at = reminder.read_at = now
        reminder.dismissed_actor_user_id = reminder.read_actor_user_id = actor
        reminder.response_data = {"requestId": request_id, "fingerprint": fingerprint,
            "actorId": actor, "recordId": str(record.pk), "response": response_choice, "respondedAt": now.isoformat()}
        reminder.save(update_fields=["dismissed_at", "read_at", "dismissed_actor_user_id",
                                    "read_actor_user_id", "response_data"])
        api.bump_workspace_revision(workspace, actor_id=actor)
        return {"ok": True, "changed": True, "record": api._serialize_task_process_record(record),
                "revision": str(workspace.revision), "version": task.version}
