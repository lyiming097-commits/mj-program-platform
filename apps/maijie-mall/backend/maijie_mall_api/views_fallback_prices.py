"""The active fallback library, with independent access and audited maintenance."""
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .api_utils import ApiError, api_view, audit, body, method, ok, permission_codes, require_any_permission
from .fallback_prices import PRICE_COLUMNS, TEXT_COLUMNS
from .models import FallbackMaterialPrice, FallbackPriceBatch


VIEW = "fallback_price.view"
MANAGE = "fallback_price.manage"
TEXT_FIELDS = {"kingdee_code": ("金蝶代码", 128), **{
    field: (label, {"unit": 32, "material_attribute": 64}.get(field, 255))
    for field, label in TEXT_COLUMNS.items()
}}


def _can_manage(user):
    granted = set(permission_codes(user))
    return "*" in granted or MANAGE in granted


def _fields(manage):
    return ["a1_price", "a0_price", "tax_cost"] if manage else ["a1_price"]


def _serialize(row, manage):
    fields = _fields(manage)
    return {
        "id": row.pk, "batch_id": row.batch_id, "revision": row.revision,
        **{field: getattr(row, field) for field in TEXT_FIELDS},
        "prices": {field: row.prices.get(field) for field in fields},
        "conflicts": {field: row.conflicts[field] for field in fields if field in row.conflicts},
        "source_rows": row.source_rows,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "updated_by": row.updated_by.name if row.updated_by_id else "",
        "is_deleted": row.is_deleted,
    }


def _response(data, manage, message="操作成功", status=200):
    response = ok(data, message, status)
    # This capability applies only to responses from this independently checked
    # library API. It never grants access to private scheme or catalog prices.
    response._fallback_prices_authorized = manage
    response["Cache-Control"] = "private, no-store"
    return response


def _changes(payload, creating=False):
    if set(payload) - {*TEXT_FIELDS, "prices", "batch_id", "revision"}:
        raise ApiError("包含不支持修改的字段", 422, "VALIDATION_ERROR")
    changes = {}
    for field, (label, maximum) in TEXT_FIELDS.items():
        if field not in payload and not creating:
            continue
        value = payload.get(field, "")
        if not isinstance(value, str):
            raise ApiError(f"{label}须为文本", 422, "VALIDATION_ERROR")
        value = value.strip()
        if len(value) > maximum or (field in {"kingdee_code", "name"} and not value):
            raise ApiError(f"{label}不能为空且不能超过 {maximum} 个字符" if field in {"kingdee_code", "name"}
                           else f"{label}不能超过 {maximum} 个字符", 422, "VALIDATION_ERROR")
        changes[field] = value
    prices = payload.get("prices", {})
    if not isinstance(prices, dict) or set(prices) - set(PRICE_COLUMNS):
        raise ApiError("价格字段无效", 422, "VALIDATION_ERROR")
    cleaned = {}
    for field, value in prices.items():
        if value is None or value == "":
            cleaned[field] = None
            continue
        try:
            if isinstance(value, (bool, dict, list)) or len(str(value)) > 80:
                raise ValueError
            amount = Decimal(str(value))
            if not amount.is_finite() or not 0 <= amount <= Decimal("9999999999.99") or not -24 <= amount.as_tuple().exponent <= 10:
                raise ValueError
        except (ValueError, InvalidOperation, TypeError):
            raise ApiError(f"{PRICE_COLUMNS[field]}须为有效非负金额，最多保留 24 位小数", 422, "VALIDATION_ERROR") from None
        cleaned[field] = format(amount, "f")
    return changes, cleaned


def _active_batch(expected=None, lock=False):
    query = FallbackPriceBatch.objects.order_by("pk")
    if lock:
        # The importer locks the same rows before changing the active batch.
        batches = list(query.select_for_update())
        batch = next((item for item in batches if item.is_active), None)
    else:
        batch = query.filter(is_active=True).first()
    if expected is not None and (batch is None or str(batch.pk) != str(expected)):
        raise ApiError("兜底库批次已变化，请重新加载后再维护", 409, "FALLBACK_BATCH_CONFLICT")
    return batch


@api_view
def fallback_materials(request, material_id=None):
    method(request, *("GET", "PATCH", "DELETE") if material_id else ("GET", "POST"))
    user = require_any_permission(request, VIEW, MANAGE) if request.method == "GET" else require_any_permission(request, MANAGE)
    manage = _can_manage(user)
    if request.method == "GET":
        batch = _active_batch()
        query = FallbackMaterialPrice.objects.filter(batch=batch, is_deleted=False).select_related("updated_by").order_by("kingdee_code", "pk")
        if material_id:
            return _response(_serialize(query.get(pk=material_id), manage), manage)
        keyword = request.GET.get("q", "").strip()[:200]
        if keyword:
            query = query.filter(Q(kingdee_code__icontains=keyword) | Q(name__icontains=keyword)
                                 | Q(model__icontains=keyword) | Q(material_attribute__icontains=keyword))
        state = request.GET.get("state", "")
        if state == "conflict":
            condition = Q()
            for field in _fields(manage):
                condition |= Q(conflicts__has_key=field)
            query = query.filter(condition)
        elif state == "missing_a1":
            query = query.filter(Q(prices__a1_price=None) | ~Q(prices__has_key="a1_price"))
        elif state:
            raise ApiError("筛选条件无效", 422)
        page = max(1, int(request.GET.get("page", 1)))
        size = min(100, max(1, int(request.GET.get("page_size", 25))))
        total = query.count()
        return _response({
            "items": [_serialize(row, manage) for row in query[(page - 1) * size:page * size]],
            "total": total, "page": page, "page_size": size, "can_manage": manage,
            "price_fields": [{"key": field, "label": PRICE_COLUMNS[field]} for field in _fields(manage)],
            "batch": {"id": batch.pk, "source_file": batch.source_file,
                      "source_row_count": batch.source_row_count,
                      "imported_at": batch.created_at.isoformat()} if batch else None,
        }, manage)

    payload = body(request)
    if not isinstance(payload.get("batch_id"), (str, int)) or isinstance(payload.get("batch_id"), bool) or not str(payload["batch_id"]).isdigit():
        raise ApiError("缺少兜底库批次，请重新加载", 422, "VALIDATION_ERROR")
    with transaction.atomic():
        batch = _active_batch(payload["batch_id"], lock=True)
        if batch is None:
            raise ApiError("请先导入兜底库", 409)
        if request.method == "POST":
            changes, prices = _changes(payload, creating=True)
            row = FallbackMaterialPrice(batch=batch, prices={field: None for field in PRICE_COLUMNS}, **changes)
            before = None
        else:
            row = FallbackMaterialPrice.objects.select_for_update(of=("self",)).select_related("updated_by").get(
                pk=material_id, batch=batch, is_deleted=False,
            )
            if isinstance(payload.get("revision"), bool) or str(payload.get("revision")) != str(row.revision):
                raise ApiError("此物料已被其他人修改，请重新读取后再编辑", 409, "FALLBACK_REVISION_CONFLICT")
            before = _serialize(row, True)
            if request.method == "DELETE":
                if set(payload) - {"batch_id", "revision"}:
                    raise ApiError("删除请求包含无效字段", 422)
                changes, prices = {}, {}
                row.is_deleted = True
            else:
                changes, prices = _changes(payload)
        for field, value in changes.items():
            setattr(row, field, value)
        if not row.is_deleted and FallbackMaterialPrice.objects.filter(
            batch=batch, kingdee_code=row.kingdee_code, is_deleted=False,
        ).exclude(pk=row.pk).exists():
            raise ApiError("当前兜底库已存在该金蝶代码，请编辑已有物料", 409, "FALLBACK_CODE_EXISTS")
        row.prices = {**row.prices, **prices}
        # Editing descriptions must not silently clear unresolved price conflicts.
        row.conflicts = {key: value for key, value in row.conflicts.items() if key not in prices}
        row.revision += 1
        row.updated_at = timezone.now()
        row.updated_by = user
        row.save()
        action = {"POST": "create", "PATCH": "update", "DELETE": "delete"}[request.method]
        result = _serialize(row, True)
        audit(request, object_type="fallback_material", object_id=row.pk, action=action,
              before=before, after=result, summary=f"兜底库物料{ {'create': '新增', 'update': '修改', 'delete': '删除'}[action]}：{row.kingdee_code}")
    return _response(result, manage, "物料已删除" if row.is_deleted else "物料已保存", 201 if action == "create" else 200)
