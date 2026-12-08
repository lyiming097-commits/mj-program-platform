"""Final assembly needs complete components, in addition to production raw inputs."""
from decimal import Decimal, ROUND_FLOOR

from ..tasks.preparation_materials import material_capacities


def ready_quantity(target):
    ready, _, _ = material_capacities(target.task_product, target.split_key, target.required_quantity)
    quantity = max(Decimal(0), ready.to_integral_value(rounding=ROUND_FLOOR))
    return quantity, ([] if quantity >= target.required_quantity else [
        f'装配部件尚未齐备：当前最多配套 {quantity} {target.unit}；自制部件须完工交接，外购及库存用料须入库并预留'])
