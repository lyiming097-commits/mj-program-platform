"""Command serialization and durable replay, scoped to an effective identity."""
from ..catalogs.models import Ledger
from ..shared.errors import require
from ..shared.services import find, signature
from .models import WorkshopCommand
from ..purchases.material_policy import policy_transaction


@policy_transaction
def execute(ctx, ledger_id, action, data, callback):
    # Serialize production quantities, task plans and handoffs within a ledger.
    ledger = find(Ledger, ledger_id)
    ledger = Ledger.objects.select_for_update().get(pk=ledger.pk)
    digest = signature({"user": ctx.user_id, "action": action, "data": data})
    previous = WorkshopCommand.objects.filter(ledger=ledger, operation_id=data["operationId"]).first()
    if previous:
        require(previous.signature == digest, "操作 ID 已被其他内容使用", code="IDEMPOTENCY_CONFLICT", status=409)
        return previous.result
    require(ledger.enabled, "账套已停用，不能办理业务", code="LEDGER_DISABLED", status=409)
    result = callback()
    WorkshopCommand.objects.create(ledger=ledger, operation_id=data["operationId"], signature=digest, result=result, created_by_user_id=ctx.user_id)
    return result
