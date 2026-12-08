from contextlib import contextmanager
from django.db import connection, transaction
from django.db.models import Q
from rest_framework.views import APIView
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from ...access.queries import context
from ...shared.views import validated
from ...shared.serializers import wire
from ...shared.services import check_version
from ...shared.errors import require
from . import inputs, queries as q, services as s, sheet_list, task_list
from .models import APSResource, APSCalendarDay, APSTransfer, APSPlan, APSException


@contextmanager
def consistent_read():
    nested = connection.in_atomic_block
    with transaction.atomic():
        if connection.vendor == 'postgresql' and not nested:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        yield


def response(value, item=False):
    return Response(wire({'ok': True, **({'item': value} if item else value)}))


class Context(APIView):
    def get(self, request):
        ctx = context(request)
        ctx.require_business()
        with consistent_read():
            return response(q.context(ctx), True)


class Query(APIView):
    def post(self, request, view):
        ctx, data = context(request), validated(inputs.Query, request)
        ctx.require_business()
        with consistent_read():
            start, end = q.window(data)
            plan = get_object_or_404(APSPlan, pk=data['planId']) if data.get('planId') else None
            if view == 'tasks':
                return response(task_list.page(ctx, data, plan))
            if view == 'gantt':
                from . import gantt
                # Keep the requested task visible even when it is beyond page one.
                all_rows = task_list.ordered([x for x in task_list.facts(ctx, data, plan)
                    if task_list.matches(x, data)], data)
                focus = next((x for x in all_rows if x['id'] == str(data.get('focusTaskId'))), None)
                scheduled = [x for x in all_rows if x['start'] and x['end']
                    and x['start'] <= end.isoformat() and x['end'] >= start.isoformat()]
                count, size = len(scheduled), data['pageSize']
                page = min(data['page'], max(1, (count+size-1)//size))
                if focus and focus in scheduled:
                    page = scheduled.index(focus)//size+1
                pool = [x for x in all_rows if x['scheduleState'] != 'full' and x['executionState'] == 'pending']
                pool_window = pool[:20] if data['includePool'] else []
                if data['includePool'] and focus and focus in pool and focus not in pool_window:
                    pool_window = [focus, *pool_window[:19]]
                return response({'items': gantt.enrich(ctx, task_list.hydrate(ctx, scheduled[(page-1)*size:page*size]), plan),
                    'page': page, 'pageSize': size, 'total': count, 'totalPages': max(1, (count+size-1)//size),
                    'pool': {'items': gantt.enrich(ctx, task_list.hydrate(ctx, pool_window), plan), 'total': len(pool)},
                    'focusedTaskId': focus['id'] if focus else None,
                    'focusedTask': gantt.enrich(ctx, task_list.hydrate(ctx, [focus]), plan)[0] if focus and focus not in scheduled and focus not in pool_window else None,
                    'planVersion': str(plan.row_version) if plan else None,
                    'focusMissing': bool(data.get('focusTaskId')) and focus is None, 'start': start, 'end': end})
            from uuid import UUID
            selected_ids = {UUID(x['id']) for x in task_list.facts(ctx, data, plan) if task_list.matches(x, data)}
            rows, _ = q.loads(ctx, start, end, plan, selected_ids)
            if view == 'capacity':
                return response({'items': rows, 'start': start, 'end': end, 'planVersion': str(plan.row_version) if plan else None})
            require(view == 'exceptions', '查询类型不存在', status=404)
            task_page = q.task_page(ctx, {**data, 'page': data['riskPage']})
            manual = APSException.objects.all()
            if data['workshop']:
                manual = manual.filter(Q(task__workshop__code=data['workshop']) | Q(resource__code=data['workshop']))
            count = manual.count()
            pages = max(1, (count+data['pageSize']-1)//data['pageSize'])
            page = min(data['page'], pages)
            offset = (page-1)*data['pageSize']
            return response({'items': [s.exception_row(x) for x in manual.order_by('-created_at', 'id')[offset:offset+data['pageSize']]],
                             'total': count, 'page': page, 'pageSize': data['pageSize'], 'totalPages': pages,
                             'detected': [{'id': f"task:{x['id']}:{risk}", 'taskId': x['id'], 'title': f"{x['name']}：{risk}", 'kind': 'task'} for x in task_page['items'] for risk in x['risks']],
                             'taskPage': task_page,
                             'capacity': [x for x in rows if x['overloaded']]})


class GanttPool(APIView):
    def post(self, request):
        from . import gantt
        ctx, data = context(request), validated(inputs.Query, request)
        ctx.require_business()
        with consistent_read():
            return response(gantt.pool_page(ctx, data, sheet_plan(data.get('planId'))))


class GanttCalendar(APIView):
    def post(self, request):
        from . import gantt
        ctx, data = context(request), validated(inputs.CalendarQuery, request)
        ctx.require_business()
        with consistent_read():
            return response(gantt.calendar(ctx, data, sheet_plan(data.get('planId'))))


def sheet_plan(plan_id):
    return get_object_or_404(APSPlan, pk=plan_id) if plan_id else None


class SheetList(APIView):
    def post(self, request):
        ctx, data = context(request), validated(inputs.SheetQuery, request)
        ctx.require_business()
        with consistent_read():
            return response(sheet_list.page(ctx, data, sheet_plan(data.get('planId'))))


class SheetDetail(APIView):
    def get(self, request, kind, pk):
        ctx = context(request)
        ctx.require_business()
        query = inputs.SheetDetailQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        with consistent_read():
            return response(sheet_list.detail(ctx, kind, pk, sheet_plan(query.validated_data.get('planId'))), True)


class SheetExport(APIView):
    def get(self, request, kind, pk):
        from .sheet_export import document
        from ...documents.production_excel import export_response
        ctx = context(request)
        ctx.require_business()
        with consistent_read():
            frozen = document(ctx, kind, pk)
        return export_response(frozen)


class Resources(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.Resource, request)
        ctx.require_business()
        get_object_or_404(APSResource, pk=pk)
        return response(s.execute(ctx, f'resource:{pk}', data, lambda: s.save_resource(ctx, pk, data)), True)


class Calendars(APIView):
    def get(self, request):
        context(request).require_business()
        data = inputs.Query(data=request.query_params)
        data.is_valid(raise_exception=True)
        start, end = q.window(data.validated_data)
        from ...audit.models import BusinessAction
        with consistent_read():
            facts = q.CapacityFacts(start, end)
            return response({
                'items': [{'id': str(x.pk), 'resourceId': str(x.resource_id), 'date': x.date, 'staff': x.staff, 'dailyHours': x.daily_hours, 'reason': x.reason} for x in APSCalendarDay.objects.filter(date__range=(start, end))],
                'days': [{'date': day, 'workshop': code, 'available': facts.available(code, day)} for day in q.dates(start, end) for code in q.CODES],
                'history': list(BusinessAction.objects.filter(object_type='aps_resource').order_by('-created_at', '-id').values('id', 'object_id', 'action', 'effective_user_id', 'created_at', 'detail')[:50]),
            })

    def post(self, request):
        ctx, data = context(request), validated(inputs.Day, request)
        ctx.require_business()
        get_object_or_404(APSResource, pk=data['resourceId'])
        return response(s.execute(ctx, 'calendar', data, lambda: s.save_day(ctx, data)), True)


class Transfers(APIView):
    def get(self, request):
        context(request).require_business()
        from ...shared.views import page_response
        return page_response(request, APSTransfer.objects.order_by('-created_at', 'id'), s.transfer_row)

    def post(self, request, pk=None):
        ctx, data = context(request), validated(inputs.Transfer, request)
        ctx.require_business()
        if pk:
            get_object_or_404(APSTransfer, pk=pk)
        get_object_or_404(APSResource, pk=data['sourceId'])
        get_object_or_404(APSResource, pk=data['targetId'])
        return response(s.execute(ctx, f'transfer:{pk}', data, lambda: s.save_transfer(ctx, pk, data)), True)


class TransferPreview(APIView):
    def post(self, request):
        ctx, data = context(request), validated(inputs.TransferPreview, request)
        ctx.require_business()
        get_object_or_404(APSResource, pk=data['sourceId'])
        get_object_or_404(APSResource, pk=data['targetId'])
        if data.get('transferId'):
            get_object_or_404(APSTransfer, pk=data['transferId'])
        with consistent_read():
            return response(s.preview_transfer(ctx, data), True)


class Plans(APIView):
    def get(self, request, pk=None):
        context(request).require_business()
        if pk:
            return response(s.plan_row(get_object_or_404(APSPlan, pk=pk), True), True)
        from ...shared.views import page_response
        query = APSPlan.objects.all()
        if request.query_params.get('q'):
            query = query.filter(name__icontains=request.query_params['q'])
        return page_response(request, query.order_by('-created_at', 'id'), s.plan_row)

    def post(self, request, pk=None):
        ctx, data = context(request), validated(inputs.Plan, request)
        return response(s.execute(ctx, f'plan:{pk}', data, lambda: s.save_plan(ctx, pk, data)), True)


class PlanAction(APIView):
    def post(self, request, pk, action):
        require(action in ('auto', 'publish'), '操作不存在', status=404)
        ctx, data = context(request), validated(inputs.Action, request)
        ctx.require_business()
        get_object_or_404(APSPlan, pk=pk)
        def run():
            plan = s.plan_for(pk)
            check_version(plan, data['expectedVersion'])
            require(plan.status == 'draft', '已发布方案不可修改', status=409)
            if action == 'auto':
                return s.auto_schedule(ctx, plan, data)
            return s.publish(ctx, plan, data)
        return response(s.execute(ctx, f'{action}:{pk}', data, run), True)


class Exceptions(APIView):
    def post(self, request, pk=None):
        ctx, data = context(request), validated(inputs.ExceptionInput, request)
        ctx.require_business()
        if pk:
            get_object_or_404(APSException, pk=pk)
        if data['resourceId']:
            get_object_or_404(APSResource, pk=data['resourceId'])
        return response(s.execute(ctx, f'exception:{pk}', data, lambda: s.save_exception(ctx, pk, data)), True)
