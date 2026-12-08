"""Read the preparation state of one authorized product/split after a write."""
from ..shared.serializers import record
from .completion_read_model import prepare_task_progress
from .execution_detail import _name_map
from .execution_modes import require_product_flow
from .flow_projection import build
from .flow_services import target_for
from .node_records import records_by_node
from ..settings.models import ProcurementNodePlan


def preparation_projection(task, ctx, data):
    product, _ = target_for(task, data)
    from ..access.reserve_scope import products
    from ..tasks.models import TaskProduct
    from ..shared.errors import require
    require(products(ctx, TaskProduct.objects.filter(pk=product.pk)).exists(),
            '产品不存在或无权访问', code='NOT_FOUND', status=404)
    require_product_flow(product)
    scope = (product.pk, data['splitKey'])
    products = prepare_task_progress(task)
    task._read_access_assignments = list(task.assignments.all())
    task._read_node_plans = list(ProcurementNodePlan.objects.filter(
        object_type='procurementtask', object_id=task.pk))
    product = next(row for row in products if row.pk == product.pk)
    registrations = [str(row.pk) for row in product.preparation_registrations.all()
                     if row.split_key == scope[1]]
    records = records_by_node(task, _name_map(ctx), registrations=registrations)
    return {
        'projection': 'preparation',
        'productId': str(scope[0]),
        'splitKey': scope[1],
        'task': record(task),
        'taskFlow': build(task, None, ctx, records, preparation_scope=scope, prepared_products=products),
    }
