"""Atomic additive seed, repeatable preview, and a persistent operation index."""
from collections import Counter

from django.apps import apps
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.utils import timezone

from ...attachments.storage import cleanup_files
from ...catalogs.models import Item
from ...models import AppConfigurationRevision
from ...shared.serializers import wire
from ...shared.services import signature
from ...shared.snapshot_models import ImportedSnapshot
from ..full_cycle.common import DEFAULT_PRODUCT
from ..rebuild.catalog import source, contexts, configured_series
from ..rebuild.common import require_development
from . import catalog, tasks, purchases, workshops, settlement, relations
from .common import DATASET, Scenarios


def manifest():
    return ImportedSnapshot.objects.filter(kind="developmentDataset", source_key=DATASET).first()


def describe(payload):
    rows = []
    for original in payload["scenarios"]:
        obj = apps.get_model(original["model"]).objects.filter(pk=original["id"]).first()
        rows.append({**original, "exists": obj is not None,
            "currentStatus": getattr(obj, "status", "") if obj else "missing"})
    missing = [row["key"] for row in rows if not row["exists"]]
    return {**payload, "scenarios": rows, "missing": missing,
        "categoryCounts": dict(Counter(row["category"] for row in rows)),
        "operationCount": len({operation for row in rows for operation in row["operations"]})}


def verify():
    require_development()
    previous = manifest()
    if not previous:
        raise CommandError("尚未生成采购操作场景数据")
    result = describe(previous.payload)
    if result["missing"]:
        raise CommandError("场景记录已被移除：" + "、".join(result["missing"]))
    return result


def prepare(*, apply=False, progress=None):
    require_development()
    progress = progress or (lambda message: None)
    previous = manifest()
    if previous:
        return {**verify(), "applied": apply, "replayed": True}
    src = source()
    ctxs, series = contexts(src), configured_series(src)
    product = Item.objects.get(code=DEFAULT_PRODUCT, unit=src["product"]["unit"], enabled=True)
    if not {"manager", "purchaser", "handler", "finance", "production"} <= set(ctxs):
        raise CommandError("现有业务岗位不完整")
    from ...workshops.models import Workshop
    if set(Workshop.objects.filter(ledger=src["ledger"]).values_list("code", flat=True)) != {"sheet", "wood", "assembly"}:
        raise CommandError("请先初始化当前账套三个车间，不自动修改现有车间设置")
    suite = Scenarios(src, ctxs, series, product)
    succeeded = False
    nested = connection.in_atomic_block
    try:
        with transaction.atomic():
            # A fixed snapshot keeps background workers' unrelated inserts out
            # of this seed's ownership report. No other App database is opened.
            if connection.vendor == "postgresql" and not nested:
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            mutex, _ = AppConfigurationRevision.objects.get_or_create(key=DATASET)
            AppConfigurationRevision.objects.select_for_update().get(pk=mutex.pk)
            previous = manifest()
            if previous:
                return {**verify(), "applied": apply, "replayed": True}
            from ..rebuild.reset import records
            before = records()
            for module, title in [(catalog, "供应商与专用资源"), (tasks, "来源、审批、接收与BOM"),
                    (purchases, "采购合同、委外与合单"), (workshops, "车间排产、报工与装配"),
                    (settlement, "发票、付款、费用和退款"), (relations, "催办、供货约定与备库参数")]:
                progress(title)
                module.prepare(suite)
            after = records()
            owned = {table: sorted(set(ids) - set(before.get(table, []))) for table, ids in after.items()}
            payload = wire({"dataset": DATASET, "createdAt": timezone.now(), "ledgerId": suite.ledger.pk,
                "productCode": product.code, "bomRevision": src["bom"]["revision"],
                "scenarios": suite.rows, "owned": {table: ids for table, ids in owned.items() if ids},
                "boundaries": [
                    "库存、到货、质检和出入库继续读取仓储真实事实，未创建虚假回执。",
                    "未修改现有员工、岗位、公共采购设置或原四组闭环案例。",
                    "仓储实收及成品闭环沿用原DEV-V2案例；新下推单等待真实仓储办理，未新增仓储退货事实。",
                    "装配新增案例已有真实BOM和自制分流，其他材料待分流或到货；不伪造物料已到齐。",
                ]})
            ImportedSnapshot.objects.create(kind="developmentDataset", source_key=DATASET,
                source_revision=1, payload=payload, content_signature=signature(payload), created_by_user_id=DATASET)
            result = {**describe(payload), "applied": apply, "replayed": False}
            if not apply:
                transaction.set_rollback(True)
        succeeded = apply
        return result
    finally:
        if not succeeded:
            cleanup_files(suite.paths)
