"""One physical-inventory availability definition for readers and all writers."""
from decimal import Decimal
from django.db.models import Case, DecimalField, F, Q, Value, When

ZERO = Decimal('0')


def usable(balance):
    return (balance.status in ('正常', '低于安全线') and balance.warehouse.status == '在用'
        and balance.warehouse.company.status == '启用' and balance.material.status == '启用'
        and balance.location.status in ('在用', '预警'))


def available_quantity(balance):
    return max(ZERO, balance.on_hand_quantity - balance.locked_quantity - balance.business_reserved_quantity) if usable(balance) else ZERO


def available_expression():
    return Case(When(Q(status__in=('正常', '低于安全线'), warehouse__status='在用',
        warehouse__company__status='启用', material__status='启用', location__status__in=('在用', '预警')),
        then=F('on_hand_quantity') - F('locked_quantity') - F('business_reserved_quantity')),
        default=Value(ZERO), output_field=DecimalField(max_digits=20, decimal_places=6))
