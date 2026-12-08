import hashlib
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from ..attachments.storage import store_file, cleanup_files
from ..audit.services import log
from ..catalogs.models import Ledger
from ..shared.errors import require
from ..shared.services import check_version, number, same_ledger, signature, touch
from .models import ReminderTask, ReminderCommand
from .permissions import (
    NODE_CATALOGS, node_catalog, can_complete, can_create, person_name, recipient_candidates,
    reminder_for, source_for, source_identity,
)


def file_signatures(files):
    result = []
    for file in files:
        require(0 < file.size <= settings.PROCUREMENT_ATTACHMENT_MAX_BYTES, "附件为空或超过大小限制")
        digest = hashlib.sha256()
        for chunk in file.chunks():
            digest.update(chunk)
        file.seek(0)
        result.append({"filename": file.name, "size": file.size, "sha256": digest.hexdigest()})
    return result


def command_digest(ctx, action, data, files=()):
    return signature({"action": action, "user": ctx.user_id, "actor": ctx.actor_user_id,
                      "data": data, "files": list(files)})


def lock_ledger(ledger_id):
    ledger = Ledger.objects.select_for_update().filter(pk=ledger_id, enabled=True).first()
    require(ledger is not None, "请选择一个有效账套后操作", code="LEDGER_REQUIRED", status=400)
    return ledger


def replay(ctx, ledger, data, digest):
    previous = ReminderCommand.objects.filter(ledger=ledger, operation_id=data["operationId"]).first()
    if previous:
        require(previous.signature == digest, "操作 ID 已被其他内容使用", code="IDEMPOTENCY_CONFLICT", status=409)
        return reminder_for(ctx, previous.reminder_id)
    return None


def save_command(ctx, ledger, data, digest, reminder):
    ReminderCommand.objects.create(ledger=ledger, operation_id=data["operationId"], signature=digest,
                                   reminder=reminder, created_by_user_id=ctx.user_id)


def create(ctx, data, files=()):
    digest = command_digest(ctx, "create", data, file_signatures(files))
    written_paths = []
    try:
        with transaction.atomic():
            ledger = lock_ledger(data["ledgerId"])
            kind, source = source_for(ctx, data, lock=True)
            same_ledger(source, ledger.pk)
            previous = replay(ctx, ledger, data, digest)
            if previous:
                return previous
            require(can_create(source), "已完成或已撤销的单据不能发起催办")
            require(data["nodeKey"] in node_catalog(kind, source), "请选择有效的采购节点")
            candidates = recipient_candidates(ctx, kind, source)
            recipient = next((row for row in candidates if row["userId"] == data["recipientUserId"]), None)
            require(recipient is not None, "接收人必须在职并有采购应用权限", code="RECIPIENT_NOT_ELIGIBLE")
            require(data["content"].strip() or files, "请填写催办内容或上传附件")
            deadline = (source.confirmed_delivery_date or source.required_delivery_date) if kind == "task" else source.required_date
            require(not data["dueDate"] or not deadline or data["dueDate"] <= deadline,
                    f"催办办结时间不能晚于关联单据交期 {deadline}")
            reminder = ReminderTask.objects.create(
                ledger=ledger, number=number("CG-URGE"), **({"task": source} if kind == "task" else {"purchase_order": source}),
                node_key=data["nodeKey"], sender_user_id=ctx.user_id, sender_name=person_name(ctx, ctx.user_id),
                recipient_user_id=recipient["userId"], recipient_name=recipient["name"],
                content=data["content"].strip() or "见附件", due_date=data["dueDate"], created_by_user_id=ctx.user_id,
            )
            for file in files:
                store_file(ctx, reminder, "reminder", file, written_paths)
            detail = {"reminderId": str(reminder.pk), "number": reminder.number, "nodeKey": reminder.node_key,
                      "recipientUserId": reminder.recipient_user_id, "recipientName": reminder.recipient_name,
                      "content": reminder.content}
            log(ctx, reminder, "create_reminder", detail)
            log(ctx, source, "create_reminder", detail)
            save_command(ctx, ledger, data, digest, reminder)
        return reminder
    except BaseException:
        cleanup_files(written_paths)
        raise


def complete(ctx, pk, data):
    digest = command_digest(ctx, f"complete:{pk}", data)
    with transaction.atomic():
        ledger = lock_ledger(data["ledgerId"])
        reminder = reminder_for(ctx, pk, lock=True)
        same_ledger(reminder, ledger.pk)
        previous = replay(ctx, ledger, data, digest)
        if previous:
            return previous
        require(reminder.status == "open", "该催办已办结，请重新加载", code="ALREADY_COMPLETED", status=409)
        require(can_complete(ctx, reminder), "需要采购应用权限才能办结催办", code="REMINDER_RECIPIENT_REQUIRED", status=403)
        check_version(reminder, data["expectedVersion"])
        reminder.status, reminder.completed_at = "done", timezone.now()
        reminder.completed_by_user_id = ctx.user_id
        reminder.completed_by_name = person_name(ctx, ctx.user_id)
        reminder.completion_note = data["note"]
        touch(reminder, ctx)
        detail = {"reminderId": str(reminder.pk), "number": reminder.number, "note": reminder.completion_note,
                  "completedByUserId": ctx.user_id, "completedByName": reminder.completed_by_name}
        log(ctx, reminder, "complete_reminder", detail)
        _, source = source_for(ctx, source_identity(reminder))
        log(ctx, source, "complete_reminder", detail)
        save_command(ctx, ledger, data, digest, reminder)
        return reminder
