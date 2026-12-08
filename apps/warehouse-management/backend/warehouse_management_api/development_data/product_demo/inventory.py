"""Initialize only reserved demonstration lots via the real posting service."""
from datetime import timedelta

from ...application.errors import DomainError
from ...application.initial_stock_import import preview_initial_stock, confirm_initial_stock
from ...inventory.models import InitialStockImportRow
from .catalog import MARKER, operation_key


def simulated_cost(index):
    # Deliberately NOT a Product Archive selling/BOM price or a real inventory cost.
    return str(120 + index * 35) + '.0000'


def seed_inventory(materials, company, warehouses, locations, day, actor):
    stocks = []
    for index, material in enumerate(materials):
        cutoff = day - timedelta(days=(7, 45, 110, 210)[index % 4])
        job = preview_initial_stock({
            'companyId': str(company.pk), 'warehouseId': str(warehouses[0].pk),
            'balanceAsOfDate': cutoff.isoformat(), 'fiscalYear': cutoff.year, 'fiscalPeriod': cutoff.month,
            'fileName': MARKER, 'rows': [{
                'code': material.code, 'name': material.name, 'unit': material.unit,
                'locationCode': locations[0][index % 3].code,
                'batchNo': f'DEMO-PA-{company.code}-{index + 1:02}',
                'onHandQuantity': str(25 + index * 3), 'lockedQuantity': '2' if index % 4 == 3 else '0',
                'unitCost': simulated_cost(index),
            }],
        }, actor=actor)
        if job.error_rows:
            messages = list(InitialStockImportRow.objects.filter(import_job=job, row_status='错误').values_list('error_message', flat=True))
            raise DomainError('演示期初预览失败：' + '；'.join(messages), code='DEMO_CONFLICT')
        confirm_initial_stock(job.pk, actor=actor, key=operation_key(f'{company.pk}:initial:{index}'))
        stocks.append(InitialStockImportRow.objects.get(import_job=job).applied_balance)
    return stocks
