"""Explicit, replay-safe supplement; never fabricate production reports or BOM sources."""
import json
from pathlib import Path
from django.apps import apps
from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction, connection
from ..models import AppConfigurationRevision
from ..shared.snapshot_models import ImportedSnapshot
from ..shared.services import signature
from ..tasks.models import TaskProduct
from ..workshops.models import Workshop, WorkshopResource, WorkshopOperation
from ..workshops.historical_catalog import STEPS, NAMES
from ..assembly.models import AssemblyTarget
from .common import Seed, identity, SOURCE, ACTOR, decimal
from .services import load_fixture, PROTOTYPE_SHA256


def load_workshop_fixture():
    data = json.loads((Path(__file__).parent / "data/v2_3_workshops.json").read_text())
    if data.get("schemaVersion") != 1 or data.get("source", {}).get("sha256") != PROTOTYPE_SHA256:
        raise CommandError("车间补充数据不属于已核对的 V2.3 原型。")
    return data


@transaction.atomic
def seed_workshops(*, apply=False):
    if not settings.DEBUG:
        raise CommandError("原型样例只允许导入 DEBUG 开发环境。")
    AppConfigurationRevision.objects.get_or_create(key="prototype-seed")
    AppConfigurationRevision.objects.select_for_update().get(key="prototype-seed")
    base = ImportedSnapshot.objects.filter(kind="prototype-seed", source_key=SOURCE, source_revision=1).first()
    if not base:
        raise CommandError("请先显式导入采购原型基础样例，再导入车间补充。")
    source, data = SOURCE + ":workshops", load_workshop_fixture()
    digest = signature(data)
    previous = ImportedSnapshot.objects.filter(kind="prototype-seed", source_key=source, source_revision=1).first()
    if previous:
        if previous.content_signature != digest:
            raise CommandError("车间补充版本内容冲突，未覆盖已有记录。")
        for name, ids in previous.payload["recordIds"].items():
            if name == 'workshopresource':
                # Old seed markers also list retired machine configurations.
                ids = [str(identity('workshopresource', f'{ledger_id}:assembly:{group}'))
                    for ledger_id in base.payload['recordIds']['ledger']
                    for group in data['devices']['assembly']]
            if apps.get_model("procurement_management_api", name).objects.filter(pk__in=ids).count() != len(ids):
                raise CommandError("车间样例记录缺失，未自动覆盖或补建。")
        return {"applied": False, "replayed": True, "counts": previous.payload["counts"]}
    seed = Seed(load_fixture())
    from ..catalogs.models import Ledger
    ledgers = Ledger.objects.filter(pk__in=base.payload["recordIds"]["ledger"])
    for ledger in ledgers:
        if Workshop.objects.filter(ledger=ledger).exists():
            raise CommandError("已有车间配置，不能用原型样例覆盖；请使用独立开发库验收导入。")
        for code in STEPS:
            capacity = data["settings"][code]
            key = f"{ledger.pk}:{code}"
            workshop = seed.create(Workshop, key, ledger=ledger, code=code, name=NAMES[code], staff=capacity["totalStaff"], daily_hours=decimal(capacity["dailyHours"]), continuation_days=decimal(capacity.get("continuationDays", 0)), short_process_name=capacity.get("shortProcessName", ""))
            for index, name in enumerate(STEPS[code]):
                seed.create(WorkshopOperation, f"{key}:{index}", ledger=ledger, workshop=workshop, position=index, name=name)
            for name in (data["devices"][code] if code == "assembly" else []):
                seed.create(WorkshopResource, f"{key}:{name}", ledger=ledger, workshop=workshop, name=name, staff=capacity.get("groupStaff", {}).get(name, 1), enabled=False)
    # Target totals and completed-before-first-issue come from final kit/finished
    # facts. No invented operation times, staff identities, receipts or reports.
    for row in base.payload["prototype"]["tasks"]:
        for product in row["products"]:
            obj = TaskProduct.objects.filter(pk=identity("taskproduct", f"{row['order']['id']}:{product['id']}")).first()
            if not obj:
                raise CommandError("原型产品来源关系已缺失。")
            for target in product.get("targets", []):
                if target.get("id"):
                    continue
                kit = target.get("kit") or {}
                if not kit.get("applicable") or not kit.get("required"):
                    continue
                seed.create(AssemblyTarget, f"{obj.pk}:{target['id']}", ledger=obj.ledger, task_product=obj, split_key=target["id"], name=target["name"], item_code=target.get("code", ""), model=obj.model, unit=target["unit"], required_quantity=decimal(kit["required"]), completed_before_first_issue=decimal(target.get("finished", {}).get("assembled", 0)), source_snapshot=target)
    rows = []
    for row in data["rows"]:
        product = TaskProduct.objects.filter(pk=identity("taskproduct", f"{row['orderId']}:{row['productId']}")).first()
        if product is None:
            raise CommandError("车间样例未匹配到采购产品，不允许创建虚假来源。")
        rows.append({**row, "id": str(identity("workshop-reference", row["key"])), "ledgerId": str(product.ledger_id), "taskProductId": str(product.pk), "procurementTaskId": str(product.task_id)})
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    ImportedSnapshot.objects.create(kind="prototype-seed", source_key=source, source_revision=1, content_signature=digest, created_by_user_id=ACTOR, payload={"counts": dict(seed.counts), "recordIds": dict(seed.ids), "rows": rows, "source": data["source"]})
    result = {"applied": apply, "replayed": False, "counts": dict(seed.counts), "referenceRows": len(rows)}
    if not apply:
        transaction.set_rollback(True)
    return result
