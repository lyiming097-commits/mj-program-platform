"""Preview and apply explicit commodity ownership for mature partner equipment."""
import hashlib
import json
import uuid
from collections import defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from product_archive.commodity_service import (
    _save_fields, normalize_commodity_payload, save_commodity_product_bindings,
)
from product_archive.domains.commodity_storage import maintenance_scope
from product_archive.models import (
    ProductArchiveCommodity, ProductArchiveCommodityProduct, ProductArchiveHistory,
    ProductArchiveProduct, ProductArchiveProductCommodityValue,
)

SOURCE = "configure_partner_commodities"
DOMAIN = "合作设备"


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def identity(product):
    return {
        "id": product.pk, "revision": product.updated_at.isoformat(),
        **{key: getattr(product, key) for key in (
            "kingdee_code", "name", "short_name", "model", "brand", "product_domain",
            "level_two", "category", "status", "lifecycle",
        )},
    }


def build_plan(products, bound_ids, grouping="series", *, preserve_card_names=False):
    if preserve_card_names and grouping != "individual":
        raise CommandError("保留卡片名称仅适用于逐产品商品计划")
    groups = defaultdict(list)
    skipped = []
    for product in products:
        if product.pk in bound_ids:
            skipped.append({"id": product.pk, "reason": "已有商品归属"})
            continue
        if product.lifecycle != "成熟产品" or product.status != "成熟产品":
            skipped.append({"id": product.pk, "reason": "非成熟在售产品"})
            continue
        key = (product.level_two, product.category, product.brand, product.name,
               product.short_name or product.name)
        if grouping == "individual":
            key = (*key, product.pk)
        groups[key].append(product)

    rows = []
    for products_in_group in groups.values():
        models = [product.model.strip() for product in products_in_group]
        # A model must identify exactly one real product. Never guess a
        # configuration or collapse same-model records with different payloads.
        can_group = (
            grouping == "series" and bool(products_in_group[0].brand.strip())
            and len(models) <= 100 and len(set(models)) == len(models)
            and all(model not in {"", "/", "-", "待定"} and len(model) <= 128 for model in models)
        )
        batches = [products_in_group] if can_group else [[product] for product in products_in_group]
        for batch in batches:
            first = batch[0]
            name = first.short_name.strip() or first.name.strip()
            if not name:
                raise CommandError(f"产品 {first.pk} 缺少名称")
            title = f"{name}（{first.brand.strip()}）" if first.brand.strip() else name
            fields, values = [], {}
            if len(batch) > 1:
                fields = [{"key": "model", "name": "型号", "fieldType": "single_select",
                           "required": True, "enabled": True, "options": [
                               {"key": f"product-{product.pk}", "label": product.model.strip(), "enabled": True}
                               for product in batch
                           ]}]
                values = {str(product.pk): {"model": f"product-{product.pk}"} for product in batch}
            payload = normalize_commodity_payload({
                # Standalone mall cards show full name and model separately;
                # commodity cards show only their full name in that position.
                "name": " ".join(value for value in (first.name.strip(), first.model.strip()) if value) if preserve_card_names else title,
                "shortName": name if preserve_card_names else title, "status": "启用",
                "commodityAttribute": "待评估", "fields": fields,
                "productIds": [product.pk for product in batch], "productValues": values,
                "representativeProductId": first.pk,
            })
            rows.append({
                "key": "partner-commodity-" + digest(payload["productIds"])[:24],
                "products": [identity(product) for product in batch], "payload": payload,
                "separateReason": "型号无法唯一识别配置，保留独立商品" if len(products_in_group) > 1 and not can_group else "",
            })
    return {"schemaVersion": 1, "domain": DOMAIN, "grouping": grouping, "groups": rows, "skipped": skipped}


def apply_plan(plan, operator):
    with maintenance_scope(DOMAIN):
        return _apply_plan(plan, operator)


@transaction.atomic
def _apply_plan(plan, operator):
    if plan.get("schemaVersion") != 1 or plan.get("domain") != DOMAIN:
        raise CommandError("维护计划版本或产品域不正确")
    if not operator.strip():
        raise CommandError("执行写入必须填写 --operator，记录实际维护来源")
    groups = plan.get("groups", [])
    source_ids = [row["id"] for group in groups for row in group["products"]]
    if len(set(source_ids)) != len(source_ids):
        raise CommandError("维护计划重复包含同一产品")
    products = {product.pk: product for product in ProductArchiveProduct.objects.select_for_update().filter(pk__in=source_ids)}
    if len(products) != len(source_ids):
        raise CommandError("计划中的产品已不存在，请重新预览")
    bindings = {row.product_id: row for row in ProductArchiveCommodityProduct.objects.select_for_update().filter(product_id__in=source_ids, is_active=True)}
    pending, existing = [], []
    for group in groups:
        ids = [row["id"] for row in group["products"]]
        payload = normalize_commodity_payload(group["payload"])
        if payload.get("productIds") != ids or group["key"] != "partner-commodity-" + digest(ids)[:24]:
            raise CommandError("计划中的商品标识与下属产品不一致")
        commodity = ProductArchiveCommodity.objects.select_for_update().filter(key=group["key"]).first()
        if commodity:
            actual_ids = set(commodity.product_bindings.filter(is_active=True).values_list("product_id", flat=True))
            if commodity.deleted_at or actual_ids != set(ids) or any(bindings.get(pk) is None or bindings[pk].commodity_id != commodity.pk for pk in ids):
                raise CommandError("已整理商品的归属发生变化，请人工核对")
            # A replay must never reset subsequent edits to labels or options.
            existing.append(commodity.pk)
            continue
        for snapshot in group["products"]:
            product = products[snapshot["id"]]
            if product.deleted_at or product.product_domain != DOMAIN or product.lifecycle != "成熟产品" or product.status != "成熟产品" or identity(product) != snapshot:
                raise CommandError(f"产品 {product.pk} 的资料已变化，请重新预览")
            if product.pk in bindings:
                raise CommandError(f"产品 {product.pk} 已有商品归属，不自动转移")
        if ProductArchiveProductCommodityValue.objects.filter(product_id__in=ids).exists():
            raise CommandError("待整理产品已有规格值，请人工核对")
        pending.append((group, payload))

    created = []
    plan_hash = digest(plan)
    for group, payload in pending:
        commodity = ProductArchiveCommodity.objects.create(
            key=group["key"], name=payload["name"], short_name=payload["shortName"],
            status=payload["status"], commodity_attribute=payload["commodityAttribute"],
        )
        _save_fields(commodity, payload.get("fields", []))
        save_commodity_product_bindings(
            commodity, payload["productIds"], product_values=payload.get("productValues", {}),
            representative_product_id=payload["representativeProductId"],
        )
        ProductArchiveHistory.objects.create(
            code=f"HIST-{uuid.uuid4().hex}", target_type="commodity", target_id=str(commodity.pk),
            action="统一合作设备商品归属", operator=operator.strip(), time_text=timezone.now().isoformat(),
            payload={"source": SOURCE, "planSha256": plan_hash, "before": {"commodityId": None},
                     "after": {"commodityId": commodity.pk, **payload}},
        )
        created.append({"commodityId": commodity.pk, "productIds": payload["productIds"], "name": commodity.short_name})
    return {"applied": True, "planSha256": plan_hash, "created": created, "alreadyConfigured": existing}


class Command(BaseCommand):
    help = "统一成熟合作设备商品归属；默认输出计划，--apply 仅执行指定计划"

    def add_arguments(self, parser):
        parser.add_argument("--plan", help="已核对的 JSON 计划文件；默认预览可省略")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--operator", default="")
        parser.add_argument("--grouping", choices=["series", "individual"], default="series")
        parser.add_argument("--product-ids", type=int, nargs="+", help="仅核对明确指定的合作设备产品ID")
        parser.add_argument("--preserve-card-names", action="store_true", help="逐产品计划保留卡片标题和名称/型号说明")
        parser.add_argument("--check", action="store_true", help="只读检查商品归属；成熟产品缺少归属时退出非零")

    def handle(self, *args, **options):
        if options["apply"] and (options.get("check") or options.get("product_ids") or options.get("preserve_card_names")):
            raise CommandError("执行仅使用已核对的 --plan；筛选、检查和名称选项用于生成计划")
        if options["apply"]:
            if not options.get("plan"):
                raise CommandError("执行前必须通过 --plan 指定已核对的计划")
            plan = json.loads(Path(options["plan"]).read_text())
            result = apply_plan(plan, options["operator"])
        else:
            query = ProductArchiveProduct.objects.filter(product_domain=DOMAIN, deleted_at__isnull=True)
            requested_ids = options.get("product_ids")
            if requested_ids is not None:
                if not requested_ids or any(pk <= 0 for pk in requested_ids) or len(set(requested_ids)) != len(requested_ids):
                    raise CommandError("产品ID须为不重复的正整数")
                query = query.filter(pk__in=requested_ids)
            products = list(query.order_by("id"))
            if requested_ids is not None and {p.pk for p in products} != set(requested_ids):
                raise CommandError("指定产品不存在、已回收或不属于合作设备，请重新核对范围")
            bound_ids = set(ProductArchiveCommodityProduct.objects.filter(product_id__in=[product.pk for product in products], is_active=True).values_list("product_id", flat=True))
            result = build_plan(products, bound_ids, options["grouping"], preserve_card_names=options.get("preserve_card_names", False))
            if options.get("check"):
                missing = [p for group in result["groups"] for p in group["products"]]
                result = {"ok": not missing, "checked": len(products), "missingCount": len(missing),
                          "missing": missing, "skipped": result["skipped"]}
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
        if options.get("check") and not result["ok"]:
            raise CommandError(f"{result['missingCount']} 个成熟在售产品缺少商品归属；未写入数据")
