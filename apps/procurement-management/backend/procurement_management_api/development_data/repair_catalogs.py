"""Procurement-owned catalog links and public purchaser defaults for old samples."""
from copy import deepcopy

from django.core.management.base import CommandError

from ..audit.services import log
from ..catalogs.models import Item, ProductSeries
from ..settings.models import GlobalProcurementSettings
from ..settings.resolver import invalidate_read_cache
from ..settings.services import _lock_global
from .repair_common import ACTOR, DATASET, change
from .sample_categories import sample_category_rule


def repair_purchaser_defaults(series, people):
    settings = _lock_global() or GlobalProcurementSettings(created_by_user_id=DATASET)
    before = deepcopy(settings.data)
    rules = settings.data.setdefault("productRules", {}).setdefault("categoryPurchasers", [])
    by_category = {(rule["level"], rule["categoryId"]): rule for rule in rules}
    for row in series:
        rule = sample_category_rule(row, row.default_purchaser_user_id)
        key = (rule["level"], rule["categoryId"])
        if key not in by_category:
            rules.append(rule)
            by_category[key] = rule
        elif by_category[key]["userId"] in people:
            by_category[key]["userId"] = people[by_category[key]["userId"]]["id"]
        elif by_category[key]["userId"].startswith("prototype:"):
            by_category[key]["userId"] = row.default_purchaser_user_id
    if settings.data != before:
        settings.row_version += 1
        settings.updated_by_user_id = DATASET
        settings.save()
        invalidate_read_cache()
        log(ACTOR, settings, "development_data_repair", {"dataset": DATASET, "before": before, "after": settings.data})


def prepare_items(data, people, default_buyer, *, apply):
    series = ProductSeries.objects.filter(code="DEV-PROC-DEFAULT").first()
    if series is None and apply:
        series = ProductSeries.objects.create(code="DEV-PROC-DEFAULT", name="原型样例产品（开发模拟）",
            default_purchaser_user_id=default_buyer, created_by_user_id=DATASET)
    changed_series = []
    for row in ProductSeries.objects.filter(created_by_user_id__in=("prototype-seed:v2.3", DATASET)):
        person = people.get(row.default_purchaser_user_id)
        if not person and row.default_purchaser_user_id.startswith("prototype:"):
            person = {"id": default_buyer}
        if person and apply:
            change(row, {"default_purchaser_user_id": person["id"]})
        if row.default_purchaser_user_id:
            changed_series.append(row)
    if apply:
        repair_purchaser_defaults(changed_series, people)
    items = {}
    for spec in data["products"]:
        selected = series
        if spec.get("seriesCode"):
            selected = ProductSeries.objects.filter(code=spec["seriesCode"], enabled=True).first()
            if not selected:
                raise CommandError(f"采购系列不存在或已停用：{spec['seriesCode']}")
        row = Item.objects.filter(code=spec["code"], unit=spec["unit"]).first()
        if row is None and spec["code"] != spec["originalCode"]:
            old = Item.objects.filter(code=spec["originalCode"], unit=spec["unit"]).first()
            if old and old.created_by_user_id not in ("prototype-seed:v2.3", DATASET):
                raise CommandError(f"单位变体涉及非原型物料，未覆盖：{spec['originalCode']}/{spec['unit']}")
            if old:
                row = old
                if apply:
                    change(row, {"code": spec["code"]})
        if row is None and apply:
            row = Item.objects.create(code=spec["code"], unit=spec["unit"], name=spec["name"], model=spec["model"],
                kind="finished", default_supply=spec["supply"], series=selected, created_by_user_id=DATASET)
        if row and row.series_id is None and apply:
            change(row, {"series_id": selected.pk})
        items[spec["code"]] = row
    return items
