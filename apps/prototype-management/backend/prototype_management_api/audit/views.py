"""Read-only, administrator-only merge of local and upstream audit streams."""
import heapq
import json
import uuid
from itertools import islice
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_aware
from rest_framework.decorators import api_view, authentication_classes
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from ..shared.authentication import PlatformAuthentication, raw_request
from ..school.views import authorize, forward
from .models import AuditLog
from .presentation import AUDIT_OBJECT_TYPE_CHOICES, AUDIT_ACTION_CHOICES, audit_action_label, audit_object_type_label, operation_text
from .query import filtered


def serialize(item, detail=False):
    fields = list(dict.fromkeys([*item.before_values, *item.after_values]))
    result = {"id": f"internal:{item.pk}", "objectType": item.object_type, "objectId": item.object_id,
        "objectLabel": item.object_label_snapshot, "objectTypeLabel": audit_object_type_label(item.object_type),
        "action": item.action, "actionLabel": audit_action_label(item.action), "operationText": operation_text(item),
        "summary": item.summary, "subjectUserId": item.subject_user_id, "subjectName": item.subject_name_snapshot,
        "actorUserId": item.actor_user_id, "actorName": item.actor_name_snapshot, "sourceSystem": "prototype-management",
        "detailVersion": item.detail_version, "changedFields": fields, "changeCount": len(fields),
        "requestId": item.request_id, "createdAt": item.created_at.isoformat()}
    if detail:
        result.update(beforeValues=item.before_values, afterValues=item.after_values)
    return result


def upstream(request, resource, params=None):
    response = forward(raw_request(request), resource, "admin", method="GET", query_params=params or {}, include_query=False)
    if response.status_code != 200:
        error = APIException("学校业务日志暂时无法读取，请稍后重试；当前结果未完整加载。")
        error.status_code = response.status_code if response.status_code in {403, 404} else 503
        raise error
    try:
        result = json.loads(response.content)
        if not isinstance(result, dict):
            raise ValueError()
        if resource == "audit/options":
            for field in ("objectTypes", "actions"):
                if not isinstance(result.get(field), list) or any(not isinstance(row, dict) or not isinstance(row.get("value"), str) or not isinstance(row.get("label"), str) for row in result[field]):
                    raise ValueError()
        else:
            if resource == "audit":
                if (not isinstance(result.get("items"), list) or type(result.get("total")) is not int or result["total"] < 0
                        or type(result.get("totalPages")) is not int or result["totalPages"] < 1):
                    raise ValueError()
                rows = result["items"]
            else:
                rows = [result]
            for row in rows:
                uuid.UUID(row["id"])
                timestamp = parse_datetime(row["createdAt"])
                if timestamp is None or not is_aware(timestamp):
                    raise ValueError()
        return result
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
        error = APIException("学校业务日志返回格式无效，请稍后重试。")
        error.status_code = 502
        raise error


def sort_key(item):
    origin, identity = item["id"].split(":", 1)
    return (parse_datetime(item["createdAt"]), 1 if origin == "internal" else 0,
            int(identity) if origin == "internal" else uuid.UUID(identity).int)


@api_view(["GET"])
@authentication_classes([PlatformAuthentication])
def audit(request, event_id=None):
    _, denied = authorize(raw_request(request))
    if denied is not None:
        return denied
    if event_id == "options":
        data = upstream(request, "audit/options")
        for field, choices in [("objectTypes", AUDIT_OBJECT_TYPE_CHOICES), ("actions", AUDIT_ACTION_CHOICES)]:
            merged = {row["value"]: row for row in data[field]}
            merged.update({k: {"value": k, "label": v} for k, v in choices})
            data[field] = list(merged.values())
        return Response(data)
    if event_id:
        try:
            origin, identifier = event_id.split(":", 1)
            if origin == "internal" and identifier.isdigit():
                return Response(serialize(get_object_or_404(AuditLog, pk=int(identifier)), True))
            if origin == "school":
                identifier = str(uuid.UUID(identifier))
                result = upstream(request, f"audit/{identifier}")
                result["id"] = f"school:{identifier}"
                return Response(result)
        except (ValueError, TypeError):
            pass
        from rest_framework.exceptions import NotFound
        raise NotFound("日志不存在。")
    from ..shared.exceptions import DomainError
    try:
        local, cutoff = filtered(AuditLog.objects.all(), request.query_params, label_field="object_label_snapshot")
    except ValidationError as exc:
        values = list(exc.detail.values()) if isinstance(exc.detail, dict) else [exc.detail]
        raise DomainError(" ".join(str(v) for v in values), code="INVALID_AUDIT_FILTER")
    try:
        page = int(request.query_params.get("page", 1))
        size = int(request.query_params.get("pageSize", 20))
    except (ValueError, TypeError):
        raise ValidationError({"page": "分页参数必须为整数。"})
    if page < 1 or not 1 <= size <= 100:
        raise ValidationError({"page": "页码必须为正整数，每页数量为 1–100。"})
    params = {k: request.query_params[k] for k in ("search", "actor", "objectType", "action", "createdFrom", "createdTo") if request.query_params.get(k)}
    params.update(asOf=cutoff, pageSize=100, page=1)
    first = upstream(request, "audit", params)
    total = local.count() + first["total"]

    def source_stream():
        data = first
        for index in range(1, data["totalPages"] + 1):
            if index > 1:
                data = upstream(request, "audit", {**params, "page": index})
            for item in data["items"]:
                yield {**item, "id": "school:" + item["id"]}

    # Merge ordered streams before slicing. Never concatenate their current pages.
    stream = heapq.merge((serialize(row) for row in local.iterator(chunk_size=100)), source_stream(), key=sort_key, reverse=True)
    return Response({"items": list(islice(stream, (page - 1) * size, page * size)), "total": total,
        "page": page, "pageSize": size, "totalPages": max(1, (total + size - 1) // size), "asOf": cutoff})
