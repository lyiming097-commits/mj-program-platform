"""Versioned snapshots of external master data; only the explicit command calls writes."""

import re
from ..shared.services import find, touch
from ..shared.errors import require
from .models import (
    Ledger,
    Supplier,
    SupplierLedgerProfile,
    ProductSeries,
    CatalogProduct,
    Item,
)
from .directory_client import company_subject

MODELS = {
    "ledger": Ledger,
    "supplier": Supplier,
    "supplierProfile": SupplierLedgerProfile,
    "series": ProductSeries,
    "product": CatalogProduct,
    "item": Item,
}


def import_catalog(ctx, kind, data, revision):
    model = MODELS[kind]
    values = {
        re.sub(r"(?<!^)(?=[A-Z])", "_", k).lower(): v
        for k, v in data.items()
        if k != "id"
    }
    if kind in {"supplier", "supplierProfile"}:
        from ..supplier_relations.company_scope import enabled, lock_directory
        lock_directory()
        if enabled():
            obj = model.objects.filter(pk=data["id"]).first()
            require(obj and (kind != "supplier" or obj.code == values.get("code")) and
                    (kind != "supplierProfile" or obj.supplier_id == data["supplierId"]),
                    "供应商身份和编码由公司目录维护", code="SUPPLIER_DIRECTORY_MANAGED", status=409)
    if kind == "ledger":
        subject = company_subject(data["subjectId"])
        values["name"] = subject["name"]
        values["subject_snapshot"] = subject
    if kind == "supplierProfile":
        if data.get("ledgerId"):
            find(Ledger, data["ledgerId"])
        find(Supplier, data["supplierId"])
        require(not model.objects.filter(supplier_id=data["supplierId"]).exclude(pk=data["id"]).exists(), "供应商已有共享合作档案，请更新原档案", code="SUPPLIER_PROFILE_CONFLICT", status=409)
        from ..settings.policy import option_value
        from ..settings.resolver import effective_data
        previous = model.objects.filter(pk=data["id"]).first()
        label = option_value(data.get("ledgerId"), "supplier.statuses", data.get("cooperationStatus", "合作中"), previous=previous.cooperation_status if previous else None, allow_blank=False)
        values["cooperation_status"] = label
        values["cooperation_status_key"] = next((row["id"] for row in effective_data(data.get("ledgerId"))["supplier"]["statuses"] if row["label"] == label), previous.cooperation_status_key if previous else "")
    if kind in ["product", "item"]:
        if data.get("seriesId"):
            find(ProductSeries, data["seriesId"])
        if data.get("catalogProductId"):
            find(CatalogProduct, data["catalogProductId"])
    if kind in {"series", "product"}:
        current = model.objects.filter(pk=data["id"]).first()
        source_managed = current and (getattr(current, "source_category_id", None) or hasattr(current, "product_binding"))
        require(not source_managed or all(getattr(current, key) == value for key, value in values.items()),
                "该系列或产品由产品档案维护，不能手工覆盖来源字段", code="SOURCE_MANAGED_PRODUCT", status=409)
    if kind == "item":
        from ..material_sync.writer import locked_state, OWNED_FIELDS
        from ..material_sync.models import MaterialSyncBinding
        locked_state()
        from ..product_sync.models import ProductSyncBinding
        bound = MaterialSyncBinding.objects.filter(item_id=data["id"]).exists() or ProductSyncBinding.objects.filter(item_id=data["id"]).exists()
        current = Item.objects.filter(pk=data["id"]).first()
        require(not bound or all(key not in values or values[key] == getattr(current, key) for key in OWNED_FIELDS),
                "该物料由产品档案自动同步，不能通过手工导入覆盖来源字段", code="SOURCE_MANAGED_ITEM", status=409)
    obj = model.objects.filter(pk=data["id"]).first()
    if obj:
        if kind == "supplierProfile":
            values.pop("ledger_id", None)
        elif hasattr(obj, "ledger_id"):
            require(str(obj.ledger_id) == str(data["ledgerId"]), "导入不能变更记录账套")
        for k, v in values.items():
            setattr(obj, k, v)
        touch(obj, ctx)
    else:
        obj = model.objects.create(
            id=data["id"], **values, created_by_user_id=ctx.user_id
        )
    return obj
