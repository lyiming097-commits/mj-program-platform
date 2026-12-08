from ..shared.errors import require


def require_product_received(product):
    require(product.task.received_at and product.task.status in {'received', 'running'},
            '生产来源尚未有效接收', status=409)
