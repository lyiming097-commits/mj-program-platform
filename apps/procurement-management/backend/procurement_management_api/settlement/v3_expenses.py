from ..shared.money import precise
"""Product benefit links and immutable versions of cost attribution."""
from decimal import Decimal
from django.utils import timezone
from ..access.permissions import visible_tasks
from ..audit.services import log
from ..shared.errors import require
from ..shared.serializers import record, wire
from ..shared.services import check_version, touch
from ..tasks.models import TaskProduct
from .models import ExpenseBeneficiary, ExpenseCostVersion, ExpenseCostLine, ExpenseCostRule
from .v3_payments import split_cents, money, ZERO

METHODS = {'amount': '金额', 'quantity': '数量', 'weight': '重量', 'volume': '体积', 'price': '价格', 'manual': '手动', 'equal': '平均'}


def recommendation(category):
    configured = ExpenseCostRule.objects.filter(category=category, enabled=True).values_list('method', flat=True).first()
    if configured:
        return configured
    if any(word in category for word in ('运费', '运输')):
        return 'weight'
    if any(word in category for word in ('仓储', '包装')):
        return 'volume'
    if any(word in category for word in ('保险', '关税')):
        return 'amount'
    return 'equal'


def save_metadata(ctx, row, data):
    fields = [('ownerUserId', 'owner_user_id'), ('occurredDate', 'occurred_date'), ('fundingMethod', 'funding_method'),
              ('batchName', 'batch_name'), ('settlementPeriod', 'settlement_period'), ('plannedDate', 'planned_date'), ('includeInCost', 'include_in_cost'),
              ('settlementMode', 'settlement_mode'), ('monthlyRule', 'monthly_rule'), ('monthlyDay', 'monthly_day'), ('invoiceRegistrationStatus', 'invoice_registration_status'), ('plannedDateManual', 'planned_date_manual')]
    for key, field in fields:
        if key in data:
            setattr(row, field, data[key])
    if data.get('flowVersion') == 3:
        require(row.owner_user_id, '请选择费用负责人')
        require(row.occurred_date is not None and row.occurred_date <= timezone.localdate(), '发生日期必填且不能晚于今天')
        require(not row.invoice_later or (row.invoice_due_date and row.invoice_owner_user_id and row.invoice_later_reason.strip()), '先付后票必须填写原因、补票日期和责任人')
        from .v3_terms import due_date
        if row.planned_date_manual:
            require(row.planned_date is not None and row.planned_date >= row.occurred_date, '计划结算日期不能早于费用发生日期')
        else:
            row.planned_date = row.occurred_date if row.settlement_mode == 'immediate' else due_date(row.occurred_date,
            'manual' if row.settlement_mode == 'agreed' else row.monthly_rule, row.monthly_days, row.monthly_day, row.planned_date)
    if row.owner_user_id:
        ctx.employee(row.owner_user_id, business=True)
    row.save(update_fields=list({field for key, field in fields if key in data} | {'planned_date','updated_at'}))


def save_beneficiaries(ctx, row, data):
    ctx.require_business(); check_version(row, data['expectedVersion'])
    from ..tasks.mutation_guards import require_mutable
    require_mutable(expense=row)
    require(row.status == 'registered', '费用已作废')
    entries = data['items']; ids = [x['taskProductId'] for x in entries]
    require(len(ids) == len(set(ids)), '受益产品重复')
    products = {str(x.pk): x for x in TaskProduct.objects.filter(pk__in=ids, ledger_id=row.ledger_id, task__in=visible_tasks(ctx)).select_related('task')}
    require(len(products) == len(ids), '产品不存在、无权访问或跨账套')
    for task in sorted({x.task for x in products.values()}, key=lambda x: str(x.pk)):
        require_mutable(task=task)
    prepared = []
    for item in entries:
        product = products[str(item['taskProductId'])]
        values = {}
        # Quantity/unit and product snapshot always come from the formal product.
        values['quantity'] = product.quantity; values['unit'] = product.unit
        for key, field in [('weight', 'weight'), ('volume', 'volume'), ('price', 'price'), ('businessAmount', 'business_amount')]:
            values[field] = item.get(key)
            require(values[field] is None or Decimal(str(values[field])) >= 0, '分摊基数不得为负')
        prepared.append(ExpenseBeneficiary(ledger_id=row.ledger_id, expense=row, task_product=product,
            source_snapshot=record(product), created_by_user_id=ctx.user_id, **values))
    from .expense_workspace import current_lines
    allocated_ids = {str(x) for x in current_lines(row).filter(amount__gt=0).values_list('task_product_id', flat=True)}
    linked_ids = {str(x) for x in row.business_links.values_list('task_product_id', flat=True)}
    require(allocated_ids | linked_ids <= {str(x) for x in ids}, '已关联业务或已分摊产品不能移除')
    from collections import defaultdict
    business_values = defaultdict(lambda: ZERO)
    for link in row.business_links.all():
        business_values[str(link.task_product_id)] += link.goods_amount
    for beneficiary in prepared:
        if str(beneficiary.task_product_id) in business_values:
            beneficiary.business_amount = business_values[str(beneficiary.task_product_id)]
    before = [record(x) for x in row.beneficiaries.all()]
    row.beneficiaries.all().delete()
    ExpenseBeneficiary.objects.bulk_create(prepared)
    # Do not silently leave a cost version current for a different benefit set.
    touch(row, ctx)
    log(ctx, row, 'expense_beneficiaries', {'before': before, 'after': [record(x) for x in prepared], 'reason': data['reason']})
    return {'id': str(row.pk), 'version': str(row.row_version), 'items': [record(x) for x in prepared]}


@precise
def calculate(row, data):
    require(row.include_in_cost, '不计入产品成本的费用无需分摊')
    entries = list(row.beneficiaries.select_related('task_product').order_by('task_product_id'))
    require(entries, '确认成本分摊前必须补齐来源产品', code='PRODUCT_ASSOCIATION_REQUIRED')
    selected = {str(x) for x in data.get('taskProductIds', [x.task_product_id for x in entries])}
    require(selected and selected <= {str(x.task_product_id) for x in entries}, '所选产品不在该费用的关联范围内')
    entries = [x for x in entries if str(x.task_product_id) in selected]
    target = money(data.get('targetAmount', row.amount))
    require(ZERO < target <= row.amount, '本次确认总额须大于零且不能超过费用总额')
    method = data['method']; require(method in METHODS, '分摊方式无效')
    if method == 'quantity':
        require(len({x.unit for x in entries}) == 1 and entries[0].unit, '产品数量单位不一致，不能自动分摊')
    overrides = {str(x['taskProductId']): x for x in data.get('bases', [])}
    require(len(overrides) == len(data.get('bases', [])) and set(overrides) <= selected, '分摊基数产品重复或不在所选范围内')
    manual = {str(x['taskProductId']): money(x['amount']) for x in data.get('items', [])}
    manual_business = {}
    if method == 'manual' and 'businessItems' in data:
        from collections import defaultdict
        amounts = defaultdict(lambda: ZERO)
        allowed = {(str(x.purchase_order_id), str(x.task_product_id)) for x in row.business_links.all() if str(x.task_product_id) in selected}
        for item in data['businessItems']:
            key = (str(item['purchaseOrderId']), str(item['taskProductId']))
            require(key in allowed and key not in manual_business, '手动分摊业务来源重复或不在所选范围内')
            manual_business[key] = money(item['amount']); amounts[key[1]] += money(item['amount'])
        require(set(manual_business) == allowed, '请填写全部所选业务来源的手动金额')
        for pid in {p for _, p in allowed}:
            require(pid not in manual, '同一来源产品不能同时提交产品及业务手动金额')
            manual[pid] = amounts[pid]

    if method == 'manual':
        require(set(manual) == selected and len(data.get('items', [])) == len({str(x['taskProductId']) for x in data.get('items', [])}), '手动分摊须逐项填写所选来源产品')
        require(all(x >= 0 for x in manual.values()) and sum(manual.values(), ZERO) == target, '手动分摊合计必须等于本次确认总额')
        bases = [(str(x.task_product_id), manual[str(x.task_product_id)]) for x in entries]
    else:
        field = {'amount': 'business_amount', 'quantity': 'quantity', 'weight': 'weight', 'volume': 'volume', 'price': 'price'}.get(method)
        bases = [(str(x.task_product_id), overrides.get(str(x.task_product_id), {}).get(field, getattr(x, field))
                  if field in ('weight', 'volume', 'price') else getattr(x, field) if field else Decimal(1)) for x in entries]
        require(all(value is not None and value > 0 for _, value in bases), '缺少有效分摊基数，请补齐或改用手动分摊', code='ALLOCATION_BASIS_MISSING')
    shares = manual if method == 'manual' else split_cents(target, bases)
    total_basis = sum((value for _, value in bases), ZERO)
    links = list(row.business_links.all().order_by('purchase_order_id', 'task_product_id'))
    result = []
    from ..shared.money import text
    for entry in entries:
        pid = str(entry.task_product_id)
        sources = [x for x in links if x.task_product_id == entry.task_product_id]
        weights = [(str(x.purchase_order_id), x.goods_amount) for x in sources]
        if weights and not any(value > 0 for _, value in weights):
            weights = [(key, Decimal(1)) for key, _ in weights]
        doc_shares = ({str(x.purchase_order_id): manual_business[(str(x.purchase_order_id), pid)] for x in sources}
            if manual_business and sources else split_cents(shares[pid], weights) if weights else {})
        snapshot = {**entry.source_snapshot, 'businessAllocations': [
            {**x.source_snapshot, 'amount': text(doc_shares[str(x.purchase_order_id)])} for x in sources]}
        result.append({'taskProductId': pid, 'basis': str(dict(bases)[pid]),
            'ratio': str(dict(bases)[pid]/total_basis), 'amount': text(shares[pid]), 'sourceSnapshot': snapshot})
    return result


def confirm(ctx, row, data):
    ctx.require_business(); check_version(row, data['expectedVersion'])
    from ..tasks.mutation_guards import require_mutable
    require_mutable(expense=row)
    require(row.status == 'registered' and data['reason'].strip(), '请填写有效费用的分摊调整原因')
    result = calculate(row, data)
    for values in data.get('bases', []):
        fields = {key: values[key] for key in ('weight', 'volume', 'price') if key in values}
        if fields:
            row.beneficiaries.filter(task_product_id=values['taskProductId']).update(**fields)
    previous = row.cost_versions.filter(version=row.cost_version).first()
    version = (row.cost_versions.order_by('-version').values_list('version', flat=True).first() or 0)+1
    header = ExpenseCostVersion.objects.create(ledger_id=row.ledger_id, expense=row, version=version,
        method=data['method'], reason=data['reason'], basis_snapshot=wire(result),
        previous_snapshot=[record(x) for x in previous.lines.all()] if previous else [], created_by_user_id=ctx.user_id)
    ExpenseCostLine.objects.bulk_create([ExpenseCostLine(ledger_id=row.ledger_id, cost_version=header,
        task_product_id=x['taskProductId'], amount=x['amount'], ratio=Decimal(x['ratio']).quantize(Decimal('.0000000001')),
        basis=x['basis'], source_snapshot=x['sourceSnapshot'], created_by_user_id=ctx.user_id) for x in result])
    row.cost_version = version; touch(row, ctx)
    log(ctx, row, 'confirm_product_cost', {'version': version, 'method': data['method'], 'reason': data['reason']})
    return {'id': str(header.pk), 'costVersion': version, 'version': str(row.row_version), 'items': result}


def projection(row):
    from .expense_workspace import allocated_amount, link_projection
    from ..shared.money import text
    allocated = allocated_amount(row)
    versions = []
    for version in row.cost_versions.prefetch_related('lines').order_by('-version'):
        versions.append({**record(version), 'number': f"FP-{version.pk.hex.upper()}",
            'isCurrent': row.cost_version == version.version, 'totalAmount': text(sum((x.amount for x in version.lines.all()), ZERO)),
            'lines': [record(line) for line in version.lines.all()]})
    return {'beneficiaries': [record(x) for x in row.beneficiaries.all()],
            'businessLinks': link_projection(row), 'allocationRecommendation': recommendation(row.category),
            'costVersions': versions, 'allocatedAmount': text(allocated),
            'pendingCostAmount': text(max(ZERO, row.amount-allocated) if row.include_in_cost else ZERO),
            'costStatus': 'excluded' if not row.include_in_cost else 'confirmed' if allocated >= row.amount else 'partial' if allocated > ZERO else 'pending'}
