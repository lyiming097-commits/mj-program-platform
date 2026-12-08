from .lectern_lengths import validate_lectern_lengths
from .working_drafts import check_draft_revision, draft_revision
import uuid
from copy import deepcopy
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from types import SimpleNamespace

from django.db import IntegrityError, transaction
from django.db.models import Case, Count, IntegerField, Q, Value, When

from .api_utils import (
    ApiError,
    api_view,
    audit,
    body,
    clean_text,
    current_user,
    decimal_or_none,
    int_or_none,
    ok,
    permission_codes,
    quantity_or_default,
    require_permission,
)
from .models import (
    Opportunity,
    Product,
    Solution,
    SolutionItem,
    SolutionTemplate,
    SolutionTemplateCategory,
    SolutionTemplateWorkingDraft,
)
from .role_assignments import effective_role_codes
from .serializers import solution_item_out, solution_out
from .views_sales import (
    _export_solution_response,
    _parse_solution_excel,
    _track_excel_import_media,
    _normalize_classroom_numbers,
    _crm_visible_solutions,
    _require_solution_opportunity,
    _is_product_order_type,
    _normalize_auxiliary_fees,
    _normalize_quote_targets,
    _opportunity_snapshot,
    _recalculate,
    can_use_direct_solution_import,
)


TEMPLATE_SCOPES = {SolutionTemplate.SCOPE_PERSONAL, SolutionTemplate.SCOPE_COMPANY}
TEMPLATE_BUSINESS_TYPES = {SolutionTemplate.BUSINESS_PRODUCT, SolutionTemplate.BUSINESS_PROJECT}


def _require_template_reader(request):
    user = current_user(request)
    if user.can_use_system_admin:
        return user
    if {"opportunity.menu", "solution.edit"} & set(permission_codes(user)):
        return user
    raise ApiError("无权限查看方案模板", 403, "FORBIDDEN")


def _can_create_company_template(user):
    if user.can_use_system_admin:
        return True
    if not hasattr(user, "_template_role_codes"):
        user._template_role_codes = set(effective_role_codes(user))
    return bool({"admin", "project_manager"} & user._template_role_codes)


def _can_edit_template(user, template):
    if template.scope == SolutionTemplate.SCOPE_COMPANY:
        return _can_create_company_template(user)
    return template.owner_id == user.id


def _can_edit_template_category(user, category):
    if category.scope == SolutionTemplate.SCOPE_COMPANY:
        return _can_create_company_template(user)
    return category.owner_id == user.id


def _visible_template_categories(user):
    return SolutionTemplateCategory.objects.filter(is_deleted=False).filter(
        Q(scope=SolutionTemplate.SCOPE_COMPANY) | Q(scope=SolutionTemplate.SCOPE_PERSONAL, owner=user)
    )


def _category_for_template(user, payload, scope):
    # Older template clients omit category_id; keep those templates grouped too.
    if "category_id" not in payload:
        category, _ = SolutionTemplateCategory.objects.get_or_create(
            scope=scope,
            owner=user if scope == SolutionTemplate.SCOPE_PERSONAL else None,
            name="未分类",
            is_deleted=False,
        )
        return _visible_template_categories(user).select_for_update().get(pk=category.pk)
    category_id = int_or_none(payload.get("category_id"))
    if not category_id:
        raise ApiError("请先选择模板分类", 422, "TEMPLATE_CATEGORY_REQUIRED")
    category = _visible_template_categories(user).select_for_update().filter(pk=category_id).first()
    if category is None:
        raise ApiError("模板分类不存在或无权访问", 404, "NOT_FOUND")
    if category.scope != scope:
        raise ApiError("模板分类与模板范围不一致", 422, "TEMPLATE_CATEGORY_SCOPE_MISMATCH")
    return category


def _template_preview_values(payload):
    values = {}
    for key, label in (("usage_scenarios", "使用场景"), ("main_equipment", "主要设备")):
        if key not in payload:
            continue
        value = payload[key]
        if not isinstance(value, str) or len(value) > 4000:
            raise ApiError(f"{label}须为不超过 4000 字的文本", 422, "VALIDATION_ERROR")
        values[key] = value.replace("\r\n", "\n").strip()
    return values


def _template_category_out(category, user):
    count = getattr(category, "live_template_count", None)
    if count is None:
        count = category.templates.filter(is_deleted=False).count()
    return {
        "id": category.id,
        "name": category.name,
        "scope": category.scope,
        "can_edit": _can_edit_template_category(user, category),
        "template_count": count,
    }


@api_view
def solution_template_categories(request, category_id=None):
    user = _require_template_reader(request)
    if request.method == "GET":
        if category_id is not None:
            category = _visible_template_categories(user).filter(pk=category_id).first()
            if category is None:
                raise ApiError("模板分类不存在或无权访问", 404, "NOT_FOUND")
            return ok(_template_category_out(category, user))
        scope = clean_text(request.GET.get("scope") or SolutionTemplate.SCOPE_PERSONAL, 20)
        if scope not in TEMPLATE_SCOPES:
            raise ApiError("模板范围无效", 422, "VALIDATION_ERROR")
        query = _visible_template_categories(user).filter(scope=scope).annotate(
            live_template_count=Count("templates", filter=Q(templates__is_deleted=False)),
        )
        return ok([_template_category_out(category, user) for category in query])
    payload = body(request)
    if request.method == "POST" and category_id is None:
        require_permission(request, "solution.edit")
        scope = clean_text(payload.get("scope") or SolutionTemplate.SCOPE_PERSONAL, 20)
        if scope not in TEMPLATE_SCOPES:
            raise ApiError("模板范围无效", 422, "VALIDATION_ERROR")
        if scope == SolutionTemplate.SCOPE_COMPANY and not _can_create_company_template(user):
            raise ApiError("只有商城管理员或项目管理员可以新建公司分类", 403, "FORBIDDEN")
        name = clean_text(payload.get("name"), 100)
        if not name:
            raise ApiError("请填写分类名称", 422, "VALIDATION_ERROR")
        try:
            with transaction.atomic():
                category = SolutionTemplateCategory.objects.create(
                    name=name, scope=scope,
                    owner=user if scope == SolutionTemplate.SCOPE_PERSONAL else None,
                    created_by=user,
                )
        except IntegrityError as exc:
            raise ApiError("该范围内已存在同名分类", 409, "TEMPLATE_CATEGORY_NAME_EXISTS") from exc
        audit(request, object_type="solution_template_category", object_id=category.pk,
              action="create", after=_template_category_out(category, user), summary=f"创建模板分类 {category.name}")
        return ok(_template_category_out(category, user), "分类已创建", 201)
    if request.method not in {"PUT", "DELETE"} or category_id is None:
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    try:
        with transaction.atomic():
            category = _visible_template_categories(user).select_for_update().filter(pk=category_id).first()
            if category is None:
                raise ApiError("模板分类不存在或无权访问", 404, "NOT_FOUND")
            if not _can_edit_template_category(user, category):
                raise ApiError("无权修改该模板分类", 403, "FORBIDDEN")
            before = _template_category_out(category, user)
            if request.method == "DELETE":
                if before["template_count"]:
                    raise ApiError("分类下仍有模板，请先移动或删除模板", 409, "TEMPLATE_CATEGORY_IN_USE")
                category.is_deleted = True
                fields = ["is_deleted", "updated_at"]
            else:
                category.name = clean_text(payload.get("name"), 100)
                if not category.name:
                    raise ApiError("请填写分类名称", 422, "VALIDATION_ERROR")
                fields = ["name", "updated_at"]
            category.save(update_fields=fields)
            audit(request, object_type="solution_template_category", object_id=category.pk,
                  action="delete" if request.method == "DELETE" else "update", before=before,
                  after=_template_category_out(category, user), summary=f"{'删除' if request.method == 'DELETE' else '更新'}模板分类 {category.name}")
    except IntegrityError as exc:
        raise ApiError("该范围内已存在同名分类", 409, "TEMPLATE_CATEGORY_NAME_EXISTS") from exc
    return ok(None if request.method == "DELETE" else _template_category_out(category, user), "分类已删除" if request.method == "DELETE" else "分类已保存")


def _visible_template(user, template_id):
    query = SolutionTemplate.objects.filter(pk=template_id, is_deleted=False).select_related(
        "owner", "created_by", "updated_by", "source_solution", "source_solution__opportunity", "category",
    )
    query = query.filter(Q(scope=SolutionTemplate.SCOPE_COMPANY) | Q(scope=SolutionTemplate.SCOPE_PERSONAL, owner=user))
    template = query.first()
    if not template:
        raise ApiError("方案模板不存在或无权访问", 404, "NOT_FOUND")
    return template


def _business_type_for_order(order_type):
    return SolutionTemplate.BUSINESS_PRODUCT if _is_product_order_type(order_type) else SolutionTemplate.BUSINESS_PROJECT


def _template_move_id(value, *, nullable=False):
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not str(value).isascii() or not str(value).isdigit() or int(value) <= 0:
        raise ApiError("模板或分类编号无效", 422, "VALIDATION_ERROR")
    return int(value)


def _check_template_group_snapshot(template, payload, prefix="source"):
    if (f"{prefix}_category_id" not in payload or f"{prefix}_group_id" not in payload
            or payload[f"{prefix}_category_id"] != template.category_id
            or str(payload[f"{prefix}_group_id"] or "") != str(template.variant_group or "")):
        raise ApiError("模板位置或合并版本已变化，请刷新后重试", 409, "TEMPLATE_GROUP_CONFLICT")


def _template_group_rows(rows, template):
    return [row for row in rows if row.pk == template.pk or (
        template.variant_group and row.variant_group == template.variant_group
    )]


@api_view
def solution_template_group(request, template_id, action="merge"):
    user = _require_template_reader(request)
    if request.method != "POST":
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    payload = body(request)
    visible = _visible_template(user, template_id)
    if not _can_edit_template(user, visible):
        raise ApiError("无权合并或拆分该模板", 403, "FORBIDDEN")
    target_id = _template_move_id(payload.get("target_template_id")) if action == "merge" else None
    with transaction.atomic():
        # Same category-first lock order as drag sorting, category editing and creation.
        list(_visible_template_categories(user).filter(scope=visible.scope).order_by("pk").select_for_update())
        # Related records may be NULL; PostgreSQL must lock only template rows.
        rows = list(SolutionTemplate.objects.filter(
            scope=visible.scope, owner_id=visible.owner_id, is_deleted=False,
        ).select_for_update(of=("self",)).select_related("category", "owner", "created_by", "updated_by", "source_solution", "source_solution__opportunity"))
        source = next((row for row in rows if row.pk == template_id), None)
        if source is None:
            raise ApiError("模板已删除，请刷新后重试", 409, "TEMPLATE_GROUP_CONFLICT")
        _check_template_group_snapshot(source, payload)
        source_rows = _template_group_rows(rows, source)
        if action == "ungroup":
            if not source.variant_group:
                raise ApiError("该模板尚未合并", 409, "TEMPLATE_GROUP_CONFLICT")
            SolutionTemplate.objects.filter(pk=source.pk).update(variant_group=None, variant_group_name="")
            if len(source_rows) == 2:
                SolutionTemplate.objects.filter(pk__in=[row.pk for row in source_rows]).update(variant_group=None, variant_group_name="")
            audit(request, object_type="solution_template", object_id=source.pk, action="ungroup",
                  before={"variant_group_id": str(source.variant_group)},
                  after={"variant_group_id": None}, summary=f"拆分模板版本 {source.name}")
            return ok(None, "当前模板版本已拆出")
        target = next((row for row in rows if row.pk == target_id), None)
        if target is None:
            raise ApiError("目标模板不存在或无权访问", 404, "NOT_FOUND")
        if source.business_type != target.business_type:
            raise ApiError("产品销售与项目销售模板不能合并", 422, "TEMPLATE_BUSINESS_TYPE_MISMATCH")
        if source.pk == target.pk or (source.variant_group and source.variant_group == target.variant_group):
            raise ApiError("这两个模板已经在同一组中", 409, "TEMPLATE_GROUP_CONFLICT")
        _check_template_group_snapshot(target, payload, "target")
        group_name = payload.get("group_name")
        if not isinstance(group_name, str) or not group_name.strip() or len(group_name.strip()) > 200:
            raise ApiError("请填写合并后的模板名称，最多 200 字", 422, "VALIDATION_ERROR")
        group_name = group_name.strip()
        if target.category is None or target.category.is_deleted:
            raise ApiError("目标分类不存在，请刷新后重试", 409, "TEMPLATE_GROUP_CONFLICT")
        target_rows = _template_group_rows(rows, target)
        group_rows = target_rows + source_rows
        if len(group_rows) > 50:
            raise ApiError("同组合并版本最多 50 个，请拆分为不同模板", 422, "VALIDATION_ERROR")
        group_ids = {row.pk for row in group_rows}
        group_id = target.variant_group or uuid.uuid4()
        # Preserve the target block's location, including rows hidden by filters.
        siblings = [row for row in rows if row.category_id == target.category_id and row.pk not in {item.pk for item in source_rows}]
        index = next(i for i, row in enumerate(siblings) if row.pk in group_ids)
        siblings = [row for row in siblings if row.pk not in group_ids]
        siblings[index:index] = group_rows
        for row in group_rows:
            row.variant_group = group_id
            row.variant_group_name = group_name
            row.category = target.category
        for position, row in enumerate(siblings, 1):
            row.sort_order = position
        SolutionTemplate.objects.bulk_update(siblings, ["sort_order", "category", "variant_group", "variant_group_name"])
        audit(request, object_type="solution_template", object_id=target.pk, action="merge",
              after={"variant_group_id": str(group_id), "variant_group_name": group_name, "template_ids": [row.pk for row in group_rows]},
              summary=f"合并模板版本 {source.name} → {target.name}")
        return ok({"variant_group_id": str(group_id)}, "模板已合并，原版本内容均已保留")


@api_view
def solution_template_move(request, template_id):
    user = _require_template_reader(request)
    if request.method != "POST":
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    payload = body(request)
    visible = _visible_template(user, template_id)
    if not _can_edit_template(user, visible):
        raise ApiError("无权移动该模板", 403, "FORBIDDEN")
    target_id = _template_move_id(payload.get("category_id"))
    if "source_category_id" not in payload:
        raise ApiError("缺少模板原分类，请刷新后重试", 422, "VALIDATION_ERROR")
    source_id = _template_move_id(payload["source_category_id"], nullable=True)
    placement = payload.get("placement", "end")
    if placement not in ("before", "after", "end"):
        raise ApiError("移动位置无效", 422, "VALIDATION_ERROR")
    anchor_id = None
    if placement != "end":
        anchor_id = _template_move_id(payload.get("anchor_template_id"))
        if anchor_id == template_id:
            raise ApiError("不能以模板自身作为移动目标", 422, "VALIDATION_ERROR")
    with transaction.atomic():
        # All movers lock categories in the same order before locking templates.
        # This also coordinates with category deletion and template creation.
        categories = list(_visible_template_categories(user).filter(
            scope=visible.scope,
        ).order_by("pk").select_for_update())
        target = next((category for category in categories if category.pk == target_id), None)
        if target is None:
            raise ApiError("目标分类不存在或无权访问", 404, "NOT_FOUND")
        template = SolutionTemplate.objects.select_for_update().filter(
            pk=visible.pk, is_deleted=False, scope=visible.scope, owner_id=visible.owner_id,
        ).first()
        if template is None or template.category_id != source_id:
            raise ApiError("模板已被移动或删除，请刷新后重试", 409, "TEMPLATE_MOVE_CONFLICT")
        members = list(SolutionTemplate.objects.filter(
            scope=template.scope, owner_id=template.owner_id, is_deleted=False,
        ).filter(Q(variant_group=template.variant_group) if template.variant_group else Q(pk=template.pk)).select_for_update())
        template = next(row for row in members if row.pk == template.pk)
        if template.variant_group:
            _check_template_group_snapshot(template, payload)
        member_ids = {row.pk for row in members}
        if anchor_id in member_ids:
            raise ApiError("不能移动到同组合并版本内部", 422, "VALIDATION_ERROR")
        siblings = list(SolutionTemplate.objects.filter(
            scope=template.scope, owner_id=template.owner_id,
            category=target, is_deleted=False,
        ).exclude(pk__in=member_ids).only("id", "sort_order", "created_at", "variant_group").select_for_update())
        index = len(siblings)
        if anchor_id is not None:
            index = next((i for i, item in enumerate(siblings) if item.pk == anchor_id), None)
            if index is None:
                raise ApiError("目标模板已被移动或删除，请刷新后重试", 409, "TEMPLATE_MOVE_CONFLICT")
            anchor_group = siblings[index].variant_group
            anchor_indexes = [i for i, row in enumerate(siblings) if row.variant_group == anchor_group] if anchor_group else [index]
            index = min(anchor_indexes) if placement == "before" else max(anchor_indexes) + 1
        before = {"category_id": template.category_id, "sort_order": template.sort_order}
        template.category = target
        # Reordering must not change content timestamps, payloads or personal drafts.
        for row in members:
            row.category = target
        SolutionTemplate.objects.bulk_update(members, ["category"])
        siblings[index:index] = members
        for position, item in enumerate(siblings, 1):
            item.sort_order = position
        SolutionTemplate.objects.bulk_update(siblings, ["sort_order"])
        audit(request, object_type="solution_template", object_id=template.pk,
              action="move", before=before,
              after={"category_id": target.pk, "sort_order": template.sort_order},
              summary=f"调整模板 {template.name} 的位置至 {target.name}")
        return ok({
            "template": _template_out(template, user),
            "templates": [_template_out(row, user) for row in members],
            "category_id": target.pk,
            "ordered_ids": [item.pk for item in siblings],
        }, "模板位置已保存")


def _business_label(value):
    return "产品销售" if value == SolutionTemplate.BUSINESS_PRODUCT else "项目销售"


def _template_payload_from_solution(solution):
    item_rows = [solution_item_out(item) for item in solution.items.select_related(
        "product", "product__category", "product__category__parent", "product__category__parent__parent", "product__category__parent__parent__parent",
    ).order_by("sort_order", "id")]
    item_classrooms = {str(row.get("classroom_type") or "未分组") for row in item_rows}
    configs = solution.classroom_configs if isinstance(solution.classroom_configs, dict) else {}
    room_counts = {}
    room_discounts = {}
    room_numbers = {}
    for name in item_classrooms | {str(value) for value in configs}:
        config = configs.get(name, {})
        if isinstance(config, dict):
            room_counts[name] = max(int_or_none(config.get("count")) or 1, 1)
            room_discounts[name] = float(decimal_or_none(config.get("discount")) or Decimal("1"))
            room_numbers[name] = _normalize_classroom_numbers(config.get("numbers"), room_counts[name])
        else:
            room_counts[name] = max(int_or_none(config) or 1, 1)
            room_discounts[name] = 1
            room_numbers[name] = _normalize_classroom_numbers([], room_counts[name])
    raw_targets = solution.quote_targets if isinstance(solution.quote_targets, dict) else {}
    budget_target = raw_targets.get("budget") if isinstance(raw_targets.get("budget"), dict) else {}
    bid_input = budget_target.get("amount")
    if bid_input is None:
        bid_input = solution.bid_price
    return {
        "name": solution.name,
        "remark": solution.remark or "",
        "items": item_rows,
        "extraClassrooms": [
            {"name": name}
            for name in configs
            if str(name) not in item_classrooms
        ],
        "roomDiscounts": room_discounts,
        "roomCounts": room_counts,
        "roomNumbers": room_numbers,
        "roomDesignDocuments": {
            str(name): deepcopy(config.get("design_documents") or {})
            for name, config in configs.items() if isinstance(config, dict)
        },
        "roomWordAttachments": {
            str(name): deepcopy(config.get("word_attachments") or [])
            for name, config in configs.items() if isinstance(config, dict) and config.get("word_attachments")
        },
        "bidPriceInput": float(bid_input) if bid_input is not None else None,
        "budgetPriceInput": float(solution.budget_price) if solution.budget_price is not None else None,
        "proposalDiscountPercent": float(solution.discount or Decimal("1")) * 100,
        "quoteTargets": deepcopy(raw_targets),
        "quoteUnits": deepcopy(solution.quote_units or []),
        "auxiliaryFees": deepcopy(solution.auxiliary_fees or {}),
    }


def _empty_template_payload(name):
    return {
        "name": name,
        "remark": "",
        "items": [],
        "extraClassrooms": [],
        "roomDiscounts": {},
        "roomCounts": {},
        "roomNumbers": {},
        "bidPriceInput": None,
        "budgetPriceInput": None,
        "proposalDiscountPercent": 100,
        "quoteTargets": {},
        "quoteUnits": [],
        "auxiliaryFees": {},
    }


def _optional_number(value, label):
    if value in (None, ""):
        return None
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ApiError(f"{label}格式无效", 422, "VALIDATION_ERROR") from exc


def _normalize_template_payload(value, *, name, business_type, scope=SolutionTemplate.SCOPE_PERSONAL):
    if not isinstance(value, dict):
        raise ApiError("模板内容格式无效", 422, "VALIDATION_ERROR")
    raw_items = value.get("items")
    if not isinstance(raw_items, list):
        raise ApiError("模板必须包含产品清单", 422, "VALIDATION_ERROR")
    if len(raw_items) > 5000:
        raise ApiError("单个模板最多包含 5000 条产品", 422, "VALIDATION_ERROR")
    items = []
    for index, row in enumerate(raw_items):
        if not isinstance(row, dict):
            raise ApiError(f"第 {index + 1} 条产品格式无效", 422, "VALIDATION_ERROR")
        snapshot = row.get("snapshot_json")
        if snapshot is not None and not isinstance(snapshot, dict):
            raise ApiError(f"第 {index + 1} 条产品快照格式无效", 422, "VALIDATION_ERROR")
        normalized = deepcopy(row)
        normalized["quantity"] = float(quantity_or_default(row.get("quantity"), allow_zero=True))
        normalized["snapshot_json"] = deepcopy(snapshot or {})
        normalized["classroom_type"] = clean_text(
            row.get("classroom_type") or ("未分组" if business_type == SolutionTemplate.BUSINESS_PRODUCT else "默认教室"),
            100,
        )
        items.append(normalized)

    from .solution_direct_import import apply_direct_import_payload_defaults
    apply_direct_import_payload_defaults(
        {"items": items}, is_product_business=business_type == SolutionTemplate.BUSINESS_PRODUCT,
    )

    extras = []
    seen_rooms = set()
    for row in value.get("extraClassrooms") or []:
        room_name = clean_text(row.get("name") if isinstance(row, dict) else row, 100)
        if room_name and room_name not in seen_rooms:
            seen_rooms.add(room_name)
            extras.append({"name": room_name})
    raw_counts = value.get("roomCounts") if isinstance(value.get("roomCounts"), dict) else {}
    raw_numbers = value.get("roomNumbers") if isinstance(value.get("roomNumbers"), dict) else {}
    raw_discounts = value.get("roomDiscounts") if isinstance(value.get("roomDiscounts"), dict) else {}
    room_counts = {
        clean_text(key, 100): max(int_or_none(number) or 1, 1)
        for key, number in raw_counts.items()
        if clean_text(key, 100)
    }
    room_numbers = {
        room_name: _normalize_classroom_numbers(raw_numbers.get(room_name), count)
        for room_name, count in room_counts.items()
    }
    room_discounts = {}
    for key, number in raw_discounts.items():
        room_name = clean_text(key, 100)
        if not room_name:
            continue
        discount = _optional_number(number, "教室折扣")
        room_discounts[room_name] = 1 if discount is None else discount
    quote_units = value.get("quoteUnits") if isinstance(value.get("quoteUnits"), list) else []
    quote_units = list(dict.fromkeys(
        clean_text(item, 20) for item in quote_units if clean_text(item, 20) in {"迈杰", "优学", "宝诺"}
    ))[:1]
    proposal_discount = _optional_number(value.get("proposalDiscountPercent"), "拟投标折扣")
    from .solution_word_attachments import normalize_attachment_map
    from .template_attachments import template_attachment_fields
    if scope == SolutionTemplate.SCOPE_COMPANY:
        for key, expected in (("templateDesignDocuments", dict), ("templateWordAttachments", list)):
            if value.get(key) is not None and not isinstance(value[key], expected):
                raise ApiError("模板附件格式无效", 422, "VALIDATION_ERROR")
        if "templateWordAttachments" in value:
            # Validate every submitted reference before deduplication.
            normalize_attachment_map({"模板": value.get("templateWordAttachments") or []})
        else:
            normalize_attachment_map(value.get("roomWordAttachments") or {})
    attachments = template_attachment_fields(value, scope=scope, business_type=business_type)
    if scope == SolutionTemplate.SCOPE_COMPANY:
        attachments["templateWordAttachments"] = normalize_attachment_map(
            {"模板": attachments["templateWordAttachments"]},
        ).get("模板", [])
    else:
        attachments["roomWordAttachments"] = normalize_attachment_map(attachments["roomWordAttachments"])
    return {
        "name": clean_text(value.get("name") or name, 200),
        "remark": clean_text(value.get("remark"), 5000),
        "items": items,
        "extraClassrooms": extras,
        "roomDiscounts": room_discounts,
        "roomCounts": room_counts,
        "roomNumbers": room_numbers,
        "bidPriceInput": _optional_number(value.get("bidPriceInput"), "拟投标金额"),
        "budgetPriceInput": _optional_number(value.get("budgetPriceInput"), "预算金额"),
        "proposalDiscountPercent": 100 if proposal_discount is None else proposal_discount,
        "quoteTargets": _normalize_quote_targets(value.get("quoteTargets")),
        "quoteUnits": quote_units,
        "auxiliaryFees": (
            _normalize_auxiliary_fees(value.get("auxiliaryFees"))
            if business_type == SolutionTemplate.BUSINESS_PRODUCT
            or (isinstance(value.get("auxiliaryFees"), dict) and value["auxiliaryFees"].get("mode") == "manual")
            else {"mode": "manual", "items": []}
        ),
        "roomCategoryConfigs": deepcopy(value.get("roomCategoryConfigs") or {})
        if business_type == SolutionTemplate.BUSINESS_PROJECT and isinstance(value.get("roomCategoryConfigs"), dict)
        else {},
        "roomDeletedFixedItems": deepcopy(value.get("roomDeletedFixedItems") or {})
        if business_type == SolutionTemplate.BUSINESS_PROJECT and isinstance(value.get("roomDeletedFixedItems"), dict)
        else {},
        **attachments,
        "importSource": clean_text(value.get("importSource"), 200),
        "importedAt": clean_text(value.get("importedAt"), 40),
    }


def _template_attachment_payload(payload, template):
    from .template_attachments import template_attachment_payload
    return template_attachment_payload(payload, scope=template.scope, business_type=template.business_type)


def _normalize_preserved_template_payload(payload, previous, template, *, name=None):
    from .template_attachments import preserve_template_attachments
    if not isinstance(payload, dict):
        raise ApiError("模板内容格式无效", 422, "VALIDATION_ERROR")
    normalized = _normalize_template_payload(
        preserve_template_attachments(payload, previous or {}, scope=template.scope),
        name=name or clean_text(payload.get("name") or template.name, 200),
        business_type=template.business_type, scope=template.scope,
    )
    previous_rows = list((template.payload or {}).get("items") or [])
    previous_rows.extend((previous or {}).get("items") or [])
    validate_lectern_lengths(normalized["items"], previous_rows)
    return normalized


def _validate_template_attachments(request, template, payload, previous):
    from .solution_word_attachments import audit_attachment_changes, validate_attachment_map
    from .template_attachments import template_word_references
    before = template_word_references(previous, template.scope)
    if template.scope == SolutionTemplate.SCOPE_COMPANY:
        checked = validate_attachment_map(request, "template", template, {"模板": payload["templateWordAttachments"]})
        payload["templateWordAttachments"] = checked.get("模板", [])
    else:
        payload["roomWordAttachments"] = validate_attachment_map(request, "template", template, payload["roomWordAttachments"])
    audit_attachment_changes(request, "template", template.pk, before, template_word_references(payload, template.scope))


def _template_budget_total(payload, business_type):
    """Sum saved row budgets with the editor's pricing and classroom rules."""
    def number(value):
        try:
            result = decimal_or_none(value)
            return result if result is not None and result.is_finite() else None
        except (InvalidOperation, TypeError, ValueError):
            return None

    def override(row, key):
        snapshot = row.get("snapshot_json")
        snapshot = snapshot if isinstance(snapshot, dict) else {}
        overrides = snapshot.get("pricing_overrides")
        overrides = overrides if isinstance(overrides, dict) else {}
        value = row.get(key)
        return number(overrides.get(key) if value is None else value)

    product_business = business_type == SolutionTemplate.BUSINESS_PRODUCT
    counts = payload.get("roomCounts")
    counts = counts if isinstance(counts, dict) else {}
    total = Decimal("0")
    for row in payload.get("items") or []:
        if not isinstance(row, dict):
            continue
        unit = number(row.get("actual_factory_unit_price")) or Decimal("0")
        if not product_business:
            budget = override(row, "proposed_budget_unit_price")
            if budget is None:
                bid = override(row, "proposed_bid_unit_price")
                if bid is None:
                    rate = number(row.get("dealer_margin_rate")) or Decimal("0")
                    bid = unit / (1 - rate / 100) if rate < 100 else Decimal("0")
                rate = number(row.get("budget_audit_margin_rate")) or Decimal("0")
                budget = bid / (1 - rate / 100) if rate < 100 else Decimal("0")
            unit = budget
        raw_quantity = row.get("quantity")
        quantity = number(1 if raw_quantity in (None, "") else raw_quantity) or Decimal("0")
        count = Decimal("1") if product_business else max(
            number(counts.get(row.get("classroom_type") or "默认教室")) or Decimal("1"),
            Decimal("1"),
        )
        total += unit * quantity * count
    return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _template_out(template, user, *, detail=False):
    payload = template.payload if isinstance(template.payload, dict) else {}
    items = payload.get("items") if isinstance(payload.get("items"), list) else []
    classroom_names = {
        str(row.get("classroom_type") or "默认教室")
        for row in items
        if isinstance(row, dict)
    }
    classroom_names.update(
        str(row.get("name"))
        for row in (payload.get("extraClassrooms") or [])
        if isinstance(row, dict) and row.get("name")
    )
    source_solution = template.source_solution
    result = {
        "id": template.id,
        "name": template.name,
        "category_id": template.category_id,
        "category_name": template.category.name if template.category else "未分类",
        "usage_scenarios": template.usage_scenarios,
        "main_equipment": template.main_equipment,
        "variant_group_id": str(template.variant_group) if template.variant_group else None,
        "variant_group_name": template.variant_group_name if template.variant_group else "",
        "scope": template.scope,
        "business_type": template.business_type,
        "business_type_label": _business_label(template.business_type),
        "item_count": len(items),
        "classroom_count": 0 if template.business_type == SolutionTemplate.BUSINESS_PRODUCT else len(classroom_names),
        "total_budget_price": _template_budget_total(payload, template.business_type),
        "owner_id": template.owner_id,
        "owner_name": template.owner.name if template.owner else None,
        "created_by_name": template.created_by.name if template.created_by else None,
        "updated_by_name": template.updated_by.name if template.updated_by else None,
        "source_solution_id": template.source_solution_id,
        "source_solution_name": source_solution.name if source_solution else None,
        "source_opportunity_name": source_solution.opportunity.name if source_solution else None,
        "import_source": payload.get("importSource") or None,
        "can_edit": _can_edit_template(user, template),
        "created_at": template.created_at.isoformat(),
        "updated_at": template.updated_at.isoformat(),
    }
    if detail:
        from .template_attachments import template_attachment_payload
        result["attachment_scope"] = "template" if template.scope == SolutionTemplate.SCOPE_COMPANY else "classroom"
        result["payload"] = template_attachment_payload(payload, scope=template.scope, business_type=template.business_type)
    return result


def _source_solution_rows(request, user, business_type=""):
    # Fetch only picker metadata. Loading every repository's versions and full
    # item snapshots separately makes this list slow as the solution count grows.
    query = _crm_visible_solutions(request, user).filter(version_no__gt=0).annotate(
        source_priority=Case(
            When(review_status="approved", is_current=True, then=Value(0)),
            default=Value(1),
            output_field=IntegerField(),
        ),
    ).order_by("repository_id", "source_priority", "-version_no", "-id").values(
        "id", "repository_id", "name", "version_no", "updated_at",
        "opportunity__name", "opportunity__customer_name", "opportunity__order_type",
    )
    selected = []
    seen_repositories = set()
    for solution in query:
        repository_id = solution["repository_id"]
        if repository_id in seen_repositories:
            continue
        seen_repositories.add(repository_id)
        row_business_type = _business_type_for_order(solution["opportunity__order_type"])
        if business_type and business_type != row_business_type:
            continue
        selected.append({
            "id": solution["id"],
            "name": solution["name"],
            "opportunity_name": solution["opportunity__name"],
            "customer_name": solution["opportunity__customer_name"],
            "business_type": row_business_type,
            "business_type_label": _business_label(row_business_type),
            "version_no": solution["version_no"],
            "item_count": 0,
            "updated_at": solution["updated_at"].isoformat(),
        })
    if selected:
        item_counts = dict(SolutionItem.objects.filter(
            solution_id__in=[row["id"] for row in selected],
        ).values("solution_id").annotate(item_count=Count("pk")).values_list("solution_id", "item_count"))
        for row in selected:
            row["item_count"] = item_counts.get(row["id"], 0)
    return sorted(selected, key=lambda row: row["updated_at"], reverse=True)


@api_view
def solution_template_sources(request):
    user = _require_template_reader(request)
    if request.method != "GET":
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    business_type = clean_text(request.GET.get("business_type"), 20)
    if business_type and business_type not in TEMPLATE_BUSINESS_TYPES:
        raise ApiError("方案业务类型无效", 422, "VALIDATION_ERROR")
    return ok(_source_solution_rows(request, user, business_type))


@api_view
def export_solution_template(request, template_id):
    user = _require_template_reader(request)
    template = _visible_template(user, template_id)
    require_permission(request, "solution.export")
    if request.method != "GET":
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    payload = template.payload if isinstance(template.payload, dict) else {}
    if str(request.GET.get("use_working_draft") or "").lower() in {"1", "true", "yes"}:
        draft = SolutionTemplateWorkingDraft.objects.filter(template=template, user=user).first()
        check_draft_revision(draft, request.GET.get("_draft_revision"), template)
        if draft and isinstance(draft.payload, dict):
            payload = draft.payload
    # Templates have their own identity and personal revision. Project their
    # payload directly; never look up or create a same-numbered Solution.
    payload = {**payload, "items": payload.get("items") or []}
    solution = SimpleNamespace(
        id=template.pk,
        name=template.name,
        opportunity=SimpleNamespace(
            order_type=_business_label(template.business_type), source_opportunity_id="",
        ),
        opportunity_snapshot={},
        classroom_configs={},
        quote_units=payload.get("quoteUnits") or [],
        auxiliary_fees=payload.get("auxiliaryFees") or {},
    )
    # Template exports use the selectable workbook, including empty templates.
    if not request.GET.get("sections"):
        request.GET = request.GET.copy()
        request.GET["sections"] = "products,classrooms"
    return _export_solution_response(request, solution, items=[], draft_payload=payload)


@api_view
def solution_template_working_draft(request, template_id):
    user = _require_template_reader(request)
    template = _visible_template(user, template_id)
    if request.method == "GET":
        draft = SolutionTemplateWorkingDraft.objects.filter(template=template, user=user).first()
        if not draft:
            return ok({"payload": None, "revision": draft_revision(None, template)})
        from .template_attachments import preserve_template_attachments
        return ok({
            "revision": draft_revision(draft, template),
            "payload": _template_attachment_payload(preserve_template_attachments(
                draft.payload or {}, template.payload or {}, scope=template.scope, stored_draft=True,
            ), template),
            "updated_at": draft.updated_at.isoformat(),
        })
    if not _can_edit_template(user, template):
        if template.scope == SolutionTemplate.SCOPE_COMPANY:
            raise ApiError("只有商城管理员或项目管理员可以操作公司模板", 403, "FORBIDDEN")
        raise ApiError("只能操作自己的模板", 403, "FORBIDDEN")
    if request.method == "PUT":
        payload = body(request)
        from .solution_admin_prices import normalize_payload_prices
        with transaction.atomic():
            template = SolutionTemplate.objects.select_for_update().get(pk=template.pk)
            previous = SolutionTemplateWorkingDraft.objects.filter(template=template, user=user).first()
            check_draft_revision(previous, payload.get("_draft_revision"), template)
            normalized = _normalize_preserved_template_payload(payload, previous.payload if previous else template.payload, template)
            _validate_template_attachments(request, template, normalized, previous.payload if previous else template.payload)
            previous_rows = list((template.payload or {}).get("items") or [])
            if previous:
                previous_rows.extend((previous.payload or {}).get("items") or [])
            normalize_payload_prices(normalized, user, previous_rows)
            draft, _ = SolutionTemplateWorkingDraft.objects.update_or_create(
                template=template, user=user, defaults={"payload": normalized},
            )
        from .solution_a1_prices import price_updates
        return ok({"revision": draft_revision(draft, template), "updated_at": draft.updated_at.isoformat(),
                   "price_updates": price_updates(normalized)}, "模板工作草稿已自动保存")
    if request.method == "DELETE":
        with transaction.atomic():
            template = SolutionTemplate.objects.select_for_update().get(pk=template.pk)
            draft = SolutionTemplateWorkingDraft.objects.filter(template=template, user=user).first()
            check_draft_revision(draft, body(request).get("_draft_revision"), template)
            if draft:
                draft.delete()
        return ok(None, "模板工作草稿已清除")
    raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")


def _create_solution_from_template(request, user, template, payload):
    require_permission(request, "solution.edit")
    opportunity = _require_solution_opportunity(request, user, payload.get("opportunity_id"))
    if opportunity.is_history:
        raise ApiError("历史商机不支持新建方案", 409, "HISTORY_OPPORTUNITY")
    business_type = _business_type_for_order(opportunity.order_type)
    if business_type != template.business_type:
        raise ApiError(
            f"该模板属于{_business_label(template.business_type)}，不能用于{_business_label(business_type)}方案",
            409,
            "TEMPLATE_BUSINESS_TYPE_MISMATCH",
        )
    existing = Solution.objects.filter(
        opportunity=opportunity,
        is_deleted=False,
        review_status="approved",
    ).order_by("-version_no").first()
    if existing:
        raise ApiError("该商机已经有方案，请从现有版本继续编辑", 409, "SOLUTION_EXISTS")

    template_payload = _normalize_template_payload(
        template.payload,
        name=template.name,
        business_type=template.business_type,
        scope=template.scope,
    )
    from .template_attachments import template_attachment_fields
    room_attachments = template_attachment_fields(
        template_payload, scope=SolutionTemplate.SCOPE_PERSONAL, business_type=template.business_type,
    )
    solution_name = clean_text(payload.get("name") or template_payload.get("name") or template.name, 200)
    room_counts = template_payload.get("roomCounts") or {}
    room_numbers = template_payload.get("roomNumbers") or {}
    classroom_names = {
        str(row.get("classroom_type") or "默认教室")
        for row in template_payload["items"]
    }
    classroom_names.update(
        str(row.get("name"))
        for row in template_payload.get("extraClassrooms") or []
        if row.get("name")
    )
    classroom_configs = {}
    if template.business_type == SolutionTemplate.BUSINESS_PROJECT:
        classroom_configs = {
            name: {
                "count": max(int_or_none(room_counts.get(name)) or 1, 1),
                "numbers": _normalize_classroom_numbers(
                    room_numbers.get(name),
                    room_counts.get(name),
                ),
                "categories": deepcopy((template_payload.get("roomCategoryConfigs") or {}).get(name) or []),
                "deleted_fixed_items": deepcopy((template_payload.get("roomDeletedFixedItems") or {}).get(name) or []),
                "design_documents": deepcopy((room_attachments.get("roomDesignDocuments") or {}).get(name) or {}),
                "word_attachments": deepcopy((room_attachments.get("roomWordAttachments") or {}).get(name) or []),
            }
            for name in classroom_names
        }
    elif (room_attachments.get("roomWordAttachments") or {}).get("未分组"):
        classroom_configs = {"未分组": {"word_attachments": deepcopy(room_attachments["roomWordAttachments"]["未分组"])}}

    discount_percent = decimal_or_none(template_payload.get("proposalDiscountPercent"))
    if discount_percent is None:
        discount_percent = Decimal("100")
    discount = max(discount_percent, Decimal("0")) / Decimal("100")
    bid_input = decimal_or_none(template_payload.get("bidPriceInput"))
    budget_input = decimal_or_none(template_payload.get("budgetPriceInput"))
    if template.business_type == SolutionTemplate.BUSINESS_PROJECT:
        budget_input = (bid_input * Decimal("100") / discount_percent) if bid_input is not None and discount_percent > 0 else None

    with transaction.atomic():
        solution = Solution.objects.create(
            opportunity=opportunity,
            name=solution_name,
            created_by=user,
            version_no=0,
            review_status="draft",
            discount=discount,
            budget_price=budget_input,
            classroom_configs=classroom_configs,
            quote_units=deepcopy(template_payload.get("quoteUnits") or []),
            quote_targets=_normalize_quote_targets(template_payload.get("quoteTargets")),
            auxiliary_fees=(
                _normalize_auxiliary_fees(template_payload.get("auxiliaryFees"))
                if template.business_type == SolutionTemplate.BUSINESS_PRODUCT
                or (template_payload.get("auxiliaryFees") or {}).get("mode") == "manual"
                else {"mode": "manual", "items": []}
            ),
            remark=template_payload.get("remark") or "",
            opportunity_snapshot=_opportunity_snapshot(opportunity),
        )
        raw_items = template_payload["items"]
        product_ids = {
            int(row["product_id"])
            for row in raw_items
            if row.get("product_id") not in (None, "") and str(row.get("product_id")).isdigit()
        }
        products = {item.id: item for item in Product.objects.filter(id__in=product_ids, is_deleted=False)}
        lineage_keys = set()
        rows = []
        for index, row in enumerate(raw_items):
            product_id = int_or_none(row.get("product_id"))
            try:
                lineage_key = uuid.UUID(str(row.get("lineage_key")))
            except (TypeError, ValueError, AttributeError):
                lineage_key = uuid.uuid4()
            if lineage_key in lineage_keys:
                lineage_key = uuid.uuid4()
            lineage_keys.add(lineage_key)
            item_snapshot = deepcopy(row.get("snapshot_json") or {})
            actual_factory_price = decimal_or_none(row.get("actual_factory_unit_price"))
            if actual_factory_price is None:
                actual_factory_price = decimal_or_none(item_snapshot.get("salesperson_price"))
            if actual_factory_price is None:
                actual_factory_price = decimal_or_none(row.get("a1_unit_price"))
            if actual_factory_price is None:
                actual_factory_price = decimal_or_none(row.get("cost_price"))
            if actual_factory_price is None:
                actual_factory_price = decimal_or_none(row.get("dealer_unit_price"))
            rows.append(SolutionItem(
                solution=solution,
                product=products.get(product_id),
                lineage_key=lineage_key,
                snapshot_json=item_snapshot,
                quantity=quantity_or_default(row.get("quantity"), allow_zero=True),
                unit_price=decimal_or_none(row.get("unit_price")),
                discount=decimal_or_none(row.get("discount")) or Decimal("1"),
                cost_price=decimal_or_none(row.get("cost_price")),
                a1_unit_price=decimal_or_none(row.get("a1_unit_price")) if row.get("a1_unit_price") is not None else decimal_or_none(row.get("cost_price")),
                a0_unit_price=decimal_or_none(row.get("a0_unit_price")),
                bom_unit_price=decimal_or_none(row.get("bom_unit_price")),
                dealer_unit_price=decimal_or_none(row.get("dealer_unit_price")),
                actual_factory_unit_price=actual_factory_price,
                dealer_margin_rate=decimal_or_none(row.get("dealer_margin_rate")) or Decimal("0"),
                budget_audit_margin_rate=decimal_or_none(row.get("budget_audit_margin_rate")) or Decimal("0"),
                bid_unit_price=decimal_or_none(row.get("bid_unit_price")),
                bid_adjustment=decimal_or_none(row.get("bid_adjustment")) or Decimal("0"),
                remark=clean_text(row.get("remark"), 2000),
                sort_order=index,
                classroom_type=clean_text(
                    row.get("classroom_type") or ("未分组" if template.business_type == SolutionTemplate.BUSINESS_PRODUCT else "默认教室"),
                    100,
                ),
            ))
        SolutionItem.objects.bulk_create(rows)
        _recalculate(solution)
        audit(
            request,
            object_type="solution",
            object_id=solution.id,
            action="create_from_template",
            after=solution_out(solution, True),
            summary=f"从模板“{template.name}”创建方案 {solution.name}",
        )
    return solution


@api_view
@_track_excel_import_media
def import_solution_template(request):
    if request.method != "POST":
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    user = _require_template_reader(request)
    require_permission(request, "solution.edit")
    scope = clean_text(request.POST.get("scope") or SolutionTemplate.SCOPE_PERSONAL, 20)
    if scope not in TEMPLATE_SCOPES:
        raise ApiError("模板范围无效", 422, "VALIDATION_ERROR")
    if scope == SolutionTemplate.SCOPE_COMPANY and not _can_create_company_template(user):
        raise ApiError("只有商城管理员或项目管理员可以新建公司模板", 403, "FORBIDDEN")
    business_type = clean_text(request.POST.get("business_type"), 20)
    if business_type not in TEMPLATE_BUSINESS_TYPES:
        raise ApiError("请选择产品销售或项目销售", 422, "VALIDATION_ERROR")
    import_mode = clean_text(request.POST.get("import_mode") or "match", 20).lower()
    if import_mode not in {"match", "direct"}:
        raise ApiError("方案 Excel 导入模式无效", 422, "VALIDATION_ERROR")
    if import_mode == "direct" and not can_use_direct_solution_import(user):
        raise ApiError("无权使用方案 Excel 直接录入模式", 403, "FORBIDDEN")
    name = clean_text(request.POST.get("name"), 200)
    if not name:
        raise ApiError("请填写模板名称", 422, "VALIDATION_ERROR")
    uploaded = request.FILES.get("file") or request.FILES.get("excel")
    media_tracker = request._excel_import_media_tracker
    with transaction.atomic():
        template_payload, import_stats = _parse_solution_excel(
            uploaded, user, business_type == SolutionTemplate.BUSINESS_PRODUCT,
            _empty_template_payload(name), media_tracker, import_mode=import_mode,
        )
        template_payload["name"] = name
        template_payload = _normalize_template_payload(
            template_payload, name=name, business_type=business_type, scope=scope,
        )
        template = SolutionTemplate.objects.create(
            name=name,
            scope=scope,
            business_type=business_type,
            category=_category_for_template(user, request.POST, scope),
            **_template_preview_values(request.POST),
            payload=template_payload,
            owner=user if scope == SolutionTemplate.SCOPE_PERSONAL else None,
            created_by=user,
            updated_by=user,
        )
        audit(
            request,
            object_type="solution_template",
            object_id=template.id,
            action="create",
            after={"template": _template_out(template, user, detail=True), **{
                key: value for key, value in import_stats.items() if key.endswith("_count")
            }},
            summary=f"从 Excel 创建{_business_label(business_type)}模板 {template.name}",
        )
    media_tracker.commit({}, template_payload, None)
    return ok({**_template_out(template, user, detail=True), "import_stats": import_stats}, "模板已创建并导入 Excel", 201)


@api_view
@_track_excel_import_media
def import_solution_template_draft(request, template_id):
    if request.method != "POST":
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    user = _require_template_reader(request)
    template = _visible_template(user, template_id)
    if not _can_edit_template(user, template):
        raise ApiError("无权编辑该方案模板", 403, "FORBIDDEN")
    require_permission(request, "solution.edit")
    import_mode = clean_text(request.POST.get("import_mode") or "match", 20).lower()
    if import_mode not in {"match", "direct"}:
        raise ApiError("方案 Excel 导入模式无效", 422, "VALIDATION_ERROR")
    if import_mode == "direct" and not can_use_direct_solution_import(user):
        raise ApiError("无权使用方案 Excel 直接录入模式", 403, "FORBIDDEN")

    existing = SolutionTemplateWorkingDraft.objects.filter(template=template, user=user).first()
    base_payload = _template_attachment_payload(
        existing.payload if existing and isinstance(existing.payload, dict) else template.payload, template,
    )
    uploaded = request.FILES.get("file") or request.FILES.get("excel")
    media_tracker = request._excel_import_media_tracker
    previous_payload = {}
    with transaction.atomic():
        template = SolutionTemplate.objects.select_for_update().get(pk=template.pk)
        imported_payload, import_stats = _parse_solution_excel(
            uploaded, user, template.business_type == SolutionTemplate.BUSINESS_PRODUCT,
            base_payload if isinstance(base_payload, dict) else _empty_template_payload(template.name),
            media_tracker,
            import_mode=import_mode,
        )
        imported_payload = _normalize_template_payload(
            imported_payload, name=template.name, business_type=template.business_type, scope=template.scope,
        )
        draft = SolutionTemplateWorkingDraft.objects.select_for_update().filter(template=template, user=user).first()
        check_draft_revision(draft, request.POST.get("_draft_revision"), template)
        if draft:
            previous_payload = deepcopy(draft.payload) if isinstance(draft.payload, dict) else {}
            draft.payload = imported_payload
            draft.save(update_fields=["payload", "updated_at"])
        else:
            draft = SolutionTemplateWorkingDraft.objects.create(
                template=template, user=user, payload=imported_payload,
            )
        audit(
            request,
            object_type="solution_template",
            object_id=template.id,
            action="import_excel",
            after={"temp_created_ids": import_stats["temp_created_ids"], "filename": uploaded.name, **{
                key: value for key, value in import_stats.items() if key.endswith("_count")
            }},
            summary=f"向模板“{template.name}”的工作草稿导入 Excel",
        )
    media_tracker.commit(previous_payload, imported_payload, None)

    return ok({"payload": imported_payload, "revision": draft_revision(draft, template), **import_stats}, "模板 Excel 已导入工作草稿")


@api_view
def solution_templates(request, template_id=None, action=None):
    user = _require_template_reader(request)
    if request.method == "GET":
        if template_id:
            template = _visible_template(user, template_id)
            return ok(_template_out(template, user, detail=True))
        scope = clean_text(request.GET.get("scope") or SolutionTemplate.SCOPE_PERSONAL, 20)
        if scope not in TEMPLATE_SCOPES:
            raise ApiError("模板范围无效", 422, "VALIDATION_ERROR")
        business_type = clean_text(request.GET.get("business_type"), 20)
        if business_type and business_type not in TEMPLATE_BUSINESS_TYPES:
            raise ApiError("方案业务类型无效", 422, "VALIDATION_ERROR")
        query = SolutionTemplate.objects.filter(scope=scope, is_deleted=False).select_related(
            "owner", "created_by", "updated_by", "source_solution", "source_solution__opportunity", "category",
        )
        if scope == SolutionTemplate.SCOPE_PERSONAL:
            query = query.filter(owner=user)
        if business_type:
            query = query.filter(business_type=business_type)
        return ok([_template_out(item, user) for item in query])

    payload = body(request)
    if request.method == "POST" and not template_id:
        require_permission(request, "solution.edit")
        scope = clean_text(payload.get("scope") or SolutionTemplate.SCOPE_PERSONAL, 20)
        if scope not in TEMPLATE_SCOPES:
            raise ApiError("模板范围无效", 422, "VALIDATION_ERROR")
        if scope == SolutionTemplate.SCOPE_COMPANY and not _can_create_company_template(user):
            raise ApiError("只有商城管理员或项目管理员可以新建公司模板", 403, "FORBIDDEN")
        source_solution = None
        source_solution_id = int_or_none(payload.get("source_solution_id"))
        raw_template_id = payload.get("source_template_id")
        source_template_id = None
        if raw_template_id not in (None, ""):
            if (isinstance(raw_template_id, bool) or not str(raw_template_id).isascii()
                    or not str(raw_template_id).isdigit() or int(raw_template_id) <= 0):
                raise ApiError("请选择有效的来源模板", 422, "VALIDATION_ERROR")
            source_template_id = int(raw_template_id)
        if source_solution_id and source_template_id:
            raise ApiError("来源方案与来源模板不能同时选择", 422, "VALIDATION_ERROR")
        preview_values = _template_preview_values(payload)
        if source_template_id:
            source_template = _visible_template(user, source_template_id)
            business_type = source_template.business_type
            template_payload = _template_attachment_payload(source_template.payload, source_template)
            default_name = f"{source_template.name}（副本）"
            preview_values = {
                "usage_scenarios": source_template.usage_scenarios,
                "main_equipment": source_template.main_equipment,
                **preview_values,
            }
        elif source_solution_id:
            source_solution = _crm_visible_solutions(request, user).filter(
                pk=source_solution_id,
                version_no__gt=0,
            ).prefetch_related("items").first()
            if not source_solution:
                raise ApiError("来源方案不存在或无权访问", 404, "NOT_FOUND")
            business_type = _business_type_for_order(source_solution.opportunity.order_type)
            template_payload = _template_payload_from_solution(source_solution)
            default_name = f"{source_solution.name}模板"
        else:
            business_type = clean_text(payload.get("business_type"), 20)
            if business_type not in TEMPLATE_BUSINESS_TYPES:
                raise ApiError("请选择产品销售或项目销售", 422, "VALIDATION_ERROR")
            default_name = "新方案模板"
            template_payload = _empty_template_payload(default_name)
        name = clean_text(payload.get("name") or default_name, 200)
        if not name:
            raise ApiError("请填写模板名称", 422, "VALIDATION_ERROR")
        template_payload["name"] = name
        template_payload = _normalize_template_payload(template_payload, name=name, business_type=business_type, scope=scope)
        with transaction.atomic():
            template = SolutionTemplate.objects.create(
                name=name,
                scope=scope,
                business_type=business_type,
                category=_category_for_template(user, payload, scope),
                **preview_values,
                payload=template_payload,
                owner=user if scope == SolutionTemplate.SCOPE_PERSONAL else None,
                source_solution=source_solution,
                created_by=user,
                updated_by=user,
            )
        audit(
            request,
            object_type="solution_template",
            object_id=template.id,
            action="create",
            after=_template_out(template, user, detail=True),
            summary=f"创建{_business_label(business_type)}模板 {template.name}",
        )
        return ok(_template_out(template, user, detail=True), "模板已创建", 201)

    template = _visible_template(user, template_id)
    if request.method == "POST" and action == "instantiate":
        solution = _create_solution_from_template(request, user, template, payload)
        return ok(solution_out(solution, True), "已从模板创建方案", 201)
    if not _can_edit_template(user, template):
        if template.scope == SolutionTemplate.SCOPE_COMPANY:
            raise ApiError("只有商城管理员或项目管理员可以操作公司模板", 403, "FORBIDDEN")
        raise ApiError("只能操作自己的模板", 403, "FORBIDDEN")
    if request.method == "PUT":
        if action == "preview":
            before = _template_out(template, user)
            with transaction.atomic():
                fields = ["updated_by", "updated_at"]
                if "category_id" in payload:
                    category = _category_for_template(user, payload, template.scope)
                    if category.pk != template.category_id:
                        # A single version moved through its metadata editor is
                        # detached; dragging the grouped row moves every version.
                        template.variant_group = None
                        template.variant_group_name = ""
                        fields.extend(["variant_group", "variant_group_name"])
                    template.category = category
                    fields.append("category")
                for key, value in _template_preview_values(payload).items():
                    setattr(template, key, value)
                    fields.append(key)
                template.updated_by = user
                template.save(update_fields=fields)
                audit(request, object_type="solution_template", object_id=template.pk,
                      action="update", before=before, after=_template_out(template, user),
                      summary=f"更新模板简介 {template.name}")
            return ok(_template_out(template, user), "模板简介已保存")
        with transaction.atomic():
            template = SolutionTemplate.objects.select_for_update().get(pk=template.pk)
            name = clean_text(payload.get("name") or template.name, 200)
            if not name:
                raise ApiError("请填写模板名称", 422, "VALIDATION_ERROR")
            before = _template_out(template, user, detail=True)
            from .solution_admin_prices import normalize_payload_prices
            previous_rows = list((template.payload or {}).get("items") or [])
            previous = SolutionTemplateWorkingDraft.objects.filter(template=template, user=user).first()
            check_draft_revision(previous, payload.get("_draft_revision"), template)
            submitted_payload = payload.get("payload") if "payload" in payload else {
                key: value for key, value in (template.payload or {}).items()
                if key not in {"templateDesignDocuments", "templateWordAttachments", "roomDesignDocuments", "roomWordAttachments"}
            }
            template_payload = _normalize_preserved_template_payload(
                submitted_payload,
                previous.payload if previous else template.payload, template, name=name,
            )
            template_payload["name"] = name
            _validate_template_attachments(request, template, template_payload, previous.payload if previous else template.payload)
            if previous:
                previous_rows.extend((previous.payload or {}).get("items") or [])
            normalize_payload_prices(template_payload, user, previous_rows)
            template.name = name
            template.payload = template_payload
            template.updated_by = user
            template.save(update_fields=["name", "payload", "updated_by", "updated_at"])
            SolutionTemplateWorkingDraft.objects.filter(template=template, user=user).delete()
        audit(
            request,
            object_type="solution_template",
            object_id=template.id,
            action="update",
            before=before,
            after=_template_out(template, user, detail=True),
            summary=f"更新模板 {template.name}",
        )
        return ok(_template_out(template, user, detail=True), "模板已保存")
    if request.method == "DELETE":
        before = _template_out(template, user, detail=True)
        template.is_deleted = True
        template.updated_by = user
        template.save(update_fields=["is_deleted", "updated_by", "updated_at"])
        audit(
            request,
            object_type="solution_template",
            object_id=template.id,
            action="delete",
            before=before,
            summary=f"删除模板 {template.name}",
        )
        return ok(None, "模板已删除")
    raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
