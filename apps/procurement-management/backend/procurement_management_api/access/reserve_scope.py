"""Live product ownership for reserve and approved sales tasks."""
from django.db.models import Exists, OuterRef, Q


SALES_EXECUTION_STATUSES = ("approved", "pending_receive", "partially_received", "received", "running")


def stock_tasks():
    from ..tasks.models import TaskSource
    return TaskSource.objects.filter(document__kind='stock').values('task_id')


def scoped_sources():
    from ..tasks.models import TaskSource
    return TaskSource.objects.filter(Q(document__kind="stock") |
        Q(document__kind="sales") & (
            Q(task__status__in=SALES_EXECUTION_STATUSES) |
            Q(task__status="returned", task__assignments__isnull=False)))


def scoped_tasks():
    return scoped_sources().values("task_id")


def own_products(ctx):
    from ..tasks.models import TaskAssignment, TaskProduct
    assigned = TaskAssignment.objects.filter(task_product_id=OuterRef('pk'))
    own = assigned.filter(purchaser_user_id=ctx.user_id)
    # Before assignment, a submitted request remains visible to its applicant.
    return TaskProduct.objects.filter(task_id__in=scoped_tasks()).alias(
        _assigned=Exists(assigned), _own=Exists(own)).filter(
        Q(_own=True) | Q(_assigned=False, source_allocations__document__kind='stock',
                          source_allocations__document__requester_user_id=ctx.user_id)).distinct()


def tasks(ctx, rows):
    if not ctx.can_use_business:
        return rows.none()
    if ctx.can_view_all_reserves:
        return rows
    return rows.filter(~Q(pk__in=scoped_tasks()) | Q(pk__in=own_products(ctx).values('task_id')))


def demands(ctx, rows):
    if not ctx.can_use_business:
        return rows.none()
    if ctx.can_view_all_reserves:
        return rows
    from ..tasks.models import TaskProductSource
    own = TaskProductSource.objects.filter(task_product__in=own_products(ctx)).values('document_id')
    return rows.filter(~scoped_demands() | Q(pk__in=own))


def scoped_demands():
    from ..tasks.models import TaskSource
    return Q(kind="stock") | Q(pk__in=TaskSource.objects.filter(
        task_id__in=scoped_tasks()).values("document_id"))


def product_ids(ctx, task):
    """Return the product IDs allowed by the live ownership policy, if scoped."""
    if not ctx.can_use_business:
        return set()
    if ctx.can_view_all_reserves:
        return None
    cache = ctx.__dict__.setdefault('_reserve_read_products', {})
    if task.pk not in cache:
        source_rows = getattr(task, '_prefetched_objects_cache', {}).get('sources')
        if source_rows is None:
            source_rows = task.sources.select_related('document').all()
        kinds = {link.document.kind for link in source_rows}
        if "stock" in kinds:
            ids = set(own_products(ctx).filter(task=task).values_list("pk", flat=True))
        elif "sales" in kinds and task.status in (*SALES_EXECUTION_STATUSES, "returned"):
            assignments = list(task.assignments.all())
            ids = ({row.task_product_id for row in assignments if row.purchaser_user_id == ctx.user_id}
                   if assignments or task.status != "returned" else None)
        else:
            ids = None
        cache[task.pk] = ids
    return cache[task.pk]


def products(ctx, rows):
    if not ctx.can_use_business:
        return rows.none()
    if ctx.can_view_all_reserves:
        return rows
    return rows.filter(~Q(task_id__in=scoped_tasks()) | Q(pk__in=own_products(ctx).values('pk')))


def balances(ctx, rows):
    if not ctx.can_use_business:
        return rows.none()
    return rows if ctx.can_view_all_reserves else rows.filter(purchaser_user_id=ctx.user_id)


def made_orders(ctx, rows):
    if not ctx.can_use_business:
        return rows.none()
    return rows if ctx.can_view_all_reserves else rows.filter(buyer_user_id=ctx.user_id)


def linked_records(ctx, rows, *, task_path, product_path):
    """A whole document requires access to each linked product of a scoped task."""
    if not ctx.can_use_business:
        return rows.none()
    if ctx.can_view_all_reserves:
        return rows
    own = own_products(ctx)
    hidden = hidden_products(ctx)
    mixed = rows.model.objects.filter(**{f'{product_path}__in': hidden}).values('pk')
    return rows.filter(~Q(**{f'{task_path}__in': scoped_tasks()}) |
                       Q(**{f'{product_path}__in': own})).exclude(pk__in=mixed).distinct()


def hidden_products(ctx):
    from ..tasks.models import TaskProduct
    return TaskProduct.objects.filter(task_id__in=scoped_tasks()).exclude(pk__in=own_products(ctx))


def complete_tasks(ctx, rows):
    """Whole-task files and snapshots require access to every product."""
    if ctx.can_view_all_reserves:
        return rows
    return tasks(ctx, rows).exclude(pk__in=hidden_products(ctx).values('task_id'))


def complete_demands(ctx, rows):
    if ctx.can_view_all_reserves:
        return rows
    return demands(ctx, rows).exclude(task_links__task_id__in=hidden_products(ctx).values("task_id"))


def node_records(ctx, rows):
    from ..tasks.models import ProcurementTask, TaskPreparationRegistration
    if ctx.can_view_all_reserves:
        return rows
    own = own_products(ctx).filter(task_id__in=rows.order_by().values("task_id"))
    ids = [str(pk) for pk in own.values_list('pk', flat=True)]
    registrations = [str(pk) for pk in TaskPreparationRegistration.objects.filter(
        task_product__in=own).values_list('pk', flat=True)]
    return rows.filter(Q(task__in=complete_tasks(ctx, ProcurementTask.objects.all())) |
        Q(result_object__productId__in=ids) | Q(result_object__taskProductId__in=ids) |
        Q(result_object__registrationId__in=registrations))
