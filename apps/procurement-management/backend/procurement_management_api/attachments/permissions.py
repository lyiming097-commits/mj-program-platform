from ..access.permissions import (
    visible_tasks,
    visible_demands,
    visible_purchases,
    require_task_writer,
    require_purchase_writer,
)
from ..shared.errors import require
from ..shared.services import check_version
from ..purchases.models import PurchaseContractVersion, ReturnRequest
from ..production.queries import visible_production
from ..bom.queries import visible_runs
from ..settlement.models import InputInvoice, PurchaseExpense, PaymentRequest, PayableAdjustment, SupplierRefund
from ..settlement.services import settlement_orders, settlement_ledgers


def target_query(ctx, kind):
    if kind == 'payment-draft':
        from django.db.models import Q
        from ..settlement.models import PaymentDraft
        ctx.require_settlement()
        return PaymentDraft.objects.filter(ledger_id__in=settlement_ledgers(ctx)).filter(
            Q(requester_user_id=ctx.user_id) | Q(status='submitted', submitted_request__isnull=False))
    if kind == 'employee-advance':
        from ..settlement.models import EmployeeAdvance
        ctx.require_settlement()
        return EmployeeAdvance.objects.filter(ledger_id__in=settlement_ledgers(ctx))
    if kind == 'settlement-job':
        from ..settlement.models import SettlementJob
        ctx.require_settlement()
        return SettlementJob.objects.filter(ledger_id__in=settlement_ledgers(ctx),requester_user_id=ctx.user_id)
    if kind == "supplier-agreement":
        from ..supplier_relations.return_queries import visible_controls
        return visible_controls(ctx)
    if kind in {"task-node-record", "task-archive"}:
        from ..tasks.models import TaskArchive, TaskNodeRecord
        from ..access.reserve_scope import node_records, complete_tasks
        if kind == 'task-node-record':
            return node_records(ctx, TaskNodeRecord.objects.filter(task__in=visible_tasks(ctx)))
        return TaskArchive.objects.filter(task__in=complete_tasks(ctx, visible_tasks(ctx)))
    if kind == "reminder":
        from ..reminders.permissions import visible_reminders
        return visible_reminders(ctx)
    if kind == "demand":
        from ..access.reserve_scope import complete_demands
        return complete_demands(ctx, visible_demands(ctx))
    if kind == "task":
        from ..access.reserve_scope import complete_tasks
        return complete_tasks(ctx, visible_tasks(ctx))
    if kind == "purchase":
        return settlement_orders(ctx) if ctx.can_use_finance else visible_purchases(ctx)
    if kind == "contract":
        return PurchaseContractVersion.objects.filter(order__in=settlement_orders(ctx) if ctx.can_use_finance else visible_purchases(ctx))
    if kind == "return":
        return ReturnRequest.objects.filter(order__in=settlement_orders(ctx) if ctx.can_use_finance else visible_purchases(ctx))
    if kind == "production":
        return visible_production(ctx)
    if kind == "bomRun":
        return visible_runs(ctx)
    if kind == "invoice":
        query = InputInvoice.objects.filter(ledger__enabled=True) if ctx.can_use_business else InputInvoice.objects.filter(ledger_id__in=settlement_ledgers(ctx))
        return query
    if kind == "expense":
        return PurchaseExpense.objects.filter(ledger__enabled=True) if ctx.can_use_business else PurchaseExpense.objects.filter(ledger_id__in=settlement_ledgers(ctx))
    if kind == "payment":
        return PaymentRequest.objects.filter(ledger_id__in=settlement_ledgers(ctx))
    if kind == "adjustment":
        return PayableAdjustment.objects.filter(ledger_id__in=settlement_ledgers(ctx))
    if kind == "refund":
        return SupplierRefund.objects.filter(ledger_id__in=settlement_ledgers(ctx))
    require(False, "不支持的附件对象类型")


def target(ctx, kind, pk, *, write=False, expected=None):
    require(not (write and kind == 'employee-advance'), '垫付凭证随登记提交，不允许单独修改', status=403)
    require(not (write and kind == "reminder"), "催办附件随发起请求提交，不允许单独修改", status=403)
    query = target_query(ctx, kind)
    require(
        query.filter(pk=pk).exists(),
        "对象不存在或无权访问",
        code="NOT_FOUND",
        status=404,
    )
    if write and kind == "demand":
        from ..tasks.models import ProcurementTask

        task_id = ProcurementTask.objects.get(sources__document_id=pk).pk
        ProcurementTask.objects.select_for_update(no_key=True).get(pk=task_id)
    obj = (
        query.model.objects.select_for_update(no_key=True).get(pk=pk)
        if write
        else query.get(pk=pk)
    )
    if write:
        check_version(obj, expected)
        if kind == 'payment-draft':
            ctx.require_business()
            require(obj.requester_user_id == ctx.user_id and obj.status == 'draft', '只能上传至本人的未提交草稿', status=403)
        elif kind in ["purchase", "contract", "return"]:
            require_purchase_writer(ctx, obj if kind == "purchase" else obj.order)
        elif kind == "supplier-agreement":
            ctx.require_business()
            require(obj.status != "closed", "已关闭返还约定不可上传附件", status=409)
        elif kind == "demand":
            ctx.require_business()
            ctx.require_business()
        elif kind in {"invoice", "expense", "payment", "adjustment", "refund"}:
            if kind in {'adjustment','refund'}:ctx.require_finance()
            else:ctx.require_business()
            from ..tasks.mutation_guards import require_mutable
            if kind in {"expense", "invoice"}:
                require_mutable(**{kind: obj}, expense_edit=kind == "expense")
            elif kind == "payment":
                require_mutable(request=obj)
            else:
                require_mutable(order=obj.purchase_order)
        elif kind in {"task-node-record", "task-archive"}:
            from ..tasks.models import TaskArchive
            require(not TaskArchive.objects.filter(task=obj.task, status="completed").exists(), "已归档任务不可修改", code="ARCHIVE_IMMUTABLE", status=409)
            if kind == "task-node-record":
                from ..tasks.models import TaskPreparationRegistration
                require(not (obj.kind in {'preparation', 'preparation-update'} and
                    TaskPreparationRegistration.objects.filter(task=obj.task,
                        pk=obj.result_object.get('registrationId'), action='parts').exists()),
                    '预采购登记附件仅供历史查看，不支持新增', code='PRE_PURCHASE_METADATA_READ_ONLY', status=409)
                from ..tasks.execution_detail import _capabilities
                if obj.kind in {"note", "chat"}:
                    from ..tasks.services import require_node_comment
                    require_node_comment(ctx, obj.task, obj.node_id)
                else:
                    require(_capabilities(ctx, obj.task, obj.node_id)["canEdit"], "无权上传当前节点附件", status=403)
                ctx.require_business()
            else:
                require_task_writer(ctx, obj.task)
            if kind == "task-archive":
                require(
                    obj.status != "completed",
                    "已归档任务不可修改",
                    code="ARCHIVE_IMMUTABLE",
                    status=409,
                )
        else:
            task = (
                obj
                if kind == "task"
                else obj.task
                if kind == "production"
                else obj.task_product.task
            )
            require_task_writer(ctx, task)
    return obj
