from datetime import datetime, time, timedelta
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework.exceptions import ValidationError


def filtered(queryset, params, *, label_field="object_label"):
    for parameter, field in [("objectType", "object_type"), ("action", "action")]:
        if params.get(parameter):
            queryset = queryset.filter(**{field: params[parameter]})
    if params.get("search", "").strip():
        value = params["search"].strip()
        queryset = queryset.filter(Q(summary__icontains=value) | Q(**{label_field + "__icontains": value}) | Q(object_id__icontains=value))
    if params.get("actor", "").strip():
        value = params["actor"].strip()
        name_field = "actor_name_snapshot" if label_field.endswith("snapshot") else "actor_name"
        queryset = queryset.filter(Q(**{name_field + "__icontains": value}) | Q(actor_user_id__icontains=value))
    dates = {}
    for key in ("createdFrom", "createdTo"):
        if params.get(key):
            try:
                parsed = parse_date(params[key])
            except (ValueError, TypeError):
                parsed = None
            if parsed is None:
                raise ValidationError({key: "日期格式必须为 YYYY-MM-DD。"})
            dates[key] = parsed
    if len(dates) == 2 and dates["createdFrom"] > dates["createdTo"]:
        raise ValidationError({"createdTo": "结束日期不能早于开始日期。"})
    for key, value in dates.items():
        if key == "createdTo":
            if value.year == 9999:
                raise ValidationError({key: "结束日期超出可用范围。"})
            value += timedelta(days=1)
        boundary = timezone.make_aware(datetime.combine(value, time.min), timezone.get_current_timezone())
        queryset = queryset.filter(**{"created_at__gte" if key == "createdFrom" else "created_at__lt": boundary})
    cutoff = params.get("asOf")
    if cutoff:
        try:
            cutoff = parse_datetime(cutoff)
        except (ValueError, TypeError):
            cutoff = None
        if cutoff is None or timezone.is_naive(cutoff):
            raise ValidationError({"asOf": "查询时间必须包含时区。"})
    else:
        cutoff = timezone.now()
    return queryset.filter(created_at__lte=cutoff).order_by("-created_at", "-id"), cutoff.isoformat()
