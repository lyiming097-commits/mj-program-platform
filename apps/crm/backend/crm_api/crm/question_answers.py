from __future__ import annotations

import json
import re

from django.db import transaction
from django.core.exceptions import RequestDataTooBig
from django.db.models import Count, Exists, OuterRef, Q, Subquery
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmQuestionAnswer, CrmQuestionAnswerComment
from .views import _actor_profile, _crm_request_context, _record_crm_history
from .question_answer_rich_text import MAX_REPLY_PAYLOAD_SIZE, sanitize_reply_html


def _access(request, *, write=False):
    context = _crm_request_context(request)
    if not context.get("can_access_crm"):
        return JsonResponse({"error": "当前账号没有CRM访问权限"}, status=403)
    if write and not context.get("is_admin"):
        return JsonResponse({"error": "只有CRM管理员及以上可以维护一问一答"}, status=403)
    return None


def _payload(request, *, max_size=250_000):
    try:
        body = request.body
    except RequestDataTooBig as exc:
        raise ValueError("提交内容过长") from exc
    if len(body) > max_size:
        raise ValueError("提交内容过长")
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("提交内容格式不正确") from exc
    if not isinstance(data, dict):
        raise ValueError("提交内容格式不正确")
    return data


def _text(value, label, limit, *, required=True):
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(f"请填写{label}")
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f"{label}最多{limit}字")
    return value


def _permissions(request, item):
    user_id = str(getattr(request, "auth_user_id", "") or "")
    admin = bool(_crm_request_context(request).get("is_admin"))
    return {
        "canEditQuestion": admin or bool(user_id and item.created_by == user_id),
        "canDelete": admin or bool(user_id and item.created_by == user_id),
        "canComment": admin or not item.assigned_to or item.assigned_to == user_id,
    }


def _serialize(item, *, detail=False, request=None):
    discussion = _discussion(request, item) if detail and request is not None else None
    count = discussion["total"] if discussion is not None else getattr(item, "comment_count", 0)
    preview_items = (discussion["pinned"]["items"] or discussion["regular"]["items"]) if discussion and "pinned" in discussion else (discussion or {}).get("items", [])
    preview = preview_items[0]["body"] if preview_items else getattr(item, "latest_reply", "") or ""
    result = {
        "id": str(item.id), "question": item.question,
        "answerPreview": re.sub(r"\s+", " ", preview).strip()[:120],
        "sortOrder": item.sort_order, "revision": item.revision,
        "updatedByName": item.updated_by_name,
        "updatedAt": timezone.localtime(item.updated_at).isoformat(),
        "createdBy": item.created_by, "createdByName": item.created_by_name,
        "createdAt": timezone.localtime(item.created_at).isoformat(),
        "status": "已解答" if count else "待解答",
        "commentCount": count,
    }
    if discussion is not None:
        from .question_answer_library import file_data, material_data, ranked, workflow_status
        from ..models import CrmQaMaterial
        result["permissions"] = _permissions(request, item)
        result["discussion"] = discussion
        latest = item.comments.filter(is_deleted=False).order_by("-created_at", "-id").first()
        result.update(
            description=item.description, categoryId=str(item.category_id or ""),
            category=item.category.name if item.category else "未分类", assignedTo=item.assigned_to,
            assignedToName=item.assigned_to_name, attachments=[file_data(file) for file in item.attachments.all()],
            satisfaction=item.satisfaction, workflowStatus=workflow_status(item),
            isTypical=item.is_typical, typicalTitle=item.typical_title, latestCommentId=str(latest.id) if latest else "",
        )
        user_id = str(getattr(request, "auth_user_id", "") or "")
        result["permissions"].update(
            canConfirm=bool(latest and item.created_by == user_id and not item.satisfaction),
            canPromote=bool(latest and item.satisfaction == "satisfied" and not item.is_typical and
                            (latest.created_by == user_id or _crm_request_context(request).get("is_admin"))),
        )
        references = ranked(CrmQaMaterial.objects.filter(is_deleted=False).select_related("category", "attachment"),
                            f"{item.question} {item.description}", ["title"], ["title", "content", "summary", "tags"])
        result["references"] = [material_data(request, row) for row in references[:5]]
    return result


def _serialize_comment(request, item, parent):
    return {
        "id": str(item.id), "body": item.body, "bodyHtml": item.body_html,
        "createdBy": item.created_by,
        "createdByName": item.created_by_name,
        "createdAt": timezone.localtime(item.created_at).isoformat(),
        "isQuestioner": item.created_by == parent.created_by,
        "isPinned": item.is_pinned,
        "sources": [{"id": str(source.id), "title": source.title, "isDeleted": source.is_deleted} for source in item.sources.all()],
        "canPin": _permissions(request, parent)["canEditQuestion"],
        "canDelete": bool(_crm_request_context(request).get("is_admin") or item.created_by == str(getattr(request, "auth_user_id", ""))),
    }


def _comments_page(request, parent, page, group=None):
    rows = parent.comments.filter(is_deleted=False).prefetch_related("sources")
    if group in ("pinned", "regular"):
        rows = rows.filter(is_pinned=group == "pinned")
    total = rows.count()
    pages = max(1, (total + 19) // 20)
    page = min(page, pages)
    return {"items": [_serialize_comment(request, row, parent) for row in rows[(page - 1) * 20:page * 20]], "total": total, "page": page, "totalPages": pages}


def _discussion(request, parent):
    # Keep the existing combined response for older callers during deployment.
    if request.GET.get("grouped") != "1":
        return _comments_page(request, parent, 1)
    pinned = _comments_page(request, parent, 1, "pinned")
    regular = _comments_page(request, parent, 1, "regular")
    return {"pinned": pinned, "regular": regular, "total": pinned["total"] + regular["total"]}


def _conflict(item, data):
    revision = data.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision != item.revision:
        return JsonResponse({"error": "该问题已被其他人修改，请刷新后再操作", "code": "REVISION_CONFLICT"}, status=409)
    return None


@csrf_exempt
@require_http_methods(["GET", "POST"])
def question_answers(request):
    denied = _access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        try:
            page = max(1, min(int(request.GET.get("page", 1)), 100_000))
        except (ValueError, TypeError):
            return JsonResponse({"error": "页码格式不正确"}, status=400)
        replies = CrmQuestionAnswerComment.objects.filter(question_answer_id=OuterRef("pk"), is_deleted=False)
        rows = CrmQuestionAnswer.objects.filter(is_deleted=False).annotate(
            comment_count=Count("comments", filter=Q(comments__is_deleted=False)),
            latest_reply=Subquery(replies.values("body")[:1]),
        ).order_by("sort_order", "created_at", "id")
        question = str(request.GET.get("question", "")).strip()[:500]
        answer = str(request.GET.get("answer", "")).strip()[:500]
        if question:
            rows = rows.filter(question__icontains=question)
        if answer:
            rows = rows.filter(Exists(replies.filter(body__icontains=answer)))
        total = rows.count()
        pages = max(1, (total + 19) // 20)
        page = min(page, pages)
        return JsonResponse({
            "items": [_serialize(row) for row in rows[(page - 1) * 20:page * 20]],
            "total": total, "page": page, "totalPages": pages, "pageSize": 20,
            "canManage": bool(_crm_request_context(request).get("is_admin")),
            "canAsk": True,
        })
    try:
        from .question_answer_library import question_fields, attachment_values
        data = _payload(request)
        content = {"question": _text(data.get("question"), "问题", 500), **question_fields(request, data)}
        attachments = attachment_values(request, data.get("attachmentIds", []))
        if data.get("answer"):
            return JsonResponse({"error": "请先提交问题，再在下方新增解答"}, status=400)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    actor_id, actor_name = _actor_profile(request)
    with transaction.atomic():
        existing = list(CrmQuestionAnswer.objects.select_for_update().filter(is_deleted=False))
        item = CrmQuestionAnswer.objects.create(
            **content, sort_order=max((row.sort_order for row in existing), default=0) + 1,
            created_by=actor_id, updated_by=actor_id, updated_by_name=actor_name,
            created_by_name=actor_name,
        )
        item.attachments.set(attachments)
        _record_crm_history(request, "question_answer", str(item.id), item.question[:255], "新增", "新增一问一答")
    return JsonResponse({"item": _serialize(item, detail=True, request=request)}, status=201)


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
def question_answer(request, qa_id):
    denied = _access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        item = CrmQuestionAnswer.objects.filter(id=qa_id, is_deleted=False).first()
        if item is None:
            return JsonResponse({"error": "该问题不存在或已删除"}, status=404)
        return JsonResponse({"item": _serialize(item, detail=True, request=request), "canManage": bool(_crm_request_context(request).get("is_admin"))})
    try:
        data = _payload(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    with transaction.atomic():
        item = CrmQuestionAnswer.objects.select_for_update().filter(id=qa_id, is_deleted=False).first()
        if item is None:
            return JsonResponse({"error": "该问题不存在或已删除"}, status=404)
        permissions = _permissions(request, item)
        if request.method == "DELETE" and not permissions["canDelete"]:
            return JsonResponse({"error": "只有提问人及管理员可以删除该问题"}, status=403)
        if request.method == "PUT":
            if not permissions["canEditQuestion"]:
                return JsonResponse({"error": "只有提问人及管理员可以修改问题"}, status=403)
            if "answer" in data:
                return JsonResponse({"error": "请在下方新增解答，不能覆盖已有解答记录"}, status=400)
            if not any(key in data for key in ("question", "description", "categoryId", "assignedTo", "attachmentIds")):
                return JsonResponse({"error": "没有要保存的修改"}, status=400)
        conflict = _conflict(item, data)
        if conflict is not None:
            return conflict
        actor_id, actor_name = _actor_profile(request)
        if request.method == "DELETE":
            item.is_deleted = True
        else:
            try:
                from .question_answer_library import question_fields, attachment_values
                if "question" in data:
                    item.question = _text(data["question"], "问题", 500)
                for key, value in question_fields(request, data, item).items(): setattr(item, key, value)
                if "attachmentIds" in data:
                    attachments = attachment_values(request, data["attachmentIds"], item.attachments.values_list("id", flat=True))
                    item.attachments.set(attachments)
            except ValueError as exc:
                return JsonResponse({"error": str(exc)}, status=400)
        item.updated_by, item.updated_by_name = actor_id, actor_name
        item.revision += 1
        item.save()
        action = "删除" if request.method == "DELETE" else "编辑"
        _record_crm_history(request, "question_answer", str(item.id), item.question[:255], action, f"{action}一问一答")
    return JsonResponse({"ok": True, "item": _serialize(item, detail=True, request=request)})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def question_answer_comments(request, qa_id):
    denied = _access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        parent = CrmQuestionAnswer.objects.filter(id=qa_id, is_deleted=False).first()
        if parent is None:
            return JsonResponse({"error": "该问题不存在或已删除"}, status=404)
        try:
            page = max(1, min(int(request.GET.get("page", 1)), 100_000))
        except (ValueError, TypeError):
            return JsonResponse({"error": "页码格式不正确"}, status=400)
        group = request.GET.get("group")
        if group is not None and group not in ("pinned", "regular"):
            return JsonResponse({"error": "解答分组不正确"}, status=400)
        if request.GET.get("grouped") == "1":
            return JsonResponse(_discussion(request, parent))
        return JsonResponse(_comments_page(request, parent, page, group))
    try:
        data = _payload(request, max_size=MAX_REPLY_PAYLOAD_SIZE)
        if "bodyHtml" in data:
            body_html, body = sanitize_reply_html(data["bodyHtml"])
        else:
            body = _text(data.get("body"), "解答内容", 10_000)
            body_html = ""
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    actor_id, actor_name = _actor_profile(request)
    with transaction.atomic():
        parent = CrmQuestionAnswer.objects.select_for_update().filter(id=qa_id, is_deleted=False).first()
        if parent is None:
            return JsonResponse({"error": "该问题不存在或已删除"}, status=404)
        if not _permissions(request, parent)["canComment"]:
            return JsonResponse({"error": "该问题已指定其他回答人"}, status=403)
        try:
            from .question_answer_library import related_ids
            from ..models import CrmQaMaterial
            source_ids = related_ids(data.get("sourceIds", []), "引用资料")
            sources = list(CrmQaMaterial.objects.filter(id__in=source_ids, is_deleted=False))
            if len(sources) != len(source_ids): raise ValueError("引用资料不存在或已删除，请重新选择")
        except ValueError as exc: return JsonResponse({"error": str(exc)}, status=400)
        item = CrmQuestionAnswerComment.objects.create(question_answer=parent, body=body, body_html=body_html, created_by=actor_id, created_by_name=actor_name)
        item.sources.set(sources)
        CrmQuestionAnswer.objects.filter(id=qa_id).update(satisfaction="", updated_at=timezone.now(), updated_by=actor_id, updated_by_name=actor_name)
        _record_crm_history(request, "question_answer", str(parent.id), parent.question[:255], "解答", "新增解答记录")
    return JsonResponse({"item": _serialize_comment(request, item, parent)}, status=201)


@csrf_exempt
@require_http_methods(["PUT", "DELETE"])
def question_answer_comment(request, qa_id, comment_id):
    denied = _access(request)
    if denied is not None:
        return denied
    if request.method == "PUT":
        try:
            is_pinned = _payload(request).get("isPinned")
            if not isinstance(is_pinned, bool):
                raise ValueError("请指定是否置顶解答")
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
    with transaction.atomic():
        parent = CrmQuestionAnswer.objects.select_for_update().filter(id=qa_id, is_deleted=False).first()
        if parent is None:
            return JsonResponse({"error": "该问题不存在或已删除"}, status=404)
        item = parent.comments.filter(id=comment_id, is_deleted=False).first()
        if item is None:
            return JsonResponse({"error": "该解答不存在或已删除"}, status=404)
        if request.method == "PUT":
            if not _permissions(request, parent)["canEditQuestion"]:
                return JsonResponse({"error": "只有提问人及管理员可以置顶或取消置顶解答"}, status=403)
            if item.is_pinned != is_pinned:
                now = timezone.now()
                item.is_pinned = is_pinned
                item.pinned_at = now if is_pinned else None
                item.save(update_fields=["is_pinned", "pinned_at"])
                actor_id, actor_name = _actor_profile(request)
                CrmQuestionAnswer.objects.filter(id=qa_id).update(updated_at=now, updated_by=actor_id, updated_by_name=actor_name)
                action = "置顶解答" if is_pinned else "取消置顶"
                _record_crm_history(request, "question_answer", str(parent.id), parent.question[:255], action, f"{action}（解答ID：{item.id}）")
            return JsonResponse({"item": _serialize_comment(request, item, parent), "discussion": _discussion(request, parent)})
        if not (_crm_request_context(request).get("is_admin") or item.created_by == str(getattr(request, "auth_user_id", ""))):
            return JsonResponse({"error": "只能删除自己的解答"}, status=403)
        latest = parent.comments.filter(is_deleted=False).order_by("-created_at", "-id").first()
        item.is_deleted = True
        item.save(update_fields=["is_deleted"])
        actor_id, actor_name = _actor_profile(request)
        changes = {"updated_at": timezone.now(), "updated_by": actor_id, "updated_by_name": actor_name}
        if latest and latest.id == item.id:
            changes.update(satisfaction="", is_typical=False, typical_title="")
        CrmQuestionAnswer.objects.filter(id=qa_id).update(**changes)
        _record_crm_history(request, "question_answer", str(parent.id), parent.question[:255], "删除解答", "删除解答记录")
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST"])
def move_question_answer(request, qa_id):
    denied = _access(request, write=True)
    if denied is not None:
        return denied
    try:
        data = _payload(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    if not isinstance(data.get("direction"), str) or data["direction"] not in {"up", "down"}:
        return JsonResponse({"error": "调整方向不正确"}, status=400)
    with transaction.atomic():
        # Lock in a stable order, then normalize ranks so legacy ties cannot prevent a move.
        entries = list(CrmQuestionAnswer.objects.select_for_update().filter(is_deleted=False))
        index = next((i for i, row in enumerate(entries) if row.id == qa_id), None)
        if index is None:
            return JsonResponse({"error": "该问题不存在或已删除"}, status=404)
        item = entries[index]
        conflict = _conflict(item, data)
        if conflict is not None:
            return conflict
        target = index + (-1 if data["direction"] == "up" else 1)
        if target < 0 or target >= len(entries):
            return JsonResponse({"ok": True})
        entries[index], entries[target] = entries[target], entries[index]
        moved_ids = {entries[index].id, entries[target].id}
        actor_id, actor_name = _actor_profile(request)
        changed = []
        now = timezone.now()
        for rank, entry in enumerate(entries, start=1):
            if entry.sort_order != rank or entry.id in moved_ids:
                entry.sort_order = rank
                entry.revision += 1
                entry.updated_by, entry.updated_by_name, entry.updated_at = actor_id, actor_name, now
                changed.append(entry)
        CrmQuestionAnswer.objects.bulk_update(changed, ["sort_order", "revision", "updated_by", "updated_by_name", "updated_at"])
        _record_crm_history(request, "question_answer", str(item.id), item.question[:255], "排序", "上移问题" if data["direction"] == "up" else "下移问题")
    return JsonResponse({"ok": True})
