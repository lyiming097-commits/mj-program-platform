"""Price drafts are isolated from the formal catalog until an admin publishes."""
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .models import ProductArchivePriceModification, ProductArchiveProduct
from .price_remarks import update_remarks


PRICE_KEYS = ("bomPrice", "a0Factor", "a1Factor", "a1Approved", "salespersonFactor", "dealerFactor", "budgetFactor", "marketFactor")


def _error(message, status=400):
    return JsonResponse({"ok": False, "error": message}, status=status)


def _number(value):
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        raise ValueError("价格及系数必须是有效数字")
    try:
        number = Decimal(str(value))
        if not number.is_finite() or abs(number) > Decimal("999999999999.99"):
            raise ValueError("价格及系数超出有效范围")
        if number != number.quantize(Decimal("0.01")):
            raise ValueError("价格及系数最多保留两位小数")
        return str(number.quantize(Decimal("0.01")))
    except (InvalidOperation, TypeError):
        raise ValueError("价格及系数必须是有效数字") from None


def _same(left, right):
    try:
        return _number(left) == _number(right)
    except ValueError:
        return left == right


def price_revision(product):
    """A durable draft depends on prices, not unrelated catalog edits."""
    prices = (product.payload or {}).get("priceInfo") or {}
    normalized = {}
    for key in PRICE_KEYS:
        try:
            normalized[key] = _number(prices.get(key))
        except ValueError:
            normalized[key] = {"raw": prices.get(key)}
    content = json.dumps([product.product_domain, normalized], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def price_source_changed(product, base_revision):
    from . import views
    # An unchanged legacy timestamp is safe. Stale legacy drafts need explicit
    # review because their original price snapshot was never stored.
    return base_revision not in {price_revision(product), views.item_revision(product)}


def _permissions(request, product):
    from . import views
    return views.effective_product_field_permissions(request, product.product_domain)


def _can_edit_keys(permissions, keys):
    from . import views
    return all(views.field_permission_is_editable(permissions, f"priceInfo.{key}") for key in keys)


def modification_payload(request, product, draft=None):
    from . import views
    permissions = _permissions(request, product)
    from .price_workflow import can_operate
    stage_allowed = can_operate(request, "modification")
    active = draft is not None and draft.status in {"draft", "submitted"}
    changes = draft.price_info if active else {}
    visible_changes = {key: value for key, value in changes.items() if views.field_permission_is_visible(permissions, f"priceInfo.{key}")}
    source_changed = bool(active and price_source_changed(product, draft.base_revision))
    can_edit = any(_can_edit_keys(permissions, [key]) for key in PRICE_KEYS)
    can_manage_draft = can_edit and _can_edit_keys(permissions, changes)
    return {
        "productId": product.pk,
        "revision": views.item_revision(draft) if draft else "",
        "status": draft.status if draft else "none",
        "priceInfo": visible_changes,
        "remarks": draft.remarks if active else {},
        "reviewReady": bool(active and draft.review_ready),
        "sourceChanged": source_changed,
        "canEdit": stage_allowed and can_edit and (not source_changed or can_manage_draft) and (not draft or draft.status != "submitted"),
        "canSubmit": False,
        "canWithdraw": False,
        "canDiscard": stage_allowed and bool(active and draft.status == "draft" and can_manage_draft),
        "canPublish": False,
        "submittedBy": draft.submitted_by if draft else "",
        "publishedBy": draft.published_by if draft else "",
        "publishedAt": draft.published_at.isoformat() if draft and draft.published_at else "",
    }


def price_modification_list(request):
    from . import views
    if request.method != "GET":
        return _error("请求方法不支持", 405)
    raw_ids = request.GET.get("productIds", "").split(",")
    if len(raw_ids) > 100 or any(re.fullmatch(r"[0-9]{1,18}", value) is None for value in raw_ids):
        return _error("请选择不超过100个有效产品")
    products = list(ProductArchiveProduct.objects.filter(pk__in={int(value) for value in raw_ids}, deleted_at__isnull=True))
    for product in products:
        denied = views.require_product_managed_domain_access(request, item=product)
        if denied is not None:
            return denied
    drafts = {row.product_id: row for row in ProductArchivePriceModification.objects.filter(product__in=products)}
    return JsonResponse({"ok": True, "items": [modification_payload(request, product, drafts.get(product.pk)) for product in products]})


@csrf_exempt
def price_modification_detail(request, pk):
    from . import views
    if request.method not in {"GET", "PATCH", "POST"}:
        return _error("请求方法不支持", 405)
    payload = {} if request.method == "GET" else views.parse_body(request)
    if not isinstance(payload, dict):
        return _error("请求数据格式错误")
    with transaction.atomic():
        # Lock the product first for both initial draft creation and publication.
        product = ProductArchiveProduct.objects.select_for_update().filter(pk=pk, deleted_at__isnull=True).first()
        if product is None:
            return _error("产品不存在或已移入回收站", 404)
        denied = views.require_product_managed_domain_access(request, item=product)
        if denied is not None:
            return denied
        draft = ProductArchivePriceModification.objects.select_for_update().filter(product=product).first()
        if request.method == "GET":
            return JsonResponse({"ok": True, "modification": modification_payload(request, product, draft)})
        if "revision" not in payload or payload["revision"] != (views.item_revision(draft) if draft else ""):
            return _error("价格草稿已被更新，请刷新后核对", 409)
        if payload.get("productRevision") != views.item_revision(product):
            return _error("正式产品已更新，请刷新后核对", 409)
        action = "save" if request.method == "PATCH" else payload.get("action")
        if set(payload) - ({"revision", "productRevision", "priceInfo", "confirmSourceChange", "remark"} if action == "save" else {"revision", "productRevision", "action"}):
            return _error("请求含不支持的字段")
        from .price_workflow import can_operate
        if not can_operate(request, "modification"):
            return _error("没有价格修改的操作权限", 403)
        permissions = _permissions(request, product)
        user_id = views.request_user_id(request)
        active = draft is not None and draft.status != "published"
        current_prices = (product.payload or {}).get("priceInfo") or {}
        if action == "save":
            if "confirmSourceChange" in payload and type(payload["confirmSourceChange"]) is not bool:
                return _error("请明确确认是否已核对最新正式价格")
            prices = payload.get("priceInfo", {})
            if not isinstance(prices, dict) or (not prices and "remark" not in payload) or set(prices) - set(PRICE_KEYS):
                return _error("只能保存可编辑的价格及系数字段")
            if not _can_edit_keys(permissions, prices) or not any(_can_edit_keys(permissions, [key]) for key in PRICE_KEYS):
                return _error("没有相应价格字段的编辑权限", 403)
            if active and draft.status == "submitted":
                return _error("价格已提交发布，请先撤回再编辑", 409)
            source_changed = active and price_source_changed(product, draft.base_revision)
            if source_changed and prices:
                if not _can_edit_keys(permissions, draft.price_info):
                    return _error("没有全部草稿价格字段的编辑权限，无法重新核对", 403)
                if payload.get("confirmSourceChange") is not True or not set(draft.price_info).issubset(prices):
                    return _error("请在价格修改中编辑，核对最新正式价格后保存草稿", 409)
            try:
                remarks = update_remarks(request, draft.remarks if active else {}, "modification", payload)
                changes = dict(draft.price_info) if active else {}
                for key, value in prices.items():
                    value = _number(value)
                    if _same(value, current_prices.get(key)):
                        changes.pop(key, None)
                    else:
                        changes[key] = value
            except ValueError as exc:
                return _error(str(exc))
            before = {"priceInfo": dict(draft.price_info), "remarks": draft.remarks} if active else {}
            if draft is None:
                draft = ProductArchivePriceModification(product=product)
            draft.status = "draft"
            draft.base_revision = draft.base_revision if active and not prices else price_revision(product)
            draft.remarks = remarks
            draft.price_info = changes
            draft.updated_by = user_id
            draft.submitted_by, draft.submitted_at = "", None
            draft.save()
            history = views.record_archive_mutation(request, "product", product, "保存价格交接备注" if not prices else "重新核对价格草稿" if source_changed else "保存价格草稿", before=before, after={"priceInfo": changes, "remarks": remarks})
        elif action in {"submit", "withdraw", "publish"}:
            return _error("请通过发版提交和发版核验统一处理", 409)
        elif action == "discard":
            if not active:
                return _error("没有待处理的价格草稿", 409)
            if not _can_edit_keys(permissions, draft.price_info) or not any(_can_edit_keys(permissions, [key]) for key in PRICE_KEYS):
                return _error("没有该价格草稿的操作权限", 403)
            history = views.record_archive_mutation(request, "product", product, "放弃价格草稿", before={"priceInfo": draft.price_info, "remarks": draft.remarks})
            draft.delete()
            draft = None
        else:
            return _error("不支持的价格草稿操作")
        response = {"ok": True, "modification": modification_payload(request, product, draft), "historyItem": views.history_to_dict(history, request)}
        return JsonResponse(response)
