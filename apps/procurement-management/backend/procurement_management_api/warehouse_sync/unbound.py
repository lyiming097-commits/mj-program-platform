"""Reject provably unassociated rows without repeatedly querying the same catalog."""
from ..shared.errors import require
from ..warehouse.collaboration_models import WarehouseMessage
from ..warehouse.feedback import quantity
from .associations import uuid_value
from .handlers import message_identity, validate_message_scope
from .models import WarehouseExternalFact, WarehouseObjectBinding


class UnboundMaterialCheck:
    def __init__(self, ledger_id, company_id, materials, warehouses, referenced_materials=()):
        self.ledger_id, self.company_id, self.warehouses = ledger_id, company_id, warehouses
        self.materials = materials
        self.referenced_materials = set(referenced_materials)
        explicit = set(WarehouseObjectBinding.objects.filter(ledger_id=ledger_id, company_id=company_id,
            kind='material').values_list('external_id', flat=True))
        self.unbound = {key for key, meta in materials.items() if key not in explicit
                        and not uuid_value(meta.get('itemId')) and not meta.get('associationConflict')}
        # Inbox metadata is global by source identity; retain replay/older-version handling.
        self.seen = set(WarehouseMessage.objects.values_list('kind', 'source_key'))
        self.seen.update(WarehouseExternalFact.objects.values_list('kind', 'source_key'))

    def check(self, message):
        """Return True only for an unrelated, validated zero-stock catalog row."""
        if message.get('kind') not in ('inventory', 'receipt', 'issue', 'return'):
            return False
        source = message.get('source', message.get('payload', {}))
        if str(source.get('materialId')) not in self.unbound or uuid_value(source.get('itemId')):
            return False
        if (message.get('kind'), message.get('key')) in self.seen:
            return False
        validate_message_scope(self.ledger_id, self.company_id, message, self.warehouses)
        _, _, _, payload = message_identity(message)
        meta = self.materials[str(source['materialId'])]
        # The global snapshot retains the full catalog, including these zero rows.
        # Do not invent a ledger Item, mark an inbox version as applied, or turn a
        # missing association for nonzero/history/document facts into success.
        if (message['kind'] == 'inventory' and not meta.get('itemId')
                and str(source['materialId']) not in self.referenced_materials
                and not source.get('itemId') and not payload.get('itemId')
                and str(payload.get('materialId')) == str(source['materialId'])
                and str(payload.get('warehouseId')) in self.warehouses
                and isinstance(payload.get('unit'), str) and payload['unit'].strip()
                and payload['unit'] == meta.get('unit')):
            fields = ('qualifiedOnHand', 'reservedQuantity', 'pendingInspectionQuantity')
            fields += tuple(key for key in ('businessReservedQuantity', 'availableQuantity') if key in payload)
            values = [quantity(payload, key) for key in fields]
            if all(value == 0 for value in values):
                return True
        require(False, '仓储记录尚未建立稳定关联', code='UNBOUND_RECORD', status=409)
