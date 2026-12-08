"""Explicit contact maintenance from a work log, preserving historical snapshots."""
import json
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from ..models import CrmCustomer, CrmCustomerContact, CrmWorkLogContactResolution, CrmHistoryLog
from . import worklogs as logs
from .worklog_entries import candidate_contacts, contacts_revision, contact_key, legacy_contact_key


@csrf_exempt
@require_POST
def manage_contacts(request, employee_user_id, work_date):
    from .views import _can_edit_customer, _record_crm_history, _bump_customer_list_cache_version
    if not logs._owner_can_write(request, employee_user_id):
        return logs._json_response_error("无权管理该日志的客户联系人", 403)
    try:
        day = logs._parse_work_date(work_date)
        data = logs._json_body(request)
        customer_id = logs._text(data.get("customerId"), "客户标识", 64)
        action = data.get("action")
        if action not in {"edit", "delete", "merge"}:
            raise logs.WorkLogPayloadError("不支持的联系人操作")
        keys = data.get("keys", [])
        if not isinstance(keys, list) or not keys or len(keys) > 100 or any(not isinstance(key, str) for key in keys) or len(set(keys)) != len(keys):
            raise logs.WorkLogPayloadError("请选择有效联系人")
        if (action == "edit" and len(keys) != 1) or (action == "merge" and len(keys) < 2):
            raise logs.WorkLogPayloadError("请选择需要编辑或合并的联系人")
        with transaction.atomic():
            customer = CrmCustomer.objects.select_for_update().filter(pk=customer_id, deleted_at__isnull=True).first()
            visible = logs._work_log_customer_queryset(request, logs._work_log_source_customer_ids(employee_user_id, day))
            if not customer or not visible.filter(pk=customer_id).exists():
                return logs._json_response_error("客户不存在或无权引用", 404)
            if not _can_edit_customer(request, customer):
                return logs._json_response_error("无权修改此客户联系人", 403)
            contacts = candidate_contacts(request, employee_user_id, customer)
            if data.get("revision") != contacts_revision(contacts):
                return logs._json_response_error("联系人已变化，请刷新后重新操作", 409, "REVISION_CONFLICT")
            by_key = {row["contactKey"]: row for row in contacts}
            if not set(keys).issubset(by_key):
                raise logs.WorkLogPayloadError("所选联系人已不存在")
            sources = [by_key[key] for key in keys]
            target_key = keys[0] if action == "edit" else data.get("targetKey")
            target = None
            if action != "delete":
                if target_key not in keys:
                    raise logs.WorkLogPayloadError("请选择合并后保留的联系人")
                original = by_key[target_key]
                values = data.get("values", {}) if action == "edit" else original
                if not isinstance(values, dict):
                    raise logs.WorkLogPayloadError("联系人资料格式错误")
                fields = {key: logs._text(values.get(key), label, limit) for key, label, limit in
                          [("name", "联系人姓名", 128), ("phone", "联系电话", 64), ("wechat", "微信", 128), ("position", "职务", 128)]}
                if not fields["name"]:
                    raise logs.WorkLogPayloadError("请填写联系人姓名")
                if action == "merge":
                    for key in ("phone", "wechat", "position"):
                        if not fields[key]:
                            fields[key] = next((row.get(key, "") for row in sources if row.get(key)), "")
                target = customer.contacts.filter(pk=original.get("customerContactId")).first()
                if target is None:
                    removed_ids = [row.get("customerContactId") for row in sources] if action == "merge" else []
                    if customer.contacts.exclude(pk__in=[key for key in removed_ids if key]).count() >= 100:
                        raise logs.WorkLogPayloadError("此客户已有100位联系人")
                    target = CrmCustomerContact(contact_id=logs._new_id("ct"), customer=customer,
                        sort_order=customer.contacts.count())
                for key, value in fields.items():
                    setattr(target, key, value)
                target.save()
            for source in sources:
                source_id = source.get("customerContactId")
                # Record old keys even after edits; old snapshots stay readable and never reappear as duplicates.
                for key in {contact_key(source), legacy_contact_key(source)}:
                    CrmWorkLogContactResolution.objects.filter(customer=customer, source_key=key).delete()
                    CrmWorkLogContactResolution.objects.create(customer=customer, source_key=key, target=target)
                if source_id and (target is None or source_id != target.pk):
                    CrmWorkLogContactResolution.objects.filter(customer=customer, target_id=source_id).update(target=target)
                    customer.contacts.filter(pk=source_id).update(deleted_at=timezone.now())
            primary = customer.contacts.first()
            customer.contact = primary.name if primary else ""
            customer.phone = primary.phone if primary else ""
            customer.save(update_fields=["contact", "phone", "updated_at"])
            _record_crm_history(request, CrmHistoryLog.MODULE_CUSTOMER, customer.pk, customer.name,
                {"edit": "日志联系人编辑", "merge": "日志联系人合并", "delete": "日志联系人删除"}[action],
                json.dumps({"before": sources, "after": {key: getattr(target, key) for key in ("contact_id", "name", "phone", "wechat", "position")} if target else None}, ensure_ascii=False))
            transaction.on_commit(_bump_customer_list_cache_version)
            updated = candidate_contacts(request, employee_user_id, customer)
            return JsonResponse({"contacts": updated, "contactsRevision": contacts_revision(updated),
                                 "canEditContacts": True, "targetContactId": target.pk if target else "", "sourceKeys": keys})
    except logs.WorkLogPayloadError as exc:
        return logs._json_response_error(str(exc))
