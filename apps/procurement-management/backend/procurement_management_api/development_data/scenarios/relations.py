from decimal import Decimal
from datetime import timedelta

from ...inventory import services as inventory
from ...inventory.models import InventoryPolicy
from ...inventory.serializers import PolicyInput
from ...inventory.warehouse_thresholds import refresh_threshold
from ...reminders import services as reminders
from ...reminders.serializers import CompleteInput, CreateInput
from ...supplier_relations import services as relations
from ...supplier_relations.models import SupplierAgreement
from ...supplier_relations.serializers import AgreementInput
from ...tasks.models import ProcurementTask
from ..rebuild.common import validated
from .common import NOTE, identity


def prepare(suite):
    buyer, manager = suite.ctxs["purchaser"], suite.ctxs["manager"]
    source = next(row for row in suite.rows if row["key"] == "bom-ready")
    task = ProcurementTask.objects.get(pk=source["id"])
    for index, (recipient, state) in enumerate([(buyer, "open"), (suite.ctxs["handler"], "open"),
            (suite.ctxs["handler"], "done")]):
        row = reminders.create(buyer, validated(CreateInput, {
            "ledgerId": str(suite.ledger.pk), "operationId": str(identity(f"reminder:{index}")),
            "taskId": str(task.pk), "nodeKey": "purchase", "recipientUserId": recipient.user_id,
            "content": NOTE + "；请核对BOM及备料", "dueDate": (suite.today - timedelta(days=1)).isoformat(),
        }))
        if state == "done":
            row = reminders.complete(recipient, row.pk, validated(CompleteInput, {
                "ledgerId": str(suite.ledger.pk), "operationId": str(identity("complete-reminder")),
                "expectedVersion": row.row_version, "note": NOTE + "；已核对"}))
        suite.record(f"reminder:{index}", "催办：" + state, "reminders", row,
            ["收到的与发出的筛选", "催办办结", "查看历史"], taskId=str(task.pk))
    for index, (kind, state) in enumerate([("rebate", "active"), ("discount", "requested"),
            ("gift", "active"), ("other", "closed")]):
        result = relations.create_agreement(manager, validated(AgreementInput, {
            "operationId": str(identity("agreement:" + kind)), "ledgerId": str(suite.ledger.pk),
            "supplierId": str(suite.profiles[index].supplier_id), "agreementType": kind,
            "metric": "amount", "thresholdAmount": "1000", "returnAmount": "20",
            "effectiveFrom": suite.today.isoformat(), "effectiveTo": suite.due.isoformat(),
            "ownerUserId": buyer.user_id, "basis": NOTE,
        }))
        row = SupplierAgreement.objects.get(pk=result["id"])
        if state == "requested":
            relations.request_agreement(manager, row, {"expectedVersion": row.row_version})
        elif state == "closed":
            relations.close_agreement(manager, row, {"expectedVersion": row.row_version, "reason": NOTE})
        row.refresh_from_db()
        suite.record("agreement:" + kind, "供应商约定：" + kind, "suppliers", row,
            ["编辑有效约定", "申请跟进", "关闭约定", "查看供应商往来"])
    for index, item in enumerate(suite.materials[:3]):
        existing = InventoryPolicy.objects.filter(ledger=suite.ledger, item=item).first()
        if existing:
            continue
        threshold = refresh_threshold(item, suite.ledger.pk)
        if threshold is None:
            raise ValueError(f"仓储未返回 {item.code} / {item.unit} 的安全库存，未伪造库存参数")
        row = inventory.save_policy(buyer, validated(PolicyInput, {
            "ledgerId": str(suite.ledger.pk), "itemId": str(item.pk),
            "targetQuantity": str(max(threshold.safety_quantity, Decimal(100 + index * 50))),
            "replenishmentDays": 7 + index, "dailyConsumption": "10", "defaultSupply": "buy",
        }))
        suite.record(f"stock-policy:{index}", "备库目标与周期缺口", "inventory", row,
            ["查看真实库存", "调整采购目标", "确认备库需求"], itemCode=item.code)
