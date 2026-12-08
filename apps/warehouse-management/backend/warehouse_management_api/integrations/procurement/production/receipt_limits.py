"""Separate receipt entitlement from genuine qualified workshop output."""
from decimal import Decimal, InvalidOperation

from ....application.errors import DomainError
from ..importer import _require


def quantities(source, planned):
    try:
        qualified = Decimal(source.get('qualifiedQuantity', '0'))
        basis = source.get('receiptBasis', 'workshop_handoff')
        _require(basis in ('workshop_handoff', 'assembly_issued'), '生产来源收货依据无效')
        limit = Decimal(source['receivableQuantity']) if basis == 'assembly_issued' else qualified
        for amount in (qualified, limit):
            _require(amount.is_finite() and 0 <= amount <= planned
                and amount == amount.quantize(Decimal('.000001')), '生产来源收货额度或精度无效')
        if basis == 'workshop_handoff' and 'receivableQuantity' in source:
            _require(Decimal(source['receivableQuantity']) == qualified, '车间来源收货额度须与真实合格交接量一致')
        return qualified, limit if basis == 'assembly_issued' else None
    except (InvalidOperation, ValueError, TypeError, KeyError):
        raise DomainError('生产来源收货额度无效', code='INVALID_PRODUCTION_SOURCE') from None
