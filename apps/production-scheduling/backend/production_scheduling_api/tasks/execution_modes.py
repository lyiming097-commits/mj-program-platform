from ..shared.errors import require


def require_product_flow(obj):
    require(obj.execution_mode == 'product_flow', '该来源不支持生产执行', status=409)
