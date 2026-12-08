"""Audited, optimistic historical order reconciliation; no deletion or ID replacement."""
import copy
import json
import os
import re
from pathlib import Path

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.utils import timezone

from ..models import CrmCustomer, CrmHistoryLog, CrmOpportunity, Employee

MARKER = "signed_order_reconciliation"
UPDATE_FIELDS = {"amount", "our_amount", "total_amount", "order_time"}
CREATE_FIELDS = UPDATE_FIELDS | {"name", "customer_id", "customer_name", "signing_customer_id", "signing_customer_name", "owner", "owner_user_id", "stage", "status", "probability", "source", "contract_no", "project_time", "order_type", "overview", "contract_info", "created_by"}


def snapshot(instance):
    return json.loads(json.dumps({f.attname: getattr(instance, f.attname) for f in instance._meta.concrete_fields}, cls=DjangoJSONEncoder))


def reconcile_plan(plan, *, apply=False, backup_dir="/app/files/admin-repairs"):
    from .views import _bump_customer_list_cache_version, _bump_opportunity_list_cache_version, _replace_customer_name_key, _sync_customer_derived_metrics, _resolve_customer_category_fields, _validate_customer_category_required
    if not re.fullmatch(r"[0-9a-f]{64}", str(plan.get("source_sha256", ""))):
        raise ValueError("缺少来源文件校验值")
    results = []
    touched_customers = set()
    for operation in plan.get("operations", []):
        key = operation.get("operation_key", "")
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            raise ValueError("同步操作标识无效")
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '10s'")
                    cursor.execute("SELECT pg_advisory_xact_lock(%s)", [748210132])
            item = CrmOpportunity.objects.select_for_update().filter(pk=operation["id"]).first()
            creating = item is None
            details = copy.deepcopy(item.contract_details or {}) if item else {}
            if not isinstance(details, dict):
                raise ValueError("商机原合同数据格式异常，请先核实")
            existing_marker = details.get(MARKER) or {}
            if existing_marker.get("operation_key") == key:
                results.append({"id": item.pk, "alreadyApplied": True})
                continue
            patch = operation.get("patch") or {}
            if set(patch) - (CREATE_FIELDS if creating else UPDATE_FIELDS):
                raise ValueError("计划包含不允许覆盖的商机字段")
            if creating:
                if operation.get("expected_updated_at") is not None or not operation.get("create"):
                    raise ValueError("原商机已不存在，未重建")
                if patch.get("stage") != "已签合同" or not patch.get("name"):
                    raise ValueError("历史商机数据不完整")
                item = CrmOpportunity(opportunity_id=operation["id"])
            elif item.deleted_at or item.stage != "已签合同" or snapshot(item)["updated_at"] != operation.get("expected_updated_at"):
                raise ValueError(f"商机 {item.name} 已变化，请重新核对")
            before = None if creating else snapshot(item)
            if creating:
                owner = Employee.objects.filter(pk=patch.get("owner_user_id"), name=patch.get("owner")).first()
                if owner is None:
                    raise ValueError("历史业务员身份已变化")
                customer = CrmCustomer.objects.select_for_update().filter(pk=patch.get("customer_id"), deleted_at__isnull=True).first()
                customer_plan = operation.get("new_customer")
                if customer is None and not customer_plan:
                    raise ValueError("客户关联已变化")
                if customer and customer.name != patch.get("customer_name"):
                    raise ValueError("客户名称已变化")
                if customer is None and customer_plan:
                    category_fields = _resolve_customer_category_fields(
                        customer_plan.get("category_level1_id"), customer_plan.get("category_level2_id"),
                        customer_plan.get("category_level1"), customer_plan.get("category_level2"),
                    )
                    customer_plan = {**customer_plan, **category_fields}
                    category_error = _validate_customer_category_required(CrmCustomer(**customer_plan))
                    if category_error is not None:
                        raise ValueError(json.loads(category_error.content)["error"])
            if not apply:
                results.append({"id": item.pk, "create": creating, "fields": list(patch), "state": operation["reconciliation"]["state"]})
                continue
            directory = Path(backup_dir)
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = directory / f"signed-orders-{key}.json"
            if not path.exists():
                with path.open("x", encoding="utf-8") as handle:
                    path.chmod(0o600)
                    json.dump({"operation": operation, "before": before, "source_sha256": plan["source_sha256"]}, handle, ensure_ascii=False, cls=DjangoJSONEncoder, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
            if creating and customer is None:
                customer = CrmCustomer.objects.create(**customer_plan)
                _replace_customer_name_key(customer)
                CrmHistoryLog.objects.create(module="customer", target_id=customer.pk, target_name=customer.name, action="create", summary=f"{plan['source_file']}历史订单客户，来源核对后建立", actor_user_id="signed-order-sync", actor_name="订单数据同步")
            for field, value in patch.items():
                setattr(item, field, value)
            details[MARKER] = {**operation["reconciliation"], "operation_key": key, "source_file": plan["source_file"], "source_sha256": plan["source_sha256"], "checked_at": timezone.now().isoformat()}
            item.contract_details = details
            # This maintenance route preserves zero-valued historical orders;
            # it does not create contract approvals or replace current personnel.
            for field in patch:
                model_field = item._meta.get_field(field)
                setattr(item, field, model_field.clean(getattr(item, field), item))
            item.save()
            changed = {field: {"before": before.get(field) if before else None, "after": snapshot(item)[field]} for field in patch}
            CrmHistoryLog.objects.create(module="opportunity", target_id=item.pk, target_name=item.name, action="signed_order_reconcile", summary=json.dumps({"source": plan["source_file"], "state": operation["reconciliation"]["state"], "changes": changed, "auditFile": str(path)}, ensure_ascii=False), actor_user_id="signed-order-sync", actor_name="订单数据同步")
            if creating or patch:
                touched_customers.add(item.customer_id)
            results.append({"id": item.pk, "created": creating, "state": operation["reconciliation"]["state"], "auditFile": str(path)})
    if apply:
        with transaction.atomic():
            _sync_customer_derived_metrics(touched_customers)
        _bump_customer_list_cache_version()
        _bump_opportunity_list_cache_version()
    return {"applied": apply, "results": results}
