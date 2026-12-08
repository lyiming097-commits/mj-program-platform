"""Task-context expense writes reuse the settlement validation and allocation services."""
from ..audit.services import log
from ..settlement.models import PurchaseExpense
from ..settlement.services import create_expense, update_expense, allocate_expense
from ..shared.errors import require
from ..shared.services import check_version
from .models import TaskFlowState


def register_expense(ctx, task, data):
    require(str(data['ledgerId']) == str(task.ledger_id), '不允许跨账套登记辅费', code='CROSS_LEDGER')
    require(not TaskFlowState.objects.filter(task=task, expense_confirmed_at__isnull=False).exists(), '辅费已确认，请先重新登记', status=409)
    require(not data['invoiceLater'] or (data.get('invoiceDueDate') and data['invoiceOwnerUserId'] and data['invoiceLaterReason'].strip()), '先付后票必须填写原因、补票日期和责任人')
    if data['invoiceOwnerUserId']:
        ctx.employee(data['invoiceOwnerUserId'])
    require(data['settlementText'] != '月结' or data.get('monthlyDays'), '请填写月结账期')
    items = data.get('allocations') or [{'purchaseOrderId': data['purchaseOrderId'], 'taskId': None if data['purchaseOrderId'] else task.pk, 'amount': data['amount']}]
    if data['expenseId']:
        expense = PurchaseExpense.objects.select_for_update().filter(pk=data['expenseId'], ledger_id=task.ledger_id).first()
        require(expense, '费用不存在', status=404)
        from .closeout_projection import facts
        require(any(row.pk == expense.pk for row in facts(task)['expenses']), '费用不属于当前任务', status=404)
        require(data.get('expenseVersion'), '请提供费用版本')
        check_version(expense, data['expenseVersion'])
        require(not expense.invoice_allocations.exclude(invoice__status__in=['void', 'rejected']).exists(), '已有发票记录，不能调整费用', status=409)
        require(not expense.payment_request_lines.exclude(request__status__in=['withdrawn', 'returned', 'cancelled']).exists(), '已有付款申请，不能调整费用', status=409)
        before = [{'purchaseOrderId': str(row.purchase_order_id or ''), 'taskId': str(row.task_id or ''), 'amount': str(row.amount)} for row in expense.allocations.all()]
        # No posted evidence may refer to these draft allocations. The complete
        # old allocation is retained in audit; any failure rolls back this command.
        expense.allocations.all().delete()
        result = update_expense(ctx, expense, {**data, 'expectedVersion': data['expenseVersion']})
        log(ctx, expense, 'task_expense_reallocation', {'before': before, 'after': items})
    else:
        result = create_expense(ctx, data)
    allocated = allocate_expense(ctx, {'expenseId': result['id'], 'ledgerId': task.ledger_id,
                                     'expectedVersion': int(result['version']), 'items': items})
    return {**result, 'version': allocated['version']}
