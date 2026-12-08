"""Visible project product rows, grouped views and audited single-row completion."""
import hashlib
import json
from decimal import Decimal
import uuid

from django.core.cache import cache
from django.core import signing
from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from .api_utils import ApiError, api_view, audit, body, can_manage, method, ok, permission_codes, require_permission
from .solution_a1_prices import A1_PERMISSION, can_edit_a1, forbidden_a1
from .models import Opportunity, Solution, SolutionItem
from .price_lookup import item_kingdee_code
from .project_product_prices import EDIT_MARKER, PRICE_FIELDS, PRICE_MODELS, parse_number, price_values, row_revision
from .serializers import _opportunity_owner_name
from .solution_anomalies import quote_unit_price
from .views_sales import STAGES, _classroom_count, _is_product_order_type, _solution_order_type
from .views_statistics import _is_rankable_product, _visible_opportunity_query


ZERO = Decimal("0")
STATUSES = {"active": "进行中", "completed": "已完成", "failed": "失败/放弃"}
STAGE_LABELS = {**dict(STAGES), "contract_review": "项目待审", "project_review": "项目待审", "project_signed": "项目签订"}


def _status(project):
    if project.crm_status == project.CRM_STATUS_FAILED or project.stage == "lost":
        return "failed"
    return "completed" if project.presales_completed else "active"


def _product(item):
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    resolution = snapshot.get("manual_match_resolution")
    retained = (resolution.get("retained_fields") or []) if isinstance(resolution, dict) else []
    product = item.product
    fields = {}
    for field in ("name", "model", "brand", "unit"):
        value = snapshot.get(field) or ""
        if product and not snapshot.get("custom_option_product") and field not in retained:
            value = getattr(product, field) or value
        fields[field] = str(value).strip()
    fields["name"] = fields["name"] or "未命名产品"
    source = "product" if item.product_id else "temp" if snapshot.get("temp_product_id") else "unmatched"
    # Unmatched lines cannot safely be merged across imports by name alone.
    identity = [source, item.product_id or snapshot.get("temp_product_id") or item.id, dict(fields)]
    customization = snapshot.get("quote_customization") or snapshot.get("customization")
    customization = customization if isinstance(customization, dict) else {}
    customized = bool(customization.get("enabled") or customization.get("content") or customization.get("points"))
    if customized:
        identity.append({"content": customization.get("content"), "attachments": sorted(
            str(file.get("sha256") or file.get("url") or file.get("name") or "")
            for file in customization.get("attachments", []) if isinstance(file, dict)
        ), "points": sorted([
            {key: point.get(key) for key in ("key", "note", "image")}
            for point in customization.get("points", []) if isinstance(point, dict)
        ], key=lambda row: json.dumps(row, sort_keys=True))})
    option_groups = snapshot.get("option_selection")
    option_groups = option_groups if isinstance(option_groups, list) else []
    configuration = []
    for group in option_groups:
        if not isinstance(group, dict):
            continue
        components = []
        for option in group.get("products", []):
            if not isinstance(option, dict):
                continue
            # Prices and display images can change between quotations of the same configuration.
            option_identity = next(([key, str(option[key])] for key in (
                "mall_product_id", "archive_product_id", "product_id", "key", "label",
            ) if option.get(key)), ["label", ""])
            components.append({"identity": option_identity,
                               "quantity": str(Decimal(str(option.get("quantity") or 1)).normalize())})
        configuration.append({"key": group.get("key"), "products": sorted(components, key=lambda row: json.dumps(row, sort_keys=True)),
                              "selected": group.get("selected") if not components else None})
    identity.append(sorted(configuration, key=lambda row: json.dumps(row, sort_keys=True)))
    identity.append({key: snapshot.get(key) for key in (
        "custom_option_product", "custom_option_inputs", "custom_parameter_text", "configuration_info", "project_parameter",
        "import_parameter_resolution",
    ) if snapshot.get(key)})
    if "parameter" in retained or snapshot.get("custom_option_product"):
        identity.append(snapshot.get("archive_parameters") or snapshot.get("specs"))
    fields.update(
        key=hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        source=source,
        customized=bool(customized or snapshot.get("custom_option_product")),
        configuration=str(customization.get("content") or snapshot.get("custom_parameter_text") or snapshot.get("option_summary") or snapshot.get("configuration_info") or ""),
    )
    return fields


def _ids(request, name):
    raw = str(request.GET.get(name) or "")
    if not raw:
        return set()
    values = raw.split(",")
    if len(values) > 500 or any(not value.isdecimal() or int(value) < 1 for value in values):
        raise ApiError("筛选参数无效", 422, "INVALID_FILTER")
    return {int(value) for value in values}


def _page(request):
    try:
        page = int(request.GET.get("page", 1))
        size = int(request.GET.get("page_size", 25))
    except (ValueError, TypeError):
        raise ApiError("分页参数无效", 422, "INVALID_PAGE")
    if page < 1 or not 1 <= size <= 100:
        raise ApiError("分页参数无效", 422, "INVALID_PAGE")
    return page, size


def _workspace_solutions(visible, user, codes):
    """One current source per repository; unpublished work retains existing visibility."""
    peers = Solution.objects.filter(repository_id=OuterRef("repository_id"), is_deleted=False)
    query = Solution.objects.filter(opportunity_id__in=visible.values("id"), is_deleted=False).annotate(
        _has_current=Exists(peers.filter(is_current=True, review_status="approved", version_no__gt=0)),
        _has_newer=Exists(peers.filter(version_no__gt=OuterRef("version_no"))),
    ).filter(
        Q(is_current=True, review_status="approved", version_no__gt=0)
        | Q(_has_current=False, _has_newer=False, review_status__in=["draft", "pending", "rejected"]),
    ).filter(Q(version_no__gt=0) | Q(created_by=user))
    if "*" not in codes and "solution.review" not in codes:
        query = query.filter(Q(review_status="approved") | Q(created_by=user))
    return query


def _context(solution):
    project = solution.opportunity
    stage = str(project.stage or "").strip()
    return {
        "project_id": project.id, "project_name": project.name, "customer_name": project.customer_name,
        "stage": stage, "stage_label": STAGE_LABELS.get(stage, stage or "未设置"),
        "owner_name": _opportunity_owner_name(project), "status": STATUSES[_status(project)],
        "solution_id": solution.id, "solution_name": solution.name, "version_no": solution.version_no,
        "solution_state": "current" if solution.is_current and solution.review_status == "approved" else solution.review_status,
    }


def _can_edit(solution, codes):
    return bool(("*" in codes or "solution.edit" in codes) and solution.review_status != "pending")


def _row(item, solution, *, admin, codes, context=None, product=None):
    count = 1 if _is_product_order_type(_solution_order_type(solution)) else _classroom_count(solution, item.classroom_type)
    quantity = (item.quantity or ZERO) * count
    values, sources = price_values(item, admin=admin)
    allowed = _can_edit(solution, codes)
    return {
        **(context or _context(solution)), **(product or _product(item)),
        "id": item.id, "kingdee_code": item_kingdee_code(item), "classroom": item.classroom_type or "未分组",
        "item_quantity": item.quantity, "classroom_count": count, "quantity": quantity,
        "unit_price": quote_unit_price(item), "amount": (quantity * quote_unit_price(item)).quantize(Decimal("0.01")),
        **values, "price_sources": sources, "missing_prices": [key for key, value in values.items() if value is None],
        "remark": item.remark, "revision": row_revision(item, solution),
        "editable_fields": [*[key for key in values if key != "a1_unit_price" or "*" in codes or A1_PERMISSION in codes], "item_quantity", "remark"] if allowed else [],
        "reference_price_fields": ["a1_unit_price"] if allowed else [],
        "price_lookup": allowed,
        "edit_block_reason": "方案审核中，暂不可修改" if solution.review_status == "pending" else "" if allowed else "无方案编辑权限",
    }


def _price_filters(request, allowed):
    filters = {}
    for key, _, _ in PRICE_FIELDS:
        state = request.GET.get(key, "")
        if not state:
            continue
        if key not in allowed:
            raise ApiError("无权筛选此价格字段", 403, "PRICE_FIELD_FORBIDDEN")
        if state not in {"missing", "zero", "filled"}:
            raise ApiError("价格筛选条件无效", 422, "INVALID_FILTER")
        filters[key] = state
    missing = request.GET.get("missing", "")
    if missing not in {"", "1"}:
        raise ApiError("缺价筛选条件无效", 422, "INVALID_FILTER")
    return filters, bool(missing)


def _matches_prices(values, filters, missing):
    if missing and all(value is not None for value in values.values()):
        return False
    return all((values[key] is None if state == "missing" else values[key] == 0 if state == "zero"
                else values[key] is not None) for key, state in filters.items())


@api_view
def project_products(request):
    method(request, "GET")
    user = require_permission(request, "opportunity.menu")
    codes, admin = set(permission_codes(user)), can_manage(user)
    fields = [{"key": key, "label": label} for key, label, _ in PRICE_FIELDS if admin or key not in {"a0_unit_price", "bom_unit_price"}]
    price_filters, missing = _price_filters(request, {field["key"] for field in fields})
    view = request.GET.get("view", "details")
    if view not in {"details", "products"}:
        raise ApiError("统计视图无效", 422, "INVALID_VIEW")
    page, size = _page(request)
    project_ids, solution_ids = _ids(request, "projects"), _ids(request, "solutions")
    stages = {value.strip() for value in str(request.GET.get("stages") or "").split(",") if value.strip()}
    if len(stages) > 100 or any(len(value) > 200 for value in stages):
        raise ApiError("阶段筛选条件无效", 422, "INVALID_FILTER")
    owner, status = str(request.GET.get("owner") or ""), str(request.GET.get("status") or "")
    if status and status not in STATUSES:
        raise ApiError("项目状态无效", 422, "INVALID_FILTER")
    keyword = str(request.GET.get("q") or "").strip().casefold()
    project_keyword = str(request.GET.get("project_q") or "").strip().casefold()
    product_key = str(request.GET.get("product_key") or "")
    visible, syncing = _visible_opportunity_query(request, user)
    solutions = _workspace_solutions(visible, user, codes).select_related(
        "opportunity", "opportunity__owner", "opportunity__crm_owner_override",
    ).only(
        "id", "name", "version_no", "classroom_configs", "opportunity_snapshot", "repository_id", "review_status", "is_current",
        "opportunity__id", "opportunity__name", "opportunity__customer_name", "opportunity__order_type",
        "opportunity__source_opportunity_id", "opportunity__crm_status", "opportunity__stage",
        "opportunity__presales_completed", "opportunity__crm_owner_name",
        "opportunity__owner__id", "opportunity__owner__name", "opportunity__owner__auth_user_id", "opportunity__crm_owner_override__id",
    ).order_by("opportunity__name", "opportunity_id", "name", "id")
    projects, owners, choices, selected, stage_choices = {}, {}, [], {}, set()
    for solution in solutions:
        project, context = solution.opportunity, _context(solution)
        owner_name = context["owner_name"]
        owner_key = str(project.owner_id or "") if project.owner and not project.crm_owner_override_id else ""
        owner_key = owner_key or f"crm:{owner_name}"
        projects[project.id] = {"value": str(project.id), "label": project.name, "searchText": project.customer_name}
        owners[owner_key] = {"value": owner_key, "label": owner_name}
        choices.append({"value": str(solution.id), "project_id": str(project.id),
                        "label": f"{project.name} / {solution.name} · V{solution.version_no}"})
        stage_choices.add(context["stage_label"])
        if (project_ids and project.id not in project_ids) or (solution_ids and solution.id not in solution_ids):
            continue
        if (owner and owner != owner_key) or (status and status != _status(project)):
            continue
        if stages and context["stage_label"] not in stages:
            continue
        if project_keyword and project_keyword not in project.name.casefold():
            continue
        selected[solution.id] = (solution, context)
    items = SolutionItem.objects.filter(solution_id__in=selected).select_related("product").only(
        "id", "solution_id", "product_id", "snapshot_json", "classroom_type", "quantity", "remark", "updated_at",
        "actual_factory_unit_price", "dealer_unit_price", "unit_price", "a1_unit_price", "a0_unit_price", "bom_unit_price",
        "product__id", "product__kingdee_code", "product__name", "product__model", "product__brand", "product__unit", "product__a0_price", "product__bom_price",
    ).order_by("solution_id", "classroom_type", "sort_order", "id")
    groups, details, matched_projects, matched_solutions = {}, [], set(), set()
    line_count, missing_count, amount = 0, 0, ZERO
    start = (page - 1) * size
    for item in items.iterator(chunk_size=1000):
        if not _is_rankable_product(item, item.snapshot_json or {}):
            continue
        product = _product(item)
        if keyword and keyword not in " ".join(product[key] for key in ("name", "model", "brand")).casefold():
            continue
        if product_key and product["key"] != product_key:
            continue
        values, _ = price_values(item, admin=admin)
        if not _matches_prices(values, price_filters, missing):
            continue
        solution, context = selected[item.solution_id]
        count = 1 if _is_product_order_type(_solution_order_type(solution)) else _classroom_count(solution, item.classroom_type)
        quantity = (item.quantity or ZERO) * count
        subtotal = (quantity * quote_unit_price(item)).quantize(Decimal("0.01"))
        row_missing = any(value is None for value in values.values())
        if view == "details" and start <= line_count < start + size:
            details.append(_row(item, solution, admin=admin, codes=codes, context=context, product=product))
        line_count += 1
        missing_count += row_missing
        amount += subtotal
        matched_projects.add(context["project_id"])
        matched_solutions.add(solution.id)
        group = groups.setdefault(product["key"], {**product, "quantity": ZERO, "amount": ZERO, "projects": {},
            "line_count": 0, "missing_count": 0, "price_ranges": {key: {"values": set(), "missing_count": 0} for key in values}})
        group["quantity"] += quantity
        group["amount"] += subtotal
        group["line_count"] += 1
        group["missing_count"] += row_missing
        for key, value in values.items():
            if value is None:
                group["price_ranges"][key]["missing_count"] += 1
            else:
                group["price_ranges"][key]["values"].add(value)
        contribution = group["projects"].setdefault(context["project_id"], {
            "id": context["project_id"], "name": context["project_name"], "quantity": ZERO, "amount": ZERO, "missing_count": 0,
        })
        contribution["quantity"] += quantity
        contribution["amount"] += subtotal
        contribution["missing_count"] += row_missing
    total = line_count if view == "details" else len(groups)
    result = details
    if view == "products":
        result = sorted(groups.values(), key=lambda row: (row["name"], row["model"], row["key"]))[start:start + size]
        for row in result:
            row["projects"] = sorted(row["projects"].values(), key=lambda project: (project["name"], project["id"]))
            row["project_count"] = len(row["projects"])
            for stats in row["price_ranges"].values():
                values = sorted(stats["values"])
                stats.update(values=values[:3], distinct_count=len(values), minimum=values[0] if values else None, maximum=values[-1] if values else None)
    response = ok({
        "items": result, "total": total, "page": page, "page_size": size,
        "summary": {"project_count": len(matched_projects), "solution_count": len(matched_solutions),
                    "product_count": len(groups), "line_count": line_count, "amount": amount, "missing_count": missing_count},
        "options": {"projects": list(projects.values()), "owners": sorted(owners.values(), key=lambda row: row["label"]),
                    "solutions": choices, "statuses": [{"value": key, "label": label} for key, label in STATUSES.items()],
                    "stages": [{"value": label, "label": label} for label in sorted(stage_choices)]},
        "crm_syncing": syncing, "price_fields": fields, "row_editing": True, "stage_filtering": True,
    })
    response["Cache-Control"] = "private, no-store"
    return response


@api_view
def project_product_item(request, item_id):
    if request.method not in {"GET", "PATCH"}:
        raise ApiError("请求方法不受支持", 405)
    user = require_permission(request, "opportunity.menu")
    codes, admin = set(permission_codes(user)), can_manage(user)
    visible, _ = _visible_opportunity_query(request, user)
    eligible = _workspace_solutions(visible, user, codes)
    item = SolutionItem.objects.select_related("solution__opportunity", "product").filter(pk=item_id, solution__in=eligible).first()
    if not item or not _is_rankable_product(item, item.snapshot_json or {}):
        raise ApiError("产品行不存在或无权访问", 404, "NOT_FOUND")
    if request.method == "GET":
        data = _row(item, item.solution, admin=admin, codes=codes)
        if request.GET.get("lookup_prices") == "1":
            require_permission(request, "solution.edit")
            if not _can_edit(item.solution, codes):
                raise ApiError("方案审核中，暂不可补价", 409, "IMMUTABLE_SOLUTION_VERSION")
            from .price_lookup import completion_values, lookup_prices, ROW_FIELDS
            from .product_source import ProductSourceError
            code = item_kingdee_code(item)
            try:
                result = lookup_prices([code])[code] if code else {
                    "status": "no_code", "prices": {}, "source": {}, "conflicts": [],
                }
            except ProductSourceError as exc:
                raise ApiError(str(exc), 502, "PRICE_LOOKUP_FAILED") from exc
            changes, sources = completion_values(item, result, admin=admin)
            visible_keys = set(ROW_FIELDS.values()) if admin else {"a1_price"}
            token = signing.dumps({"user": user.pk, "item": item.pk, "revision": data["revision"],
                                   "changes": {field: str(value) for field, value in changes.items()}, "sources": sources},
                                  salt="mall.price-completion") if changes else None
            data["price_completion"] = {"status": result["status"], "kingdee_code": code,
                                        "changes": changes, "token": token,
                                        "conflicts": [key for key in result["conflicts"] if key in visible_keys]}
        response = ok(data)
    else:
        require_permission(request, "solution.edit")
        payload = body(request)
        changes = payload.get("changes")
        if not isinstance(changes, dict) or not changes:
            raise ApiError("请提交本行需要修改的字段", 422, "INVALID_ROW_FIELDS")
        allowed = {key for key, _, _ in PRICE_FIELDS if admin or key not in {"a0_unit_price", "bom_unit_price"}} | {"item_quantity", "remark"}
        if set(changes) & {"a0_unit_price", "bom_unit_price"} and not admin:
            raise ApiError("无权修改 A0/BOM 单价", 403, "PRICE_FIELD_FORBIDDEN")
        if set(changes) - allowed:
            raise ApiError("包含不可在此维护的字段", 422, "INVALID_ROW_FIELDS")
        parsed = {}
        for key, value in changes.items():
            if key == "remark":
                if not isinstance(value, str) or len(value) > 2000:
                    raise ApiError("备注最多 2000 字", 422, "INVALID_ROW_VALUE")
                parsed["remark"] = value
            else:
                label = next((label for field, label, _ in PRICE_FIELDS if field == key), "数量")
                parsed["quantity" if key == "item_quantity" else PRICE_MODELS[key]] = parse_number(value, label, quantity=key == "item_quantity")
        with transaction.atomic():
            from .solution_public_fees import lock_repository
            from .views_sales import _recalculate
            lock_repository(item.solution)
            Opportunity.objects.select_for_update().only("id").get(pk=item.solution.opportunity_id)
            # Re-evaluate current version membership after the repository lock.
            item = SolutionItem.objects.select_for_update(of=("self",)).select_related("solution__opportunity", "product").filter(
                pk=item_id, solution__in=eligible,
            ).first()
            if not item:
                raise ApiError("方案生效版本已变化，请刷新后重新编辑", 409, "PROJECT_PRODUCT_ROW_CHANGED")
            solution = item.solution
            if not _can_edit(solution, codes):
                raise ApiError("方案审核中，暂不可修改", 409, "IMMUTABLE_SOLUTION_VERSION")
            if not isinstance(payload.get("revision"), str) or payload["revision"] != row_revision(item, solution):
                raise ApiError("此行或方案已被更新，请重新读取后再编辑；本次填写已保留。", 409, "PROJECT_PRODUCT_ROW_CHANGED")
            from .price_lookup import SOURCE_KEY
            lookup_sources = {}
            if payload.get("price_lookup_token"):
                try:
                    plan = signing.loads(payload["price_lookup_token"], salt="mall.price-completion", max_age=1800)
                    if plan["user"] != user.pk or plan["item"] != item.pk or plan["revision"] != payload["revision"]:
                        raise signing.BadSignature()
                except (signing.BadSignature, ValueError, TypeError, KeyError) as exc:
                    raise ApiError("参考价已过期或此行已变化，请重新补齐参考价；当前输入已保留。", 409, "PRICE_LOOKUP_EXPIRED") from exc
                lookup_sources = {field: plan["sources"][field] for field, value in parsed.items()
                                  if field in plan["changes"] and value == Decimal(plan["changes"][field])}
            if "a1_unit_price" in parsed and not can_edit_a1(user):
                # Sales may accept an unchanged, signed server lookup only
                # while A1 is missing. A token never authorizes manual edits.
                if item.a1_unit_price is not None or "a1_unit_price" not in lookup_sources:
                    forbidden_a1()
            before = {field: str(getattr(item, field)) if getattr(item, field) is not None else None for field in parsed}
            changed = {field: value for field, value in parsed.items() if getattr(item, field) != value}
            if changed:
                for field, value in changed.items():
                    setattr(item, field, value)
                stored_sources = (item.snapshot_json or {}).get(SOURCE_KEY)
                source_map = dict(stored_sources) if isinstance(stored_sources, dict) else {}
                for field in changed:
                    source_map.pop(field, None)
                source_map.update({field: source for field, source in lookup_sources.items() if field in changed})
                item.snapshot_json = {**(item.snapshot_json or {}), EDIT_MARKER: str(uuid.uuid4()), SOURCE_KEY: source_map}
                item.save(update_fields=[*changed, "snapshot_json", "updated_at"])
                _recalculate(solution, preserve_item_inputs=True)
                item.refresh_from_db()
                after = {field: str(getattr(item, field)) if getattr(item, field) is not None else None for field in parsed}
                actor = {"user_id": str(getattr(request, "auth_actor_user_id", "") or ""),
                         "name": str(getattr(request, "auth_actor_name", "") or "")}
                audit(request, object_type="solution", object_id=solution.id, action="complete_project_product_row",
                      before={"item_id": item.pk, **before}, after={"item_id": item.pk, **after, "actor": actor,
                                                                  "price_lookup_sources": lookup_sources},
                      summary=f"项目产品统计：补录 {item.pk} 号产品行（V{solution.version_no}）")
                # Preserve the version's statistical date while invalidating cached totals.
                generation = str(uuid.uuid4())
                transaction.on_commit(lambda: cache.set("maijie-mall:statistics-fees-generation", generation, None))
            response = ok(_row(item, solution, admin=admin, codes=codes), "本行已保存，方案金额及异常已重新计算")
    response["Cache-Control"] = "private, no-store"
    return response
