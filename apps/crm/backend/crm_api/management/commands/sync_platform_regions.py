"""Audited code-only reconciliation against the published platform directory."""
import hashlib
import json
import os
from collections import Counter
from copy import deepcopy
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from crm_api import models as m
from crm_api.crm.region_directory import get_snapshot, clear_memory
from crm_api.crm.procurement_regions import procurement_region_values


class Command(BaseCommand):
    help = "Keep current platform region codes; clear obsolete values/configuration without deleting business records."

    def add_arguments(self, parser):
        parser.add_argument("--refresh", action="store_true")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-fingerprint", default="")
        parser.add_argument("--output", required=True)

    def handle(self, *args, **options):
        snapshot = get_snapshot(refresh=options["refresh"])
        changes, counts = [], Counter()
        classes = (m.CrmCustomer, m.CrmVisit, m.CrmOpportunity, m.CrmContract,
                   m.CrmProcurementAnnouncement, m.CrmProcurementAnnouncementArchive)
        model_map = {model._meta.label: model for model in (*classes, m.CrmProcurementUserRule,
                     m.CrmSalesOrgSetting, m.CrmSalespersonPlannedRegion)}

        def change(model, pk, before, after):
            if before != after:
                changes.append(dict(model=model._meta.label, id=pk, before=before, after=after))
                counts[model._meta.label] += 1

        for model in classes:
            names = list(model.REGION_NAME_FIELDS)
            fields = names + ["province_code", "city_code", "district_code", "region_revision"]
            procurement = model in (m.CrmProcurementAnnouncement, m.CrmProcurementAnnouncementArchive)
            if procurement:
                fields.append("region_resolution")
            for row in model.objects.values(model._meta.pk.name, *fields).order_by(model._meta.pk.name).iterator(chunk_size=1000):
                before = {field: row[field] for field in fields}
                after = deepcopy(before)
                parent = None
                for index, level in enumerate(("province", "city", "district")):
                    ref = snapshot.by_code.get(row[level + "_code"])
                    valid = ref and ref["level"] == level and (level == "province" or parent and ref["parentCode"] == parent["code"])
                    parent = ref if valid else None
                    after[names[index]] = ref["name"] if valid else ""
                    after[level + "_code"] = ref["code"] if valid else ""
                if procurement or any(before.values()):
                    after["region_revision"] = snapshot.revision
                if procurement:
                    after["region_resolution"] = procurement_region_values(
                        after["province_code"], after["city_code"], after["district_code"], snapshot=snapshot)["region_resolution"]
                change(model, row[model._meta.pk.name], before, after)
        for rule in m.CrmProcurementUserRule.objects.order_by("pk"):
            codes = list(dict.fromkeys(code for code in rule.preferred_province_codes
                         if code in snapshot.by_code and snapshot.by_code[code]["level"] == "province"))
            change(type(rule), rule.pk,
                   dict(preferred_provinces=rule.preferred_provinces, preferred_province_codes=rule.preferred_province_codes),
                   dict(preferred_provinces=[snapshot.by_code[code]["name"] for code in codes], preferred_province_codes=codes))
        for setting in m.CrmSalesOrgSetting.objects.order_by("pk"):
            items = deepcopy(setting.items)
            if setting.setting_key == "sales-territories":
                for item in items:
                    item["regionCodes"] = [code for code in item.get("regionCodes", []) if code in snapshot.by_code]
            else:
                for region in items:
                    for department in region.get("departments", []):
                        for field in ("memberPlannedRegions", "memberPlannedRegionCodes", "memberTerritorySummaries"):
                            department.pop(field, None)
            change(type(setting), setting.pk, dict(items=setting.items), dict(items=items))
        for row in m.CrmSalespersonPlannedRegion.objects.order_by("pk").values():
            change(m.CrmSalespersonPlannedRegion, row["id"], row, None)

        fingerprint = hashlib.sha256(json.dumps(changes, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
        report = dict(revision=snapshot.revision, stats=snapshot.stats, counts=dict(counts),
                      changeCount=len(changes), fingerprint=fingerprint, changes=changes)
        path = Path(options["output"])
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            os.chmod(path, 0o600)
            json.dump(report, stream, ensure_ascii=False, indent=2, default=str)
            stream.flush()
            os.fsync(stream.fileno())
        if options["apply"]:
            if options["expected_fingerprint"] != fingerprint:
                raise CommandError("预览指纹已变化，未写入，请核对新的预览")
            applied = 0
            with Path(str(path) + ".progress.jsonl").open("x", encoding="utf-8") as progress:
                os.chmod(progress.name, 0o600)
                for label, model in model_map.items():
                    grouped = [c for c in changes if c["model"] == label]
                    for offset in range(0, len(grouped), 200):
                        batch = grouped[offset:offset + 200]
                        with transaction.atomic():
                            revisions = []
                            if model is m.CrmSalesOrgSetting:
                                for key in ("sales-org", "sales-territories"):
                                    state, _ = m.CrmConfigurationRevision.objects.select_for_update().get_or_create(key=key)
                                    revisions.append(state)
                            rows = {row[model._meta.pk.name]: row for row in model.objects.select_for_update(nowait=True)
                                    .filter(pk__in=[c["id"] for c in batch]).order_by(model._meta.pk.name)
                                    .values(model._meta.pk.name, *batch[0]["before"])}
                            for c in batch:
                                row = rows.get(c["id"])
                                if row is None or any(row[field] != value for field, value in c["before"].items()):
                                    raise CommandError(f"记录已被并发修改：{label}/{c['id']}；已完成 {applied} 条")
                            if batch[0]["after"] is None:
                                model.objects.filter(pk__in=rows).delete()
                            else:
                                objects = [model(pk=c["id"], **c["after"]) for c in batch]
                                fields = sorted({field for c in batch for field in c["after"]
                                                 if c["before"][field] != c["after"][field]})
                                model.objects.bulk_update(objects, fields, batch_size=100)
                            for state in revisions:
                                state.revision += 1
                                state.save(update_fields=["revision", "updated_at"])
                        applied += len(batch)
                        progress.write(json.dumps(dict(model=label, appliedCount=applied, time=timezone.now().isoformat())) + "\n")
                        progress.flush()
                    self.stdout.write(json.dumps(dict(model=label, appliedCount=applied)))
            from crm_api.crm.views import _bump_crm_default_cache_versions
            from crm_api.crm.permissions import invalidate_crm_sales_org_scope_cache
            _bump_crm_default_cache_versions()
            invalidate_crm_sales_org_scope_cache()
        clear_memory()
        self.stdout.write(json.dumps({k: v for k, v in report.items() if k != "changes"}, ensure_ascii=False))
