import csv
import io
from decimal import Decimal
from django.http import HttpResponse
from rest_framework.views import APIView
from ..access.queries import context
from ..shared.views import page_response, item_response
from .order_board import orders
from . import planning
from .task_services import task_for


class Orders(APIView):
    def get(self, request):
        rows, counts = orders(context(request), request.query_params)
        response = page_response(request, rows, lambda x:x)
        response.data['counts'] = counts
        return response


class IssueContext(APIView):
    def get(self, request, pk):
        from ..production.queries import visible_production
        from ..shared.errors import require
        from .process_routes import issue_context
        ctx = context(request)
        obj = visible_production(ctx).filter(pk=pk).first()
        require(obj, '生产任务不存在或无权访问', status=404)
        return item_response(issue_context(obj))


class ScheduleContext(APIView):
    def get(self, request, pk):
        ctx = context(request)
        return item_response(planning.context(ctx, task_for(ctx, pk)))


class Export(APIView):
    def get(self, request):
        rows, _ = orders(context(request), request.query_params)
        output = io.StringIO()
        output.write('\ufeff')
        writer = csv.writer(output)
        workshop = request.query_params.get('workshop', 'sheet')
        from .configuration import NAMES as labels
        writer.writerow(['车间','生产顺序编号','计划生产开始日期','计划生产结束日期','订单编号','客户','产品','生产任务','编码','数量','预计完成时间','当前状态','生产时间测算']+(['预计完成天数'] if workshop=='assembly' else []))
        index = 0
        for group in rows:
            for task in group['tasks']:
                index += 1
                writer.writerow([labels[workshop],index,task.get('plannedDate') or '', task.get('plannedEndDate') or '', group['number'],group['customer'],
                    '、'.join(x['name'] for x in task['products']), task['itemName'], task['itemCode'],f"{format(Decimal(task['quantity']).normalize(), 'f')} {task['unit']}",task.get('orderEstimatedFinish') or '整单排完后计算',
                    {'pending':'齐料待生产','scheduled':'齐料待生产','running':'生产中','done':'生产完成','handed_off':'交接完毕'}.get(task['status'], task.get('sourceStatus',{}).get('label','未记录')),{'none':'尚未填写计划','partial':'部分排单','full':'确定生产时间'}.get(task.get('scheduleState'),'未记录')]
                    +([task.get('statistics',{}).get('processingDays','')] if workshop=='assembly' else []))
        response = HttpResponse(output.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = "attachment; filename=workshop-schedule.csv; filename*=UTF-8''%E8%BD%A6%E9%97%B4%E6%8E%92%E5%8D%95.csv"
        return response
