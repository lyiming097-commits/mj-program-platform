"""Count one customer visit per employee and local calendar day."""

import hashlib
import json
from copy import copy
from collections.abc import Mapping
from zoneinfo import ZoneInfo

from django.utils.dateparse import parse_datetime


def _value(visit, field):
    return visit.get(field) if isinstance(visit, Mapping) else getattr(visit, field, "")


def visit_participants(visit) -> list[dict]:
    """The immutable registrar is first; legacy visits have one participant."""
    registrar_id = str(_value(visit, "visitor_user_id") or "").strip()
    registrar_name = str(_value(visit, "visitor") or "").strip()
    ids = [registrar_id] if registrar_id else []
    raw_ids = _value(visit, "participant_user_ids") or []
    raw_names = _value(visit, "participants") or []
    names = dict(zip(raw_ids, raw_names))
    for user_id in raw_ids:
        user_id = str(user_id or "").strip()
        if user_id and user_id not in ids:
            ids.append(user_id)
    return [{"userId": user_id, "name": registrar_name if user_id == registrar_id else str(names.get(user_id) or user_id)}
            for user_id in ids] or [{"userId": "", "name": registrar_name}]


def participant_query(queryset, user_ids):
    from django.db import connection
    from django.db.models import Q
    ids = {str(value).strip() for value in user_ids if str(value).strip()}
    query = Q(visitor_user_id__in=ids)
    if connection.features.supports_json_field_contains:
        for user_id in ids:
            query |= Q(participant_user_ids__contains=[user_id])
    elif ids:
        matching_ids = [pk for pk, participants in queryset.order_by().values_list("pk", "participant_user_ids")
                        if isinstance(participants, list) and ids.intersection(participants)]
        query |= Q(pk__in=matching_ids)
    return query


def visit_local_date(value) -> str:
    text = str(value or "").strip()
    try:
        parsed = parse_datetime(text)
    except ValueError:
        return text[:10]
    if parsed is not None and parsed.tzinfo is not None:
        return parsed.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
    return text[:10]


def visit_local_time(value) -> str:
    """Keep legacy local strings; normalize explicit offsets at the API boundary."""
    text = str(value or "").strip()
    try:
        parsed = parse_datetime(text)
    except ValueError:
        return text  # Field validation reports an invalid calendar date.
    if parsed is not None and parsed.tzinfo is not None:
        return parsed.astimezone(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None).isoformat(sep=" ")
    return text


def daily_customer_visit_key(visit, employee_user_id=None) -> str:
    def value(field):
        raw = visit.get(field) if isinstance(visit, Mapping) else getattr(visit, field, "")
        return str(raw or "").strip()

    user_id = str(employee_user_id or value("visitor_user_id")).strip()
    employee = ["id", user_id] if user_id else ["name", value("visitor")]
    if value("customer_id"):
        customer = ["id", value("customer_id")]
    elif value("customer_name"):
        customer = ["name", value("customer_name")]
    else:
        customer = ["visit", value("visit_id")]
    # CrmVisit stores start_time in the platform's local YYYY-MM-DD format.
    identity = [employee, visit_local_date(value("start_time")), customer]
    return hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()


def serialize_visit_participants(visit):
    return [{**person, "dailyCustomerVisitKey": daily_customer_visit_key(visit, person["userId"])}
            for person in visit_participants(visit)]


def effective_visits(visits):
    """Project each participant for reporting without changing the stored visit."""
    seen = set()
    result = []
    for visit in visits:
        for person in visit_participants(visit):
            key = daily_customer_visit_key(visit, person["userId"])
            if key in seen:
                continue
            seen.add(key)
            row = copy(visit)
            row.visitor_user_id = person["userId"]
            row.visitor = person["name"]
            if hasattr(visit, "_crm_participant_departments"):
                row._crm_departments = visit._crm_participant_departments.get(person["userId"], [])
            elif person["userId"] != visit.visitor_user_id:
                row._crm_departments = []
            result.append(row)
    return result
