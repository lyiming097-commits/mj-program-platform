"""Local, batched auxiliary-expense business links. No warehouse calls."""
from collections import defaultdict
from decimal import Decimal
from uuid import UUID
from django.db.models import Q, Sum, F
from ..access.permissions import visible_tasks
from ..purchases.models import PurchaseAllocation, PurchaseOrder
from ..purchases.source_amounts import source_amounts
from ..shared.errors import require
from ..shared.money import money, text, precise
from ..shared.serializers import record
from ..tasks.models import TaskProduct
from ..tasks.mutation_guards import require_mutable
from .models import ExpenseBusinessLink, ExpenseBeneficiary, ExpenseCostLine
from .services import settlement_orders


def key(order_id, product_id):
    return f'{order_id}:{product_id}'


def allocations(ctx, ledger_id=None):
    query = PurchaseAllocation.objects.filter(order__in=settlement_orders(ctx).exclude(status__in=['merged', 'cancelled', 'void']),
        allocation_kind='task', task_product__isnull=False)
    if ledger_id and ledger_id != 'all':
        query = query.filter(ledger_id=ledger_id, task_product__ledger_id=ledger_id)
    if not ctx.can_use_finance:
        query = query.filter(task__in=visible_tasks(ctx))
    return query


@precise
def business_products(ctx, pairs):
    """Read all source allocations for the selected documents in one query.

    Saved line amounts are apportioned before selecting source products, so extra
    stock and unassigned portions never inflate their business value.
    """
    pairs = {(str(o), str(p)) for o, p in pairs}
    grouped = defaultdict(list)
    for allocation in PurchaseAllocation.objects.filter(order_id__in={o for o, _ in pairs}).select_related(
            'order', 'order_line', 'task_product__task').order_by('id'):
        grouped[str(allocation.order_id)].append(allocation)
    result = {}
    for order_id, rows in grouped.items():
        order = rows[0].order
        amounts = source_amounts(order, rows)
        for allocation in rows:
            product = allocation.task_product
            if allocation.allocation_kind != 'task' or not product or (order_id, str(product.pk)) not in pairs:
                continue
            entry = result.setdefault(key(order_id, product.pk), {
                'key': key(order_id, product.pk), 'purchaseOrderId': order_id, 'businessType': order.kind,
                'businessNumber': order.number, 'contractNumber': order.contract_number,
                'ledgerId': str(order.ledger_id), 'taskProductId': str(product.pk),
                'taskId': str(product.task_id), 'taskNumber': product.task.number,
                'itemName': product.item_name, 'itemCode': product.item_code, 'unit': product.unit,
                'specification': getattr(product, 'specification', ''), 'quantity': str(product.quantity),
                'goodsAmount': money(0), 'allocationIds': []})
            entry['goodsAmount'] += amounts[str(allocation.pk)]
            entry['allocationIds'].append(str(allocation.pk))
    for entry in result.values():
        entry['goodsAmount'] = text(entry['goodsAmount'])
    return result


def candidates(ctx, params):
    ctx.require_settlement()
    query = allocations(ctx, params.get('ledgerId'))
    if params.get('taskId'):
        try:
            task_id = UUID(str(params['taskId']))
        except (ValueError, TypeError, AttributeError):
            require(False, '任务编号无效')
        query = query.filter(task_id=task_id, task_product__task_id=task_id)
    search = params.get('search', '').strip()
    if search:
        query = query.filter(Q(order__number__icontains=search) | Q(order__contract_number__icontains=search)
            | Q(task__number__icontains=search) | Q(task_product__item_name__icontains=search)
            | Q(task_product__item_code__icontains=search))
    kind = params.get('businessType', '')
    require(kind in ('', 'all', 'purchase', 'outsource'), '业务类型无效')
    if kind not in ('', 'all'):
        query = query.filter(order__kind=kind)
    try:
        page = int(params.get('page', 1)); size = int(params.get('pageSize', 20))
    except (TypeError, ValueError):
        require(False, '分页参数无效')
    require(page > 0 and size in (20, 50, 100), '分页参数无效')
    query = query.order_by('order_id', 'task_product_id').values_list('order_id', 'task_product_id').distinct()
    total = query.count()
    pairs = list(query[(page-1)*size:page*size])
    rows = business_products(ctx, pairs)
    return {'ok': True, 'items': [rows[key(o, p)] for o, p in pairs], 'total': total,
            'page': page, 'pageSize': size, 'totalPages': max(1, (total+size-1)//size)}


def current_lines(row):
    return ExpenseCostLine.objects.filter(cost_version__expense=row, cost_version__version=row.cost_version)


def allocated_amount(row):
    return current_lines(row).aggregate(total=Sum('amount'))['total'] or money(0)


def cost_complete(row):
    if not row.include_in_cost:
        return True
    if row.cost_version:
        return allocated_amount(row) >= row.amount
    return not row.beneficiaries.exists() and sum((x.amount for x in row.allocations.all()), money(0)) >= row.amount


def validate_cost_edit(row, data):
    allocated = allocated_amount(row)
    require(money(data['amount']) >= allocated, '费用金额不能低于当前已分摊金额，请先调整分摊')
    require(not allocated or data.get('includeInCost', row.include_in_cost), '已有产品成本分摊，不能改为不计入成本')


def save_links(ctx, row, items, bases=()):
    ctx.require_business()
    require_mutable(expense=row)
    wanted = {(str(x['purchaseOrderId']), str(x['taskProductId'])) for x in items}
    require(len(wanted) == len(items), '业务产品关联重复')
    # All commands lock the expense first, then business documents/products in UUID order.
    orders = list(PurchaseOrder.objects.select_for_update().filter(pk__in={o for o, _ in wanted}).order_by('id'))
    allowed = {(str(o), str(p)) for o, p in allocations(ctx, row.ledger_id).filter(
        order_id__in={o for o, _ in wanted}, task_product_id__in={p for _, p in wanted}).values_list('order_id', 'task_product_id')}
    require(wanted <= allowed, '业务来源不存在、已取消、无权访问或跨账套，不能猜测关联')
    products = {str(x.pk): x for x in TaskProduct.objects.select_for_update().filter(
        pk__in={p for _, p in wanted}, ledger_id=row.ledger_id).select_related('task').order_by('id')}
    require(len(products) == len({p for _, p in wanted}), '来源产品账套不一致')
    for product in products.values():
        require_mutable(task=product.task)
    existing = {(str(x.purchase_order_id), str(x.task_product_id)): x for x in row.business_links.all()}
    allocated_products = {str(x) for x in current_lines(row).filter(amount__gt=0).values_list('task_product_id', flat=True)}
    require(allocated_products <= {p for _, p in wanted} | {str(x.task_product_id) for x in row.beneficiaries.all() if str(x.task_product_id) not in {p for _, p in existing}},
            '已分摊产品不能取消关联，请先调整分摊')
    protected = set()
    for line in current_lines(row):
        for link in (line.source_snapshot or {}).get('businessAllocations', []):
            if money(link['amount']) > 0:
                protected.add((str(link['purchaseOrderId']), str(line.task_product_id)))
    require(protected <= wanted, '已分摊的业务来源不能取消关联，请先调整分摊')
    snapshots = business_products(ctx, wanted)
    for pair in sorted(wanted):
        snapshot = snapshots[key(*pair)]
        if pair not in existing:
            ExpenseBusinessLink.objects.create(ledger_id=row.ledger_id, expense=row, purchase_order_id=pair[0],
                task_product_id=pair[1], goods_amount=snapshot['goodsAmount'], source_snapshot=snapshot, created_by_user_id=ctx.user_id)
    for pair, link in existing.items():
        if pair not in wanted:
            link.delete()
    old = {str(x.task_product_id): x for x in row.beneficiaries.all()}
    basis_map = {str(x['taskProductId']): x for x in bases}
    require(len(basis_map) == len(bases), '产品基数重复')
    amounts = defaultdict(lambda: money(0))
    # Frozen link amounts never silently change when a purchase document is edited.
    for link in row.business_links.all():
        amounts[str(link.task_product_id)] += link.goods_amount
    for pid, product in products.items():
        beneficiary = old.get(pid) or ExpenseBeneficiary(ledger_id=row.ledger_id, expense=row,
            task_product=product, created_by_user_id=ctx.user_id)
        beneficiary.quantity = product.quantity; beneficiary.unit = product.unit
        beneficiary.business_amount = amounts[pid]
        beneficiary.source_snapshot = {**record(product), 'taskNumber': product.task.number}
        for field in ('weight', 'volume', 'price'):
            if field in basis_map.get(pid, {}):
                setattr(beneficiary, field, basis_map[pid][field])
        beneficiary.save()
    # Keep legacy product-only associations unless explicitly replaced by a business link.
    former_products = {p for _, p in existing}
    for pid, beneficiary in old.items():
        if pid in former_products and pid not in products:
            require(pid not in allocated_products, '已分摊产品不能取消关联')
            beneficiary.delete()
    from ..audit.services import log
    log(ctx, row, 'expense_business_links', {'before': [key(*p) for p in sorted(existing)], 'after': [key(*p) for p in sorted(wanted)]})


def link_projection(row):
    return [{**x.source_snapshot, 'goodsAmount': text(x.goods_amount)} for x in sorted(row.business_links.all(), key=lambda x: (str(x.purchase_order_id), str(x.task_product_id)))]


def detail(ctx, row):
    from .v3_expenses import projection
    from .document_edits import expense_locks
    from .models import PaymentRequest
    from .v3_reads import expenses, serialize
    result = {**serialize('expenses', expenses(ctx).select_related('ledger').get(pk=row.pk)), **projection(row)}
    from .read_models import files
    result.update(files=files('expense', row.pk), locks=expense_locks(row))
    from .v3_reads import advances, serialize
    from ..attachments.models import AttachmentLink
    advance_rows = list(advances(ctx).filter(expense=row).select_related('ledger'))
    advance_files = defaultdict(list)
    for link in AttachmentLink.objects.filter(object_type='employee-advance', object_id__in=[x.pk for x in advance_rows]).select_related('attachment'):
        advance_files[str(link.object_id)].append({'id':str(link.attachment_id), 'filename':link.attachment.filename,
            'contentType':link.attachment.content_type, 'size':link.attachment.size})
    legacy_files = {x['id']:x for x in result['files']}
    result['advances'] = [{**serialize('advances', x), 'files':advance_files[str(x.pk)] or
        ([legacy_files[x.source_snapshot['attachmentId']]] if x.source_snapshot.get('attachmentId') in legacy_files else [])} for x in advance_rows]
    result['advanceTotal'] = text(sum((money(x['amount']) for x in result['advances']), money(0)))
    advance_ids = [x['id'] for x in result['advances']]
    requests = PaymentRequest.objects.filter(Q(expense=row) | Q(lines__expense=row)
        | Q(lines__employee_advance_id__in=advance_ids)).annotate(_source_amount=Sum('lines__amount',
            filter=Q(lines__expense=row)|Q(lines__employee_advance_id__in=advance_ids))).distinct()
    result['requests'] = [{**record(x), 'sourceAmount':text(x._source_amount if x._source_amount is not None else x.amount)} for x in requests]
    result['invoices'] = [{**record(x), 'invoiceNumber': x.invoice.invoice_number, 'status': x.invoice.status}
                          for x in row.invoice_allocations.select_related('invoice')]
    return result
