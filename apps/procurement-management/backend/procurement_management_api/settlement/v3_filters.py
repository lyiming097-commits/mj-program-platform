"""Strict header filters shared by paged reads and exports."""
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from django.db import models
from ..shared.errors import require

NUMBERS = {'amount', 'netTotal', 'available', 'reserved', 'paid', 'businessBalance', 'refund', 'missingInvoice',
           'baseAmount', 'taxAmount', 'totalAmount', 'allocationTotal', 'remainingAmount'}
DATES = {'documentDate', 'expectedPaymentDate', 'occurredDate', 'invoiceDate', 'paidDate', 'registeredDate'}
ENUMS = {'status', 'documentType', 'kind', 'fundingMethod', 'currency', 'sourceType', 'costStatus', 'originalComplete'}


def parse(params):
    value = params.get('headerFilters') or '{}'
    require(isinstance(value, str) and len(value) <= 16000, '表头筛选格式无效')
    try:
        value = json.loads(value)
    except (ValueError, TypeError):
        require(False, '表头筛选格式无效')
    require(isinstance(value, dict) and len(value) <= 30, '表头筛选格式无效')
    return {key: item for key, item in value.items() if item not in (None, '', [], {})}


def terms(params, mapping):
    result = []
    for key, value in parse(params).items():
        require(key in mapping, '表头筛选字段不适用于当前列表')
        field = mapping[key]
        if key in NUMBERS or key in DATES:
            bounds = ('min', 'max') if key in NUMBERS else ('from', 'to')
            require(isinstance(value, dict) and not set(value) - set(bounds), '筛选区间格式无效')
            for name, comparison in zip(bounds, ('gte', 'lte')):
                raw = value.get(name)
                if raw in (None, ''):
                    continue
                try:
                    number = Decimal(str(raw)) if key in NUMBERS else date.fromisoformat(raw)
                    require(key not in NUMBERS or number.is_finite(), '筛选数值无效')
                except (ValueError, TypeError, InvalidOperation):
                    require(False, '筛选数值或日期无效')
                result.append((field, comparison, number))
        elif key in ENUMS:
            values = value if isinstance(value, list) else [value]
            require(len(values) <= 100 and all(isinstance(x, (str, bool)) for x in values), '筛选选项无效')
            if key == 'originalComplete':
                require(all(x in (True, False, 'true', 'false') for x in values), '原件筛选值无效')
                values = [x is True or x == 'true' for x in values]
            result.append((field, 'in', values))
        else:
            require(isinstance(value, str) and len(value) <= 255, '筛选文字无效')
            result.append((field, 'icontains', value))
    return result


def apply(query, params, mapping):
    for field, comparison, value in terms(params, mapping):
        if field in {x.name for x in query.model._meta.fields} and isinstance(query.model._meta.get_field(field), models.DateTimeField) and comparison in ('gte', 'lte'):
            field += '__date'
        query = query.filter(**{field + '__' + comparison: value})
    return query


def source_sql(params):
    mapping = {'number':'number', 'ledgerName':'ledger_name', 'origin':'origin', 'supplierName':'party', 'issuerName':'issuer',
        'buyerUserId':'owner', 'netTotal':'amount', 'amount':'amount', 'reserved':'reserved', 'businessBalance':'_business',
        'available':'available', 'paid':'paid', 'refund':'refund', 'missingInvoice':'_missing', 'terms':'terms', 'sourceType':'kind', 'status':'status', 'invoiceStatus':"CASE WHEN _missing>0 THEN '待补原件' ELSE '原件完整' END"}
    conditions, args = [], []
    for field, comparison, value in terms(params, mapping):
        if comparison == 'in':
            conditions.append(f'{field} = ANY(%s)'); args.append(value)
        elif comparison == 'icontains':
            conditions.append(f'POSITION(LOWER(%s) IN LOWER({field})) > 0'); args.append(value)
        else:
            conditions.append(f'{field} {">=" if comparison == "gte" else "<="} %s'); args.append(value)
    return (' AND ' + ' AND '.join(conditions) if conditions else ''), args
