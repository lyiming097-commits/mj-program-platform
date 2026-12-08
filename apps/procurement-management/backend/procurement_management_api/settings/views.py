from uuid import UUID
from rest_framework.response import Response
from rest_framework.views import APIView

from ..access.queries import context
from ..catalogs.models import CatalogProduct, Item, Ledger, ProductSeries
from ..permissions import get_request_app_permission
from ..shared.errors import require
from ..shared.serializers import wire
from .defaults import default_metadata
from .serializers import GlobalSettingsInput
from .services import save_global
from .resolver import resolve
from .assignment_categories import assignment_categories, assignment_category_nodes


def _ledger(request, ledger_id):
    require(ledger_id and str(ledger_id) != "all", "请选择具体账套后查看采购设置", code="LEDGER_REQUIRED")
    try:
        ledger_id = UUID(str(ledger_id))
    except (ValueError, TypeError, AttributeError):
        require(False, "账套标识无效", code="LEDGER_INVALID")
    ledger = Ledger.objects.filter(pk=ledger_id, enabled=True).first()
    require(ledger is not None, "账套不存在或已停用", code="LEDGER_NOT_FOUND", status=404)
    return ledger


def _can_read(request, ctx):
    return "admin" if ctx.can_manage_settings else ""


def _series_payload(row):
    return {
        "id": str(row.pk),
        "code": row.code,
        "name": row.name,
        "enabled": row.enabled,
        "sourceCategoryId": row.source_category_id,
        "sourceCategoryLevel": row.source_category_level,
    }


def _product_payload(row):
    from ..product_sync.queries import product_metadata
    binding = getattr(row, "product_binding", None)
    return {
        "product": product_metadata(binding) if binding else None,
        "id": str(row.pk),
        "seriesId": str(row.series_id) if row.series_id else None,
        "name": row.name,
        "enabled": row.enabled,
    }


def _item_payload(row):
    from ..product_sync.queries import binding_for, product_metadata
    binding = binding_for(row)
    return {
        "id": str(row.pk),
        "catalogProductId": str(row.catalog_product_id) if row.catalog_product_id else None,
        "seriesId": str(row.series_id) if row.series_id else None,
        "externalItemId": row.external_item_id,
        "code": row.code,
        "name": row.name,
        "model": row.model,
        "brand": row.brand,
        "specification": row.specification,
        "unit": row.unit,
        "kind": row.kind,
        "defaultSupply": row.default_supply,
        "enabled": row.enabled,
        "product": product_metadata(binding) if binding else None,
    }


def _payload(value, ctx, permission, *, ledger=None, compact=False):
    from ..product_sync.queries import sync_summary
    metadata = default_metadata()
    data = value["data"]
    if compact:
        return {"ok":True,"item":{"scope":"global","ledgerId":None,"schemaVersion":2,
                "data":wire(data),"globalVersion":value["globalVersion"],"rowVersion":value["globalVersion"]},
                "canEdit":ctx.can_manage_settings,"metadata":metadata}
    series = [_series_payload(row) for row in ProductSeries.objects.filter(enabled=True).order_by("name", "id")]
    return {
        "ok": True,
        "item": {
            "scope": "global", "ledgerId": None,
            "schemaVersion": 2, "data": wire(data), "globalVersion": value["globalVersion"],
            "rowVersion": value["globalVersion"],
        },
        "canEdit": ctx.can_manage_settings,
        "directorySource": "auth",
        "directories": {"employees": [
            {"userId": str(person.get("userId") or person.get("id")), "name": person.get("rawName") or person.get("name") or "",
             "pinyin": person.get("pinyin", ""), "pinyinInitials": person.get("pinyinInitials", ""),
             "roles": sorted(ctx.employee_roles(str(person.get("userId") or person.get("id"))))}
            for person in ctx.employees if isinstance(person, dict)
        ], "departments": ctx.departments, "ledgers": [
            {"id": str(row.pk), "name": row.name, "code": row.code, "enabled": True}
            for row in Ledger.objects.filter(enabled=True).order_by("name", "id")]},
        "catalog": {"productSync": sync_summary(), "productSeries": series,
                    # Kept for old clients that only understand the maximum
                    # source level. New clients use assignmentCategoryNodes.
                    "assignmentCategoryLevel": 3,
                    "assignmentCategories": assignment_categories(),
                    "assignmentPurchaserPolicy": "category_only",
                    "materialPurchasingPolicy": "fixed_material_v1",
                    "assignmentCategoryLevels": [1, 2, 3],
                    "assignmentCategoryNodes": assignment_category_nodes(),
                    "products": [_product_payload(x) for x in CatalogProduct.objects.filter(enabled=True).select_related("product_binding").order_by("name", "id")],
                    "items": [_item_payload(x) for x in Item.objects.filter(enabled=True).select_related("product_binding").order_by("code", "unit")]},
        "metadata": metadata,
    }


def _access(request, *, write=False):
    ctx = context(request)
    permission = _can_read(request, ctx)
    if write or request.query_params.get("projection") != "context":
        require(ctx.can_manage_settings, "需要应用管理员权限", code="APP_ADMIN_REQUIRED", status=403)
    else:
        ctx.require_business()
    return ctx, permission


class GlobalSettingsView(APIView):
    def get(self, request):
        ctx, permission = _access(request)
        return Response(_payload(resolve(), ctx, permission,compact=request.query_params.get("projection")=="context"))

    def put(self, request):
        ctx, permission = _access(request, write=True)
        data = GlobalSettingsInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(_payload(save_global(ctx, data.validated_data), ctx, permission))


class MaterialReassignmentPreview(APIView):
    def post(self, request):
        ctx, _ = _access(request, write=True)
        from .validation import normalize_global
        from .services import _version
        from .material_reassignment import preview
        payload = GlobalSettingsInput(data=request.data)
        payload.is_valid(raise_exception=True)
        value = resolve()
        _version(value['globalVersion'], payload.validated_data['expectedVersion'])
        after = normalize_global(payload.validated_data['data'], ctx=ctx, previous=value['data'])
        return Response({'ok': True, 'item': preview(ctx, value['data'], after, value['globalVersion'])})


class RemovedLedgerSettingsView(APIView):
    def get(self, request, ledger_id):
        _access(request)
        require(False, "采购设置已统一为公共设置，不再支持账套独立配置", code="SETTINGS_SCOPE_REMOVED", status=410)

    def put(self, request, ledger_id):
        _access(request, write=True)
        require(False, "采购设置已统一为公共设置，不再支持账套独立配置", code="SETTINGS_SCOPE_REMOVED", status=410)


class BusinessSettingsView(APIView):
    def get(self, request):
        ctx, permission = _access(request)
        ledger = _ledger(request, request.query_params.get("ledgerId"))
        return Response(_payload(resolve(ledger.pk), ctx, permission,compact=request.query_params.get("projection")=="context"))
