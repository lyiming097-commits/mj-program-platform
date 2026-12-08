"""Explicit warehouse API fixture; never used by the application runtime."""
from django.utils import timezone
from decimal import Decimal
from ..shared.services import signature


class PartsWarehouse:
    def __init__(self, ledger, items):
        self.ledger = str(ledger.pk)
        self.ledgers = {self.ledger}
        self.items = items
        self.warehouses = ['1']
        self.warehouse_companies = {}
        self.scope = 'parts-stock-scope'
        self.revision = 1
        self.as_of = timezone.now().isoformat()
        self.stock, self.reserved, self.pending = {}, {}, {}
        self.business_reserved = {}
        self.safety = {}
        self.calls = []
        self.companies = [{'id': '17', 'code': 'C1', 'name': '测试公司1', 'status': '启用'},
                          {'id': '18', 'code': 'C2', 'name': '测试公司2', 'status': '启用'},
                          {'id': '19', 'code': 'EMPTY', 'name': '无库存公司', 'status': '停用'}]

    def page(self, resource, ledger_id, cursor=None, *, filters=None, method="GET"):
        if resource == 'inventory-summary':
            self.calls.append((resource, cursor, filters))
            codes = (filters or {}).get('materialCodes', [])
            rows = []
            for index, item in enumerate(self.items(), 1):
                if codes and item.code not in codes:
                    continue
                positions = []
                for warehouse in self.warehouses:
                    on_hand = Decimal(self.stock.get((str(item.pk), warehouse), '0'))
                    reserved = Decimal(self.reserved.get((str(item.pk), warehouse), '0'))
                    business = Decimal(self.business_reserved.get((str(item.pk), warehouse), '0'))
                    free = max(Decimal(0), on_hand-reserved-business)
                    company = self.warehouse_companies.get(warehouse, '17' if warehouse == '1' else '18')
                    positions.append({'companyId': company, 'companyName': next(row['name'] for row in self.companies if row['id'] == company),
                        'companyStatus': '启用', 'warehouseStatus': '在用',
                        'warehouseId': warehouse, 'warehouseName': '测试仓库'+warehouse, 'allocatable': True,
                        'stockVersion': signature([self.revision, str(item.pk), warehouse]),
                        'qualifiedOnHand': format(on_hand, '.6f'), 'reservedQuantity': format(reserved, '.6f'),
                        'businessReservedQuantity': format(business, '.6f'),
                        'pendingInspectionQuantity': format(Decimal(self.pending.get((str(item.pk), warehouse), '0')), '.6f'), 'availableQuantity': format(free, '.6f'), 'allocatableQuantity': format(free, '.6f')})
                row = {'key': str(index), 'materialId': str(index), 'code': item.code, 'name': item.name,
                    'safetyQuantity': format(Decimal(self.safety.get(str(item.pk), '0')), '.6f'),
                    'model': '', 'unit': item.unit, 'matched': True, 'status': '启用', 'positions': positions}
                for key in ('qualifiedOnHand', 'reservedQuantity', 'businessReservedQuantity', 'pendingInspectionQuantity', 'availableQuantity', 'allocatableQuantity'):
                    row[key] = format(sum((Decimal(p[key]) for p in positions), Decimal(0)), '.6f')
                rows.append(row)
            found = {row['code'] for row in rows}
            rows += [{'code': code, 'matched': False, 'positions': []} for code in codes if code not in found]
            return {'ok': True, 'scope': 'all-companies', 'scopeSignature': self.scope, 'contentSignature': signature(rows),
                    'snapshotId': 'fixture-snapshot', 'asOf': self.as_of, 'companies': self.companies, 'items': rows, 'nextCursor': None}
        assert str(ledger_id) in self.ledgers
        self.calls.append((resource, cursor, filters))
        base = {'ledgerId': str(ledger_id), 'companyId': '17'}
        items = list(self.items())
        if resource == 'bindings':
            rows = [{'payload': {**base, 'type': 'connection', 'warehouseIds': self.warehouses}}]
            rows += [{'payload': {**base, 'type': 'material', 'materialId': str(index),
                                 'itemId': str(item.pk), 'code': item.code, 'unit': item.unit}}
                     for index, item in enumerate(items, 1)]
        else:
            assert resource == 'inventory' and filters and filters['materialId']
            index = int(filters['materialId'])
            item = items[index - 1]
            rows = [{'kind': 'inventory', 'key': f'inventory:17:{index}:{warehouse}', 'revision': self.revision,
                     'payload': {**base, 'materialId': str(index), 'itemId': str(item.pk),
                                 'code': item.code, 'unit': item.unit, 'warehouseId': warehouse,
                                 'warehouseName': f'测试仓库{warehouse}',
                                 'qualifiedOnHand': self.stock.get((str(item.pk), warehouse), '0'),
                                 'reservedQuantity': self.reserved.get((str(item.pk), warehouse), '0'),
                                 'pendingInspectionQuantity': '0', 'asOf': self.as_of}}
                    for warehouse in self.warehouses]
        return {'ok': True, 'scopeSignature': self.scope, 'items': rows, 'nextCursor': None}

    def set_stock(self, item, quantity, *, warehouse='1', reserved='0', business_reserved=None):
        self.stock[str(item.pk), warehouse] = quantity
        self.reserved[str(item.pk), warehouse] = reserved
        if business_reserved is not None:
            self.business_reserved[str(item.pk), warehouse] = business_reserved

    def advance(self):
        self.revision += 1
        self.as_of = timezone.now().isoformat()
