"""Small, paged approval inbox. No BOM, production, warehouse or detail assembly."""
import json

from django.db.models import OuterRef, Subquery, Value, CharField
from django.db.models.functions import Coalesce, Concat
from rest_framework import serializers
from rest_framework.views import APIView

from ..access.permissions import visible_purchases
from ..access.queries import context
from ..permissions import _employee_directory
from ..shared.pagination import DomainPagination
from ..shared.read_scopes import related_filters
from .models import PurchaseOrderLine, PurchaseReview


class ApprovalFilters(serializers.Serializer):
    title = serializers.CharField(required=False, allow_blank=True, max_length=500)
    status = serializers.CharField(required=False, allow_blank=True, max_length=40)
    by = serializers.CharField(required=False, allow_blank=True, max_length=200)
    time = serializers.DictField(child=serializers.DateField(allow_null=True), required=False)

    def validate_time(self, value):
        if set(value) - {'from', 'to'}:
            raise serializers.ValidationError('无效的时间筛选')
        if value.get('from') and value.get('to') and value['from'] > value['to']:
            raise serializers.ValidationError('开始日期不能晚于结束日期')
        return value


class ApprovalPagination(DomainPagination):
    def get_page_number(self, request, paginator):
        page = serializers.IntegerField(min_value=1).run_validation(request.query_params.get('page', 1))
        return min(page, paginator.num_pages)


class PurchaseApprovals(APIView):
    def get(self, request):
        ctx = context(request)
        ctx.require_business()
        try:
            raw = json.loads(request.query_params.get('filters') or '{}')
        except (ValueError, TypeError):
            raise serializers.ValidationError('审批筛选格式无效')
        if not isinstance(raw, dict) or set(raw) - {'title', 'status', 'by', 'time'}:
            raise serializers.ValidationError('审批筛选字段无效')
        # Empty date boundaries are the table filter's public representation.
        if isinstance(raw, dict) and isinstance(raw.get('time'), dict):
            raw['time'] = {k: v for k, v in raw['time'].items() if v}
        filters = ApprovalFilters(data=raw)
        filters.is_valid(raise_exception=True)
        filters = filters.validated_data
        people = _employee_directory(ctx.employees)
        name = lambda user: str(people.get(user, {}).get('name') or user)
        status = '待审批' if ctx.can_approve else '无审批权限'
        rows = PurchaseOrderLine.objects.filter(order__in=visible_purchases(ctx).filter(status='pending'))
        rows = rows.filter(**related_filters(request.query_params, {'ledgerId': 'order__ledger_id'}))
        submitted = PurchaseReview.objects.filter(order_id=OuterRef('order_id'), status='pending').order_by('-round_no')
        rows = rows.annotate(inbox_time=Coalesce(Subquery(submitted.values('created_at')[:1]), 'order__updated_at'),
            inbox_title=Concat('order__number', Value(' · '), 'item_name', output_field=CharField()))
        # Candidates describe the full ledger scope, never just the current page.
        by = sorted({name(user) for user in rows.order_by().values_list('order__approver_user_id', flat=True).distinct()})
        if filters.get('title'):
            rows = rows.filter(inbox_title__icontains=filters['title'])
        if filters.get('status') and filters['status'] != status:
            rows = rows.none()
        if filters.get('by'):
            ids = [user for user in people if name(user) == filters['by']]
            rows = rows.filter(order__approver_user_id__in=ids + [filters['by']])
        dates = filters.get('time', {})
        for key, lookup in [('from', 'inbox_time__date__gte'), ('to', 'inbox_time__date__lte')]:
            if dates.get(key):
                rows = rows.filter(**{lookup: dates[key]})
        pager = ApprovalPagination()
        # Project only inbox columns; no per-record relationship reads.
        page = pager.paginate_queryset(rows.order_by('-inbox_time', 'order_id', 'line_no', 'id').values(
            'id', 'order_id', 'order__ledger_id', 'order__approver_user_id', 'inbox_title', 'inbox_time'), request)
        response = pager.get_paginated_response([{
            'id': str(row['id']), 'purchaseId': str(row['id']), 'orderId': str(row['order_id']),
            'ledgerId': str(row['order__ledger_id']), 'title': row['inbox_title'], 'status': status,
            'by': name(row['order__approver_user_id']), 'time': row['inbox_time'].isoformat(),
        } for row in page])
        response.data['filterOptions'] = {'by': by, 'status': [status] if by else []}
        return response
