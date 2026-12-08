"""Bounded DISTINCT candidates; never serialize list records or historic JSON."""
from django.db.models import Q
from rest_framework import serializers
from rest_framework.response import Response


def filter_options(request, rows, *, value_field, label_field=None, description_field=None):
    label_field = label_field or value_field
    page = serializers.IntegerField(min_value=1).run_validation(request.query_params.get("optionPage", 1))
    size = serializers.IntegerField(min_value=1, max_value=100).run_validation(request.query_params.get("pageSize", 50))
    term = serializers.CharField(max_length=200, allow_blank=True).run_validation(request.query_params.get("optionQuery", ""))
    rows = rows.prefetch_related(None).order_by()
    if term:
        condition = Q(**{f"{label_field}__icontains": term})
        # UUID fields cannot be searched with arbitrary text on every DB backend.
        if value_field != label_field:
            from django.db.models.functions import Cast
            from django.db.models import CharField
            rows = rows.alias(_candidate_id=Cast(value_field, CharField()))
            condition |= Q(_candidate_id__icontains=term)
        rows = rows.filter(condition)
    fields = list(dict.fromkeys([value_field, label_field] + ([description_field] if description_field else [])))
    values = rows.exclude(**{f"{value_field}__isnull": True}).values(*fields).distinct().order_by(label_field, value_field)
    total = values.count()
    items = [{"value": str(row[value_field]), "label": str(row[label_field] or "未填写"), **({"description":str(row[description_field] or "")} if description_field else {})} for row in values[(page-1)*size:page*size]]
    return Response({"ok": True, "items": items, "total": total, "page": page, "pageSize": size})
