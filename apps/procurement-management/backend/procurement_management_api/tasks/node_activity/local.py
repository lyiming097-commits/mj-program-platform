"""Only named business commands enter history. Chat and technical flags stay out."""
from django.db.models import Q

from ...access.permissions import task_purchases
from ...audit.models import BusinessAction
from ..models import TaskFlowCommand
from ..flow_nodes import DEFINITIONS

TASK_ACTIONS = {
    "intake_approve": ("intake_approval", "接单审批通过"),
    "intake_return": ("intake_approval", "接单审批退回"),
    "receive": ("pending", "接收任务产品"),
    "source_change_request": ("pending", "退回来源修改"),
    "assignments_changed": ("pending", "调整采购分工"),
    "assign": ("pending", "调整采购分工"),
    "archive": ("archive", "保存归档记录"),
    "task_flow_split": ("purchase", "更新产品拆单"),
    "task_flow_preparation": ("purchase", "保存备料执行登记"),
    'manual_production_completion': ('purchase', '登记生产实际完工'),
    "task_flow_direct-purchase": ("quality", "按辅料需求制作采购草稿"),
    "task_flow_finished-inbound": ("purchase", "登记待入库成品"),
    "task_flow_preparation-update": ("purchase", "更新备料执行登记"),
    "task_flow_assembly": ("assembly", "登记装配计划或交付"),
    'task_flow_assembly-completion': ('assembly', '人工登记装配完成'),
    "task_flow_assembly-wage": ("assembly", "登记装配工资"),
    "task_flow_assembly-wage-change-request": ("assembly", "申请修改装配工资"),
    "task_flow_assembly-inspection": ("quality", "登记成品检验"),
    "task_flow_expense-confirmation": ("expense", "更新辅费登记状态"),
    "task_flow_no-external-purchase": ("purchase", "更新外部采购确认"),
    "execution_operation": ("purchase", "更新节点办理状态"),
    "task_purchase_merge": ("purchase", "合并采购单"),
}
ASSEMBLY_ACTIONS = {"save_assembly": "保存装配任务单", "dispatch_assembly": "下发装配任务单"}
EXPENSE_ACTIONS = {"task_expense_reallocation": "调整采购辅费及分摊"}
PURCHASE_ACTIONS = {
    "create_draft": "创建采购单", "edit_draft": "编辑采购单", "allocate": "关联采购任务",
    "generate_contract": "生成采购合同", "submit_contract": "提交采购审批",
    "contract_approve": "采购审批通过", "contract_return": "采购审批退回",
    "contract_reject": "采购审批退回", "place_order": "采购下单",
    "arrival_followup": "登记到货跟进", "merge_purchase": "合并采购单",
}
PREPARATION = {"stock": "库存调用", "finished": "成品采购", "parts": "零部件采购", "production": "车间生产"}


def local_events(task, ctx, closeout, events):
    from ...access.reserve_scope import product_ids
    from ...assembly.queries import readable_sheets
    allowed = product_ids(ctx, task)
    partial = allowed is not None and len(allowed) != task.products.count()
    expenses = {row["id"]: row for row in closeout.get("expenses", [])
                if closeout.get("canView") and row.get("ledgerId") == str(task.ledger_id)}
    sheets = dict(readable_sheets(ctx).filter(task=task, ledger_id=task.ledger_id).values_list("pk", "number"))
    order_rows = list(task_purchases(ctx, task).filter(ledger_id=task.ledger_id, allocations__task=task)
                      .values_list("pk", "number", "allocations__order_line_id").distinct())
    orders = {pk: number for pk, number, _line in order_rows}
    line_ids = {str(line) for _pk, _number, line in order_rows}
    direct_orders = set(task.purchase_allocations.filter(order_id__in=orders,
        task_product__execution_mode="direct_purchase").values_list("order_id", flat=True))
    scope = (Q(object_type="procurementtask", object_id=task.pk)
             | Q(object_type="assemblysheet", object_id__in=sheets)
             | Q(object_type="purchaseorder", object_id__in=orders)
             | Q(object_type="purchaseexpense", object_id__in=expenses))
    actions = set(TASK_ACTIONS) | set(ASSEMBLY_ACTIONS) | set(PURCHASE_ACTIONS) | set(EXPENSE_ACTIONS)
    rows = list(BusinessAction.objects.filter(scope, ledger_id=task.ledger_id, action__in=actions))
    operation_ids = [row.detail["operationId"] for row in rows if row.detail.get("operationId")]
    commands = {str(row.operation_id): row.result for row in TaskFlowCommand.objects.filter(
        task=task, ledger_id=task.ledger_id, operation_id__in=operation_ids)}
    for row in rows:
        if partial and row.object_type == 'procurementtask':
            saved = commands.get(str(row.detail.get('operationId')), {})
            owner_product = saved.get('productId') or saved.get('taskProductId') or row.detail.get('productId')
            if owner_product not in {str(pk) for pk in allowed}:
                continue
        number, result, at = task.number, row.detail.get("note", ""), row.created_at
        if row.object_type == "assemblysheet":
            if row.action not in ASSEMBLY_ACTIONS:
                continue
            node, text, number = "assembly", ASSEMBLY_ACTIONS[row.action], sheets[row.object_id]
        elif row.object_type == "purchaseorder":
            if row.action not in PURCHASE_ACTIONS:
                continue
            if row.action == "arrival_followup" and str(row.detail.get("lineId")) not in line_ids:
                continue
            node, text, number = "purchase", PURCHASE_ACTIONS[row.action], orders[row.object_id]
        elif row.object_type == "purchaseexpense":
            if row.action not in EXPENSE_ACTIONS:
                continue
            node, text, number = "expense", EXPENSE_ACTIONS[row.action], expenses[str(row.object_id)]["number"]
        else:
            if row.action not in TASK_ACTIONS:
                continue
            node, text = TASK_ACTIONS[row.action]
            if row.action == "execution_operation":
                node = {"bom": "purchase", "contract": "purchase", "approval": "purchase",
                        "inspection": "quality", "request": "pending"}.get(row.detail.get("nodeId"), row.detail.get("nodeId"))
                label = dict(DEFINITIONS).get(node)
                if not label:
                    continue
                text = f"更新{label}办理状态"
                result = {"pending": "待处理", "processing": "处理中", "completed": "已完成", "blocked": "已阻断"}.get(row.detail.get("status"), "")
            if node in {"expense", "invoice", "payment"} and not closeout.get("canView"):
                continue
            saved = commands.get(str(row.detail.get("operationId")), {})
            if row.action == 'manual_production_completion':
                number = row.detail['productionNumber']
                result = f"累计完工 {'、'.join(item['completedQuantity'] for item in row.detail['lines'])}；{result}"
            elif row.action == "archive":
                text = "完成归档" if row.detail.get("status") == "completed" else "保存归档草稿"
            elif row.action == "task_flow_assembly-inspection":
                inspection = saved.get("inspection", {})
                result = {"pass": "检验合格", "fail": "检验不合格"}.get(inspection.get("decision"), "")
                at = inspection.get("at") or at
            elif row.action == "task_flow_assembly":
                text = "登记装配交付" if saved.get("reportId") else "登记装配计划"
            elif row.action == 'task_flow_assembly-completion':
                result = f"累计装配完成 {saved.get('completedQuantity', '')}；{saved.get('note', '')}"
            elif row.action in {"task_flow_preparation", "task_flow_finished-inbound", "task_flow_preparation-update"}:
                result = '成品入库' if saved.get('details', {}).get('stockPurpose') == 'finished-inbound' else PREPARATION.get(saved.get("action"), "")
                number = "、".join(x["number"] for x in saved.get("executionRefs", []) if x.get("number")) or number
            elif row.action == "task_flow_no-external-purchase" and saved:
                text = "确认无外部采购" if saved.get("noExternalPurchase") else "取消无外部采购确认"
            elif row.action == "task_flow_expense-confirmation" and saved:
                text = "确认辅费登记完成" if saved.get("expenseConfirmedAt") else "重新开放辅费登记"
        direct_order = row.object_type == "purchaseorder" and row.object_id in direct_orders
        if (task.execution_mode == "direct_purchase" or direct_order) and node == "purchase":
            node = "quality"
        events.add(f"audit:{row.pk}", node, text, at, user=row.effective_user_id,
                   number=number, result=result, action=row.action)
