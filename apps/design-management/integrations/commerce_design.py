"""Commerce-to-design integration through the documented service API."""
import os
from urllib.parse import urlencode
from django.db import transaction
from django.http import JsonResponse
from ..procurement_bridge.views import endpoint, body
from ..procurement_bridge.preparation import order_for
from ..procurement_bridge.transport import exchange, credentials
from ..procurement_bridge.protocol import require, BridgeError
from ..services.order_stage_access import can_enter_order


def source_lines(order):
    return [{'lineId': line.crm_product_line_id or str(line.pk), 'orderNo': order.order_no,
        'projectName': order.project_name, 'customerName': order.customer_name,
        'productName': line.product_name, 'specification': line.specification or line.brand_model,
        'quantity': str(line.quantity), 'unit': line.unit, 'requirements': line.other_note,
        'expectedDate': '', 'salesperson': order.owner_name, 'commercialOwner': order.business_user_name,
        'references': ''} for line in order.lines.all() if line.customization_type == 'custom']


def peer(data=None, order_id=''):
    base = os.getenv('COMMERCE_DESIGN_URL', 'http://design-management-backend:8000/api/design-management/internal/commerce')
    result = exchange(base + ('?' + urlencode({'orderId': order_id}) if data is None else ''), data=data, headers=credentials())
    require(isinstance(result.get('items'), list), '设计服务响应格式无效', 'DESIGN_UNAVAILABLE', 503)
    return result


@endpoint(['GET', 'POST'])
def design_bridge(request, order_id):
    # Same object scope as the order workspace; stage completion is independent.
    order = order_for(request, order_id, write=request.method == 'POST')
    if request.method == 'POST':
        payload = body(request)
        with transaction.atomic():
            order = order_for(request, order_id, write=True, lock=True)
            require(not order.deleted_at and not order.archived_at and order.lifecycle not in ('completed', 'cancelled'), '订单已关闭，不能下发设计', 'ORDER_CLOSED', 409)
            require(payload.get('revision') == order.updated_at.isoformat(), '订单已更新，请保存并刷新后再下发', 'VERSION_CONFLICT', 409)
            lines = source_lines(order)
            require(bool(lines) and len(lines) <= 100, '请保存 1 至 100 个定制产品后再下发', 'INVALID_LINES', 400)
            result = peer({'orderId': str(order.pk), 'sourceVersion': order.updated_at.isoformat(), 'items': lines,
                'userId': request.auth_user_id, 'actorId': getattr(request, 'auth_actor_user_id', '') or request.auth_user_id})
        return JsonResponse({'ok': True, 'items': result['items']})
    tasks, error = None, ''
    try:
        tasks = peer(order_id=str(order.pk))['items']
    except BridgeError as exc:
        error = str(exc)
    return JsonResponse({'ok': True, 'items': tasks, 'sourceLines': source_lines(order), 'revision': order.updated_at.isoformat(),
        'canPublish': can_enter_order(request, order) and not order.deleted_at and not order.archived_at and order.lifecycle not in ('completed','cancelled'), 'syncError': error})
