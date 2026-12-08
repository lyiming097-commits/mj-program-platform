"""Atomic, append-only, DEBUG-only Product Archive demonstration dataset."""
from collections import defaultdict
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction

from ...application.errors import DomainError
from ...companies.models import WarehouseCompany
from ...inventory.locking import lock_command
from ...inventory.models import InitialStockImport, InventoryBalance
from ...master_data.models import Material
from ...operations.models import InboundOrder, OutboundOrder, TransferOrder, InventoryCount
from .catalog import MARKER, NOTE, WAREHOUSES, catalog_rows, catalog_signature, conflicts, create_master
from .inventory import seed_inventory
from .receiving import seed_receiving
from .shipping import seed_shipping, seed_operations


def dataset_status(company):
    balances = list(InventoryBalance.objects.filter(warehouse__company=company,
        warehouse__code__in=[code for code, _ in WAREHOUSES]).select_related('lot', 'material'))
    by_unit = defaultdict(lambda: Decimal('0'))
    for balance in balances:
        by_unit[balance.material.unit] += balance.on_hand_quantity
    return {
        'companyId': str(company.pk), 'companyCode': company.code, 'companyName': company.name,
        'balances': len(balances), 'inventoryByUnit': {key: str(value) for key, value in by_unit.items()},
        'inventoryAmount': str(sum((balance.on_hand_quantity * balance.lot.unit_cost for balance in balances), Decimal('0'))),
        **{name: model.objects.filter(company=company, note=NOTE).count() for name, model in (
            ('inbound', InboundOrder), ('outbound', OutboundOrder), ('transfers', TransferOrder), ('counts', InventoryCount),
        )},
    }


def initialize_product_demo(*, products, company_codes, day, actor, apply=False):
    if not settings.DEBUG:
        raise DomainError('模拟展示数据只允许本地 DEBUG 环境', code='LOCAL_ONLY')
    if not actor.user_id.strip():
        raise DomainError('模拟操作人不能为空', code='INVALID_ACTOR')
    rows = catalog_rows(products)
    if not company_codes or len(company_codes) != len(set(company_codes)) or any(code in ('', 'all') for code in company_codes):
        raise DomainError('必须明确指定不重复的已有公司编码', code='COMPANY_REQUIRED')
    try:
        return _initialize(rows, company_codes, day, actor, apply)
    except IntegrityError as exc:
        raise DomainError('演示标识与并发修改发生冲突，整批已回滚；请重新预览', code='DEMO_CONFLICT') from exc


@transaction.atomic
def _initialize(rows, company_codes, day, actor, apply):
    if apply:
        lock_command('local_product_demo', MARKER)
    query = WarehouseCompany.objects.filter(code__in=company_codes).order_by('pk')
    companies = list(query.select_for_update() if apply else query)
    if len(companies) != len(company_codes):
        raise DomainError('指定公司不存在，不自动新建或按名称匹配', code='INVALID_COMPANY')
    if apply:
        list(Material.objects.select_for_update().filter(code__in=[row['kingdeeCode'] for row in rows]).order_by('pk'))
    filename = MARKER + ':' + catalog_signature(rows)
    pending, existing, issues = [], [], []
    for company in companies:
        jobs = InitialStockImport.objects.filter(company=company, file_name__startswith=MARKER)
        if jobs.exists():
            if jobs.exclude(file_name=filename).exists() or jobs.exclude(status='已导入').exists() or jobs.count() != len(rows):
                issues.append(f'{company.name} 已有不同快照或不完整的展示数据；保留原记录，不重新记账')
            existing.append(company)
        else:
            pending.append(company)
    issues.extend(conflicts(rows, pending))
    report = {
        'dataset': MARKER, 'preview': not apply, 'businessDate': day.isoformat(),
        'catalogSignature': catalog_signature(rows), 'productCount': len(rows),
        'products': [{'productArchiveId': row['id'], 'code': row['kingdeeCode'], 'name': row['name'], 'unit': row['unit']} for row in rows],
        'toCreateCompanies': [company.code for company in pending],
        'alreadyInitialized': [company.code for company in existing], 'conflicts': issues,
        'warning': '仅产品身份来自档案；数量、库存成本、往来方、审批及来源单据均为模拟展示。已有业务不覆盖。',
    }
    if not apply:
        return report
    if issues:
        raise DomainError('；'.join(issues), code='DEMO_CONFLICT')
    for company in pending:
        materials, warehouses, locations = create_master(rows, company)
        stocks = seed_inventory(materials, company, warehouses, locations, day, actor)
        # All rows in both companies commit together; the import marker is the completion checkpoint.
        InitialStockImport.objects.filter(company=company, file_name=MARKER).update(file_name=filename)
        seed_receiving(materials, company, warehouses[0], locations[0], day, actor)
        seed_shipping(materials, company, warehouses[0], stocks, day, actor)
        seed_operations(company, warehouses, locations, stocks, day, actor)
    return {**report, 'created': bool(pending), 'companies': [dataset_status(company) for company in companies]}
