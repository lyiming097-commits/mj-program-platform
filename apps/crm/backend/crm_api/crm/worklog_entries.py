"""Structured visit notes. Existing plain-text notes remain independently intact."""
import json
import hashlib
from django.views.decorators.http import require_GET

CONTACT_FIELDS = {"id": 64, "customerContactId": 64, "name": 128, "department": 128,
                  "position": 128, "phone": 64, "wechat": 128, "tag": 64, "note": 10000,
                  "incompleteDueDate": 10, "collectedAt": 40}
GAIN_FIELDS = {"id": 64, "type": 32, "title": 255, "product": 255,
               "amount": 64, "stage": 64, "note": 50000}
GAIN_TYPES = {"商机信息", "竞品信息", "行业信息", "产品信息", "其他"}


def normalize_entry_details(value):
    if not isinstance(value, dict):
        raise ValueError("拜访登记内容格式错误")
    if len(json.dumps(value, ensure_ascii=False).encode()) > 150000:
        raise ValueError("单条拜访登记内容过大")

    def text(raw, limit, label):
        if raw is not None and not isinstance(raw, str):
            raise ValueError(f"{label}应为文本")
        result = (raw or "").strip()
        if len(result) > limit:
            raise ValueError(f"{label}超过长度限制")
        return result

    result = {key: text(value.get(key), limit, label) for key, limit, label in [
        ("city", 255, "出差城市/区域"), ("companions", 2000, "同行人员"),
        ("otherContent", 50000, "其他内容"),
    ]}
    for key, fields, limit, label in [("contacts", CONTACT_FIELDS, 100, "见到的人"),
                                      ("contactUpdates", CONTACT_FIELDS, 100, "客户联系人"),
                                      ("gains", GAIN_FIELDS, 100, "收录收获")]:
        if key == "contactUpdates" and key not in value:
            continue  # Optional desktop field; legacy clients do not submit it.
        rows = value.get(key, [])
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError(f"{label}应为最多{limit}条的数组")
        result[key], seen = [], set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"{label}格式错误")
            item = {field: text(row.get(field), maximum, label) for field, maximum in fields.items()}
            if key in {"contacts", "contactUpdates"}:
                if "wechat" not in row:
                    item.pop("wechat")  # Omission by an older client is not an explicit clear.
                if isinstance(row.get("original"), dict):
                    item["original"] = {field: text(row["original"].get(field), CONTACT_FIELDS[field], label)
                                        for field in ("name", "phone", "wechat", "position") if field in row["original"]}
            if item["id"] and item["id"] in seen:
                raise ValueError(f"{label}不能重复")
            seen.add(item["id"])
            if key == "gains" and item["type"] not in GAIN_TYPES:
                raise ValueError("收录类型无效")
            result[key].append(item)
    return result


@require_GET
def customer_context(request, employee_user_id, work_date):
    """Referencing a customer does not grant access to its contact directory."""
    from django.http import JsonResponse
    from . import worklogs as logs
    from .views import _can_edit_customer, _filter_customer_management_queryset_for_crm
    from .visit_customers import activity_customers
    if not logs._owner_can_write(request, employee_user_id):
        return logs._json_response_error("无权读取该日志的联系人候选", 403, "FORBIDDEN")
    try:
        logs._parse_work_date(work_date)
    except logs.WorkLogPayloadError as exc:
        return logs._json_response_error(str(exc))
    customer_id = str(request.GET.get("customerId") or "").strip()
    customer = activity_customers(request).filter(pk=customer_id).first()
    if customer is None:
        return logs._json_response_error("客户不存在或无权引用", 404, "NOT_FOUND")
    if not _filter_customer_management_queryset_for_crm(request, activity_customers(request).filter(pk=customer.pk)).exists():
        return JsonResponse({"contacts": [], "canEditContacts": False, "contactsRevision": contacts_revision([])})
    contacts = candidate_contacts(request, employee_user_id, customer)
    return JsonResponse({"contacts": contacts, "canEditContacts": _can_edit_customer(request, customer),
                         "contactsRevision": contacts_revision(contacts)})


def contact_key(person):
    return "contact:" + str(person["customerContactId"]) if person.get("customerContactId") else legacy_contact_key(person)


def legacy_contact_key(person):
    value = json.dumps([person.get("name", ""), person.get("phone", "")], ensure_ascii=False)
    return "legacy:" + hashlib.sha256(value.encode()).hexdigest()


def contacts_revision(contacts):
    return hashlib.sha256(json.dumps(contacts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def candidate_contacts(request, employee_user_id, customer):
    from . import worklogs as logs
    from ..models import CrmWorkLogVisitDetail, CrmWorkLogContactResolution
    contacts = [{"id": row.pk, "customerContactId": row.pk, "name": row.name,
                 "wechat": row.wechat, "updatedAt": row.updated_at.isoformat(),
                 "phone": row.phone, "position": row.position, "department": "", "tag": "", "note": "",
                 "original": {"name": row.name, "phone": row.phone, "wechat": row.wechat, "position": row.position}}
                for row in customer.contacts.all()]
    known = {(row["name"], row["phone"]) for row in contacts}
    context = logs._request_context(request)
    history = CrmWorkLogVisitDetail.objects.filter(customer=customer).select_related("work_log")
    if not context.get("is_admin"):
        history = history.filter(work_log__employee_user_id__in={employee_user_id, logs._current_user_id(request),
            *context.get("accessible_user_ids", set())})
    for detail in history.order_by("-work_log__work_date", "-updated_at")[:200]:
        for person in [*(detail.entry_details or {}).get("contacts", []),
                       *(detail.entry_details or {}).get("contactUpdates", []), *organization_contacts(detail.dealer_org)]:
            key = (person.get("name"), person.get("phone"))
            if not key[0]:
                continue
            if key in known:
                existing = next((row for row in contacts if (row["name"], row["phone"]) == key), None)
                if existing:
                    for field in ("department", "tag", "note"):
                        if not existing.get(field):
                            existing[field] = person.get(field, "")
                continue
            known.add(key)
            contacts.append(person)
    from ..models import CrmVisit
    from .views import _filter_visit_queryset_for_crm
    visits = _filter_visit_queryset_for_crm(request, CrmVisit.objects.filter(customer=customer, deleted_at__isnull=True))
    for visit in visits.order_by("-start_time")[:200]:
        for index, person in enumerate(visit.contacts if isinstance(visit.contacts, list) else []):
            if not isinstance(person, dict):
                continue
            key = (person.get("name"), person.get("phone", ""))
            if not key[0] or key in known:
                continue
            known.add(key)
            contacts.append({**person, "id": f"visit-contact-{visit.pk}-{index}"[:64], "customerContactId": ""})
    resolutions = {row.source_key: row.target_id for row in CrmWorkLogContactResolution.objects.filter(customer=customer).order_by("updated_at", "pk")}
    live = {row["customerContactId"]: row for row in contacts if row.get("customerContactId") and "updatedAt" in row}
    result, seen = [], set()
    for person in contacts:
        key = contact_key(person)
        if key in resolutions:
            person = live.get(resolutions[key])
            if not person:
                continue
            key = contact_key(person)
        elif person.get("customerContactId") and person["customerContactId"] not in live:
            continue
        if key in seen:
            continue
        seen.add(key)
        result.append({**person, "contactKey": key})
    return result[:200]


def organization_contacts(organization):
    """Offer legacy organization people in the single contact table; keep source history."""
    if not isinstance(organization, dict):
        return []
    result = []
    def add(person, position):
        if isinstance(person, dict) and person.get("name"):
            result.append({**person, "position": person.get("position") or position,
                           "phone": person.get("phone") or "",
                           "id": person.get("id") or legacy_contact_key(person)[:64], "customerContactId": ""})
    add(organization.get("manager"), "总经理（老板）")
    departments = organization.get("departments")
    for department in departments if isinstance(departments, list) else []:
        if not isinstance(department, dict):
            continue
        add(department.get("leader"), str(department.get("name", "")) + "负责人")
        employees = department.get("employees")
        for person in employees if isinstance(employees, list) else []:
            add(person, department.get("name", ""))
    return result


def sync_contacts(request, item, customer, previous=None):
    """Three-way sync of explicitly changed contact fields; never delete a contact."""
    from datetime import timedelta
    from django.utils import timezone
    from ..models import CrmCustomer, CrmCustomerContact, CrmHistoryLog, CrmWorkLogContactResolution
    from . import worklogs as logs
    from .views import _can_edit_customer, _record_crm_history, _bump_customer_list_cache_version
    entry = item.get("entry_details") or {}
    previous_entry = getattr(previous, "entry_details", {}) or {}
    if "contactUpdates" not in entry and "contactUpdates" in previous_entry:
        from copy import deepcopy
        entry["contactUpdates"] = deepcopy(previous_entry["contactUpdates"])
    people = [*entry.get("contactUpdates", []), *entry.get("contacts", [])]
    if not customer or not people:
        return
    customer = CrmCustomer.objects.select_for_update().get(pk=customer.pk)
    writable = _can_edit_customer(request, customer)
    records = list(customer.contacts.all())
    resolved_legacy_keys = set(CrmWorkLogContactResolution.objects.filter(customer=customer).values_list("source_key", flat=True))
    by_id = {row.pk: row for row in records}
    previous_people = {row.get("id"): row for key in ("contacts", "contactUpdates") for row in previous_entry.get(key, [])}
    changes = []
    fields = ("name", "phone", "wechat", "position")
    synchronized = {}
    for person in people:
        old = previous_people.get(person.get("id"), {})
        if "wechat" not in person and "wechat" in old:
            person["wechat"] = old["wechat"]
        if not person.get("name"):
            continue
        if not person.get("collectedAt"):
            person["collectedAt"] = timezone.now().isoformat()
        if not person.get("phone") or not (person.get("department") or person.get("position")):
            if not person.get("incompleteDueDate"):
                day, remaining = timezone.localdate(), 3
                while remaining:
                    day += timedelta(days=1)
                    if day.weekday() < 5:
                        remaining -= 1
                person["incompleteDueDate"] = day.isoformat()
        else:
            person["incompleteDueDate"] = ""
        contact_id = person.get("customerContactId")
        record = by_id.get(contact_id) if contact_id else None
        if contact_id and record is None:
            # A historical reference may have been deleted or belong to the previously selected customer.
            # Keep the diary snapshot, but never recreate it implicitly or edit another customer's contact.
            continue
        if not contact_id and legacy_contact_key(person) in resolved_legacy_keys:
            # A legacy diary is a snapshot: saving it must not recreate an explicitly removed contact.
            continue
        if not record and person.get("phone"):
            matches = [row for row in records if row.name == person["name"] and row.phone == person["phone"]]
            if len(matches) == 1:
                record = matches[0]
        if not writable:
            continue
        signature = (person.get("id"), contact_id or (person.get("name"), person.get("phone", "")))
        if signature in synchronized:
            person.update(synchronized[signature])
            continue
        if record:
            baseline = {**(old.get("original") or {}), **(person.get("original") or {})} or {field: old.get(field, getattr(record, field)) for field in fields}
            updates = {field: person[field] for field in fields if field in person and person[field] != baseline.get(field, getattr(record, field))}
            if any(getattr(record, field) not in (baseline.get(field, ""), value) for field, value in updates.items()):
                raise logs.WorkLogPayloadError(f"联系人{record.name}已在客户档案中更新，请重新读取联系人后编辑；当前填写内容已保留")
            if updates:
                before = {field: getattr(record, field) for field in fields}
                for field, value in updates.items():
                    setattr(record, field, value)
                record.save(update_fields=[*updates, "updated_at"])
                changes.append({"id": record.pk, "before": before, "after": {field: getattr(record, field) for field in fields}})
        else:
            if len(records) >= 100:
                raise logs.WorkLogPayloadError("此客户已有100位联系人，无法继续收录")
            record = CrmCustomerContact.objects.create(contact_id=logs._new_id("ct"), customer=customer,
                name=person["name"], phone=person.get("phone", ""), wechat=person.get("wechat", ""), position=person.get("position", ""),
                sort_order=max((row.sort_order for row in records), default=-1) + 1)
            records.append(record)
            by_id[record.pk] = record
            changes.append({"id": record.pk, "after": {field: getattr(record, field) for field in fields}})
        person["customerContactId"] = record.pk
        # Retain the snapshot baseline, including for unchanged old entries.
        person["original"] = {field: person.get(field, getattr(record, field)) for field in fields}
        synchronized[signature] = {"customerContactId": person["customerContactId"], "original": person["original"]}
    if changes:
        primary = customer.contacts.first()
        customer.contact = primary.name if primary else ""
        customer.phone = primary.phone if primary else ""
        customer.save(update_fields=["contact", "phone", "updated_at"])
        _record_crm_history(request, CrmHistoryLog.MODULE_CUSTOMER, customer.pk, customer.name, "日志联系人收录", json.dumps(changes, ensure_ascii=False))
        from django.db import transaction
        transaction.on_commit(_bump_customer_list_cache_version)
