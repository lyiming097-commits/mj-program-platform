"""Persistent knowledge library and question workflow from the CRM QA prototype."""
from __future__ import annotations

import mimetypes
import re
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import transaction
from django.db.models import Case, Count, Exists, F, IntegerField, OuterRef, Q, Subquery, Value, When
from django.http import FileResponse, JsonResponse
from django.utils.html import strip_tags
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..auth.org_client import AuthOrgClientError, list_auth_active_employees
from ..models import CrmQaAttachment, CrmQaCategory, CrmQaMaterial, CrmQuestionAnswer, CrmQuestionAnswerComment, Employee
from .permissions import get_user_crm_scope
from .question_answers import _access, _payload, _serialize, _text
from .views import _actor_profile, _crm_request_context, _record_crm_history

SYNONYMS = {
    "回款": ["收款", "款项", "应收"], "拜访": ["走访", "客户拜访", "拜访记录"],
    "经销商": ["渠道商", "代理商", "集成商"], "竞品": ["竞争对手", "友商", "替代产品"],
    "合同": ["签约", "成交", "中标"], "商机": ["机会", "项目线索", "潜在项目"],
    "客户画像": ["客户信息", "组织架构", "用户关系"],
}
MAX_FILE_SIZE = 20 * 1024 * 1024
FILE_EXTENSIONS = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".txt", ".md", ".markdown", ".csv", ".json", ".html", ".htm", ".xml", ".png", ".jpg", ".jpeg", ".webp", ".zip"}
TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".json", ".html", ".htm", ".xml"}


def actor_id(request):
    return str(getattr(request, "auth_user_id", "") or "")


def category_value(value):
    if not value:
        return None
    try:
        row = CrmQaCategory.objects.filter(id=uuid.UUID(str(value)), is_deleted=False).first()
    except (ValueError, TypeError, AttributeError):
        row = None
    if row is None:
        raise ValueError("请选择有效分类")
    return row


def related_ids(value, label, maximum=10):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(f"{label}最多选择{maximum}项")
    try:
        return list(dict.fromkeys(uuid.UUID(str(item)) for item in value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(f"{label}格式不正确") from exc


def attachment_values(request, ids, existing=()):
    ids = related_ids(ids, "附件")
    allowed = CrmQaAttachment.objects.filter(id__in=ids).filter(Q(uploaded_by=actor_id(request)) | Q(id__in=existing))
    result = list(allowed)
    if len(result) != len(ids):
        raise ValueError("附件不存在或不属于当前人员，请重新上传")
    return result


def question_fields(request, data, item=None):
    result = {}
    if "description" in data:
        result["description"] = _text(data["description"], "问题描述", 20000)
    if "categoryId" in data:
        result["category"] = category_value(data["categoryId"])
    if "assignedTo" in data:
        user_id = _text(data["assignedTo"], "指定回答人", 64, required=False)
        # Unchanged historical assignments can still be displayed/cleared after departure.
        if item is None or user_id != item.assigned_to:
            employee = Employee.objects.filter(user_id=user_id, status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED).first() if user_id else None
            if user_id and (employee is None or not get_user_crm_scope(user_id).get("can_access_crm")):
                raise ValueError("请选择在职且可进入CRM的回答人")
            result.update(assigned_to=user_id, assigned_to_name=employee.name[:128] if employee else "")
    return result


def file_data(item):
    return {"id": str(item.id), "name": item.name, "size": item.size, "type": item.content_type,
            "url": f"/api/crm/qa/attachments/{item.id}"}


def material_data(request, item, detail=False):
    result = {
        "id": str(item.id), "kind": "material", "title": item.title,
        "categoryId": str(item.category_id or ""), "category": item.category.name if item.category else "未分类",
        "summary": item.summary, "tags": item.tags, "sourceName": item.attachment.name if item.attachment else "手工录入",
        "createdBy": item.created_by, "createdByName": item.created_by_name,
        "updatedAt": item.updated_at.isoformat(), "revision": item.revision,
        "canEdit": bool(_crm_request_context(request).get("is_admin") or actor_id(request) == item.created_by),
    }
    if detail:
        result.update(content=item.content, attachment=file_data(item.attachment) if item.attachment else None)
    else:
        result["summary"] = item.summary or item.content[:190]
    return result


def tokenize(query):
    query = str(query or "").lower().strip()[:500]
    terms = re.findall(r"[\w]+", query)
    for chunk in re.findall(r"[\u4e00-\u9fff]+", query):
        terms.extend(chunk[i:i + 2] for i in range(len(chunk) - 1))
    for key, synonyms in SYNONYMS.items():
        if any(term in query for term in [key, *synonyms]):
            terms.extend([key, *synonyms])
    return list(dict.fromkeys(term for term in terms if len(term) > 1))[:40]


def ranked(rows, query, title_fields, fields, extra_match=None):
    if not query:
        return rows.annotate(search_score=Value(0, output_field=IntegerField())).order_by("-updated_at", "-id")
    terms = tokenize(query) or [str(query)[:500]]
    score = Value(0, output_field=IntegerField())
    if extra_match:
        score = score + Case(When(**{extra_match: True}, then=Value(2)), default=Value(0), output_field=IntegerField())
    for term in terms:
        title_match = Q()
        text_match = Q()
        for field in title_fields:
            title_match |= Q(**{f"{field}__icontains": term})
        for field in fields:
            text_match |= Q(**{f"{field}__icontains": term})
        score = score + Case(When(title_match, then=Value(6)), default=Value(0), output_field=IntegerField())
        score = score + Case(When(text_match, then=Value(2)), default=Value(0), output_field=IntegerField())
    return rows.annotate(search_score=score).filter(search_score__gt=0).order_by("-search_score", "-updated_at", "-id")


def question_rows():
    replies = CrmQuestionAnswerComment.objects.filter(question_answer_id=OuterRef("pk"), is_deleted=False)
    return CrmQuestionAnswer.objects.filter(is_deleted=False).select_related("category").annotate(
        comment_count=Count("comments", filter=Q(comments__is_deleted=False)),
        latest_reply=Subquery(replies.values("body")[:1]),
    )


def workflow_status(item):
    count = getattr(item, "comment_count", None)
    if count is None:
        count = item.comments.filter(is_deleted=False).count()
    if not count:
        return "open"
    return item.satisfaction or "answered"


def filter_questions(rows, request):
    mode = request.GET.get("filter", "all")
    if mode == "mine": rows = rows.filter(created_by=actor_id(request))
    elif mode == "assigned": rows = rows.filter(assigned_to=actor_id(request))
    elif mode == "open": rows = rows.filter(Q(comment_count=0) | Q(satisfaction="needs_more"))
    elif mode == "answered": rows = rows.filter(comment_count__gt=0).exclude(satisfaction="needs_more")
    elif mode == "typical": rows = rows.filter(is_typical=True)
    return rows


def question_card(request, item):
    result = _serialize(item)
    result.update(title=item.question, description=item.description, categoryId=str(item.category_id or ""),
                  category=item.category.name if item.category else "未分类", assignedTo=item.assigned_to,
                  assignedToName=item.assigned_to_name, workflowStatus=workflow_status(item),
                  isTypical=item.is_typical, typicalTitle=item.typical_title)
    return result


@require_http_methods(["GET"])
def library_overview(request):
    denied = _access(request)
    if denied is not None: return denied
    rows = question_rows()
    pending = rows.filter(Q(comment_count=0) | Q(satisfaction="needs_more"))
    if not _crm_request_context(request).get("is_admin"):
        pending = pending.filter(Q(assigned_to="") | Q(assigned_to=actor_id(request)))
    typical = rows.filter(is_typical=True)
    materials = CrmQaMaterial.objects.filter(is_deleted=False)
    counts = dict(materials.values("category_id").annotate(total=Count("id")).values_list("category_id", "total"))
    for category_id, count in CrmQuestionAnswer.objects.filter(is_deleted=False, is_typical=True).values("category_id").annotate(total=Count("id")).values_list("category_id", "total"):
        counts[category_id] = counts.get(category_id, 0) + count
    categories = [{"id": str(row.id), "name": row.name, "revision": row.revision, "count": counts.get(row.id, 0)} for row in CrmQaCategory.objects.filter(is_deleted=False)]
    return JsonResponse({"categories": categories, "materialCount": materials.count(), "typicalCount": typical.count(),
                         "pendingCount": pending.count(), "questionCount": rows.count(),
                         "pending": [question_card(request, item) for item in pending.order_by("-updated_at", "-id")[:5]],
                         "typical": [question_card(request, item) for item in typical.order_by("-updated_at", "-id")[:5]],
                         "canManage": bool(_crm_request_context(request).get("is_admin"))})


@require_http_methods(["GET"])
def library_search(request):
    denied = _access(request)
    if denied is not None: return denied
    try:
        page = max(1, min(int(request.GET.get("page", 1)), 10000))
        category = category_value(request.GET.get("categoryId"))
    except (ValueError, TypeError) as exc: return JsonResponse({"error": str(exc)}, status=400)
    query = str(request.GET.get("q", "")).strip()[:500]
    mode = request.GET.get("tab", "knowledge")
    rows = question_rows()
    if category: rows = rows.filter(category=category)
    if query:
        matching = CrmQuestionAnswerComment.objects.filter(question_answer_id=OuterRef("pk"), is_deleted=False)
        terms = tokenize(query) or [query]
        match = Q()
        for term in terms: match |= Q(body__icontains=term)
        rows = rows.annotate(reply_match=Exists(matching.filter(match)))
    if mode == "questions":
        rows = filter_questions(rows, request)
        if query:
            match = Q(reply_match=True)
            for term in tokenize(query) or [query]:
                match |= Q(question__icontains=term) | Q(description__icontains=term) | Q(created_by_name__icontains=term)
            rows = rows.filter(match)
        rows = rows.order_by("-updated_at", "-id")
        total = rows.count(); page = min(page, max(1, (total + 19) // 20))
        items = [question_card(request, item) for item in rows[(page - 1) * 20:page * 20]]
    else:
        materials = CrmQaMaterial.objects.filter(is_deleted=False).select_related("category", "attachment")
        if category: materials = materials.filter(category=category)
        materials = ranked(materials, query, ["title"], ["title", "summary", "content", "tags", "category__name", "attachment__name"])
        typical = ranked(rows.filter(is_typical=True), query, ["question", "typical_title"], ["question", "typical_title", "description", "latest_reply", "category__name"], extra_match="reply_match" if query else None)
        if mode == "typical": materials = materials.none()
        if mode == "materials": typical = typical.none()
        total = materials.count() + typical.count(); page = min(page, max(1, (total + 19) // 20))
        candidates = [(item.search_score, item.updated_at, str(item.id), material_data(request, item)) for item in materials[:page * 20]]
        candidates += [(item.search_score, item.updated_at, str(item.id), {
            **question_card(request, item), "kind": "typical", "title": item.typical_title or item.question,
            "summary": item.latest_reply or item.description, "sourceName": "典型问题",
        }) for item in typical[:page * 20]]
        candidates.sort(key=lambda row: row[:3], reverse=True)
        items = [row[3] for row in candidates[(page - 1) * 20:page * 20]]
    for item in items:
        text = " ".join(str(item.get(key, "")) for key in ("title", "summary", "category"))
        item["matchedTerms"] = [term for term in tokenize(query) if term in text.lower()][:5]
    return JsonResponse({"items": items, "total": total, "page": page, "totalPages": max(1, (total + 19) // 20)})


@require_http_methods(["GET"])
def library_assignees(request):
    denied = _access(request)
    if denied is not None: return denied
    try:
        employees = list_auth_active_employees(include_departments=False)
    except AuthOrgClientError as exc:
        return JsonResponse({"error": "回答人目录加载失败，请重试"}, status=exc.status_code)
    items = [{key: row.get(key, "") for key in ("userId", "name", "pinyin", "pinyinInitials")}
             for row in employees if get_user_crm_scope(str(row.get("userId", ""))).get("can_access_crm")]
    return JsonResponse({"items": items})


@csrf_exempt
@require_http_methods(["PUT"])
def library_categories(request):
    denied = _access(request, write=True)
    if denied is not None: return denied
    try:
        data = _payload(request)
        entries = data.get("items")
        if not isinstance(entries, list) or not 1 <= len(entries) <= 50:
            raise ValueError("请保留1至50个分类")
        cleaned = [(row.get("id"), _text(row.get("name"), "分类名称", 80), row.get("revision")) for row in entries if isinstance(row, dict)]
        if len(cleaned) != len(entries) or len({name for _, name, _ in cleaned}) != len(cleaned):
            raise ValueError("分类名称不能重复")
        with transaction.atomic():
            # Serialize category collection edits and detect additions/removals as well as renames.
            current = list(CrmQaCategory.objects.select_for_update().filter(is_deleted=False))
            snapshot = {str(row.id): row.revision for row in current}
            if data.get("snapshot") != snapshot:
                return JsonResponse({"error": "分类已被其他人修改，请重新打开后再保存"}, status=409)
            existing = {str(row.id): row for row in current}
            seen = set()
            for order, (row_id, name, revision) in enumerate(cleaned):
                if row_id:
                    row = existing.get(str(row_id))
                    if row is None or row_id in seen or revision != row.revision:
                        raise ValueError("分类数据已变化，请重新打开")
                    row.name = name; row.sort_order = order; row.revision += 1; row.save()
                    seen.add(row_id)
                else: CrmQaCategory.objects.create(name=name, sort_order=order)
            for row_id, row in existing.items():
                if row_id not in seen:
                    row.is_deleted = True; row.revision += 1; row.save()
                    CrmQaMaterial.objects.filter(category=row).update(category=None, revision=F('revision') + 1)
                    CrmQuestionAnswer.objects.filter(category=row).update(category=None, revision=F('revision') + 1)
            _record_crm_history(request, "question_answer", "categories", "一问一答分类", "编辑", "调整知识库分类")
    except ValueError as exc: return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse({"ok": True})


@csrf_exempt
@require_http_methods(["POST", "GET", "PUT", "DELETE"])
def library_material(request, material_id=None):
    denied = _access(request)
    if denied is not None: return denied
    if request.method == "GET":
        item = CrmQaMaterial.objects.filter(id=material_id, is_deleted=False).select_related("category", "attachment").first()
        return JsonResponse({"item": material_data(request, item, True)}) if item else JsonResponse({"error": "资料不存在或已删除"}, status=404)
    try:
        data = _payload(request, max_size=1_500_000)
        with transaction.atomic():
            item = CrmQaMaterial.objects.select_for_update().filter(id=material_id, is_deleted=False).first() if material_id else None
            if material_id and item is None: return JsonResponse({"error": "资料不存在或已删除"}, status=404)
            if item and not material_data(request, item)["canEdit"]:
                return JsonResponse({"error": "只有上传人及管理员可以维护该资料"}, status=403)
            if item and data.get("revision") != item.revision:
                return JsonResponse({"error": "资料已被其他人修改，请重新打开"}, status=409)
            if request.method == "DELETE":
                if item is None: return JsonResponse({"error": "资料不存在"}, status=404)
                item.is_deleted = True; item.revision += 1; item.save()
                _record_crm_history(request, "question_answer", str(item.id), item.title, "删除", "删除知识资料")
                return JsonResponse({"ok": True})
            title = _text(data.get("title"), "资料标题", 500)
            content = _text(data.get("content", ""), "正文", 250000, required=False)
            summary = _text(data.get("summary", ""), "摘要", 2000, required=False)
            tags = data.get("tags", [])
            if not isinstance(tags, list) or len(tags) > 30: raise ValueError("检索标签最多30个")
            tags = list(dict.fromkeys(_text(tag, "标签", 50) for tag in tags))
            attachments = attachment_values(request, [data["attachmentId"]] if data.get("attachmentId") else [], [item.attachment_id] if item else [])
            if not content and not attachments: raise ValueError("请填写正文或上传资料文件")
            user_id, name = _actor_profile(request)
            if item is None: item = CrmQaMaterial(created_by=user_id, created_by_name=name)
            else: item.revision += 1
            item.title = title; item.content = content; item.summary = summary; item.tags = tags
            item.category = category_value(data.get("categoryId")); item.attachment = attachments[0] if attachments else None
            item.updated_by = user_id; item.save()
            _record_crm_history(request, "question_answer", str(item.id), title, "编辑" if material_id else "新增", "保存知识资料")
    except ValueError as exc: return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse({"item": material_data(request, item, True)}, status=200 if material_id else 201)


def file_storage():
    return FileSystemStorage(location=getattr(settings, "CRM_QA_FILES_ROOT", Path(settings.BASE_DIR) / "files" / "qa-library"))


@csrf_exempt
@require_http_methods(["POST", "GET"])
def library_attachment(request, attachment_id=None):
    denied = _access(request)
    if denied is not None: return denied
    storage = file_storage()
    if request.method == "GET":
        item = CrmQaAttachment.objects.filter(id=attachment_id).first()
        if item is None or not (item.uploaded_by == actor_id(request) or item.questions.filter(is_deleted=False).exists() or item.materials.filter(is_deleted=False).exists()):
            return JsonResponse({"error": "附件不存在或不可访问"}, status=404)
        if not storage.exists(item.storage_name): return JsonResponse({"error": "附件文件不存在"}, status=404)
        response = FileResponse(storage.open(item.storage_name, "rb"), as_attachment=True, filename=item.name, content_type=item.content_type)
        response["X-Content-Type-Options"] = "nosniff"; response["Cache-Control"] = "private, no-store"
        return response
    uploaded = request.FILES.get("file")
    if not uploaded or not 0 < uploaded.size <= MAX_FILE_SIZE:
        return JsonResponse({"error": "请选择不超过20MB的非空文件"}, status=400)
    name = Path(uploaded.name).name[:255]; extension = Path(name).suffix.lower()
    if extension not in FILE_EXTENSIONS: return JsonResponse({"error": "不支持此文件类型"}, status=400)
    storage_name = storage.save(f"{uuid.uuid4().hex}{extension}", uploaded)
    try:
        item = CrmQaAttachment.objects.create(name=name, storage_name=storage_name, size=uploaded.size,
                                             content_type=mimetypes.guess_type(name)[0] or "application/octet-stream", uploaded_by=actor_id(request))
    except Exception:
        storage.delete(storage_name); raise
    text = ""
    if extension in TEXT_EXTENSIONS:
        with storage.open(storage_name, "rb") as stream: raw = stream.read(1_000_000)
        try: text = raw.decode("utf-8-sig")
        except UnicodeDecodeError: text = raw.decode("gb18030", errors="replace")
        if extension in {".html", ".htm", ".xml"}: text = strip_tags(text)
        text = text[:250000]
    return JsonResponse({"item": file_data(item), "text": text}, status=201)


@csrf_exempt
@require_http_methods(["POST"])
def question_workflow(request, qa_id):
    denied = _access(request)
    if denied is not None: return denied
    try:
        data = _payload(request)
        with transaction.atomic():
            item = CrmQuestionAnswer.objects.select_for_update().filter(id=qa_id, is_deleted=False).first()
            if item is None: return JsonResponse({"error": "该问题不存在或已删除"}, status=404)
            latest = item.comments.filter(is_deleted=False).order_by("-created_at", "-id").first()
            if latest is None: raise ValueError("请先等待解答")
            if data.get("latestCommentId") != str(latest.id):
                return JsonResponse({"error": "已有新的回答，请重新查看后操作"}, status=409)
            action = data.get("action")
            if action in ("satisfied", "needs_more"):
                if item.created_by != actor_id(request): return JsonResponse({"error": "只有提问人可以确认回答"}, status=403)
                item.satisfaction = action
                summary = "提问人确认满意" if action == "satisfied" else "提问人要求补充"
            elif action == "promote":
                if item.satisfaction != "satisfied": raise ValueError("提问人确认满意后才能沉淀典型问题")
                if not (_crm_request_context(request).get("is_admin") or latest.created_by == actor_id(request)):
                    return JsonResponse({"error": "只有最新回答人及管理员可以沉淀典型问题"}, status=403)
                if item.is_typical: raise ValueError("该问题已进入典型问题库")
                item.typical_title = _text(data.get("title"), "典型问题标题", 500)
                item.is_typical = True; summary = "沉淀为典型问题"
            else: raise ValueError("操作类型不正确")
            item.updated_by, item.updated_by_name = _actor_profile(request)
            item.save(update_fields=["satisfaction", "is_typical", "typical_title", "updated_by", "updated_by_name", "updated_at"])
            _record_crm_history(request, "question_answer", str(item.id), item.question[:255], "编辑", summary)
    except ValueError as exc: return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse({"item": _serialize(item, detail=True, request=request)})
