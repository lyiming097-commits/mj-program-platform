import re
from unicodedata import category
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.views.decorators.csrf import csrf_exempt

from . import views
from .domains import BY_SLUG
from .domains.context import current_domain
from .models import ProductArchiveProductListView


BUILTIN_VIEWS = {
    "list": "综合视图",
    "archives": "产品资料",
    "optionals": "选配信息",
    "developmentVersions": "生产资料",
    "developmentMaterials": "开发资料",
}
COLUMN_PERMISSION_KEYS = {
    alias: (key,)
    for key, aliases in views.PRODUCT_FIELD_PERMISSION_ALIAS_KEYS.items()
    for alias in aliases
}
COLUMN_PERMISSION_KEYS.update({
    "commodity.summary": ("commodityInfo",),
    "productDocuments": tuple(f"documentUrls.{key}" for key in ("brochure", "render", "spec", "video")),
    "productInstructions": tuple(f"documentUrls.{key}" for key in ("productManual", "installManual", "manual")),
})
MAX_NAME_LENGTH = 40
# Commodity column identifiers URI-encode up to 128 Unicode characters after case conversion.
MAX_COLUMN_KEY_LENGTH = 4096
MAX_COLUMN_COUNT = 2000
UNSET = object()
LAYOUT_REVISION_KEY = "product-list-view-layout"


def can_read_column(key, permissions):
    if key.startswith("commodity.field."):
        keys = ("commodityInfo",)
    elif re.fullmatch(r"optionalGroup[1-9][0-9]*", key):
        keys = ("optionalProducts",)
    else:
        keys = COLUMN_PERMISSION_KEYS.get(key, (key,))
    return any(
        views.product_field_permission_from_source(permissions, permission_key) != views.PRODUCT_FIELD_PERMISSION_HIDDEN
        for permission_key in keys
    )


def can_read_detail_field(key, permissions):
    if key in views.PRODUCT_FIELD_PERMISSION_ALIAS_KEYS["categoryInfo"]:
        key = "categoryInfo"
    elif key.startswith("parameter.") and key in views.PRODUCT_FIELD_PERMISSION_ALIAS_KEYS["parameterInfo"]:
        key = "parameterInfo"
    return (
        key not in views.PRODUCT_DOMAIN_SCOPED_MODULE_KEYS
        and views.product_field_permission_from_source(permissions, key) != views.PRODUCT_FIELD_PERMISSION_HIDDEN
    )


def merge_readable_fields(previous, configured, can_read):
    """Apply the submitted group order while retaining restricted fields in that group."""
    pending = iter(configured)
    merged = []
    for key in previous:
        if can_read(key):
            key = next(pending, None)
        if key is not None:
            merged.append(key)
    merged.extend(pending)
    return merged


def readable_field_keys(keys, can_read):
    return None if keys is None else [key for key in keys if can_read(key)]


def fields_explicitly_empty(visible, hidden):
    return visible == [] and not hidden


def view_item(view, permissions):
    return {
        "id": view.key,
        "name": view.name,
        "columnKeys": readable_field_keys(view.column_keys, lambda key: can_read_column(key, permissions)),
        "hiddenColumnKeys": readable_field_keys(view.hidden_column_keys, lambda key: can_read_column(key, permissions)),
        "columnFieldsExplicitlyEmpty": fields_explicitly_empty(view.column_keys, view.hidden_column_keys),
        "detailFieldKeys": readable_field_keys(view.detail_field_keys, lambda key: can_read_detail_field(key, permissions)),
        "hiddenDetailFieldKeys": readable_field_keys(view.hidden_detail_field_keys, lambda key: can_read_detail_field(key, permissions)),
        "detailFieldsExplicitlyEmpty": fields_explicitly_empty(view.detail_field_keys, view.hidden_detail_field_keys),
        "revision": view.revision,
        "hidden": view.hidden,
    }


def list_views(permissions, include_hidden=True):
    stored = {view.key: view for view in ProductArchiveProductListView.objects.all()}
    positions = {key: view.sort_order for key, view in stored.items()}
    items = []
    for key, name in BUILTIN_VIEWS.items():
        view = stored.pop(key, None)
        if view is not None and view.deleted:
            continue
        items.append(view_item(view, permissions) if view else {
            "id": key,
            "name": name,
            "columnKeys": None,
            "hiddenColumnKeys": [],
            "columnFieldsExplicitlyEmpty": False,
            "detailFieldKeys": None,
            "hiddenDetailFieldKeys": [],
            "detailFieldsExplicitlyEmpty": False,
            "revision": 0,
            "hidden": False,
        })
    items.extend(view_item(view, permissions) for view in stored.values() if not view.deleted)
    defaults = {item["id"]: index for index, item in enumerate(items)}
    items.sort(key=lambda item: positions.get(item["id"]) if positions.get(item["id"]) is not None else defaults[item["id"]])
    return items if include_hidden else [item for item in items if not item["hidden"]]


def collection_payload(permissions, can_manage, *, include_hidden=True):
    return {"ok": True, "items": list_views(permissions, include_hidden=can_manage and include_hidden),
            "canManage": can_manage, "capabilities": {"lifecycle": True},
            "collectionRevision": views.configuration_revision_value(LAYOUT_REVISION_KEY)}


def materialize(item):
    return ProductArchiveProductListView.objects.get_or_create(
        key=item["id"], defaults={"name": item["name"], "revision": 0},
    )[0]


def view_name(value):
    if not isinstance(value, str):
        raise ValueError("视图名称必须是文本")
    name = views.bounded_text(value, MAX_NAME_LENGTH, "视图名称", required=True)
    if any(category(char) in {"Cc", "Cs"} for char in name):
        raise ValueError("视图名称包含无效字符")
    return name


def field_keys(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label}配置必须是数组")
    if len(value) > MAX_COLUMN_COUNT:
        raise ValueError(f"{label}配置不能超过{MAX_COLUMN_COUNT}项")
    for key in value:
        if not isinstance(key, str) or not key or len(key) > MAX_COLUMN_KEY_LENGTH:
            raise ValueError(f"{label}标识无效")
        if any(char.isspace() or category(char) in {"Cc", "Cs"} for char in key):
            raise ValueError(f"{label}标识包含无效字符")
    if len(set(value)) != len(value):
        raise ValueError(f"{label}标识不能重复")
    return value


def merge_field_groups(visible, hidden, previous_visible, previous_hidden, can_read, label):
    configured = [
        key
        for group in (visible, hidden)
        if isinstance(group, list)
        for key in group
    ]
    if any(not can_read(key) for key in configured):
        raise PermissionDenied(f"没有权限配置所选{label}，或字段已失效")

    # The editor displays the ordered visible group before the ordered hidden
    # group. Merge them independently to preserve restricted fields.
    if visible is UNSET:
        visible = previous_visible
    elif visible is None:
        if any(not can_read(key) for key in previous_visible or ()):
            raise PermissionDenied(f"没有权限将全部{label}恢复为默认")
    else:
        visible = merge_readable_fields(previous_visible or [], visible, can_read)
    hidden = previous_hidden if hidden is UNSET else merge_readable_fields(previous_hidden, hidden, can_read)
    if len(visible or ()) > MAX_COLUMN_COUNT or len(hidden) > MAX_COLUMN_COUNT:
        raise ValueError(f"{label}配置不能超过{MAX_COLUMN_COUNT}项")
    if set(visible or ()) & set(hidden):
        raise ValueError(f"同一{label}不能同时设置为显示和隐藏")
    return visible, hidden


def edit_capability(request, permissions):
    if views.request_is_product_archive_admin(request):
        return True
    return (
        views.product_permission_has_visible_product_field(permissions)
        and permissions.get(views.PRODUCT_VIEW_MANAGEMENT_PERMISSION_KEY) == views.PRODUCT_FIELD_PERMISSION_EDIT
    )


def can_clear_builtin_defaults(request, domain, permissions):
    if views.request_is_product_archive_admin(request):
        return True
    context = views.request_product_permission_context(request)
    available = views.apply_domain_field_config_to_permissions({
        key: views.PRODUCT_FIELD_PERMISSION_READONLY
        for key in context["field_keys"]
        if key not in views.PRODUCT_DOMAIN_SCOPED_MODULE_KEYS
    }, domain, context=context)
    return all(
        value == views.PRODUCT_FIELD_PERMISSION_HIDDEN or can_read_detail_field(key, permissions)
        for key, value in available.items()
    )


def conflict(message, code):
    return views.json_response({"ok": False, "message": message, "error": message, "code": code}, status=409)


@csrf_exempt
def product_list_views(request):
    slug = current_domain()
    if slug is None:
        return views.bad_request("请从对应产品域读取和设置视图", status=404)
    domain = BY_SLUG[slug][0]
    permissions = views.effective_product_field_permissions(request, domain)
    if request.method == "GET":
        # Read the item list and its collection revision from one locked snapshot.
        with transaction.atomic():
            views.lock_configuration_state(views.PRODUCT_PERMISSION_CONFIGURATION_KEY)
            views.invalidate_request_product_permission_context(request)
            permissions = views.effective_product_field_permissions(request, domain)
            # Older clients render every returned item as a visible product tab.
            return views.json_response(collection_payload(
                permissions, edit_capability(request, permissions), include_hidden=request.GET.get("includeHidden") == "1",
            ))
    if request.method not in {"POST", "PATCH", "DELETE"}:
        return views.method_not_allowed()
    if not edit_capability(request, permissions):
        return views.bad_request("没有当前产品域的视图配置权限", status=403)

    payload = views.parse_body(request)
    if payload is None:
        return views.bad_request("请求数据格式错误")
    creating = request.method == "POST"
    reordering = request.method == "PATCH" and payload.get("action") == "reorder"
    deleting = request.method == "DELETE"
    key = "custom-" + uuid4().hex if creating else payload.get("id")
    if not reordering and (not isinstance(key, str) or (key not in BUILTIN_VIEWS and re.fullmatch(r"custom-[0-9a-f]{32}", key) is None)):
        return views.bad_request("视图标识无效")
    auto_name = creating and payload.get("autoName") is True
    try:
        visible = field_keys(payload.get("columnKeys", [] if auto_name else None), "视图列") if creating or "columnKeys" in payload else UNSET
        hidden = field_keys(payload["hiddenColumnKeys"], "视图列") if "hiddenColumnKeys" in payload else UNSET
        detail = payload.get("detailFieldKeys", [] if auto_name else UNSET)
        if detail is not UNSET and detail is not None:
            detail = field_keys(detail, "详情字段")
        hidden_detail = field_keys(payload["hiddenDetailFieldKeys"], "详情字段") if "hiddenDetailFieldKeys" in payload else UNSET
        name = "新视图" if auto_name else view_name(payload.get("name")) if "name" in payload or creating else None
        hidden_view = payload.get("hidden", auto_name if creating else UNSET)
        if hidden_view is not UNSET and type(hidden_view) is not bool:
            raise ValueError("视图显示状态必须为布尔值")
    except ValueError as error:
        return views.bad_request(str(error))

    with transaction.atomic():
        # The permission writer takes the same domain-local lock. Recheck after
        # waiting so a revoked grant cannot authorize a queued write.
        views.lock_configuration_state(views.PRODUCT_PERMISSION_CONFIGURATION_KEY)
        views.invalidate_request_product_permission_context(request)
        permissions = views.effective_product_field_permissions(request, domain)
        if not edit_capability(request, permissions):
            return views.bad_request("没有当前产品域的视图配置权限", status=403)

        layout = views.lock_configuration_state(LAYOUT_REVISION_KEY)
        current = list_views(permissions)
        if reordering:
            order = payload.get("viewIds")
            if type(payload.get("collectionRevision")) is not int or payload["collectionRevision"] != layout.revision:
                return conflict("视图列表已变化，请加载最新配置后重试", "VIEW_COLLECTION_CONFLICT")
            if not isinstance(order, list) or any(not isinstance(value, str) for value in order) or len(set(order)) != len(order) or set(order) != {item["id"] for item in current}:
                return views.bad_request("排序必须包含当前产品域的全部视图且不能重复")
            by_key = {item["id"]: item for item in current}
            for position, view_key in enumerate(order):
                row = materialize(by_key[view_key])
                row.sort_order = position
                row.save(update_fields=["sort_order", "updated_at"])
            views.advance_configuration_revision(layout)
            views.record_archive_history(request, "productListView", "order", "调整产品视图顺序")
            return views.json_response(collection_payload(permissions, True))

        view = None if creating else ProductArchiveProductListView.objects.filter(key=key).first()
        default_name = BUILTIN_VIEWS.get(key)
        if not creating:
            if view is not None and view.deleted:
                return views.bad_request("视图已被删除，请加载最新配置", status=404)
            if view is None and default_name is None:
                return views.bad_request("视图不存在", status=404)
            expected = view.revision if view is not None else 0
            if type(payload.get("revision")) is not int or payload["revision"] != expected:
                return conflict("视图已被其他用户更新，请刷新后重试", "REVISION_CONFLICT")

        currently_visible = any(item["id"] == key and not item["hidden"] for item in current)
        if (deleting or hidden_view is True) and currently_visible and not any(item["id"] != key and not item["hidden"] for item in current):
            return conflict("至少保留一个显示的视图", "LAST_VISIBLE_VIEW")
        if deleting:
            view = view or materialize(next(item for item in current if item["id"] == key))
            view.deleted = True
            view.revision += 1
            view.save(update_fields=["deleted", "revision", "updated_at"])
            views.advance_configuration_revision(layout)
            views.record_archive_history(request, "productListView", key, "删除产品视图", target_name=view.name)
            return views.json_response(collection_payload(permissions, True))

        if name is None:
            name = view.name if view is not None else default_name
        previous_columns = (view.column_keys, view.hidden_column_keys) if view else (None, [])
        previous_details = (view.detail_field_keys, view.hidden_detail_field_keys) if view else (None, [])
        try:
            visible, hidden = merge_field_groups(
                visible, hidden, *previous_columns,
                lambda key: can_read_column(key, permissions), "视图列",
            )
            detail, hidden_detail = merge_field_groups(
                detail, hidden_detail, *previous_details,
                lambda key: can_read_detail_field(key, permissions), "详情字段",
            )
        except PermissionDenied as error:
            return views.bad_request(str(error), status=403)
        except ValueError as error:
            return views.bad_request(str(error))

        # An empty override also suppresses implicit default fields, which may
        # not be visible to the current editor or stored in the previous row.
        newly_empty = any(
            fields_explicitly_empty(*current) and not fields_explicitly_empty(*previous)
            for current, previous in (((visible, hidden), previous_columns), ((detail, hidden_detail), previous_details))
        )
        if default_name is not None and newly_empty and not can_clear_builtin_defaults(request, domain, permissions):
            return views.bad_request("没有权限清空内置视图的全部字段，仍可单独隐藏有权限的字段", status=403)

        # Unsaved built-ins still contribute their displayed names to the domain.
        names_in_use = {item["id"]: item["name"] for item in current}
        if auto_name:
            used_name_keys = {value.casefold() for value in names_in_use.values()}
            suffix = 2
            while name.casefold() in used_name_keys:
                name = f"新视图{suffix}"
                suffix += 1
        name_key = name.casefold()
        if any(other_key != key and other_name.casefold() == name_key for other_key, other_name in names_in_use.items()):
            return conflict("当前产品域已有同名视图", "VIEW_NAME_CONFLICT")

        values = {
            "name": name,
            "column_keys": visible,
            "hidden_column_keys": hidden,
            "detail_field_keys": detail,
            "hidden_detail_field_keys": hidden_detail,
        }
        if hidden_view is not UNSET:
            values["hidden"] = hidden_view
        if creating:
            positions = ProductArchiveProductListView.objects.filter(deleted=False).values_list("sort_order", flat=True)
            values["sort_order"] = max([len(current) - 1, *(value for value in positions if value is not None)]) + 1
        if view is None:
            view = ProductArchiveProductListView.objects.create(key=key, **values)
        else:
            for field, value in values.items():
                setattr(view, field, value)
            view.revision += 1
            view.save(update_fields=[*values, "revision", "updated_at"])
        views.record_archive_history(request, "productListView", key, "新增产品视图" if creating else "修改产品视图", target_name=name)
        if creating or hidden_view is not UNSET:
            views.advance_configuration_revision(layout)
        result = collection_payload(permissions, True)
        result["item"] = view_item(view, permissions)
        return views.json_response(result, status=201 if creating else 200)
