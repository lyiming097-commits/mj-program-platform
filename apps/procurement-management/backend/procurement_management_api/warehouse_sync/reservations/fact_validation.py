"""Reject incomplete or mis-scoped responses before advancing local business facts."""
from ...shared.errors import require
from ...tasks.models import TaskProduct
from .models import WarehouseReservationOwner


def validate(command, result):
    groups = command.payload.get('groups', []) if command.operation == 'historical-cutover' else [command.payload]
    expected = {(str(group['ledgerId']), spec['ownerKey']):(group, spec)
        for group in groups for spec in group.get('owners', [])}
    facts = result.get('owners', []) + [fact for group in result.get('groups', []) for fact in group.get('owners', [])]
    actual = [(str(fact.get('ledgerId', command.ledger_id)), fact.get('ownerKey')) for fact in facts]
    require(len(actual) == len(set(actual)) and set(actual) == set(expected),
        '仓储预留结果依据缺失、重复或超出原命令范围', code='RESERVATION_FACT_MISMATCH', status=409)
    for fact, key in zip(facts, actual):
        group, spec = expected[key]
        if command.operation == 'cancel-demand':
            old = WarehouseReservationOwner.objects.filter(ledger_id=key[0], owner_key=key[1], task_id=command.task_id).first()
            require(old is not None, '取消依据已变化', code='RESERVATION_FACT_MISMATCH', status=409)
            spec = {'taskId':str(old.task_id), 'productId':str(old.product_id), 'splitKey':old.split_key, 'sourceSignature':old.source_signature}
        require(all(str(fact.get(name, '')) == str(spec.get(name, '')) for name in ('taskId','productId','splitKey','sourceSignature'))
            and str(fact.get('companyId', group.get('companyId'))) == str(group.get('companyId'))
            and TaskProduct.objects.filter(pk=fact.get('productId'), task_id=fact.get('taskId'), ledger_id=key[0]).exists(),
            '仓储预留结果与原采购任务、产品或来源版本不一致', code='RESERVATION_FACT_MISMATCH', status=409)
    return facts
