from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.exceptions import ValidationError

from .models import AuditLog


class AuditService:
    @staticmethod
    def _date_boundary(value, field_name: str):
        raw_value = str(value or "").strip()
        if not raw_value:
            return None
        parsed = parse_date(raw_value)
        if parsed is None:
            raise ValidationError({field_name: "日期格式必须为 YYYY-MM-DD"})
        return timezone.make_aware(
            datetime.combine(parsed, time.min),
            timezone.get_current_timezone(),
        )

    @staticmethod
    def queryset(filters=None, *, queryset=None):
        filters = filters or {}
        if queryset is None:
            queryset = AuditLog.objects.all()
        combined_identity = None
        if filters.get("objectType") in {"requirement", "software_defect"} and str(filters.get("objectId", "")).isdigit():
            from ..requirements.models import RequirementIdentity
            field = "hardware_id" if filters["objectType"] == "requirement" else "software_id"
            combined_identity = RequirementIdentity.objects.filter(**{field: filters["objectId"]}).first()
        if combined_identity:
            queryset = queryset.filter(Q(object_type="requirement", object_id=str(combined_identity.hardware_id))
                                       | Q(object_type="software_defect", object_id=str(combined_identity.software_id)))
        elif filters.get("objectType"):
            queryset = queryset.filter(object_type=filters["objectType"])
        if filters.get("objectId") and not combined_identity:
            queryset = queryset.filter(object_id=filters["objectId"])
        if filters.get("subjectUserId"):
            queryset = queryset.filter(subject_user_id=filters["subjectUserId"])
        if filters.get("actor"):
            actor = str(filters["actor"]).strip()
            queryset = queryset.filter(
                Q(actor_user_id__icontains=actor) | Q(actor_name_snapshot__icontains=actor)
            )
        if filters.get("action"):
            queryset = queryset.filter(action=filters["action"])
        if filters.get("search"):
            search = str(filters["search"]).strip()
            queryset = queryset.filter(
                Q(summary__icontains=search)
                | Q(object_label_snapshot__icontains=search)
                | Q(object_id__icontains=search)
                | Q(object_type__icontains=search)
                | Q(action__icontains=search)
            )
        created_from = AuditService._date_boundary(filters.get("createdFrom"), "createdFrom")
        if created_from is not None:
            queryset = queryset.filter(created_at__gte=created_from)
        created_to = AuditService._date_boundary(filters.get("createdTo"), "createdTo")
        if created_to is not None:
            queryset = queryset.filter(created_at__lt=created_to + timedelta(days=1))
        return queryset.order_by("-created_at", "-id")
