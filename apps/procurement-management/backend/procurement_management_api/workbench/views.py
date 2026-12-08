import csv
import io
import json
from pathlib import Path
from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from ..access.queries import context
from ..tasks.models import TaskProduct
from ..access.reserve_scope import products as visible_products
from ..shared.views import page_response, item_response, validated
from ..shared.serializers import record, CommandSerializer
from .queries import filtered_tasks, product_projection, technical_projection, summary
from .serializers import FIELDS, ProgressViewInput, ProgressViewUpdate, PreferenceInput
from .models import ProgressView, UserWorkspacePreference
from .services import save_view, save_preference, delete_view
from ..shared.errors import require
from .list_views import ListExportView


class WorkbenchView(APIView):
    def get(self, request, mode="progress"):
        ctx = context(request)
        query = filtered_tasks(ctx, request.query_params)
        if mode == "summary":
            return item_response(summary(query))
        if mode == "technical":
            return page_response(
                request, query.exclude(execution_mode="direct_purchase"), lambda obj: technical_projection(obj, ctx)
            )
        if mode in ["workflow", "plan"]:
            from ..access.permissions import task_purchases
            return page_response(
                request,
                query,
                lambda obj: {
                    **record(
                        obj, exclude=()
                    ),
                    "purchases": [str(pk) for pk in task_purchases(ctx, obj).values_list('pk', flat=True)],
                },
            )
        products = visible_products(ctx, TaskProduct.objects.filter(task__in=query)).select_related("task")
        return page_response(
            request, products, lambda obj: product_projection(obj, ctx)
        )


class ExportView(ListExportView):
    def get(self, request):
        ctx = context(request)
        products = visible_products(ctx, TaskProduct.objects.filter(
            task__in=filtered_tasks(ctx, request.query_params)
        )).select_related("task")
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["任务 ID"] + [x["label"] for x in FIELDS])

        def cell(value):
            if value is None:
                return ""
            value = str(value)
            return (
                "'" + value if value[:1] in ["=", "+", "-", "@", "\t", "\r"] else value
            )

        for product in products.iterator(chunk_size=200):
            row = product_projection(product, ctx)
            writer.writerow([row["taskId"]] + [cell(row[x["key"]]) for x in FIELDS])
        response = HttpResponse(
            "\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8"
        )
        response["Content-Disposition"] = (
            'attachment; filename="procurement-progress.csv"'
        )
        return response


class ProgressViewCollection(APIView):
    def get(self, request, pk=None):
        ctx = context(request)
        ctx.require_business()
        query = ProgressView.objects.filter(user_id=ctx.user_id)
        if pk:
            obj = query.filter(pk=pk).first()
            require(obj, "视图不存在或无权访问", code="NOT_FOUND", status=404)
            return item_response(record(obj))
        return page_response(request, query)

    def post(self, request, pk=None):
        if pk is not None:
            return self.http_method_not_allowed(request)
        return item_response(
            record(save_view(context(request), validated(ProgressViewInput, request))),
            status=201,
        )

    def put(self, request, pk=None):
        if pk is None:
            return self.http_method_not_allowed(request)
        return item_response(
            record(
                save_view(context(request), validated(ProgressViewUpdate, request), pk)
            )
        )

    def delete(self, request, pk=None):
        if pk is None:
            return self.http_method_not_allowed(request)
        delete_view(context(request), pk, validated(CommandSerializer, request))
        return Response({"ok": True, "item": None})


class ProgressConfigView(APIView):
    def get(self, request):
        context(request).require_business()
        presets = json.loads(
            (Path(__file__).parent / "data/progress-presets.json").read_text()
        )
        return item_response({"fields": FIELDS, "presets": presets})


class PreferenceView(APIView):
    def get(self, request):
        ctx = context(request)
        ctx.require_business()
        return page_response(
            request, UserWorkspacePreference.objects.filter(user_id=ctx.user_id)
        )

    def put(self, request):
        return item_response(
            record(
                save_preference(context(request), validated(PreferenceInput, request))
            )
        )
