"""Project discussion uses project visibility, independently of content-edit roles."""
from django.db import transaction
from django.db.models import Count, Max, OuterRef, Q, Subquery
from django.utils import timezone
from rest_framework import serializers

from .models import DevelopmentProject, ProjectComment, ProjectCommentAcceptance
from .locking import lock_project
from ..access.permission_service import scope_project_queryset, request_has_permission
from ..catalogs.comment_services import ProductCommentService
from ..shared.authentication import raw_request
from ..shared.audit import record_audit_change
from ..shared.exceptions import DomainError
from ..shared.services import actor_id, actor_name, actor_context


SUMMARY_FIELDS = {
    "count": Count("id", distinct=True),
    "latest": Max("id"),
    "accepted": Count("acceptances", distinct=True),
    "last_accept": Max("acceptances__id"),
    "acknowledged": Count("id", filter=Q(acknowledged_at__isnull=False), distinct=True),
}


class CommentCreateSerializer(serializers.Serializer):
    content = serializers.CharField(max_length=2000, allow_blank=False, trim_whitespace=True)


def visible_project(request, project_id, *, lock=False):
    source = raw_request(request)
    if lock:
        project = lock_project(project_id)
        # Discard pre-lock role/participant snapshots: revocations must win after waiting.
        source.__dict__.pop("_dev_management_access_context", None)
    if not request_has_permission(source, "project.view"):
        raise DomainError("无权查看项目留言", code="PROJECT_COMMENT_FORBIDDEN", status_code=403)
    row = scope_project_queryset(source, DevelopmentProject.objects.filter(pk=project_id, deleted_at__isnull=True)).first()
    if row is None:
        raise DomainError("项目不存在或无权访问", code="PROJECT_NOT_FOUND", status_code=404)
    return project if lock else row


def active_comments(project_id):
    return ProjectComment.objects.filter(project_id=project_id, deleted_at__isnull=True)


def summary_values(values):
    count = int(values.get("count") or 0)
    acknowledged = int(values.get("acknowledged") or 0)
    revision = ProductCommentService.state_revision(
        count, values.get("latest"), values.get("accepted"), values.get("last_accept"))
    return {"count": count, "unacknowledgedCount": count - acknowledged,
            "revision": f"{revision}:{acknowledged}"}


def summary(project):
    if hasattr(project, "_comment_count"):
        current = summary_values({key: getattr(project, f"_comment_{key}") for key in SUMMARY_FIELDS})
    else:
        current = summary_values(active_comments(project.pk).aggregate(**SUMMARY_FIELDS))
    # Handover changes workflow permissions even when the comments are unchanged.
    current["revision"] += f":{project.owner_user_id}"
    return current


def annotate_summaries(queryset):
    rows = active_comments(OuterRef("pk")).order_by().values("project_id").annotate(**SUMMARY_FIELDS)
    return queryset.annotate(**{f"_comment_{key}": Subquery(rows.values(key)[:1]) for key in SUMMARY_FIELDS})


def response_state(project):
    current = summary(project)
    return {"commentCount": current["count"], "unacknowledgedCount": current["unacknowledgedCount"],
            "revision": current["revision"]}


def payload(row, project, request):
    identity = actor_id(request)
    acceptors = [{"userId": item.acceptor_user_id, "name": item.acceptor_name_snapshot,
                  "acceptedAt": item.accepted_at.isoformat()} for item in row.acceptances.all()]
    own = identity == row.author_user_id
    is_owner = bool(identity and identity == project.owner_user_id)
    can_complete = bool(own and (is_owner or acceptors))
    accepted_by_me = any(item["userId"] == identity for item in acceptors)
    return {"id": row.pk, "projectId": project.pk, "content": row.content,
            "authorUserId": row.author_user_id, "authorName": row.author_name_snapshot,
            "createdAt": row.created_at.isoformat(), "isOwn": own,
            "acceptors": acceptors, "acceptedByMe": accepted_by_me,
            "status": "accepted" if acceptors else "pending",
            "acknowledgedAt": row.acknowledged_at.isoformat() if row.acknowledged_at else None,
            "canAcknowledge": can_complete and not row.acknowledged_at,
            "canAccept": is_owner and not own and not accepted_by_me,
            "canComplete": can_complete,
            "canDelete": own or getattr(raw_request(request), "auth_can_use_system_admin", False) is True}


def audit(request, project, comment, action, before=None):
    after = {"projectId": project.pk, "name": project.name, "content": comment.content,
             "author": {"id": comment.author_user_id, "label": comment.author_name_snapshot},
             "acceptors": [{"userId": a.acceptor_user_id, "name": a.acceptor_name_snapshot,
                            "acceptedAt": a.accepted_at} for a in comment.acceptances.all()],
             "acknowledgedAt": comment.acknowledged_at, "deletedAt": comment.deleted_at}
    record_audit_change(request, object_type="project_comment", object_id=comment.pk,
                        object_label_snapshot=project.name, action=action, summary=project.name, before=before, after=after)


@transaction.atomic
def create(request, project_id, data):
    project = visible_project(request, project_id, lock=True)
    context = actor_context(request)
    comment = ProjectComment.objects.create(project=project, content=data["content"],
        author_user_id=actor_id(request)[:64], author_name_snapshot=actor_name(request)[:128],
        author_actor_user_id=context["actor_user_id"][:64])
    audit(request, project, comment, "create")
    return {"ok": True, "item": payload(comment, project, request), **response_state(project)}


@transaction.atomic
def mutate(request, project_id, comment_id, operation):
    project = visible_project(request, project_id, lock=True)
    comment = active_comments(project.pk).select_for_update().filter(pk=comment_id).first()
    if comment is None:
        raise DomainError("留言不存在或已移除", code="PROJECT_COMMENT_NOT_FOUND", status_code=404)
    before = payload(comment, project, request)
    identity = actor_id(request)
    deleted = operation in ("complete", "delete")
    if operation == "accept":
        if identity != project.owner_user_id or identity == comment.author_user_id:
            raise DomainError("仅当前项目负责人可受理他人的留言", code="PROJECT_COMMENT_ACCEPT_FORBIDDEN", status_code=403)
        _, changed = ProjectCommentAcceptance.objects.get_or_create(comment=comment, acceptor_user_id=identity,
            defaults={"acceptor_name_snapshot": actor_name(request)[:128], "acceptor_actor_user_id": actor_context(request)["actor_user_id"][:64]})
    elif operation == "acknowledge":
        if not before["isOwn"]:
            raise DomainError("只有留言者可以标记已知晓", code="PROJECT_COMMENT_ACKNOWLEDGE_FORBIDDEN", status_code=403)
        if not before["canAcknowledge"] and not comment.acknowledged_at:
            raise DomainError("留言尚未受理", code="PROJECT_COMMENT_NOT_ACCEPTED", status_code=409)
        changed = before["canAcknowledge"]
        if changed:
            comment.acknowledged_at = timezone.now()
            comment.save(update_fields=["acknowledged_at"])
    elif operation == "complete":
        if not before["isOwn"]:
            raise DomainError("只有留言者可以确认完成", code="PROJECT_COMMENT_COMPLETE_FORBIDDEN", status_code=403)
        if not before["canComplete"]:
            raise DomainError("留言尚未受理", code="PROJECT_COMMENT_NOT_ACCEPTED", status_code=409)
        changed = True
    elif operation == "delete":
        if not before["canDelete"]:
            raise DomainError("无权删除该留言", code="PROJECT_COMMENT_DELETE_FORBIDDEN", status_code=403)
        changed = True
    else:
        raise ValueError(f"Unknown project comment operation: {operation}")
    if deleted:
        comment.deleted_at = timezone.now()
        comment.save(update_fields=["deleted_at"])
    if changed:
        audit(request, project, comment, operation, before)
    return {"ok": True, "item": payload(comment, project, request), "changed": changed,
            "deleted": deleted, **response_state(project)}
