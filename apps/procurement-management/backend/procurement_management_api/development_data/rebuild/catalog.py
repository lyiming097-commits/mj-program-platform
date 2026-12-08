"""Read Product Archive and existing identity directories; export stable local identities."""

from datetime import timedelta
from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone
from ...catalogs.models import (
    Ledger,
    Item,
    Supplier,
    SupplierLedgerProfile,
    ProductSeries,
)
from ...development_data.full_cycle.common import DEFAULT_PEOPLE, DEFAULT_PRODUCT
from ...development_data.full_cycle.sources import read_sources
from ...access.queries import AccessContext, roles_for
from ...settings.resolver import purchaser_for
from .reset import digest
from .common import DATASET, NOTE, identity, checkpoint, state


def source():
    ledger = Ledger.objects.get(code="MJ-001", enabled=True)
    result = read_sources(DEFAULT_PRODUCT, DEFAULT_PEOPLE, ledger.subject_id)
    result["ledger"] = ledger
    problems = []
    units = {}
    for row in result["rows"]:
        if (
            not row.get("materialId")
            or not row.get("materialCode")
            or not row.get("unit")
        ):
            problems.append(str(row.get("sourceNodeId")) + " 缺少物料身份、编码或单位")
        previous = units.setdefault(row["materialCode"], row["unit"])
        if previous != row["unit"]:
            problems.append(row["materialCode"] + " 存在不同单位")
    if problems:
        raise CommandError("BOM 来源不完整：" + "；".join(problems))
    return result


def contexts(src):
    result = {}
    for role, user in src["people"].items():
        ctx = AccessContext(
            user,
            user,
            False,
            False,
            roles_for(user, src["departments"], src["employees"]),
            src["departments"],
            src["employees"],
            src["orgRevision"],
        )
        ctx.employee(user, business=True)
        result[role] = ctx
    return result


def fingerprints(src):
    return {
        "productArchive": digest({"product": src["product"], "bom": src["bom"]}),
        "auth": digest(
            {
                "departments": src["departments"],
                "employees": src["employees"],
                "revision": src["orgRevision"],
            }
        ),
        "subject": digest(src["subject"]),
    }


def configured_series(src):
    for series in ProductSeries.objects.filter(enabled=True).order_by("code"):
        if purchaser_for(src["ledger"].pk, series.pk) == src["people"]["purchaser"]:
            return series
    raise CommandError("MJ-001 缺少现有有效系列采购分工，请先在采购设置配置")


def preflight():
    src = source()
    contexts(src)
    configured_series(src)
    return {
        "dataset": DATASET,
        "version": 2,
        "product": src["product"],
        "bomRevision": src["bom"]["revision"],
        "bomRows": src["rows"],
        "people": src["people"],
        "ledgerId": str(src["ledger"].pk),
        "day": timezone.localdate().isoformat(),
        "sourceFingerprints": fingerprints(src),
    }


@transaction.atomic
def prepare():
    old = state("catalog")
    if old:
        return old.payload
    src = source()
    ctxs = contexts(src)
    series = configured_series(src)
    p = src["product"]
    product, _ = Item.objects.get_or_create(
        code=p["kingdeeCode"],
        unit=p["unit"],
        defaults={
            "id": identity("product"),
            "name": p["name"],
            "model": p.get("model", ""),
            "external_item_id": str(p["id"]),
            "series": series,
            "kind": "finished",
            "default_supply": "make",
            "created_by_user_id": DATASET,
        },
    )
    if (
        not product.enabled
        or product.name != p["name"]
        or product.default_supply != "make"
    ):
        raise CommandError("产品与产品档案不一致")
    supplier = Supplier.objects.create(
        id=identity("supplier"),
        code="DEV-PROC-WH-V2",
        name="联调供应商（开发模拟）",
        contact_name="模拟联系人",
        created_by_user_id=DATASET,
    )
    profile = SupplierLedgerProfile.objects.create(
        id=identity("supplier-profile"),
        ledger=src["ledger"],
        supplier=supplier,
        settlement_snapshot={"developmentDataset": DATASET},
        created_by_user_id=DATASET,
    )
    codes = {(r["materialCode"], r["unit"]) for r in src["rows"]} | {
        (product.code, product.unit)
    }
    items = []
    for code, unit in sorted(codes):
        item = Item.objects.get(code=code, unit=unit, enabled=True)
        items.append(
            {
                "id": str(item.pk),
                "code": item.code,
                "unit": item.unit,
                "name": item.name,
                "specification": item.model,
                "sourceMaterialId": (
                    item.material_binding.source_material_id
                    if hasattr(item, "material_binding")
                    else None
                ),
            }
        )
    result = {
        "dataset": DATASET,
        "version": 2,
        "ledgerId": str(src["ledger"].pk),
        "productId": str(product.pk),
        "productCode": product.code,
        "seriesId": str(series.pk),
        "profileId": str(profile.pk),
        "items": items,
        "sourceFingerprints": fingerprints(src),
        "bomRevision": src["bom"]["revision"],
        "day": timezone.localdate().isoformat(),
        "due": (timezone.localdate() + timedelta(days=30)).isoformat(),
        "people": src["people"],
    }
    checkpoint("catalog", result)
    return result


def catalog():
    data = state("catalog").payload
    from datetime import date

    return {
        "ledger": Ledger.objects.get(pk=data["ledgerId"]),
        "series": ProductSeries.objects.get(pk=data["seriesId"]),
        "profile": SupplierLedgerProfile.objects.get(pk=data["profileId"]),
        "item": Item.objects.get(pk=data["productId"]),
        "due": date.fromisoformat(data["due"]),
    }
