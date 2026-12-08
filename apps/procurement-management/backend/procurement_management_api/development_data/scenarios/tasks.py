from datetime import timedelta
from decimal import Decimal

from ...bom import services as bom
from ...catalogs.models import Ledger
from ...demands.models import DemandDocument
from ...tasks.flow_inputs import TechnicalInput
from ..rebuild.common import flow


def prepare(suite):
    for key, title, status, operations in [
        ("intake-pending", "01 接单审批待办", "pending_review", ["接单审批", "退回来源"]),
        ("intake-returned", "02 接单审批已退回", "returned", ["查看退回原因", "校对来源"]),
        ("receipt-pending", "03 审批通过待接收", "pending_receive", ["接收任务", "要求修改来源"]),
        ("bom-ready", "05 已接收待拆料", "running", ["读取实时BOM", "拆料预览", "确认分流"]),
    ]:
        suite.task(key, title, status=status, operations=operations)
    suite.task("receipt-partial", "04 多产品分批接收", status="partially_received",
        lines=[suite.line(quantity=n, model=f"{suite.product.model} / 项目批次{n}") for n in (4, 6, 8)],
        operations=["继续接收本人剩余产品", "查看逐产品接收历史"])
    task = suite.task("bom-calculated", "06 已计算BOM待分流", operations=["核对BOM明细", "库存分配", "生成采购与生产草稿"])
    task.refresh_from_db()
    bom.calculate(suite.ctxs["purchaser"], {"taskProductId": task.products.get().pk, "expectedVersion": task.row_version})
    custom = suite.task("technical-custom", "07 定制产品待出图与BOM", lines=[suite.line(
        isCustom=True, customRequirements={"颜色": "深灰", "铭牌": "开发模拟定制铭牌"},
        materialAttribute="定制", shippingMethod="整机发运", labelContent="开发场景专用标签",
        customizationContent="预留接口及定制安装孔")], operations=["出图确认", "BOM确认", "查看定制要求"])
    flow(suite.ctxs["purchaser"], custom, "technical", TechnicalInput,
         productId=str(custom.products.get().pk), field="drawing", value=True)
    suite.task("overdue", "08 已逾期未备料", due=suite.today - timedelta(days=7),
        operations=["逾期筛选", "节点催办", "查看节点时效"])
    suite.task("urgent", "09 即将到期多产品", due=suite.today + timedelta(days=2),
        lines=[suite.line(quantity=2, due=suite.today + timedelta(days=2)), suite.line(quantity=3)],
        operations=["交期筛选", "按产品并行办理"])
    from ...warehouse_sync.live_inventory import read_inventory, apply_inventory_read
    from ...inventory.warehouse_models import WarehouseInventoryFact
    apply_inventory_read(read_inventory(suite.ledger.pk, [item.pk for item in suite.materials]))
    for item in suite.materials:
        facts = WarehouseInventoryFact.objects.filter(item=item, is_current=True, allocatable=True)
        available = sum((max(Decimal(0), (fact.available_quantity if fact.available_quantity is not None
            else fact.qualified_on_hand - fact.reserved_quantity - fact.business_reserved_quantity)) for fact in facts), Decimal(0))
        whole = int(available)
        if whole >= 2:
            suite.task("stock-covered", "真实库存可完全覆盖", category="inventory",
                lines=[suite.line(item=item, supply="buy", quantity=min(whole, 10))],
                operations=["选择库存来源", "保存库存使用计划", "核对仓储领料事实"])
            suite.task("stock-shortage", "真实库存部分覆盖仍需采购", category="inventory",
                lines=[suite.line(item=item, supply="buy", quantity=whole + 10)],
                operations=["部分使用库存", "对剩余数量制单"])
            break
    for key, title, kind, supply in [
        ("internal", "10 内部需求待审批", "internal", "buy"),
        ("purchase-demand", "11 采购需求待审批", "purchase", "buy"),
        ("stock-buy", "12 外购备库待审批", "stock", "buy"),
        ("stock-make", "13 自制备库待审批", "stock", "make"),
    ]:
        suite.task(key, title, kind=kind, status="pending_review", lines=[suite.line(supply=supply)],
            operations=["查看来源字段", "接单审批", "接收后办理备料"])
    for ledger in Ledger.objects.filter(enabled=True).exclude(pk=suite.ledger.pk).exclude(code__startswith="DEV-").order_by("code"):
        suite.task("ledger-" + ledger.code.lower(), ledger.name + "独立账套待办", ledger=ledger,
            status="pending_review", operations=["账套切换", "跨账套汇总筛选", "接单审批"])
    doc = DemandDocument.objects.get(pk=suite.rows[0]["demandId"])
    suite.pdf(doc, "demand", "销售任务单", [f"合同：{doc.contract_number}",
        f"项目名称：{doc.project_name}", f"客户：{doc.customer_name}",
        f"日期：{suite.today}   纳期：{suite.due}",
        f"产品代码：{suite.product.code}  产品名称：{suite.product.name}",
        f"规格型号：{suite.product.model}  数量：10  单位：{suite.product.unit}"])
