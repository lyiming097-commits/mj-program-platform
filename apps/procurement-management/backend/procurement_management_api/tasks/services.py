from django.db import transaction
from django.utils import timezone
from ..access.permissions import visible_tasks, require_task_writer
from ..shared.errors import require
from ..shared.services import check_version, get_locked, touch
from ..audit.services import log
from ..demands.services import invalidate, pending_round
from .models import ProcurementTask, TaskArchive, TaskNodeOperation, TaskNodeRecord
from ..attachments.models import Attachment, AttachmentLink


# Public imports retained for existing callers and concurrency tests.
from .intake import install_assignments, review_task, receive_task, request_source_change


@transaction.atomic
def change_assignments(ctx, pk, data):
    ctx.require_business()
    from ..access.reserve_scope import complete_tasks
    task = get_locked(complete_tasks(ctx, ProcurementTask.objects.all()), pk, data["expectedVersion"])
    require(
        not task.received_at and task.status in ["pending_review", "pending_receive"],
        "当前状态不能修改分工",
    )
    install_assignments(ctx, task, data)
    invalidate(task, "采购分工修改")
    task.status = "pending_review"
    touch(task, ctx)
    pending_round(task, ctx)
    log(ctx, task, "assignments_changed")
    return task


def _require_execution_edit(ctx, task, node_id):
    from .execution_modes import require_node
    require_node(task, node_id)
    from .execution_detail import _capabilities

    if TaskArchive.objects.filter(task=task, status="completed").exists():
        require(
            False,
            "已归档任务不可修改",
            code="ARCHIVE_IMMUTABLE",
            status=409,
        )

    require(
        _capabilities(ctx, task, node_id)["canEdit"],
        "当前业务岗位无权编辑此执行节点",
        code="NODE_EDIT_FORBIDDEN",
        status=403,
    )


def require_node_comment(ctx, task, node_id):
    from .execution_modes import require_node
    require_node(task, node_id)
    from .execution_detail import _capabilities

    require(not TaskArchive.objects.filter(task=task, status="completed").exists(),
            "已归档任务不可修改", code="ARCHIVE_IMMUTABLE", status=409)
    require(_capabilities(ctx, task, node_id)["canComment"],
            "当前业务岗位无权发送此节点消息", code="NODE_COMMENT_FORBIDDEN", status=403)


def _link_attachments(task, object_id, attachment_ids, object_type="task-node-record", created_by_user_id=""):
    if not attachment_ids:
        return
    rows = list(Attachment.objects.filter(pk__in=attachment_ids))
    require(len(rows) == len(set(attachment_ids)), "附件不存在或已删除")
    require(all(str(row.ledger_id) == str(task.ledger_id) for row in rows), "不允许跨账套关联附件", code="CROSS_LEDGER")
    AttachmentLink.objects.bulk_create(
        [
            AttachmentLink(
                ledger=task.ledger,
                attachment=row,
                object_type=object_type,
                object_id=object_id,
                created_by_user_id=created_by_user_id or task.updated_by_user_id or task.created_by_user_id,
            )
            for row in rows
        ],
        ignore_conflicts=True,
    )


@transaction.atomic
def update_execution_operation(ctx, pk, operation_id, data):
    task = visible_tasks(ctx).filter(pk=pk).first()
    require(task is not None, "对象不存在或无权访问", code="NOT_FOUND", status=404)
    operation = TaskNodeOperation.objects.select_for_update().filter(task=task, operation_key=str(operation_id)).first()
    if operation is None:
        from .execution_detail import NODE_DEFINITIONS

        operation_key = str(operation_id)
        node_id, _, index = operation_key.partition(":")
        definition = next((item for item in NODE_DEFINITIONS if item[0] == node_id), None)
        require(definition is not None and index.isdigit(), "节点操作不存在或无权访问", code="NOT_FOUND", status=404)
        labels = definition[4]
        position = int(index) - 1
        require(0 <= position < len(labels), "节点操作不存在或无权访问", code="NOT_FOUND", status=404)
        operation = TaskNodeOperation.objects.create(
            ledger=task.ledger,
            task=task,
            node_id=node_id,
            operation_key=operation_key,
            operation_label=labels[position],
            created_by_user_id=ctx.user_id,
        )
    _require_execution_edit(ctx, task, operation.node_id)
    check_version(operation, data["expectedVersion"])
    operation.owner_user_id = data.get("ownerUserId", operation.owner_user_id)
    operation.owner_name = ""
    if operation.owner_user_id:
        employee = ctx.employee(operation.owner_user_id)
        operation.owner_name = str(employee.get("rawName") or employee.get("name") or "")
    operation.result_object = data.get("resultObject")
    operation.status = data["status"]
    operation.note = data.get("note", "")
    operation.row_version += 1
    operation.updated_by_user_id = ctx.user_id
    operation.save()
    log(ctx, task, "execution_operation", {"nodeId": operation.node_id, "operationId": str(operation.pk), "status": operation.status})
    return operation


@transaction.atomic
def create_node_record(ctx, pk, data):
    task = ProcurementTask.objects.filter(pk__in=visible_tasks(ctx).values('pk')).select_for_update(no_key=True).filter(pk=pk).first()
    require(task, "任务不存在或无权访问", status=404)
    from .models import TaskFlowCommand
    from ..shared.services import signature
    operation_id = data.get("operationId")
    digest = signature({"action": "node-record", "user": ctx.user_id, "data": data})
    previous = TaskFlowCommand.objects.filter(task=task, operation_id=operation_id).first() if operation_id else None
    if previous:
        require(previous.signature == digest, "操作 ID 已被其他内容使用", code="IDEMPOTENCY_CONFLICT", status=409)
        return TaskNodeRecord.objects.get(pk=previous.result["id"])
    check_version(task, data["expectedVersion"])
    if data.get("kind", "note") in {"note", "chat"}:
        require_node_comment(ctx, task, data["nodeId"])
    else:
        _require_execution_edit(ctx, task, data["nodeId"])
    require(data.get("kind", "note") not in {
        "assembly-plan", "assembly-delivery", "assembly-inspection", "assembly-manual-completion", "preparation", "preparation-update", "technical",
    }, "业务记录必须通过对应办理接口创建")
    row = TaskNodeRecord.objects.create(
        ledger=task.ledger,
        task=task,
        node_id=data["nodeId"],
        kind=data.get("kind", "note"),
        note=data.get("note", ""),
        result_object=data.get("resultObject") or {},
        created_by_user_id=ctx.user_id,
    )
    _link_attachments(task, row.pk, data.get("attachmentIds", []), created_by_user_id=ctx.user_id)
    touch(task, ctx)
    log(ctx, task, "execution_node_record", {"nodeId": data["nodeId"], "recordId": str(row.pk)})
    if operation_id:
        TaskFlowCommand.objects.create(ledger=task.ledger, task=task, operation_id=operation_id, signature=digest, result={"id": str(row.pk)}, created_by_user_id=ctx.user_id)
    return row


@transaction.atomic
def archive_task(ctx, pk, data):
    from .models import TaskFlowCommand
    from ..shared.services import signature
    from ..catalogs.models import Ledger
    visible = visible_tasks(ctx).filter(pk=pk).first()
    require(visible, "任务不存在或无权访问", status=404)
    Ledger.objects.select_for_update().get(pk=visible.ledger_id)
    task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=pk)
    operation_id = data.get("operationId")
    digest = signature({"action": "archive", "user": ctx.user_id, "data": data})
    previous = TaskFlowCommand.objects.filter(task=task, operation_id=operation_id).first() if operation_id else None
    if previous:
        require(previous.signature == digest, "操作 ID 已被其他内容使用", code="IDEMPOTENCY_CONFLICT", status=409)
        return TaskArchive.objects.get(pk=previous.result["id"])
    check_version(task, data["expectedVersion"])
    _require_execution_edit(ctx, task, "archive")
    if data["status"] == "completed":
        from .receipts import receipt_summary
        require(receipt_summary(task)["pending"] == 0, "尚有产品未接收，不能完成整单归档", code="PRODUCTS_NOT_RECEIVED", status=409)
        from .archive_checks import evaluate
        checks = evaluate(task)
        require(all(row["done"] for row in checks), "归档检查尚未全部通过，请补齐采购、仓库、结算资料", code="ARCHIVE_CHECKS_INCOMPLETE", status=409)
        data = {**data, "checklist": checks}
    row = TaskArchive.objects.select_for_update().filter(task=task).first()
    if row:
        require(
            row.status != "completed",
            "已归档任务不可修改",
            code="ARCHIVE_IMMUTABLE",
            status=409,
        )
        check_version(row, data.get("archiveVersion") or row.row_version)
        row.checklist = data.get("checklist", [])
        row.conclusion = data.get("conclusion", "")
        row.status = data["status"]
        row.archived_by_user_id = ctx.user_id if data["status"] == "completed" else row.archived_by_user_id
        row.archived_at = timezone.now() if data["status"] == "completed" else row.archived_at
        row.row_version += 1
        row.updated_by_user_id = ctx.user_id
        row.save()
    else:
        row = TaskArchive.objects.create(
            ledger=task.ledger,
            task=task,
            checklist=data.get("checklist", []),
            conclusion=data.get("conclusion", ""),
            status=data["status"],
            archived_by_user_id=ctx.user_id if data["status"] == "completed" else "",
            archived_at=timezone.now() if data["status"] == "completed" else None,
            created_by_user_id=ctx.user_id,
        )
    _link_attachments(task, row.pk, data.get("attachmentIds", []), "task-archive", ctx.user_id)
    if task.execution_mode in {"direct_purchase", "mixed"} and row.status == "completed":
        task.status = "completed"
    touch(task, ctx)
    log(ctx, task, "archive", {"archiveId": str(row.pk), "status": row.status})
    if operation_id:
        TaskFlowCommand.objects.create(ledger=task.ledger, task=task, operation_id=operation_id,
                                       signature=digest, result={"id": str(row.pk)}, created_by_user_id=ctx.user_id)
    return row
