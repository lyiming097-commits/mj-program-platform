"""Read-only POST endpoints; queries do not preview BOMs or synchronize stock."""
import csv
import io
import re

from django.http import StreamingHttpResponse
from rest_framework.response import Response
from rest_framework.views import APIView

from ..access.queries import context
from ..settings.resolver import settings_read_scope
from ..shared.views import validated
from ..shared.errors import require
from .list_inputs import ListQueryInput, WORKFLOW_FIELDS
from .list_query import read
from .list_rules import natural_key, text


class ListQueryView(APIView):
    def post(self, request):
        params = validated(ListQueryInput, request)
        with settings_read_scope():
            result, _, _ = read(context(request), params)
        return Response(result)


class FilterOptionsView(APIView):
    def post(self, request):
        params = validated(ListQueryInput, request)
        require(params["field"], "请选择候选字段")
        with settings_read_scope():
            ctx = context(request)
            _, _, candidates = read(ctx, params)
        if params["mode"] == "workflow" and params["field"] == "ledgerId":
            names = {row["ledgerId"]: row["ledgerName"] for row in candidates}
            values = sorted(names, key=lambda key: (natural_key(names[key]), key))
            values = [key for key in values if text(params["optionQuery"]) in text(names[key]) or text(params["optionQuery"]) in key]
            start, size = (params["optionPage"] - 1) * 50, 50
            return Response({"ok": True, "items": [{"value": key, "label": names[key]} for key in values[start:start + size]],
                             "total": len(values), "page": params["optionPage"], "pageSize": size})
        values = {str(row.get(params["field"]) if row.get(params["field"]) is not None else "") for row in candidates}
        if params["mode"] == "workflow" and params["field"] == "delivery":
            values.update(["正常", "逾期", "已交付", "已完成", "交期待确认"])
        values = sorted(values, key=natural_key)
        term = text(params["optionQuery"])
        if params['mode'] == 'progress' and params['field'] in {'business','sales','buyer','technical'}:
            # Retain name-valued rules and historic names, adding directory ID/pinyin
            # search only for people already represented in the authorized results.
            normalize = lambda value: re.sub(r"[\s'’\-]+", "", text(value))
            matching = set()
            for person in ctx.employees:
                name = person.get('name') or person.get('rawName') or str(person.get('userId') or '')
                if any(normalize(term) in normalize(person.get(key) or '') for key in
                       ['name','rawName','userId','pinyin','pinyinInitials']):
                    matching.add(name)
            values = [v for v in values if term in text(v) or v in matching]
        else:
            values = [v for v in values if term in text(v)]
        start, size = (params["optionPage"] - 1) * 50, 50
        return Response({"ok": True, "items": [{"value": v, "label": v or "未填写"} for v in values[start:start + size]], "total": len(values), "page": params["optionPage"], "pageSize": size})


class ListExportView(APIView):
    def post(self, request):
        params = validated(ListQueryInput, request)
        with settings_read_scope():
            _, rows, _ = read(context(request), params)
        columns = params["columns"] or list(WORKFLOW_FIELDS if params["mode"] == "workflow" else params["definitions"])
        labels = WORKFLOW_FIELDS if params["mode"] == "workflow" else {key: params["table"].get("labels", {}).get(key) or definition.get("label", key) for key, definition in params["definitions"].items()}
        def cell(value):
            value = str(value if value is not None else "")
            return "'" + value if value[:1] in ["=", "+", "-", "@", "\t", "\r", "\n"] or re.match(r"^[\s\ufeff]*[=+@-]",value) else value
        def stream():
            output = io.StringIO()
            writer = csv.writer(output)
            yield "\ufeff"
            for values in [[cell(labels.get(key, key)) for key in columns]]:
                writer.writerow(values)
                yield output.getvalue()
                output.seek(0); output.truncate(0)
            for row in rows:
                writer.writerow([cell(row.get(key)) for key in columns])
                yield output.getvalue()
                output.seek(0); output.truncate(0)
        response = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="procurement-workbench.csv"'
        return response
