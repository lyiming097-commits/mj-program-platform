"""Apply reviewed historical order plans without editing existing solution content."""
import copy
import json
import re
from pathlib import Path

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.db.models import Max
from django.utils import timezone

from .models import AppUser, AuditLog, Opportunity, Product, Solution, SolutionItem, TempProduct
from .solution_anomalies import content_revision, invalidate_reviews

ACTION = "reconcile_signed_orders"
MARKER = "signed_order_reconciliation"
PATCH_FIELDS = {"quantity", "a1_unit_price", "cost_price", "a0_unit_price", "bom_unit_price", "actual_factory_unit_price", "bid_unit_price", "remark", "snapshot_json"}


def snapshot(instance):
    return json.loads(json.dumps({f.attname: getattr(instance, f.attname) for f in instance._meta.concrete_fields}, cls=DjangoJSONEncoder))


def _clone_values(instance):
    return {f.attname: copy.deepcopy(getattr(instance, f.attname)) for f in instance._meta.concrete_fields if not f.primary_key and f.name not in {"created_at", "updated_at"}}


def _audit_file(directory, key, payload):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / f"signed-orders-{key}.json"
    if not path.exists():
        with path.open("x", encoding="utf-8") as handle:
            path.chmod(0o600)
            json.dump(payload, handle, ensure_ascii=False, cls=DjangoJSONEncoder, indent=2)
            handle.flush()
            import os
            os.fsync(handle.fileno())
    return str(path)


def reconcile_plan(plan, *, apply=False, backup_dir="/app/images/admin-repairs"):
    from .views_sales import _recalculate, _refresh_opportunity_solution_totals
    if not re.fullmatch(r"[0-9a-f]{64}", str(plan.get("source_sha256", ""))):
        raise ValueError("缺少来源文件校验值")
    results = []
    for operation in plan.get("operations", []):
        key = operation.get("operation_key", "")
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            raise ValueError("同步操作标识无效")
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '10s'")
                    cursor.execute("SELECT pg_advisory_xact_lock(%s)", [748210131])
            prior = AuditLog.objects.filter(action=ACTION, after_json__operationKey=key).first()
            if prior:
                result = prior.after_json
                version = Solution.objects.get(pk=result["solutionId"])
                if not version.is_current or version.is_deleted:
                    raise ValueError("该批次方案之后已有变化，请重新对账")
                results.append({**result, "alreadyApplied": True})
                continue
            crm_id = str(operation.get("crm_id") or "")
            if not crm_id or len(crm_id) > 64:
                raise ValueError("缺少明确的 CRM 商机 ID")
            base = None
            if operation.get("base_solution_id"):
                base = Solution.objects.select_for_update(of=("self",)).select_related("opportunity", "anomaly_review").get(pk=operation["base_solution_id"])
                opportunity = Opportunity.objects.select_for_update().get(pk=base.opportunity_id)
                existing_items = list(base.items.select_for_update().order_by("id"))
                if not base.is_current or base.is_deleted or base.review_status != "approved" or opportunity.is_deleted:
                    raise ValueError(f"方案 {base.pk} 已不是当前有效版本")
                if (opportunity.linked_crm_opportunity_id or opportunity.source_opportunity_id) != crm_id:
                    raise ValueError(f"方案 {base.pk} 的 CRM 关联已改变")
                if content_revision(base, existing_items) != operation.get("expected_content_revision"):
                    raise ValueError(f"方案 {base.pk} 内容已改变，未覆盖")
                item_map = {str(item.pk): item for item in existing_items}
                if set(operation.get("item_patches", {})) - set(item_map):
                    raise ValueError("方案明细不属于目标版本")
            else:
                existing_items = []
                opportunity = Opportunity.objects.select_for_update().filter(source_opportunity_id=crm_id).first()
                linked = Opportunity.objects.filter(linked_crm_opportunity_id=crm_id, is_deleted=False)
                if opportunity is None and linked.exists():
                    raise ValueError("已有商城本地项目关联此商机，须先核实")
                if opportunity and (opportunity.is_deleted or opportunity.solutions.filter(is_current=True, is_deleted=False, review_status="approved").exists()):
                    raise ValueError("商机已经有生效方案，请重新对账")
            patches = operation.get("item_patches", {})
            if any(set(patch) - PATCH_FIELDS for patch in patches.values()):
                raise ValueError("不允许修改方案明细的身份或未审核字段")
            before = {"opportunity": snapshot(opportunity) if opportunity else None, "solution": snapshot(base) if base else None,
                      "items": [snapshot(item) for item in existing_items],
                      "review": snapshot(base.anomaly_review) if base and hasattr(base, "anomaly_review") else None}
            if not apply:
                results.append({"operationKey": key, "crmId": crm_id, "baseSolutionId": base.pk if base else None, "patches": len(patches), "addedItems": len(operation.get("new_items", []))})
                continue
            audit_path = _audit_file(backup_dir, key, {"plan": operation, "before": before, "source_sha256": plan["source_sha256"]})
            if opportunity is None:
                values = operation["opportunity"]
                owner = AppUser.objects.filter(auth_user_id=values.get("owner_user_id"), status="active").first()
                opportunity = Opportunity.objects.create(source_opportunity_id=crm_id, name=values["name"], customer_name=values["customer_name"], source_customer_id=values["customer_id"], owner=owner,
                    crm_owner_name=values.get("owner_name", ""), order_type=values["order_type"], stage="已签合同", crm_status="进行中", crm_raw_snapshot={"id": crm_id, "contractNo": values.get("contract_no", "")})
            if base:
                list(Solution.objects.select_for_update().filter(repository_id=base.repository_id).values_list("id", flat=True))
                values = _clone_values(base)
                values["version_no"] = (Solution.objects.filter(repository_id=base.repository_id).aggregate(v=Max("version_no"))["v"] or 0) + 1
                values["base_version_id"] = base.pk
                invalidate_reviews([base.pk])
                Solution.objects.filter(pk=base.pk).update(is_current=False)
            else:
                values = {"opportunity": opportunity, "name": operation["name"], "version_no": 1,
                    "classroom_configs": {"默认教室": {"count": 1, "numbers": []}} if opportunity.order_type == "项目销售" else {},
                    "opportunity_snapshot": {"id": opportunity.id, "name": opportunity.name, "customer_name": opportunity.customer_name, "order_type": opportunity.order_type}}
            marker = {"operation_key": key, "source_file": plan["source_file"], "source_sha256": plan["source_sha256"], "source_rows": operation["source_rows"], "source_tax_total": operation["source_tax_total"], "documents": operation["documents"]}
            values["opportunity_snapshot"] = {**copy.deepcopy(values.get("opportunity_snapshot") or {}), MARKER: marker}
            values.update(is_current=True, is_deleted=False, review_status="approved", created_by_id=None, reviewed_by_id=None, reviewed_at=timezone.now(), review_comment="历史订单数据同步生效", change_description=f"{plan['source_file']}订单核对同步；原版本和审核历史保留")
            version = Solution.objects.create(**values)
            for item in existing_items:
                values = _clone_values(item)
                values.update(copy.deepcopy(patches.get(str(item.pk), {})))
                values["solution_id"] = version.pk
                row = SolutionItem(**values)
                row.full_clean(validate_unique=False, validate_constraints=False, exclude=["snapshot_json"])
                row.save()
            for index, source in enumerate(operation.get("new_items", [])):
                row_data = copy.deepcopy(source)
                product = Product.objects.filter(pk=row_data.get("product_id"), is_deleted=False).first() if row_data.get("product_id") else None
                if row_data.get("product_id") and product is None:
                    raise ValueError("商品目录记录已变化")
                snap = row_data["snapshot_json"]
                if product and str(product.kingdee_code).strip() != str(snap["kingdee_code"]).strip():
                    raise ValueError("商品金蝶编码已变化")
                if not product:
                    temporary = TempProduct.objects.create(name=snap["name"], full_name=snap["name"], model=snap.get("model", ""), brand=snap.get("brand", ""), unit=snap.get("unit", ""), kingdee_code=snap["kingdee_code"], guide_price=row_data["actual_factory_unit_price"], cost_price=row_data["a1_unit_price"], created_by=opportunity.owner, remark=f"历史订单来源：{plan['source_file']}")
                    snap["temp_product_id"] = temporary.pk
                row_data.update(solution=version, sort_order=len(existing_items) + index, classroom_type="默认教室")
                row = SolutionItem(**row_data)
                row.full_clean(validate_unique=False, validate_constraints=False, exclude=["snapshot_json"])
                row.save()
            _recalculate(version)
            _refresh_opportunity_solution_totals(opportunity)
            result = {"operationKey": key, "crmId": crm_id, "opportunityId": opportunity.pk, "baseSolutionId": base.pk if base else None, "solutionId": version.pk, "versionNo": version.version_no, "auditFile": audit_path}
            AuditLog.objects.create(object_type="solution", object_id=version.pk, action=ACTION, operator_name="订单数据同步", before_json={"baseSolutionId": base.pk if base else None}, after_json=result, change_summary=f"{plan['source_file']}：保存核对后的新版本，保留原方案及审核记录")
            results.append(result)
    return {"applied": apply, "results": results}
