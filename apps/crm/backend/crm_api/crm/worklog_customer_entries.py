"""Desktop customer/day registrations; old visit-bound records remain intact."""
from copy import deepcopy
import hashlib
import json
from zoneinfo import ZoneInfo
from django.utils.dateparse import parse_datetime

from ..models import CrmWorkLogCustomerRegistration, CrmWorkLogVisitDetail


def customer_key(item):
    customer_id = str(item.get("customerId") or "").strip()
    return "id:" + customer_id if customer_id else "name:" + str(item.get("customerName") or "").strip()


def preview_id(key):
    return "customer-entry-" + hashlib.sha256(key.encode()).hexdigest()[:32]


def checkin_fields(sources):
    """Use real checkins, never editable legacy diary fields, for visit metadata."""
    def local_time(row):
        value = row.get("sourceStartTime", "")
        parsed = parse_datetime(value)
        if parsed and parsed.tzinfo:
            parsed = parsed.astimezone(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None)
        return parsed.isoformat() if parsed else value

    ordered = sorted(sources, key=local_time)
    selected = ordered[min(1, len(ordered) - 1)]
    participants, seen = [], set()
    for source in ordered:
        for person in source.get("sourceParticipants", []):
            key = person.get("userId") or person.get("name")
            if key and key not in seen:
                seen.add(key)
                participants.append(deepcopy(person))
    return {
        "sourceVisitId": selected["sourceVisitId"],
        "startTime": selected.get("sourceStartTime", ""),
        "endTime": selected.get("sourceEndTime", ""),
        "city": " / ".join(dict.fromkeys(value for value in [selected.get("sourceProvince"), selected.get("sourceCity")] if value)),
        "address": selected.get("place", ""),
        "location": deepcopy(selected.get("sourceLocation", {})),
        "participants": participants,
        "companions": "、".join(person.get("name") or person["userId"] for person in participants),
    }


def apply_checkin_fields(item, sources):
    info = checkin_fields(sources)
    item.update(customer_name=sources[0].get("customerName", ""),
                original_customer_name=sources[0].get("customerName", ""),
                source_start_time=info["startTime"], source_end_time=info["endTime"],
                place=info["address"], is_new_customer=False)
    if item.get("entry_details") is not None:
        item["entry_details"].update(city=info["city"], companions=info["companions"])


def _checkin_summary(source):
    """Serialize the read-only fields shown under a customer in the desktop log.

    Keep this deliberately small: the customer/day registration remains the
    editable record, while each source visit contributes only its identity,
    customer name, location and photos.  Purpose/remarks stay on the legacy
    visit payload and are not copied into this summary.
    """
    photos = source.get("photos")
    return {
        "id": str(source.get("sourceVisitId") or ""),
        "sourceVisitId": str(source.get("sourceVisitId") or ""),
        "customerName": str(source.get("customerName") or ""),
        "place": str(source.get("place") or ""),
        "photos": deepcopy(photos) if isinstance(photos, list) else [],
        "sourceStartTime": str(source.get("sourceStartTime") or ""),
    }


def merge_values(left, right):
    """Combine legacy notes without discarding differing text or structured rows."""
    if not left:
        return deepcopy(right)
    if not right or left == right:
        return deepcopy(left)
    if isinstance(left, dict) and isinstance(right, dict):
        result = deepcopy(left)
        for key, value in right.items():
            result[key] = merge_values(result.get(key), value)
        return result
    if isinstance(left, list) and isinstance(right, list):
        result = deepcopy(left)
        seen = {json.dumps(row, sort_keys=True, ensure_ascii=False) for row in result}
        used_ids = {row.get("id") for row in result if isinstance(row, dict)}
        for row in right:
            signature = json.dumps(row, sort_keys=True, ensure_ascii=False)
            if signature in seen:
                continue
            seen.add(signature)
            row = deepcopy(row)
            if isinstance(row, dict) and row.get("id") in used_ids:
                row["id"] = "merged-" + hashlib.sha256(signature.encode()).hexdigest()[:32]
            if isinstance(row, dict):
                used_ids.add(row.get("id"))
            result.append(row)
        return result
    if isinstance(left, str) and isinstance(right, str):
        return left if right in left.split("\n") else left + "\n" + right
    return deepcopy(left)


def build_items(work_log, visit_items, source_items=None):
    from . import worklogs as logs
    groups, source_groups = {}, {}
    legacy_by_source = {row.get("sourceVisitId"): row for row in visit_items if row.get("sourceVisitId")}
    for source in source_items if source_items is not None else visit_items:
        item = legacy_by_source.get(source.get("sourceVisitId"), source)
        if customer_key(item) != customer_key(source):
            item = source
        source_id = item.get("sourceVisitId")
        if not source_id:
            continue
        key = customer_key(item)
        groups.setdefault(key, []).append(item)
        source_groups.setdefault(key, []).append(source)
    saved = {}
    if work_log:
        saved = {customer_key(logs._serialize_visit_detail(row.detail)): row
                 for row in work_log.customer_registrations.select_related("detail__customer")}
    result = []
    metadata = {"id", "sourceVisitId", "sourceStartTime", "sourceEndTime", "customerId", "customerName",
                "sortOrder", "historicalVisitCount", "fieldHistory", "visitHistory", "pendingSourceVisit"}
    single_values = {"objectType", "salesRating", "nextReviewDate", "newCustomerDueDate", "isNewCustomer", "ratingScores"}
    for key, sources in groups.items():
        registration = saved.get(key)
        if registration:
            item = logs._serialize_visit_detail(registration.detail)
        else:
            item = deepcopy(sources[0])
            for source in sources[1:]:
                for field, value in source.items():
                    if field not in metadata:
                        if field in single_values:
                            if value:
                                item[field] = deepcopy(value)
                        else:
                            item[field] = merge_values(item.get(field), value)
            item["id"] = preview_id(key)
        item.update({
            "registrationSaved": registration is not None,
            "sourceCheckinsMissing": False,
            "sourceVisitId": "",
            "sourceVisitIds": list(dict.fromkeys(row["sourceVisitId"] for row in sources)),
            "relatedDetailIds": [row["id"] for row in sources if row.get("id")],
            "historicalVisitCount": max(row.get("historicalVisitCount", 0) for row in sources),
            "customerId": sources[0].get("customerId", ""),
            "customerName": sources[0].get("customerName", ""),
            "sortOrder": len(result),
        })
        info = checkin_fields(source_groups[key])
        item.update(checkinInfo=info, sourceStartTime=info["startTime"], sourceEndTime=info["endTime"], place=info["address"])
        item["checkins"] = [_checkin_summary(source) for source in source_groups[key]]
        item["entryDetails"] = {**(item.get("entryDetails") or {}), "city": info["city"], "companions": info["companions"]}
        result.append(item)
    # Registrations belong to the customer's diary, not to the lifetime of a
    # check-in. Keep the saved snapshot when the last check-in is removed/moved.
    for key, registration in saved.items():
        if key in groups:
            continue
        item = logs._serialize_visit_detail(registration.detail)
        item.update(sourceVisitId="", sourceVisitIds=[], checkins=[], checkinInfo={},
                    relatedDetailIds=[item["id"]], registrationSaved=True,
                    sourceCheckinsMissing=True, sortOrder=len(result))
        result.append(item)
    return result


def validate_items(employee_user_id, work_date, raw_items):
    from . import worklogs as logs
    if not isinstance(raw_items, list) or len(raw_items) > logs.WORK_LOG_MAX_VISIT_ITEMS:
        raise logs.WorkLogPayloadError("客户登记信息必须为最多100条的数组")
    sources = logs._initial_visit_items(employee_user_id, work_date)
    groups = {}
    for source in sources:
        groups.setdefault(customer_key(source), []).append(source)
    saved = {customer_key(logs._serialize_visit_detail(row.detail)): row for row in
             CrmWorkLogCustomerRegistration.objects.filter(
                 work_log__employee_user_id=employee_user_id, work_log__work_date=work_date,
             ).select_related("detail__customer").prefetch_related("source_visits")}
    seen, result = set(), []
    for index, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            raise logs.WorkLogPayloadError("客户登记信息格式错误")
        if raw.get("activityType", "offline") != "offline":
            raise logs.WorkLogPayloadError("线上交流不能作为线下拜访保存")
        key = customer_key(raw)
        registration = saved.get(key)
        if key not in groups and registration is None:
            raise logs.WorkLogPayloadError("该客户不在当天打卡拜访中，请刷新后重试")
        if key in seen:
            raise logs.WorkLogPayloadError("同一客户当天只能有一份登记信息")
        seen.add(key)
        current_sources = groups.get(key, [])
        source_ids = [row["sourceVisitId"] for row in current_sources]
        allowed_source_ids = set(source_ids)
        if registration is not None:
            allowed_source_ids.update(str(source.pk) for source in registration.source_visits.all())
        requested_sources = raw.get("sourceVisitIds", [])
        if not isinstance(requested_sources, list) or any(not isinstance(value, str) or value not in allowed_source_ids for value in requested_sources):
            raise logs.WorkLogPayloadError("关联打卡不属于当前人员、日期或客户")
        customer_name = current_sources[0]["customerName"] if current_sources else registration.detail.customer_name
        item = logs._normalize_visit_item({**raw, "sourceVisitId": "", "customerName": customer_name}, index)
        if current_sources:
            apply_checkin_fields(item, current_sources)
        else:
            _preserve_saved_checkin_fields(item, registration.detail)
        if not item["customer_name"]:
            raise logs.WorkLogPayloadError("客户名称为必填项")
        result.append((key, item, source_ids))
    return result


def _preserve_saved_checkin_fields(item, detail):
    for field in ("customer_name", "source_start_time", "source_end_time", "place"):
        item[field] = getattr(detail, field)
    item["original_customer_name"] = detail.customer_name
    if item["entry_details"] is not None:
        for field in ("city", "companions"):
            item["entry_details"][field] = (detail.entry_details or {}).get(field, "")


def stored_items(work_log):
    from . import worklogs as logs
    result = []
    for index, row in enumerate(work_log.customer_registrations.select_related("detail__customer").prefetch_related("source_visits").order_by("detail__sort_order", "pk")):
        item = logs._normalize_visit_item(logs._serialize_visit_detail(row.detail), index)
        item["linked_source_ids"] = sorted(str(source.pk) for source in row.source_visits.all())
        result.append(item)
    return result


def save_items(request, work_log, validated):
    """Caller holds the daily log lock and checks its revision before writing."""
    from . import worklogs as logs
    logs._validate_offline_activity_ids([item for _, item, _ in validated])
    saved_ids = []
    source_by_id = {source["sourceVisitId"]: source for source in
                    logs._initial_visit_items(work_log.employee_user_id, work_log.work_date)} if validated else {}
    for key, item, source_ids in validated:
        row = work_log.customer_registrations.select_related("detail").filter(customer_key=key).first()
        if row is None and item["customer_id"]:
            # Customer merges can change the canonical ID while leaving the old key as history.
            row = work_log.customer_registrations.select_related("detail").filter(detail__customer_id=item["customer_id"]).first()
        requested_id = item["requested_detail_id"]
        expected_id = row.detail_id if row else preview_id(key)
        if requested_id.startswith(("worklog-detail-", "customer-entry-")) and requested_id not in {expected_id, preview_id(key)}:
            raise logs.WorkLogPayloadError("客户登记已变化，请重新加载后重试")
        previous = row.detail if row else None
        if previous is not None and not source_ids:
            # Only the already-authorized diary's existing customer may remain.
            # This does not grant access to customer profiles or other logs.
            customers = {previous.customer_id: previous.customer} if previous.customer_id else {}
        else:
            customers = logs._validate_customers(request, work_log.employee_user_id, work_log.work_date, [item])
        if item["entry_details"] is None:
            item["entry_details"] = deepcopy(previous.entry_details) if previous else {}
        current_sources = [source_by_id[source_id] for source_id in source_ids if source_id in source_by_id]
        if len(current_sources) != len(source_ids):
            raise logs.WorkLogPayloadError("关联打卡已变化，请刷新后重试")
        if current_sources:
            apply_checkin_fields(item, current_sources)
        elif previous is not None:
            _preserve_saved_checkin_fields(item, previous)
        logs.sync_contacts(request, item, customers.get(item["customer_id"]), previous)
        values = logs._detail_model_values(item, {}, customers)
        if previous is None:
            detail = CrmWorkLogVisitDetail.objects.create(detail_id=logs._new_id("worklog-detail"), work_log=work_log, **values)
            row = CrmWorkLogCustomerRegistration.objects.create(work_log=work_log, customer_key=key, detail=detail)
        else:
            logs.preserve_omitted_rating_details(previous, values)
            for field, value in values.items():
                setattr(previous, field, value)
            previous.save(update_fields=[*values, "updated_at"])
            if row.customer_key != key:
                row.customer_key = key
                row.save(update_fields=["customer_key"])
        if source_ids:
            row.source_visits.set(source_ids)
        saved_ids.append(row.detail_id)
    return saved_ids
