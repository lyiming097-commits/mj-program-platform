"""Isolated warehouse protocol fixture, including live business stock holds."""
from copy import deepcopy
from decimal import Decimal
from threading import RLock
from uuid import NAMESPACE_URL, uuid5

from ..shared.errors import DomainError


class ReservationWarehouse:
    def __init__(self, stock):
        self.stock = stock
        self.commands = {}
        self.owners = {}
        self.calls = []
        self.lock = RLock()

    def command(self, action, payload, operator):
        # The real warehouse serializes prepare and immediately holds its budget.
        with self.lock:
            return self._command(action, payload, operator)

    def _command(self, action, payload, operator):
        self.calls.append((action, deepcopy(payload)))
        key = payload['key']
        if action == 'prepare':
            if key not in self.commands:
                facts = [self.prepare_owner(payload, owner) for owner in payload['owners']]
                self.commands[key] = {'key': key, 'status': 'prepared', 'owners': facts}
            return deepcopy(self.commands[key])
        if action == 'confirm':
            result = self.commands[key]
            if result['status'] != 'confirmed':
                for fact in result['owners']:
                    fact['status'] = 'active'
                    self.replace(fact)
                result['status'] = 'confirmed'
            return deepcopy(result)
        if action == 'cancel-prepared':
            self.commands[key]['status'] = 'cancelled'
            return deepcopy(self.commands[key])
        raise AssertionError(f'Unsupported test warehouse command: {action}')

    def prepare_owner(self, payload, owner):
        previous = self.owners.get(owner['ownerKey'], {})
        items = {str(item.pk): item for item in self.stock.items()}
        allocations, requested = [], Decimal(0)
        for item in owner['items']:
            amount = Decimal(item['quantity'])
            requested += amount
            for warehouse in item['warehouseIds']:
                stock_key = item['itemId'], warehouse
                own = sum((Decimal(row['heldQuantity']) for row in previous.get('allocations', [])
                    if row['warehouseId'] == warehouse and row['itemId'] == item['itemId']), Decimal(0))
                available = (Decimal(self.stock.stock.get(stock_key, '0'))
                    - Decimal(self.stock.reserved.get(stock_key, '0'))
                    - Decimal(self.stock.business_reserved.get(stock_key, '0')) + own)
                available -= sum((Decimal(allocation['heldQuantity'])
                    for command in self.commands.values() if command['status'] == 'prepared'
                    for fact in command['owners'] for allocation in fact['allocations']
                    if allocation['itemId'] == item['itemId'] and allocation['warehouseId'] == warehouse), Decimal(0))
                held = min(amount, max(Decimal(0), available))
                if held:
                    assert items[item['itemId']].unit == item['unit']
                    allocations.append({'id': str(len(allocations) + 1), 'balanceId': warehouse,
                        'kind': 'transfer' if item['sourceLedgerId'] != payload['ledgerId'] else 'outbound',
                        'companyId': payload['companyId'], 'warehouseId': warehouse,
                        'materialId': item['materialId'], 'itemId': item['itemId'], 'quantity': str(held),
                        'heldQuantity': str(held), 'consumedQuantity': '0', 'releasedQuantity': '0'})
                    amount -= held
            if amount:
                raise DomainError('测试仓储可分配库存不足', code='INSUFFICIENT_STOCK', status=409)
        version = int(previous.get('version', '0')) + 1
        return {**owner, 'id': str(uuid5(NAMESPACE_URL, owner['ownerKey'])),
            'ledgerId': payload['ledgerId'], 'companyId': payload['companyId'],
            'scopeSignature': payload.get('scopeSignature', ''), 'version': str(version),
            'factRevision': str(version), 'status': 'prepared', 'requestedQuantity': str(requested),
            'reservedQuantity': str(requested), 'consumedQuantity': '0', 'releasedQuantity': '0',
            'inTransitQuantity': '0', 'allocations': allocations, 'documents': [
                {'id': f'outbound-{owner["ownerKey"]}', 'number': 'TEST-OUTBOUND',
                    'kind': 'outbound', 'status': '待审核'}] if requested else []}

    def replace(self, fact):
        previous = self.owners.get(fact['ownerKey'], {})
        for source, sign in [(previous, -1), (fact, 1)]:
            for allocation in source.get('allocations', []):
                key = allocation['itemId'], allocation['warehouseId']
                self.stock.business_reserved[key] = str(Decimal(self.stock.business_reserved.get(key, '0'))
                    + sign * Decimal(allocation['heldQuantity']))
        self.owners[fact['ownerKey']] = deepcopy(fact)
        self.stock.advance()

    def facts(self, ledger_id, company_id, **filters):
        return deepcopy([fact for fact in self.owners.values() if fact['ledgerId'] == str(ledger_id)
            and fact['companyId'] == str(company_id)
            and (not filters.get('taskId') or fact['taskId'] == filters['taskId'])])
