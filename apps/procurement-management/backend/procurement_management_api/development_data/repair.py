"""Repair only the missing links in the explicitly identified prototype dataset."""
from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction

from ..access.models import BusinessRoleRule
from ..audit.services import log
from ..catalogs.directory_client import company_subject
from ..catalogs.models import Item, Ledger, Supplier, SupplierLedgerProfile
from ..demands.models import DemandDocument, DemandLine
from ..models import AppConfigurationRevision
from ..org_client import get_auth_organization_snapshot
from ..prototype_seed.common import identity
from ..shared.services import touch
from ..tasks.models import ProcurementTask, TaskAssignment, TaskProduct, IntakeReview
from ..tasks.queries import task_signature
from .repair_common import ACTOR, DATASET, change
from .repair_catalogs import prepare_items


@transaction.atomic
def prepare(data, *, apply=False):
    if not settings.DEBUG or data.get("dataset") != DATASET or data.get("version") != 1:
        raise CommandError("仅允许本地 DEBUG 环境及版本化联调清单")
    people = {p["prototypeId"]: p for p in data["employees"]}
    default_buyer = next(p["id"] for p in data["employees"] if "purchaser" in p["roles"])
    if apply:
        _, employees, _ = get_auth_organization_snapshot()
        available = {p["userId"] for p in employees}
        if any(p["id"] not in available for p in data["employees"]):
            raise CommandError("Auth 权威目录中尚未准备好全部开发员工")
    revision_changed = False
    for p in data["employees"]:
        for role in ({"purchaser"} if set(p["roles"]) - {"warehouse"} else set()):
            if apply:
                rule, new = BusinessRoleRule.objects.get_or_create(role=role, scope_type="employee", target_id=p["id"],
                    defaults={"target_name": p["name"], "created_by_user_id": DATASET})
                revision_changed |= new
                if new:
                    log(ACTOR, rule, "development_data_repair", {"dataset": DATASET, "role": role, "userId": p["id"]})
    if revision_changed:
        revision, _ = AppConfigurationRevision.objects.get_or_create(key="business-roles")
        revision.revision += 1
        revision.save()
    items = prepare_items(data, people, default_buyer, apply=apply)
    repaired, pending = 0, 0
    for spec in data["tasks"]:
        task = ProcurementTask.objects.select_for_update(no_key=True).filter(
            pk=identity("procurementtask", spec["number"]), created_by_user_id="prototype-seed:v2.3").first()
        if task is None:
            raise CommandError(f"原型任务已被删除，未自动重建：{spec['number']}")
        before = task_signature(task)
        task_changed = False
        for line_spec in spec["lines"]:
            key = f"{spec['number']}:{line_spec['sourceProductId']}"
            product = TaskProduct.objects.filter(pk=identity("taskproduct", key), task=task).first()
            line = DemandLine.objects.filter(pk=identity("demandline", key)).first()
            if not product or not line:
                raise CommandError(f"原型任务明细已删除，未自动重建：{key}")
            item = items[line_spec["code"]]
            for target in (product, line):
                if target.unit != line_spec["unit"] or target.item_code not in ("", line_spec["originalCode"], line_spec["code"]):
                    raise CommandError(f"明细存在人工身份修改，未覆盖：{key}")
                if target.item_id and target.item.code not in (line_spec["originalCode"], line_spec["code"]):
                    raise CommandError(f"明细物料已被人工改绑：{key}")
                if not item or target.item_id != item.pk or target.item_code != line_spec["code"]:
                    pending += 1
                if apply:
                    values = {"item_id": item.pk, "item_code": line_spec["code"]}
                    if target is product and not target.series_id:
                        values["series_id"] = item.series_id
                    changed = change(target, values)
                    repaired += changed
                    task_changed |= changed
        if apply:
            for row in [task, *DemandDocument.objects.filter(task_links__task=task).distinct(), *task.assignments.all()]:
                # Current responsibility fields only; immutable approvals and receipt actors remain historical.
                changes = {}
                for field in ("handler_user_id", "requester_user_id", "sales_user_id", "business_user_id",
                              "requested_buyer_user_id", "purchaser_user_id"):
                    person = people.get(getattr(row, field, ""))
                    if person:
                        changes[field] = person["id"]
                        if field == "requester_user_id":
                            changes["requester_name"] = person["name"]
                        elif field == "purchaser_user_id":
                            changes["purchaser_name"] = person["name"]
                if isinstance(row, DemandDocument) and row.department_id.startswith("prototype:"):
                    changes.update(department_id=str(data["departmentId"]),
                                   department_name=data.get("departmentName", "采购仓储联调（开发）"))
                if changes:
                    task_changed |= change(row, changes)
            after = task_signature(task)
            if before != after and not task.received_at and task.status in {"pending_review", "pending_receive"}:
                # Never rewrite old approval signatures to make an edited document appear approved.
                review = task.reviews.order_by("-round_no").first()
                IntakeReview.objects.create(ledger=task.ledger, task=task, round_no=(review.round_no if review else 0) + 1,
                    source_signature=after, submitted_by_user_id=DATASET, reason="开发基础资料补齐，需重新审核",
                    created_by_user_id=DATASET)
                change(task, {"status": "pending_review"})
            if task_changed:
                touch(task, ACTOR)
                log(ACTOR, task, "development_data_repair", {"dataset": DATASET, "catalogLinksRepaired": True})
    auth_entities = {r["ledgerCode"]: r for r in data.get("auth", {}).get("entities", [])}
    for ledger in Ledger.objects.filter(code__in=[row["code"] for row in data["ledgers"]]):
        if ledger.subject_id.startswith("prototype:"):
            if apply:
                subject_id = auth_entities.get(ledger.code, {}).get("id")
                if not subject_id:
                    raise CommandError(f"账套主体映射缺失：{ledger.code}")
                subject = auth_entities[ledger.code].get("subject") or company_subject(subject_id)
                change(ledger, {"subject_id": str(subject["id"]),
                    "subject_snapshot": {**ledger.subject_snapshot, "developmentDataset": DATASET, "currentSubject": subject}})
        for supplier in Supplier.objects.filter(created_by_user_id="prototype-seed:v2.3"):
            if apply:
                SupplierLedgerProfile.objects.get_or_create(supplier=supplier,
                    defaults={"ledger": ledger, "settlement_snapshot": {"developmentDataset": DATASET}, "created_by_user_id": DATASET})
    return {"dataset": DATASET, "applied": apply, "taskCount": len(data["tasks"]), "pendingLinks": pending,
            "repairedRecords": repaired, "items": [{"id": str(row.pk), "code": row.code, "unit": row.unit}
                for row in Item.objects.filter(code__in=[r["code"] for r in data["materials"]])]}
