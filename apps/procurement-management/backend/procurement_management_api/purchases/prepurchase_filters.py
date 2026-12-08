"""Column filters shared by paginated document lists and their full exports."""
import json
from functools import reduce
from operator import or_

from django.db.models import Exists, OuterRef, Q
from django.db.models.fields.json import KeyTextTransform
from rest_framework import serializers

from ..shared.errors import require


PENDING_TEXT = {
    'ledgerName': ['ledger__name'], 'orderNumber': ['task__number'],
    'productName': ['task_product__item_name'],
    'material': ['item_snapshot__item_code', 'item_snapshot__item_name'],
    'model': ['item_snapshot__model'], 'unit': ['item_snapshot__unit'],
}
MADE_TEXT = {
    'number': ['number'], 'ledgerName': ['ledger__name'],
    'supplierName': ['supplier_profile__supplier__name'], 'contractNumber': ['contract_number'],
}
PENDING_NUMBERS = {
    'registeredQuantity': 'registered_quantity', 'orderedQuantity': 'ordered_quantity',
    'remainingQuantity': 'remaining_quantity',
}
MADE_NUMBERS = {'totalQuantity': 'total_quantity', 'totalAmount': 'total_amount'}
STATUSES = {'draft', 'pending', 'returned', 'approved', 'ordered', 'merged', 'cancelled'}


def parse(params, *, made=False):
    raw = params.get('filters') or '{}'
    require(isinstance(raw, str) and len(raw) <= 8192, '表头筛选条件过长')
    try:
        filters = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        require(False, '表头筛选格式无效')
    text = MADE_TEXT if made else PENDING_TEXT
    numbers = MADE_NUMBERS if made else PENDING_NUMBERS
    allowed = {'ledgerId'} | (set() if made else {'unitExact'}) | set(text) | set(numbers) | ({'status'} if made else {'requiredDate', 'handlerUserId', 'purchaserUserId', 'supplier'})
    require(isinstance(filters, dict) and not (set(filters) - allowed), '包含不支持的表头筛选列')
    result = {}
    for key, value in filters.items():
        if value is None or value == '':
            continue
        if key in numbers or key == 'requiredDate':
            keys = ('min', 'max') if key in numbers else ('from', 'to')
            require(isinstance(value, dict) and not (set(value) - set(keys)), '筛选范围格式无效')
            field = serializers.DecimalField(max_digits=24, decimal_places=6) if key in numbers else serializers.DateField()
            bounds = {bound: field.run_validation(value[bound]) for bound in keys if value.get(bound) not in (None, '')}
            require(len(bounds) < 2 or bounds[keys[0]] <= bounds[keys[1]], '筛选范围起值不能大于止值')
            if bounds:
                result[key] = bounds
        else:
            require(isinstance(value, str) and len(value) <= 200, '筛选文字格式无效或超过 200 字符')
            if key == 'ledgerId':
                value = str(serializers.UUIDField().run_validation(value))
            if key == 'status':
                require(value in STATUSES, '采购状态无效')
            if value.strip():
                result[key] = value.strip()
    return result


def apply(rows, params, *, made=False):
    filters = parse(params, made=made)
    text = MADE_TEXT if made else PENDING_TEXT
    numbers = MADE_NUMBERS if made else PENDING_NUMBERS
    for key, value in filters.items():
        if key == 'unitExact':
            rows = rows.filter(item_snapshot__unit=value)
        elif key == 'ledgerId':
            rows = rows.filter(ledger_id=value)
        elif key in text:
            rows = rows.filter(reduce(or_, (Q(**{f'{field}__icontains': value}) for field in text[key])))
        elif key in numbers or key == 'requiredDate':
            field = numbers[key] if key in numbers else 'required_date'
            for bound, number in value.items():
                rows = rows.filter(**{f'{field}__{"gte" if bound in ("min", "from") else "lte"}': number})
        elif key == 'supplier':
            rows = filter_supply(rows, value)
        else:
            rows = rows.filter(**{{'handlerUserId': 'handler_user_id', 'purchaserUserId': 'purchaser_user_id'}.get(key, key): value})
    return rows


def filter_supply(rows, term):
    # Match the candidates displayed by supply_queries.resolve: snapshot code/unit,
    # enabled formal material/relationship and the shared cooperation policy.
    # EXISTS avoids multiplying registration quantities for multiple suppliers.
    from ..catalogs.models import SupplierLedgerProfile
    from ..settings.policy import supplier_eligible
    from ..settings.resolver import effective_data
    from ..supplier_relations.supply_models import SupplierSupply

    profiles = list(SupplierLedgerProfile.objects.filter(supplier__name__icontains=term).select_related('supplier'))
    settings = effective_data()
    eligible = [profile.supplier_id for profile in profiles if supplier_eligible(profile, settings)]
    rows = rows.alias(_filter_item_code=KeyTextTransform('item_code', 'item_snapshot'),
                      _filter_unit=KeyTextTransform('unit', 'item_snapshot'))
    supplies = SupplierSupply.objects.filter(enabled=True, kind=OuterRef('kind'), item__enabled=True,
        supplier_id__in=eligible, item_id=OuterRef('item_id'), item__unit=OuterRef('_filter_unit')).filter(Q(source_unit='') | Q(source_unit=OuterRef('_filter_unit')))
    from ..supplier_relations.company_scope import enabled as company_directory_enabled
    if company_directory_enabled():
        supplies = supplies.filter(supplier__company_subject_id=OuterRef('ledger__subject_id'),
                                   supplier__directory_disabled=False).exclude(supplier__company_subject_id='')
    return rows.filter(Exists(supplies), ledger__enabled=True)
