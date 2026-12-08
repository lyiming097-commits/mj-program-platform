"""Bounded, audited correction authorized for the two 2026 supplier workbooks.

Executed by the maintenance orchestrator in this App's own environment. No API,
permission rule, category, BOM structure or historical execution fact is changed.
The orchestrator must first obtain fresh authority evidence from Auth itself.
"""
import hashlib
import json
from datetime import datetime, timezone as dt_timezone
from uuid import NAMESPACE_URL, uuid5

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.utils import timezone

from product_archive import views
from product_archive.models import (
    ProductArchiveBaseBomMaterial as Material,
    ProductArchiveCategory as Category,
    ProductArchiveHistory as History,
    ProductArchiveProduct as Product,
    ProductArchiveProductBomCombinationItem as CombinationItem,
    ProductArchiveStandardBom as Bom,
    ProductArchiveStandardBomNode as Node,
)

ACTOR_ID, ACTOR_NAME = "022828331918845033", "朱旺"
SOURCE_DIGEST = "f97a46509b45a1e902dba650a4ff856b07816e7adaa5c64c780cce70b0919e02"
BATCH = str(uuid5(NAMESPACE_URL, "supplier-source-buy-correction:v1:" + SOURCE_DIGEST))
AUDIT_CODE = "SUPBUY-" + BATCH
MATERIAL_IDS = (1558, 1559, 1560, 2067, 2949, 2951, 1789, 2261, 3103, 3104,
                3105, 2329, 2438, 2836, 1408, 1410, 1411, 1419, 1420, 1421,
                1423, 1431, 1432, 1433, 525, 529, 489, 490, 491, 492, 493,
                535, 536, 537, 538, 494, 507, 430, 1438, 1439, 2910)
PRODUCT_CODES = {340: "9.1.17.0761", 653: "9.3.02.2069", 654: "9.3.02.2070",
                 658: "9.1.13.0023", 660: "9.1.13.0025", 661: "9.1.13.0026",
                 663: "9.1.13.0028", 767: "9.1.08.0180", 823: "9.1.08.0184"}
TARGET_PATHS = {234: ("合作家具", "常规教室家具", "固定桌"),
                424: ("合作设备", "默认分类", "默认分类")}


class CorrectionBlocked(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise CorrectionBlocked(message)


def wire(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False))


def digest(value):
    return hashlib.sha256(json.dumps(wire(value), sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode()).hexdigest()


def authorize(evidence):
    require(evidence.get("authority") == "Auth" and evidence.get("userId") == ACTOR_ID
            and evidence.get("name") == ACTOR_NAME and evidence.get("status") == "在职"
            and evidence.get("canUseSystemAdmin") is True,
            "缺少 Auth 当前真实操作人及最高维护权限证据")
    checked = datetime.fromisoformat(evidence.get("checkedAt", ""))
    require(checked.tzinfo is not None and 0 <= (timezone.now() - checked).total_seconds() < 120,
            "Auth 权限证据已过期，须重新核实")


def rows(model, **filters):
    return wire(list(model.objects.filter(**filters).order_by("pk").values()))


def snapshot():
    nodes = rows(Node, material_id__in=MATERIAL_IDS)
    bom_ids = {row["bom_id"] for row in nodes}
    return {"materials": rows(Material, pk__in=MATERIAL_IDS),
            "products": rows(Product, pk__in=PRODUCT_CODES),
            "nodes": nodes, "boms": rows(Bom, pk__in=bom_ids),
            "combinations": rows(CombinationItem, material_id__in=MATERIAL_IDS),
            "targets": rows(Category, pk__in=TARGET_PATHS)}


def validate_before(state):
    require(len(state["materials"]) == 41 and all(row["supply_type"] == "自制"
            and row["deleted_at"] is None and row["material_status"] == "启用"
            for row in state["materials"]), "41 个物料的原值、启用状态或数量变化")
    require(len(state["products"]) == 9 and all(row["kingdee_code"] == PRODUCT_CODES[row["id"]]
            and row["deleted_at"] is None and row["product_domain"] in {"自制设备", "自制家具"}
            for row in state["products"]), "9 个产品的身份或来源分类变化")
    require(len(state["nodes"]) == 87 and len(state["boms"]) == 22
            and not state["combinations"], "BOM 引用基线变化")
    require(len(state["targets"]) == 2, "目标分类不存在")
    for category in Category.objects.filter(pk__in=TARGET_PATHS).select_related("parent__parent"):
        require(views.category_record_path(category) == TARGET_PATHS[category.pk], "目标分类路径变化")


def preview():
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cursor.execute("SET LOCAL statement_timeout = '15s'")
        state = snapshot()
        validate_before(state)
        plan = {"batchId": BATCH, "sourceDigest": SOURCE_DIGEST, "actorId": ACTOR_ID,
                "actorName": ACTOR_NAME, "batchNote": "系统维护", "before": state}
        plan["digest"] = digest(plan)
        return plan


def locked():
    # A bounded maintenance transaction excludes concurrent edits and new BOM
    # references, while ordinary reads remain available. Never wait indefinitely.
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = '5s'")
        cursor.execute("SET LOCAL statement_timeout = '30s'")
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [AUDIT_CODE])
        for table in sorted(model._meta.db_table for model in (Material, Product, Bom, Node, CombinationItem, Category)):
            cursor.execute('LOCK TABLE "' + table + '" IN SHARE ROW EXCLUSIVE MODE')


def audit(kind, pk, before, after, now, suffix=""):
    History.objects.create(
        code=f"{AUDIT_CODE}-{kind}-{pk}{suffix}", target_type=kind, target_id=str(pk),
        action="供应商资料导入：来源类型更正" if not suffix else "供应商资料导入：来源类型补偿恢复",
        operator=ACTOR_NAME, time_text=timezone.localtime(now).strftime("%Y-%m-%d %H:%M:%S"),
        payload={"batchId": BATCH, "batchNote": "系统维护", "actorId": ACTOR_ID,
                 "before": wire(before), "after": wire(after)})


def apply(plan, expected_digest, evidence, *, fault=None):
    authorize(evidence)
    require(expected_digest and plan.get("digest") == expected_digest
            and digest({k: v for k, v in plan.items() if k != "digest"}) == expected_digest,
            "源头更正预检摘要无效")
    require(plan.get("batchId") == BATCH and plan.get("sourceDigest") == SOURCE_DIGEST,
            "不是已确认的限定批次")
    with transaction.atomic(durable=True):
        locked()
        prior = History.objects.filter(code=AUDIT_CODE).first()
        if prior:
            require(prior.payload.get("planDigest") == expected_digest, "批次内容冲突")
            require(not prior.payload.get("undo"), "批次已补偿恢复，不能自动重新执行")
            return {**prior.payload["result"], "replayed": True}
        before = snapshot()
        validate_before(before)
        require(before == plan["before"], "源头生产基线已变化，整批停止")
        now = timezone.now()
        material_by_id = {row["id"]: row for row in before["materials"]}
        for item in Material.objects.filter(pk__in=MATERIAL_IDS).order_by("pk"):
            item.supply_type, item.updated_by, item.updated_by_name = "外购", ACTOR_ID, ACTOR_NAME
            item.save(update_fields=["supply_type", "updated_by", "updated_by_name", "updated_at"])
            audit("material", item.pk, material_by_id[item.pk], rows(Material, pk=item.pk)[0], now)
        if fault:
            fault("after_materials")
        products = {row["id"]: row for row in before["products"]}
        targets = {row.pk: row for row in Category.objects.filter(pk__in=TARGET_PATHS)}
        for product in Product.objects.filter(pk__in=PRODUCT_CODES).order_by("pk"):
            target = targets[234 if product.pk == 340 else 424]
            views.apply_category_path_to_product(product, TARGET_PATHS[target.pk], target)
            audit("product", product.pk, products[product.pk], rows(Product, pk=product.pk)[0], now)
        boms = {row["id"]: row for row in before["boms"]}
        for bom in Bom.objects.filter(pk__in=boms).order_by("pk"):
            bom.updated_by, bom.updated_by_name = ACTOR_ID, ACTOR_NAME
            bom.save(update_fields=["updated_by", "updated_by_name", "updated_at"])
            audit("standardBom", bom.pk, boms[bom.pk], rows(Bom, pk=bom.pk)[0], now)
        after = snapshot()
        require(after["nodes"] == before["nodes"] and after["targets"] == before["targets"]
                and after["combinations"] == before["combinations"], "BOM 结构或分类表被意外更改")
        for old, new in zip(before["materials"], after["materials"]):
            require({k:v for k,v in old.items() if k not in {"supply_type","updated_by","updated_by_name","updated_at"}}
                    == {k:v for k,v in new.items() if k not in {"supply_type","updated_by","updated_by_name","updated_at"}},
                    "非授权物料字段变化")
        result = {"batchId": BATCH, "materials": 41, "products": 9, "bomReferences": 87,
                  "boms": 22, "beforeDigest": digest(before), "afterDigest": digest(after),
                  "completedAt": now.isoformat(), "replayed": False}
        History.objects.create(code=AUDIT_CODE, target_type="supplierSourceCorrection", target_id=BATCH,
            action="供应商资料源头更正（系统维护）", operator=ACTOR_NAME,
            time_text=timezone.localtime(now).strftime("%Y-%m-%d %H:%M:%S"),
            payload={"actorId": ACTOR_ID, "planDigest": expected_digest, "authorization": evidence,
                     "result": result, "before": before, "after": after})
        return result


def compensate(evidence, *, downstream_clear):
    """Caller must check later real procurement references before compensation."""
    authorize(evidence)
    require(downstream_clear is True, "后续真实业务引用尚未核实，禁止源头补偿")
    with transaction.atomic(durable=True):
        locked()
        batch = History.objects.select_for_update().filter(code=AUDIT_CODE).first()
        require(batch is not None, "源头更正批次不存在")
        if batch.payload.get("undo"):
            return batch.payload["undo"]
        require(snapshot() == batch.payload["after"], "源头资料已被后续维护，禁止覆盖恢复")
        before, now = batch.payload["before"], timezone.now()
        for row in before["materials"]:
            current = rows(Material, pk=row["id"])[0]
            Material.objects.filter(pk=row["id"]).update(supply_type=row["supply_type"],
                updated_by=ACTOR_ID, updated_by_name=ACTOR_NAME, updated_at=now)
            audit("material", row["id"], current, rows(Material, pk=row["id"])[0], now, "-undo")
        for row in before["products"]:
            product = Product.objects.get(pk=row["id"])
            current = rows(Product, pk=product.pk)[0]
            # Preserve every non-category product field and publish a new source revision.
            for key in ("product_domain","level_two","category","level_four","category_node_id","payload"):
                setattr(product, key, row[key])
            product.save(update_fields=["product_domain","level_two","category","level_four","category_node","payload","updated_at"])
            audit("product", product.pk, current, rows(Product, pk=product.pk)[0], now, "-undo")
        for row in before["boms"]:
            current = rows(Bom, pk=row["id"])[0]
            Bom.objects.filter(pk=row["id"]).update(updated_by=ACTOR_ID, updated_by_name=ACTOR_NAME, updated_at=now)
            audit("standardBom", row["id"], current, rows(Bom, pk=row["id"])[0], now, "-undo")
        result = {"batchId": BATCH, "compensatedAt": now.isoformat(), "afterDigest": digest(snapshot())}
        batch.payload = {**batch.payload, "undo": result}
        batch.save(update_fields=["payload", "updated_at"])
        return result
