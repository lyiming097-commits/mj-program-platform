"""Attachment access shares project/task locks and preserves submitted evidence."""
from . import access
from .consolidation_projection import projected_snapshot
from .models import PresalesTaskReview, PrivateAttachment
from .services import DomainValidationError

TYPES = {"presales_task", "presales_review"}


def allowed(request, kind, target, write=False):
    task = target.task if kind == "presales_review" else target
    if not access.can_read_project(request, task.project) or task.deleted_at or task.project.deleted_at:
        return False
    if not write:
        return True
    if task.project.status in {"completed", "cancelled"}:
        return False
    if kind == "presales_review":
        return (task.status == "pending_review" and task.current_review_id == target.pk and
                target.result == "pending" and target.reviewer_user_id == request.auth_user_id)
    return task.status not in {"pending_review", "completed", "cancelled"}


def target_access(request, kind, pk, write=False):
    from . import presales_tasks as api
    access.require_management(request)
    review = None
    if kind == "presales_review":
        review = PresalesTaskReview.objects.filter(pk=pk).first()
        if review is None:
            api.fail("审核记录不存在或无权访问", "TASK_REVIEW_NOT_FOUND", 404)
        task_id = review.task_id
    else:
        task_id = pk
    request._presales_detail_access = True
    task = api.locked_task(request, task_id) if write else api.get_task(request, task_id)
    if review:
        qs = PresalesTaskReview.objects.select_for_update() if write else PresalesTaskReview.objects
        review = qs.get(pk=pk)
        review.task = task
    target = review or task
    if not allowed(request, kind, target, write):
        api.fail("任务资料只读或当前账号无权维护", "TASK_ATTACHMENT_READ_ONLY", 409 if write else 404)
    return target


def protected_archive(task, attachment_id):
    return any(attachment_id in projected_snapshot("presales_task_reviews", row.pk, row.snapshot).get("archiveIds", []) for row in task.reviews.all()) or attachment_id in projected_snapshot("presales_tasks", task.pk, task.completion_snapshot).get("archiveIds", [])


def changed(request, kind, target, action, attachment_id):
    from . import presales_tasks as api
    if kind == "presales_task":
        api.save(target, request)
        task = target
    else:
        # Feedback does not change submitted task content or invalidate its snapshot revision.
        api.save(target, request)
        task = target.task
    api.audit(request, task, action, attachmentId=attachment_id, attachmentTarget=kind)
