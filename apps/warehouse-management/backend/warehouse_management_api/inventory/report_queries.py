"""Read-only inventory reports. Display options never change the stock facts."""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Q, Sum, Min, Count
from django.utils import timezone
from rest_framework import serializers

from ..application.contracts import parse_date, parse_quantity
from ..application.inventory_costs import inventory_value
from ..application.errors import DomainError
from ..companies.scope import scope_queryset
from ..platform_api.serializers import StrictSerializer
from .models import InventoryBalance, InventoryLedgerEntry
from .availability import available_quantity


class ReportQuery(StrictSerializer):
    categoryId = serializers.CharField(required=False, allow_blank=True)
    includeDescendants = serializers.BooleanField(required=False)
    uncategorized = serializers.BooleanField(required=False)
    companyId = serializers.CharField(required=False, allow_blank=True)
    page = serializers.IntegerField(required=False, min_value=1)
    pageSize = serializers.IntegerField(required=False, min_value=1, max_value=200)
    dateStart = serializers.CharField(required=False, allow_blank=True)
    dateEnd = serializers.CharField(required=False, allow_blank=True)
    fiscalYear = serializers.IntegerField(required=False, min_value=1)
    fiscalPeriod = serializers.IntegerField(required=False, min_value=1)
    fiscalYearEnd = serializers.IntegerField(required=False, min_value=1)
    fiscalPeriodEnd = serializers.IntegerField(required=False, min_value=1)
    materialId = serializers.CharField(required=False, allow_blank=True)
    warehouseId = serializers.CharField(required=False, allow_blank=True)
    locationId = serializers.CharField(required=False, allow_blank=True)
    lotId = serializers.CharField(required=False, allow_blank=True)
    materialCodeStart = serializers.CharField(required=False, allow_blank=True)
    materialCodeEnd = serializers.CharField(required=False, allow_blank=True)
    materialName = serializers.CharField(required=False, allow_blank=True)
    specification = serializers.CharField(required=False, allow_blank=True)
    unit = serializers.CharField(required=False, allow_blank=True)
    keyword = serializers.CharField(required=False, allow_blank=True)
    status = serializers.CharField(required=False, allow_blank=True)
    category = serializers.CharField(required=False, allow_blank=True)
    minAvailable = serializers.CharField(required=False, allow_blank=True)
    maxAvailable = serializers.CharField(required=False, allow_blank=True)
    lastMovementDays = serializers.CharField(required=False, allow_blank=True)
    batch = serializers.CharField(required=False, allow_blank=True)
    planningTrackingNo = serializers.CharField(required=False, allow_blank=True)
    auxiliaryAttribute = serializers.CharField(required=False, allow_blank=True)
    warehouseCodeStart = serializers.CharField(required=False, allow_blank=True)
    warehouseCodeEnd = serializers.CharField(required=False, allow_blank=True)
    locationCodeStart = serializers.CharField(required=False, allow_blank=True)
    locationCodeEnd = serializers.CharField(required=False, allow_blank=True)
    batchStart = serializers.CharField(required=False, allow_blank=True)
    batchEnd = serializers.CharField(required=False, allow_blank=True)
    planningTrackingNoStart = serializers.CharField(required=False, allow_blank=True)
    planningTrackingNoEnd = serializers.CharField(required=False, allow_blank=True)
    includeInactive = serializers.BooleanField(required=False, default=True)
    includeTransfers = serializers.BooleanField(required=False, default=True)
    hideZero = serializers.BooleanField(required=False, default=False)
    showNoMovement = serializers.BooleanField(required=False, default=True)
    sort = serializers.ChoiceField(required=False, choices=('code', '-code', 'date', '-date'))


def _period(filters):
    if bool(filters.get('fiscalYear')) != bool(filters.get('fiscalPeriod')) or bool(filters.get('fiscalYearEnd')) != bool(filters.get('fiscalPeriodEnd')):
        raise DomainError('会计年度和期间必须成对提供', code='INVALID_PERIOD')
    if filters.get('fiscalYearEnd') and not filters.get('fiscalYear'):
        raise DomainError('请提供起始会计期间', code='INVALID_PERIOD')
    if filters.get('fiscalYear'):
        if filters.get('dateStart') or filters.get('dateEnd'):
            raise DomainError('日期范围和会计期间只能选择一种', code='INVALID_PERIOD')
        year, period = filters['fiscalYear'], filters['fiscalPeriod']
        end_year, end_period = filters.get('fiscalYearEnd', year), filters.get('fiscalPeriodEnd', period)
        if (end_year, end_period) < (year, period):
            raise DomainError('截止期间不得早于开始期间', code='INVALID_PERIOD')
        before = Q(fiscal_year__lt=year) | Q(fiscal_year=year, fiscal_period__lt=period)
        through = Q(fiscal_year__lt=end_year) | Q(fiscal_year=end_year, fiscal_period__lte=end_period)
        valid = Q(fiscal_year__isnull=False, fiscal_period__isnull=False)
        ytd = Q(fiscal_year=end_year) & through
        return before & valid, through & ~before & valid, through & valid, ytd, 'fiscal'
    start = timezone.make_aware(datetime.combine(parse_date(filters['dateStart']), time.min)) if filters.get('dateStart') else None
    try:
        end = timezone.make_aware(datetime.combine(parse_date(filters['dateEnd']) + timedelta(days=1), time.min)) if filters.get('dateEnd') else None
    except OverflowError:
        raise DomainError('截止日期超出支持范围', code='INVALID_DATE') from None
    if start and end and start >= end:
        raise DomainError('截止日期不得早于开始日期', code='INVALID_DATE')
    before = Q(occurred_at__lt=start) if start else Q(pk__isnull=True)
    through = Q(occurred_at__lt=end) if end else Q()
    cutoff = end - timedelta(microseconds=1) if end else timezone.now()
    year_start = timezone.make_aware(datetime(timezone.localtime(cutoff).year, 1, 1))
    return before, through & ~before, through, through & Q(occurred_at__gte=year_start), 'date'


DIMENSIONS = ('warehouse__company_id', 'material_id', 'warehouse__company__code', 'warehouse__company__name',
              'material__code', 'material__name', 'material__specification', 'material__unit')
POSITIONS = ('warehouse_id', 'warehouse__code', 'warehouse__name', 'location_id', 'location__code', 'lot_id', 'lot__batch_no')


def _quantity(value):
    return format(value or Decimal(0), '.6f')


def _identity(row):
    result = dict(zip(('companyId', 'materialId', 'companyCode', 'companyName', 'materialCode', 'materialName', 'specification', 'unit'), (row.get(key) for key in DIMENSIONS)))
    for key in ('companyId', 'materialId'):
        result[key] = str(result[key])
    if 'warehouse_id' in row:
        result.update(dict(zip(('warehouseId', 'warehouseCode', 'warehouseName', 'locationId', 'locationCode', 'lotId', 'batchNo'), (row.get(key) for key in POSITIONS))))
        for key in ('warehouseId', 'locationId', 'lotId'):
            result[key] = str(result[key])
    return result


def _base(filters):
    rows = scope_queryset(InventoryLedgerEntry.objects.all(), filters.get('companyId')).exclude(quantity_delta=0)
    from ..master_data.categories.tree import filter_categories
    rows = filter_categories(rows, filters, material_path='material')
    if filters.get('includeInactive') is False:
        rows=rows.filter(material__status='启用')
    for key, field in (('materialId', 'material_id'), ('warehouseId', 'warehouse_id'), ('locationId', 'location_id'), ('lotId', 'lot_id')):
        value = filters.get(key)
        if value not in (None, '', 'all'):
            if not str(value).isascii() or not str(value).isdigit() or len(str(value)) > 19 or not 0 < int(value) <= 9223372036854775807:
                raise DomainError('报表查询 ID 无效', code='INVALID_FILTER')
            rows = rows.filter(**{field: value})
    for key, field in (('materialCodeStart', 'material__code__gte'), ('materialCodeEnd', 'material__code__lte'), ('batch', 'lot__batch_no__icontains'), ('planningTrackingNo', 'planning_tracking_no__icontains')):
        if filters.get(key):
            rows = rows.filter(**{field: filters[key]})
    for key, field in (
        ('materialName', 'material__name'),
        ('specification', 'material__specification'),
        ('unit', 'material__unit'),
    ):
        if filters.get(key):
            rows = rows.filter(**{field + '__icontains': filters[key]})
    if filters.get('materialCodeStart') and filters.get('materialCodeEnd') and filters['materialCodeStart'] > filters['materialCodeEnd']:
        raise DomainError('物料代码结束值不得早于开始值', code='INVALID_FILTER')
    for key,path,label in [('warehouseCode','warehouse__code','仓库代码'),('locationCode','location__code','库位代码'),('batch','lot__batch_no','批次'),('planningTrackingNo','planning_tracking_no','计划跟踪号')]:
        lower,upper=filters.get(key+'Start'),filters.get(key+'End')
        if lower and upper and lower>upper:raise DomainError(label+'结束值不得早于开始值',code='INVALID_FILTER')
        if lower:rows=rows.filter(**{path+'__gte':lower})
        if upper:rows=rows.filter(**{path+'__lte':upper})
    if filters.get('keyword'):
        rows = rows.filter(Q(material__code__icontains=filters['keyword']) | Q(material__name__icontains=filters['keyword']) | Q(material__specification__icontains=filters['keyword']))
    if filters.get('category') not in (None, '', 'all'):
        rows = rows.filter(Q(material__category_node__name=filters['category']) | Q(material__category_node__isnull=True, material__category=filters['category']))
    if filters.get('auxiliaryAttribute'):
        rows=rows.filter(Q(inbound_order_line__auxiliary_attribute__icontains=filters['auxiliaryAttribute']) |
                         Q(outbound_order_line__auxiliary_attribute__icontains=filters['auxiliaryAttribute']) |
                         Q(transfer_order_line__auxiliary_attribute__icontains=filters['auxiliaryAttribute']))
    return rows


def _facts(rows, fields, periods):
    before, current, through, ytd, _ = periods
    return rows.filter(through).order_by().values(*fields).annotate(
        opening=Sum('quantity_delta', filter=before),
        inbound=Sum('quantity_delta', filter=current & Q(quantity_delta__gt=0)),
        outbound=Sum('quantity_delta', filter=current & Q(quantity_delta__lt=0)),
        closing=Sum('quantity_delta'),
        ytd_in=Sum('quantity_delta', filter=ytd & Q(quantity_delta__gt=0)),
        ytd_out=Sum('quantity_delta', filter=ytd & Q(quantity_delta__lt=0)),
        saved_cost=Min('unit_cost'), cost_count=Count('unit_cost',distinct=True),
    )


def _summary(row):
    return {**_identity(row), 'openingQuantity': _quantity(row['opening']), 'inboundQuantity': _quantity(row['inbound']),
            'outboundQuantity': _quantity(-row['outbound'] if row['outbound'] else 0), 'closingQuantity': _quantity(row['closing']),
            'yearInboundQuantity': _quantity(row['ytd_in']), 'yearOutboundQuantity': _quantity(-row['ytd_out'] if row['ytd_out'] else 0)}


def _current_snapshots(filters, facts):
    """Load current balances for all report positions in one query.

    The report period is based on posted ledger facts while current quantities
    come from the live balance projection. Keeping the two sources separate is
    deliberate: a historical period must not rewrite the current balance.
    """
    keys = {
        (row['material_id'], row['warehouse_id'], row['location_id'], row['lot_id'])
        for row in facts
    }
    if not keys:
        return {}

    balances = InventoryBalance.objects.select_related('lot').all()
    from .status import with_display_status
    balances = with_display_status(balances)
    from ..companies.scope import scope_queryset
    balances = scope_queryset(balances, filters.get('companyId'))
    balances = balances.filter(
        material_id__in={key[0] for key in keys},
        warehouse_id__in={key[1] for key in keys},
        location_id__in={key[2] for key in keys},
        lot_id__in={key[3] for key in keys},
    )
    result = {}
    for balance in balances:
        key = (balance.material_id, balance.warehouse_id, balance.location_id, balance.lot_id)
        if key not in keys:
            continue
        result[key] = balance
    return result


def _current_values(balance):
    if balance is None:
        return {
            'balanceId': None,
            'currentOnHandQuantity': _quantity(0),
            'currentLockedQuantity': _quantity(0),
            'currentAvailableQuantity': _quantity(0),
            'currentInventoryValue': '0.000000',
            'currentUnitCost': None,
            'currentStatus': '无当前余额',
            'currentLastMovementAt': None,
        }
    value = inventory_value(balance.on_hand_quantity, balance.lot.unit_cost)
    return {
        'balanceId': str(balance.pk),
        'currentOnHandQuantity': _quantity(balance.on_hand_quantity),
        'currentLockedQuantity': _quantity(balance.locked_quantity),
        'currentAvailableQuantity': _quantity(available_quantity(balance)),
        'currentInventoryValue': format(value, '.6f'),
        'currentUnitCost': format(balance.lot.unit_cost, '.6f'),
        'currentStatus': balance.display_status,
        'currentLastMovementAt': balance.last_movement_at.isoformat() if balance.last_movement_at else None,
    }


def _available_bounds(filters):
    minimum = parse_quantity(filters['minAvailable']) if filters.get('minAvailable') not in (None, '') else None
    maximum = parse_quantity(filters['maxAvailable']) if filters.get('maxAvailable') not in (None, '') else None
    if minimum is not None and maximum is not None and minimum > maximum:
        raise DomainError('最大可用数量不得小于最小可用数量', code='INVALID_FILTER')
    return minimum, maximum


def _matches_current(balance, filters, bounds):
    status = filters.get('status')
    if status not in (None, '', 'all') and (balance is None or balance.display_status != status):
        return False
    available = available_quantity(balance) if balance else Decimal(0)
    minimum, maximum = bounds
    if minimum is not None and available < minimum:
        return False
    if maximum is not None and available > maximum:
        return False
    days = filters.get('lastMovementDays')
    if days not in (None, '', 'all'):
        try:
            days = int(days)
        except (TypeError, ValueError):
            raise DomainError('最近变动天数无效', code='INVALID_FILTER') from None
        if days < 0:
            raise DomainError('最近变动天数无效', code='INVALID_FILTER')
        if balance is None or balance.last_movement_at is None or balance.last_movement_at < timezone.now() - timedelta(days=days):
            return False
    return True


def _visible(row, filters):
    return not (filters.get('hideZero') and not row['closing']) and not (filters.get('showNoMovement') is False and not row['inbound'] and not row['outbound'])


def _sort_facts(facts, snapshots, sort):
    """Sort complete inventory-position rows while keeping empty dates last."""
    if sort in ('date', '-date'):
        dated, undated = [], []
        for row in facts:
            key = (row['material_id'], row['warehouse_id'], row['location_id'], row['lot_id'])
            if snapshots.get(key) and snapshots[key].last_movement_at:
                dated.append(row)
            else:
                undated.append(row)
        dated.sort(
            key=lambda row: snapshots[(row['material_id'], row['warehouse_id'], row['location_id'], row['lot_id'])].last_movement_at,
            reverse=sort == '-date',
        )
        return dated + undated

    reverse = sort == '-code'
    return sorted(
        facts,
        key=lambda row: (
            str(row['material__code'] or '').casefold(),
            str(row['warehouse__company__code'] or '').casefold(),
            str(row['warehouse__code'] or '').casefold(),
            str(row['location__code'] or '').casefold(),
            str(row['lot__batch_no'] or '').casefold(),
        ),
        reverse=reverse,
    )


def inventory_report(filters, *, ledger=False):
    bounds = _available_bounds(filters)
    rows, periods = _base(filters), _period(filters)
    from ..master_data.categories.tree import catalog, metadata as category_metadata
    from ..master_data.models import Material
    categories = catalog()
    materials = {str(row.pk): row for row in Material.objects.filter(pk__in=rows.values('material_id')).only('pk', 'category_node_id', 'category')}
    def classification(result):
        material = materials[result['materialId']]
        node = categories.get(material.category_node_id)
        return {**result, **category_metadata(node, categories), 'category': node.name if node else material.category}
    summary = [classification(_summary(row)) for row in _facts(rows, DIMENSIONS, periods) if _visible(row, filters)]
    summary.sort(key=lambda row: (row['materialCode'], row['companyCode'], row['materialId']), reverse=filters.get('sort') == '-code')
    metadata = {'byMaterial': summary, 'basis': 'posted-ledger', 'periodMode': periods[4],
                'missingFiscalPeriodCount': rows.filter(fiscal_year__isnull=True).count() if periods[4] == 'fiscal' else 0,
                'limitations': ['辅助数量、VMI、MTO及未记账仓库没有完整流水依据，当前报表按基本单位和已记账仓库展示。',
                                '隐藏调拨明细只影响明细显示，期间收发合计及结存仍包含全部真实流水。',
                                '辅助属性仅筛选带有该来源明细快照的流水；无快照的期初、调整及耗用不纳入该条件下的收发结存。']}
    if not ledger:
        return {'items': [{**row, 'id': f"{row['companyId']}:{row['materialId']}"} for row in summary], 'summary': metadata}

    facts = list(_facts(rows, DIMENSIONS + POSITIONS, periods))
    facts = [row for row in facts if _visible(row, filters)]
    snapshots = _current_snapshots(filters, facts)
    facts = [row for row in facts if _matches_current(snapshots.get((row['material_id'], row['warehouse_id'], row['location_id'], row['lot_id'])), filters, bounds)]
    facts = _sort_facts(facts, snapshots, filters.get('sort', 'code'))
    result = []
    for row in facts:
        key = (row['material_id'], row['warehouse_id'], row['location_id'], row['lot_id'])
        identity = {**classification(_identity(row)), 'unitCost': format(row['saved_cost'], '.6f') if row['cost_count'] == 1 else None}
        total = _summary(row)
        result.append({
            **identity,
            **total,
            **_current_values(snapshots.get(key)),
            'id': ':'.join(map(str, key)),
            'rowType': 'summary',
            'fiscalYear': filters.get('fiscalYear'),
            'fiscalPeriod': filters.get('fiscalPeriod'),
        })
    return {'items': result, 'summary': metadata}
