"""Keep unissued assembly orders reachable without inventing execution tasks."""
from decimal import Decimal
from django.db.models import Prefetch

from ..access.permissions import visible_tasks
from ..assembly.models import AssemblySheet, AssemblySheetLine
from ..assembly.queries import eligible_products
from ..assembly.requirements import target_requirement
from ..assembly.services import totals


def candidate(product, target=None):
    if target:
        amounts = totals(target)
    else:
        required = str(target_requirement(product)['requiredQuantity'])
        amounts = {'requiredQuantity': required, 'available': required}
    required, available = Decimal(amounts['requiredQuantity']), Decimal(amounts['available'])
    due = product.required_date or product.task.confirmed_delivery_date or product.task.required_delivery_date
    split_key = target.split_key if target else ''
    return {'id': f'{product.pk}:{split_key}', 'taskProductId': str(product.pk), 'splitKey': split_key,
        'name': target.name if target else product.item_name,
        'itemCode': target.item_code if target else product.item_code,
        'model': target.model if target else product.model, 'unit': target.unit if target else product.unit,
        'requiredQuantity': str(required), 'availableQuantity': str(available),
        'requiredDate': due.isoformat() if due else None,
        'statusLabel': '当前无需装配' if required <= 0 else '待下发' if available > 0 else '无待下发数量'}


def pending_sources(ctx, ledger_id, existing_ids):
    sources = {}
    products = eligible_products(ctx, ledger_id=ledger_id).exclude(task_id__in=existing_ids)
    products = products.select_related('task__ledger').prefetch_related('assembly_targets', 'task__sources__document')
    for product in products:
        children = list(product.assembly_targets.all())
        for target in children or [None]:
            item = candidate(product, target)
            if Decimal(item['requiredQuantity']) > 0:
                row = sources.setdefault(product.task_id, {'task': product.task, 'products': {}})
                row['products'][item['id']] = item
    # Drafts remain accessible even if a later supply-path change removes their
    # current compilation candidates. Saving/dispatch still use the existing guards.
    sheets = AssemblySheet.objects.filter(task__in=visible_tasks(ctx))
    if ledger_id:
        sheets = sheets.filter(ledger_id=ledger_id)
    lines = AssemblySheetLine.objects.select_related('target__task_product__task')
    for sheet in sheets.exclude(task_id__in=existing_ids).select_related('task__ledger').prefetch_related(
            'task__sources__document', Prefetch('lines', queryset=lines)):
        row = sources.setdefault(sheet.task_id, {'task': sheet.task, 'products': {}})
        for line in sheet.lines.all():
            target = line.target
            key = f'{target.task_product_id}:{target.split_key}'
            if key not in row['products']:
                row['products'][key] = candidate(target.task_product, target)
    for row in sources.values():
        row['products'] = list(row['products'].values())
    return list(sources.values())
