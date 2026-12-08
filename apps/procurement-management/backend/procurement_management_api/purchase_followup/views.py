import csv
import io
import re
from itertools import chain
from django.http import StreamingHttpResponse
from django.db import connection
from rest_framework.response import Response
from rest_framework.views import APIView
from ..access.queries import context
from ..settings.resolver import settings_read_scope
from ..shared.views import validated
from ..shared.errors import require
from ..workbench.list_rules import natural_key, text
from .query import QueryInput, read, FIELDS, display

class QueryView(APIView):
    def post(self, request):
        params = validated(QueryInput, request)
        with settings_read_scope():
            result, _, _ = read(context(request), params)
        return Response(result)

class FilterOptionsView(APIView):
    def post(self, request):
        params = validated(QueryInput, request)
        require(params["field"], "请选择候选字段")
        if connection.vendor=='postgresql':
            from .sql_query import filter_options
            return Response(filter_options(context(request),params))
        with settings_read_scope():
            _, _, candidates = read(context(request), params)
        values = sorted({str(r.get(params["field"]) or "") for r in candidates}, key=natural_key)
        values = [v for v in values if text(params["optionQuery"]) in text(v)]
        start = (params["optionPage"] - 1) * 50
        return Response(dict(ok=True, items=[dict(value=v,label=v or "未填写") for v in values[start:start+50]], total=len(values), page=params["optionPage"],pageSize=50))

class ExportView(APIView):
    def post(self, request):
        params = validated(QueryInput, request)
        ctx=context(request)
        if connection.vendor=='postgresql':
            from .sql_query import export_rows
            chunks=export_rows(ctx,params)
        else:
            with settings_read_scope():
                _, rows, _ = read(ctx, params)
            chunks=iter([rows])
        labels = {**FIELDS, **(dict(id="委外合同 / 加工件", received="回库进度", due="计划与预计回库", purpose="关联任务") if params["kind"] == "outsource" else {})}
        excluded = {"action", "taskId"} | ({"inspection"} if params["kind"] == "outsource" else set())
        columns = params["columns"] or [k for k in FIELDS if k not in excluded]
        def cell(value):
            value = str(value if value is not None else "")
            return "'" + value if re.match(r"^[\s\ufeff]*[=+@-]",value) or value[:1] in ["\t","\r","\n"] else value
        def stream():
            output = io.StringIO(); writer = csv.writer(output)
            try:
                # Read first chunk before headers, so authorization/query errors stay JSON.
                first=next(chunks,[])
                writer.writerow([labels[k] for k in columns])
                prefix='\ufeff'
                for batch in chain([first],chunks):
                    for row in batch:
                        values=display(row)
                        writer.writerow([cell(values.get(k,'')) for k in columns])
                    yield prefix+output.getvalue()
                    prefix=''
                    output.seek(0);output.truncate(0)
            finally:
                close=getattr(chunks,'close',None)
                if close:close()
        from ..inventory.warehouse_summary import PrefetchedExport
        response = StreamingHttpResponse(PrefetchedExport(stream()), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="purchase-followup.csv"'
        return response
