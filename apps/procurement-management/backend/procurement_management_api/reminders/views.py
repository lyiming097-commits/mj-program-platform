import csv
import io
import json
from django.http import HttpResponse
from rest_framework.views import APIView
from ..access.queries import context
from ..shared.errors import require
from ..shared.pagination import DomainPagination
from ..shared.views import item_response, validated
from . import queries, services
from .permissions import reminder_for
from .serializers import CreateInput, CompleteInput, ListInput, TargetInput


def query_input(request):
    serializer = ListInput(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class Collection(APIView):
    def get(self, request):
        ctx, data = context(request), query_input(request)
        pager = DomainPagination()
        rows = pager.paginate_queryset(queries.filtered_query(ctx, data), request)
        response = pager.get_paginated_response([queries.reminder_detail(row, ctx) for row in rows])
        response.data["filters"] = queries.filter_options(ctx, data)
        response.data["scopeCounts"] = queries.scope_counts(ctx, data)
        return response

    def post(self, request):
        if request.content_type.startswith("multipart/"):
            require(not (set(request.data) - {"payload", "files"}), "不允许额外的上传字段")
            try:
                payload = json.loads(request.data.get("payload", ""))
            except (ValueError, TypeError):
                require(False, "payload 必须为有效 JSON 对象")
            files = request.FILES.getlist("files")
        else:
            payload, files = request.data, []
        serializer = CreateInput(data=payload)
        serializer.is_valid(raise_exception=True)
        ctx = context(request)
        result = services.create(ctx, serializer.validated_data, files)
        return item_response(queries.reminder_detail(result, ctx), status=201)


class Detail(APIView):
    def get(self, request, pk):
        ctx = context(request)
        return item_response(queries.reminder_detail(reminder_for(ctx, pk), ctx))


class Complete(APIView):
    def post(self, request, pk):
        ctx = context(request)
        return item_response(queries.reminder_detail(services.complete(ctx, pk, validated(CompleteInput, request)), ctx))


class Summary(APIView):
    def get(self, request):
        return item_response(queries.summary(context(request), query_input(request)))


class Options(APIView):
    def get(self, request):
        serializer = TargetInput(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return item_response(queries.options(context(request), serializer.validated_data))


class Export(APIView):
    def get(self, request):
        ctx, data = context(request), query_input(request)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["任务编号", "采购单号", "采购需求", "供应商", "节点", "发起人", "接收人", "催办内容", "要求办结", "状态", "创建时间", "办结时间", "办结说明"])
        for reminder in queries.filtered_query(ctx, data):
            row = queries.reminder_detail(reminder, ctx)
            values = [row["number"], row["targetNumber"], row["targetTitle"], row["supplierName"], row["nodeLabel"],
                      row["senderName"], row["recipientName"], row["content"], row["dueDate"] or "",
                      "已办结" if row["status"] == "done" else "未办结", row["createdAt"], row["completedAt"] or "", row["completionNote"]]
            writer.writerow(["'" + str(value) if str(value).lstrip().startswith(("=", "+", "-", "@")) else value for value in values])
        response = HttpResponse("\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="procurement-reminders.csv"'
        response["Cache-Control"] = "private, no-store"
        return response
