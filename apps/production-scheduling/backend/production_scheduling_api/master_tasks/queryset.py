"""Database selection and pagination; detailed workshop projections stay page-local."""
from decimal import Decimal
from django.db.models import (Q, F, Value, Case, When, Count, Sum, Max, Exists, OuterRef, Subquery,
                             IntegerField, DecimalField, DateField, BooleanField, TextField, Func, Min)
from django.db.models.functions import Cast, Coalesce, Greatest, Least, NullIf
from django.db.models.fields.json import KeyTextTransform
from django.utils import timezone
from ..workshops.models import ProductionReport
from ..workshops.process_models import WorkshopExecutionStep
from ..workshops.aps.models import APSPlanItem
from .models import ProductionMasterTask, ProductionMasterDemand, ProductionMasterExecution, ProductionMasterSheetLine

NUMBER = DecimalField(max_digits=30, decimal_places=6)


class OperationQuantity(Func):
    output_field = NUMBER

    def as_postgresql(self, compiler, connection, **extra):
        args = [compiler.compile(x) for x in self.source_expressions]
        return 'COALESCE((%s ->> (%s)::int)::numeric, 0)' % (args[0][0], args[1][0]), args[0][1] + args[1][1]

    def as_sqlite(self, compiler, connection, **extra):
        args = [compiler.compile(x) for x in self.source_expressions]
        return "COALESCE(CAST(json_extract(%s, '$[' || %s || ']') AS NUMERIC), 0)" % (args[0][0], args[1][0]), args[0][1] + args[1][1]


def executions(plan=None):
    rows = ProductionMasterExecution.objects.filter(batch__status='active', task__procurement_task__ledger__enabled=True).exclude(task__status='cancelled')
    steps = WorkshopExecutionStep.objects.filter(task_id=OuterRef('task_id'), position__gte=F('task__rework_start')).annotate(
        left=Greatest(F('task__quantity') - OperationQuantity(F('task__operation_totals'), F('position')), Value(Decimal(0)), output_field=NUMBER),
        rate=Coalesce('unit_hours', Case(When(estimate_cycle=F('task__cycle'), then=F('estimate_hours')), output_field=NUMBER)))
    hours = steps.order_by().values('task_id').annotate(value=Sum(F('left') * F('rate'), output_field=NUMBER)).values('value')
    missing = steps.filter(left__gt=0, rate__isnull=True)
    from ..workshops.models import ProductionHandoff
    rows = rows.annotate(
        effective_start=Cast(NullIf(KeyTextTransform('plannedStart', 'task__plan_details'), Value('')), DateField()),
        effective_end=Cast(NullIf(KeyTextTransform('plannedEnd', 'task__plan_details'), Value('')), DateField()),
        effective_priority=Coalesce('task__aps_policy__priority', Value(0)),
        effective_locked=Coalesce('task__aps_policy__locked', Value(False)),
        material_state=Coalesce(KeyTextTransform('state', KeyTextTransform('integrationMaterial', 'task__plan_details')), Value(''), output_field=TextField()),
        material_ready=Cast(NullIf(KeyTextTransform('materialReadyDate', 'task__plan_details'), Value('')), DateField()),
        accepted=Exists(ProductionHandoff.objects.filter(task_id=OuterRef('task_id'), cycle=OuterRef('task__cycle'), decision='accept')),
        reported=Exists(ProductionReport.objects.filter(task_id=OuterRef('task_id'), cycle=OuterRef('task__cycle'))),
        remaining=Case(When(task__status__in=['done', 'handed_off'], then=Value(Decimal(0))),
                       When(~Exists(steps) | Exists(missing), then=Value(None)),
                       default=Subquery(hours), output_field=NUMBER))
    if plan:
        overlay = APSPlanItem.objects.filter(plan=plan, task_id=OuterRef('task_id'))
        for field in ('start', 'end', 'priority', 'locked'):
            output = DateField() if field in ('start', 'end') else BooleanField() if field == 'locked' else IntegerField()
            rows = rows.annotate(**{'effective_' + field: Case(When(Exists(overlay), then=Subquery(overlay.values(field)[:1])), default=F('effective_' + field), output_field=output)})
    return rows


def aggregate(rows, expression, output=None):
    inner = rows.filter(master_id=OuterRef('pk')).order_by().values('master_id').annotate(value=expression).values('value')
    return Subquery(inner, output_field=output)


def selected(data, plan=None):
    query = ProductionMasterTask.objects.filter(active=True)
    links = ProductionMasterSheetLine.objects.filter(master_id=OuterRef('pk'), line__active=True)
    if term := data.get('q'):
        matched = links.filter(Q(line__sheet__header__number__icontains=term) | Q(line__payload__productionNumber__icontains=term)
                               | Q(line__payload__item__code__icontains=term) | Q(line__payload__item__name__icontains=term))
        old = ProductionMasterExecution.objects.filter(master_id=OuterRef('pk'), batch__status='active').filter(
            Q(task__production_sheet_execution__line__sheet__number__icontains=term) |
            Q(task__production_sheet_execution__line__production_number__icontains=term) |
            Q(task__production_line__order__number__icontains=term) | Q(task__assembly_line__sheet__number__icontains=term) |
            Q(task__assembly_line__production_number__icontains=term) | Q(task__item_code__icontains=term) | Q(task__item_name__icontains=term))
        query = query.filter(Q(order_number__icontains=term) | Q(contract_name__icontains=term)
                             | Q(product_code__icontains=term) | Q(product_name__icontains=term) | Exists(matched) | Exists(old))
    if code := data.get('workshop'):
        query = query.filter(Exists(links.filter(line__sheet__header__workshop=code)) |
                             Exists(ProductionMasterExecution.objects.filter(master_id=OuterRef('pk'), task__workshop__code=code, batch__status='active').exclude(task__status='cancelled')))
    for key, lookup in [('dueStart', 'due_date__gte'), ('dueEnd', 'due_date__lte')]:
        if data.get(key): query = query.filter(**{lookup: data[key]})
    if data.get('masterTaskId'): query = query.filter(pk=data['masterTaskId'])
    rows = executions(plan)
    pending = links.filter(line__batch__isnull=True)
    # Compare frozen demand to output, never to the sum of its workshop stages.
    received = ProductionMasterSheetLine.objects.filter(master_id=OuterRef('master_id'),
        demand_key=OuterRef('source_key'), line__active=True).order_by().values('master_id').annotate(
        qty=Sum(Cast(KeyTextTransform('quantity', 'line__payload'), NUMBER))).values('qty')
    first = ProductionMasterExecution.objects.filter(batch_id=OuterRef('batch_id'), output_key=OuterRef('output_key')).order_by('task__route_segment', 'task_id').values('task_id')[:1]
    legacy = rows.filter(master_id=OuterRef('master_id'), demand_key=OuterRef('source_key'),
        task_id=Subquery(first)).exclude(batch__received_lines__active=True).order_by().values('master_id').annotate(qty=Sum('task__quantity', output_field=NUMBER)).values('qty')
    unmet = ProductionMasterDemand.objects.filter(master_id=OuterRef('pk'), active=True).annotate(
        received=Coalesce(Subquery(received, output_field=NUMBER), Value(Decimal(0)), output_field=NUMBER)
                 + Coalesce(Subquery(legacy, output_field=NUMBER), Value(Decimal(0)), output_field=NUMBER)).filter(quantity__gt=F('received'))
    grouped = dict(
        task_count=Count('pk'), planned_count=Count('pk', filter=Q(effective_start__isnull=False, effective_end__isnull=False)),
        date_count=Count('pk', filter=Q(effective_start__isnull=False) | Q(effective_end__isnull=False)),
        started_count=Count('pk', filter=Q(reported=True) | Q(task__status__in=['running', 'done', 'handed_off'])),
        locked_count=Count('pk', filter=Q(effective_locked=True)), priority=Max('effective_priority'),
        hours=Sum('remaining', output_field=NUMBER), missing_hours=Count('pk', filter=Q(remaining__isnull=True)),
        overdue_count=Count('pk', filter=Q(effective_end__lt=timezone.localdate()) & ~Q(task__status__in=['done', 'handed_off'])),
        delivery_count=Count('pk', filter=Q(effective_end__gt=F('task__required_date'))),
        material_count=Count('pk', filter=(Q(task__plan_details__has_key='integrationBatchId') & ~Q(material_state__in=['ready', 'not_required']) & ~Q(task__status__in=['done', 'handed_off'])) |
                             Q(effective_start__lt=F('material_ready'))))
    query = query.alias(pending_execution=Exists(pending) | Exists(unmet),
        source_blocked=Case(When(Q(source_version=0) | (Q(snapshot__has_key='blockers') & ~Q(snapshot__blockers=[])), then=Value(True)), default=Value(False), output_field=BooleanField()))
    for name, expression in grouped.items():
        output = NUMBER if name == 'hours' else IntegerField()
        query = query.alias(**{'db_' + name: Coalesce(aggregate(rows, expression, output), Value(Decimal(0) if name == 'hours' else 0), output_field=output)})
    schedule = data.get('scheduleState') or {'unscheduled': 'incomplete', 'scheduled': 'full'}.get(data.get('state'))
    full = Q(db_task_count__gt=0, db_task_count=F('db_planned_count'), pending_execution=False)
    if schedule == 'full': query = query.filter(full)
    elif schedule == 'partial': query = query.filter(db_date_count__gt=0).exclude(full)
    elif schedule == 'none': query = query.filter(db_date_count=0)
    elif schedule == 'incomplete': query = query.exclude(full).filter(db_started_count=0)
    if data.get('priority', '') != '': query = query.filter(db_priority=int(data['priority']))
    locked = data.get('locked')
    if locked == 'false': query = query.filter(db_locked_count=0)
    elif locked == 'true': query = query.filter(db_task_count__gt=0, db_locked_count=F('db_task_count'), pending_execution=False)
    elif locked == 'partial': query = query.filter(db_locked_count__gt=0).filter(Q(db_locked_count__lt=F('db_task_count')) | Q(pending_execution=True))
    risk = data.get('risk')
    risks = {'source': Q(source_blocked=True), 'hours': Q(db_missing_hours__gt=0), 'overdue': Q(db_overdue_count__gt=0), 'delivery': Q(db_delivery_count__gt=0),
             'material': Q(db_material_count__gt=0), 'shortage': Q(db_material_count__gt=0), 'execution': Q(pending_execution=True)}
    if risk and risk != 'any': query = query.filter(risks[risk])
    if risk == 'any' or data.get('metric') == 'risk':
        query = query.filter(Q(source_blocked=True) | Q(pending_execution=True) | Q(db_missing_hours__gt=0) | Q(db_overdue_count__gt=0) | Q(db_delivery_count__gt=0) | Q(db_material_count__gt=0))
    state = data.get('executionState') or (data.get('state') if data.get('state') in ('running', 'done') else '')
    if state == 'pending': query = query.filter(db_started_count=0)
    # Product completion uses terminal accepted output, never component sums.
    finals = ProductionMasterDemand.objects.filter(master_id=OuterRef('master_id'), active=True, final_output=True, source_key=OuterRef('demand_key'))
    successors = rows.filter(batch_id=OuterRef('batch_id'), output_key=OuterRef('output_key'), task__predecessor_id=OuterRef('task_id'))
    chain = rows.filter(batch_id=OuterRef('batch_id'), output_key=OuterRef('output_key'))
    invalid_chain = chain.exclude(task__status='handed_off', accepted=True)
    terminals = chain.filter(~Exists(successors)).order_by().values('batch_id', 'output_key').annotate(n=Count('pk')).values('n')
    chain_output = chain.order_by().values('batch_id', 'output_key').annotate(qty=Min(Least('task__handed_quantity', 'task__quantity'))).values('qty')
    final_rows = rows.annotate(terminals=Subquery(terminals)).filter(Exists(finals), ~Exists(successors), ~Exists(invalid_chain),
                                                                    task__status='handed_off', accepted=True, terminals=1)
    query = query.alias(db_produced=Coalesce(aggregate(final_rows, Sum(Subquery(chain_output, output_field=NUMBER), output_field=NUMBER), NUMBER), Value(Decimal(0)), output_field=NUMBER))
    final_demands = ProductionMasterDemand.objects.filter(master_id=OuterRef('pk'), active=True, final_output=True)
    final_amount = final_demands.order_by().values('master_id').annotate(qty=Sum('quantity')).values('qty')
    malformed_output = rows.annotate(terminals=Subquery(terminals)).filter(Exists(finals)).exclude(terminals=1)
    query = query.alias(final_amount=Subquery(final_amount, output_field=NUMBER), invalid_output=Exists(malformed_output))
    done = Q(source_version__gt=0, required_quantity__gt=0, final_amount__gte=F('required_quantity'),
             invalid_output=False, db_produced__gte=F('required_quantity'))
    if state == 'done': query = query.filter(done)
    if state == 'running' or data.get('metric') == 'running': query = query.filter(db_started_count__gt=0).exclude(done)
    if data.get('metric') == 'unscheduled': query = query.exclude(full)
    return query


def ordered(query, data):
    fields = ['source_order_id'] if data.get('group') == 'order' else []
    sort = data.get('sort', 'sequence')
    if sort in ('due', '-due'): fields.append(F('due_date').desc(nulls_last=True) if sort[0] == '-' else F('due_date').asc(nulls_last=True))
    elif sort == 'priority': fields.append('-db_priority')
    elif sort in ('hours', '-hours'):
        query = query.alias(hours_unknown=Case(When(Q(db_missing_hours__gt=0) | Q(pending_execution=True), then=Value(1)), default=Value(0), output_field=IntegerField()))
        fields += ['hours_unknown', '-db_hours' if sort.startswith('-') else 'db_hours']
    else: fields.append(F('confirmed_at').desc(nulls_last=True))
    return query.order_by(*fields, 'id')
