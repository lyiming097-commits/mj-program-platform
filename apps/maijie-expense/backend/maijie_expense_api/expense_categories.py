"""Expense types from the approved catalog, with legacy record compatibility."""
import json
import re
from pathlib import Path

CATALOG = json.loads(Path(__file__).with_name('expense_category_catalog.json').read_text())
CATALOG_VERSION = CATALOG['version']
CATEGORY_GROUPS = [group['name'] for group in CATALOG['groups']]
CATEGORY_DEFINITIONS = [dict(item, id='expense-' + item['code'].lower(), group=group['name'],
    enabled=True, description='', catalogVersion=CATALOG_VERSION)
    for group in CATALOG['groups'] for item in group['items']]
MILEAGE_CATEGORIES = {'自驾油费补贴', '里程补贴'}
NON_DEDUCTIBLE_CATEGORIES = {'餐费', '业务招待费', '福利费', '娱乐费',
    '集成项目-其他费用-餐费', '集成项目-其他费用-商务招待费'}
FARE_FORMULA_EXCLUSIONS = NON_DEDUCTIBLE_CATEGORIES | MILEAGE_CATEGORIES | {'退票/改签'}


def effective_categories(configured):
    """Project old settings once; a saved v1 catalog remains fully configurable.

    Reads do not mutate stored settings or historical expense items. Legacy-only
    types remain valid for old records/clients, but are hidden from new choices.
    An explicitly empty or already upgraded configuration is never repopulated.
    """
    if not isinstance(configured, list):
        return [dict(row) for row in CATEGORY_DEFINITIONS]
    if not configured or any(row.get('catalogVersion') == CATALOG_VERSION for row in configured if isinstance(row, dict)):
        return configured
    old = {row.get('name'): row for row in configured if isinstance(row, dict)}
    result = []
    names = {row['name'] for row in CATEGORY_DEFINITIONS}
    for definition in CATEGORY_DEFINITIONS:
        previous = old.get(definition['name'])
        if previous is None:
            previous = next((old[name] for name, target in CATALOG['aliases'].items() if target == definition['name'] and name in old), {})
        overrides = {key: previous[key] for key in ('enabled', 'requiresInvoice', 'description', 'documentType') if key in previous}
        result.append({**definition, **overrides})
    result.extend({**row, 'legacyOnly': True, 'catalogVersion': CATALOG_VERSION, 'group': '历史类型'}
                  for row in configured if isinstance(row, dict) and row.get('name') not in names)
    return result


def historical_category_definitions():
    # These original defaults describe old records; they are not new choices.
    from .defaults import EXPENSE_CATEGORIES, category_document_type
    return [{'name': name, 'code': code, 'requiresInvoice': invoice, 'enabled': True,
             'documentType': category_document_type({'name': name, 'code': code}), 'legacyOnly': True}
            for name, code, _description, invoice in EXPENSE_CATEGORIES]


def recognized_category(fields, categories):
    allowed = {row['name'] for row in categories if row.get('enabled') is not False and not row.get('legacyOnly')}
    name = fields.get('category', '')
    if name in allowed:
        return name
    target = CATALOG['aliases'].get(name, '')
    if name == '交通费':
        text = str(fields.get('itemSummary', '')) + ' ' + str(fields.get('invoiceType', ''))
        target = '地铁/公交' if re.search('地铁|公交|公共交通', text) else '打车' if re.search('出租车|网约车|打车|行程', text) else ''
    return target if target in allowed else ''
