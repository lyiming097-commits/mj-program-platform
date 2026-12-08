"""Recognize a proposed completion date without changing the task stage."""
from datetime import date
import hashlib
import json
import uuid
from html import escape

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from . import views
from .daily_summary import BEIJING
from .models import FeedbackDeadlineExtension, FeedbackItem, FeedbackNotification, FeedbackProcessRecord, FeedbackReminderOperation
from .org_client import AuthOrgClientError, get_auth_organization_snapshot
from .reminder_calendar import due_morning, supervisor_ids


def eligible(item):
    return (not item.deleted_at and item.workflow_status == "active"
            and item.workflow_stage == "processing" and not item.pending_abort_record_id)


def serialized(item, user_id, *, organization=None):
    pending = item.deadline_extensions.filter(status="pending").first()
    can_approve = bool(pending and user_id == item.creator_user_id)
    leader_eligible = bool(pending and timezone.now() >= due_morning(pending.created_at))
    if pending and not can_approve and user_id != item.assignee_user_id and leader_eligible:
        departments, employees, _ = organization or get_auth_organization_snapshot()
        can_approve = user_id in supervisor_ids(item.assignee_user_id, departments, employees)
    return {"supported": True, "pending": ({
        "id": str(pending.pk), "date": pending.requested_date.isoformat(),
        "originalDate": pending.original_date.isoformat() if pending.original_date else "",
        "createdAt": pending.created_at.isoformat(), "revision": str(pending.revision),
        "rejectionReason": pending.rejection_reason,
    } if pending else None), "canRequest": eligible(item) and user_id == item.assignee_user_id and not pending,
        "canApprove": eligible(item) and can_approve,
        "canReject": eligible(item) and bool(pending and user_id == item.creator_user_id)}


@csrf_exempt
@require_http_methods(["GET", "POST"])
def deadline_extensions(request, item_id):
    denied = views._ensure_app_access(request)
    if denied is not None:
        return denied
    user_id, name = views._request_identity(request)
    actor_id = str(getattr(request, "auth_actor_user_id", "") or user_id)
    try:
        if request.method == "GET":
            item = FeedbackItem.objects.filter(pk=item_id, deleted_at__isnull=True).first()
            if not item:
                return views._error("任务不存在", status=404, code="ITEM_NOT_FOUND")
            return JsonResponse(serialized(item, user_id))
        payload = views._body(request)
        if not isinstance(payload, dict):
            return views._error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        try:
            request_id = uuid.UUID(str(payload.get("requestId", "")))
        except (ValueError, TypeError, AttributeError):
            return views._error("缺少有效操作编号，请重新打开", status=400, code="INVALID_REQUEST_ID")
        action = payload.get("action")
        if action not in ("request", "approve", "reject"):
            return views._error("延期操作无效", status=400, code="INVALID_EXTENSION_ACTION")
        note = payload.get("reason", "")
        if not isinstance(note, str) or len(note) > 2000 or "\x00" in note or any(0xD800 <= ord(c) <= 0xDFFF for c in note):
            return views._error("说明不能超过2000字", status=400, code="INVALID_EXTENSION_REASON")
        if action == "reject" and not note.strip():
            return views._error("请填写暂不认可的原因", status=400, code="EXTENSION_REASON_REQUIRED")
        proposed = None
        if action == "request":
            raw = payload.get("date")
            try:
                proposed = date.fromisoformat(raw) if isinstance(raw, str) and len(raw) == 10 else None
            except ValueError:
                pass
            if not proposed:
                return views._error("请填写有效的预计完成日期", status=400, code="INVALID_EXTENSION_DATE")
        fingerprint = hashlib.sha256(json.dumps([user_id, payload], sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        with transaction.atomic():
            item = FeedbackItem.objects.select_for_update().filter(pk=item_id).first()
            if not item:
                return views._error("任务不存在", status=404, code="ITEM_NOT_FOUND")
            receipt = FeedbackReminderOperation.objects.filter(pk=request_id).first()
            if receipt:
                if receipt.item_id != item.pk or receipt.actor_id != actor_id or receipt.fingerprint != fingerprint:
                    return views._error("操作编号已用于其他请求", status=409, code="REQUEST_CONFLICT")
                return JsonResponse({"ok": True, "replayed": True, "extension": serialized(item, user_id),
                    "item": views._serialize_feedback_item(item, include_html=True, request_user_id=user_id)})
            if not eligible(item):
                return views._error("任务已结束或不在处理中，请刷新", status=409, code="EXTENSION_STALE")
            if str(payload.get("expectedUpdatedAt", "")) != item.updated_at.isoformat():
                return views._error("任务已更新，请刷新后重新核对", status=409, code="EXTENSION_STALE")
            pending = item.deadline_extensions.select_for_update().filter(status="pending").first()
            before = views._feedback_history_values(item)
            now = timezone.now()
            if action == "request":
                if user_id != item.assignee_user_id:
                    return views._error("只有当前负责人可以申请延期", status=403, code="EXTENSION_FORBIDDEN")
                if pending:
                    return views._error("已有延期日期待认可", status=409, code="EXTENSION_PENDING")
                approved = item.deadline_extensions.filter(status="approved").order_by("-pk").first()
                original = approved.requested_date if approved else item.expected_completion_date
                if proposed < now.astimezone(BEIJING).date() or (original and proposed <= original):
                    return views._error("新日期须晚于当前截止日期，且不能早于今天", status=400, code="INVALID_EXTENSION_DATE")
                pending = FeedbackDeadlineExtension.objects.create(item=item, requested_date=proposed,
                    original_date=original, requested_by=user_id, created_at=now)
                label, record_action = "申请延期", "extension_requested"
            else:
                if not pending or str(pending.pk) != str(payload.get("extensionId")) or str(pending.revision) != str(payload.get("revision")):
                    return views._error("延期申请已更新，请刷新", status=409, code="EXTENSION_STALE")
                rights = serialized(item, user_id)
                if not rights["canApprove"] or (action == "reject" and not rights["canReject"]):
                    return views._error("当前账号无权认可该延期日期", status=403, code="EXTENSION_FORBIDDEN")
                if action == "approve":
                    pending.status, pending.decided_by, pending.decided_at = "approved", user_id, now
                    # The expected date is the initiator's original requirement;
                    # the approved estimate is tracked independently.
                    item.estimated_completion_date = pending.requested_date
                    label, record_action = "认可延期", "extension_approved"
                else:
                    pending.rejection_reason = note.strip()
                    label, record_action = "暂不认可延期", "extension_rejected"
                pending.revision += 1
                pending.save()
                if action == "approve":
                    FeedbackNotification.objects.filter(item_id=item.pk, action="task_reminder", status="pending", attempts=0).update(status="cancelled")
            item.updated_at = now
            item.save(update_fields=["estimated_completion_date", "updated_at"])
            content = f"{label}：{pending.requested_date}" + (f"\n{note.strip()}" if note.strip() else "")
            FeedbackProcessRecord.objects.create(item=item, action=record_action, from_stage=item.workflow_stage,
                to_stage=item.workflow_stage, content_text=content, content_html="<p>" + escape(content).replace("\n", "<br>") + "</p>",
                actor_user_id=user_id, actor_name=name)
            views._create_feedback_history(item, "update", request, before=before,
                after={**views._feedback_history_values(item), "延期处理": content}, notify=False)
            FeedbackReminderOperation.objects.create(request_id=request_id, item=item, actor_id=actor_id, fingerprint=fingerprint)
            return JsonResponse({"ok": True, "extension": serialized(item, user_id),
                "item": views._serialize_feedback_item(item, include_html=True, request_user_id=user_id)})
    except IntegrityError:
        return views._error("延期申请或操作编号已变化，请重新读取", status=409, code="EXTENSION_CONFLICT")
    except AuthOrgClientError as exc:
        return views._org_error(exc)
