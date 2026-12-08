"""Resolve task purchases from current product assignments, including receipt overrides."""
from ..shared.errors import require
from .models import TaskAssignment


def product_purchaser(ctx, product):
    assignment = TaskAssignment.objects.filter(task_id=product.task_id, task_product=product).first()
    require(assignment and assignment.purchaser_user_id,
            "该产品缺少已确认的采购分工，不能生成采购单", code="PRODUCT_ASSIGNMENT_REQUIRED", status=409)
    ctx.employee(assignment.purchaser_user_id, business=True)
    return assignment.purchaser_user_id
