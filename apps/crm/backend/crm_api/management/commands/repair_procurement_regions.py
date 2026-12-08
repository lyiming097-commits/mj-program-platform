from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from crm_api.crm.procurement_regions import procurement_region_values
from crm_api.crm.region_directory import get_snapshot, resolve_source_city, resolve_source_province
from crm_api.models import CrmProcurementAnnouncement, CrmProcurementAnnouncementArchive


REGION_FIELDS = (
    "province_name",
    "city_name",
    "district",
    "province_code",
    "city_code",
    "district_code",
    "region_revision",
    "region_resolution",
)


def _current_region_ref(current, level, snapshot, parent_code=None):
    code = snapshot.resolve(current.get(f"{level}_code"), level, parent_code)
    if code:
        return code
    name_field = "district" if level == "district" else f"{level}_name"
    name = current.get(name_field)
    if level == "province":
        return resolve_source_province(name, snapshot=snapshot)
    if level == "city":
        return resolve_source_city(name, parent_code, snapshot=snapshot) if parent_code else None
    return snapshot.resolve(name, level, parent_code) if parent_code else None


def _region_values(item, current, snapshot):
    province = _current_region_ref(current, "province", snapshot)
    if province is None:
        province = resolve_source_province(item.get("provinceName"), snapshot=snapshot)
    city = _current_region_ref(current, "city", snapshot, province["code"]) if province else None
    if city is None and province:
        city = resolve_source_city(item.get("cityName"), province["code"], snapshot=snapshot)
    district = _current_region_ref(current, "district", snapshot, city["code"]) if city else None
    raw_district = item.get("districtName") or item.get("district") or ""
    if district is None and city:
        district = snapshot.resolve(raw_district, "district", city["code"])
    return procurement_region_values(
        province["code"] if province else item.get("provinceName"),
        city["code"] if city else item.get("cityName"),
        district["code"] if district else raw_district,
        snapshot=snapshot,
    )


def _current_values(row):
    return {field: getattr(row, field) for field in REGION_FIELDS}


def _as_json(value):
    return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str))


class Command(BaseCommand):
    help = "Preview or repair procurement province names using the authoritative region directory."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write the changes after validating the preview fingerprint.")
        parser.add_argument("--expected-fingerprint", default="")
        parser.add_argument("--output", required=True, help="New JSON report path; existing files are never overwritten.")

    def handle(self, *args, **options):
        snapshot = get_snapshot()
        archive_changes = []
        pool_changes = []
        canonical_by_announcement_id = {}
        unresolved = Counter()

        archives = CrmProcurementAnnouncementArchive.objects.only(
            "pk", "source", "announcement_id", "source_payload", *REGION_FIELDS
        ).order_by("pk")
        for archive in archives.iterator(chunk_size=1000):
            payload = archive.source_payload if isinstance(archive.source_payload, dict) else {}
            raw_province = str(payload.get("provinceName") or "").strip()
            if not raw_province:
                continue
            before = _current_values(archive)
            after = _region_values(payload, before, snapshot)
            if not after["province_code"]:
                unresolved[raw_province] += 1
                continue
            after = {field: after[field] for field in REGION_FIELDS}
            canonical_by_announcement_id[archive.announcement_id] = after
            if all(before[field] == after[field] for field in REGION_FIELDS[:6]):
                continue
            if before != after:
                archive_changes.append({
                    "id": archive.pk,
                    "source": archive.source,
                    "announcementId": archive.announcement_id,
                    "before": before,
                    "after": after,
                })

        pool_rows = {
            row.announcement_id: row
            for row in CrmProcurementAnnouncement.objects.filter(announcement_id__in=canonical_by_announcement_id).only(
                "announcement_id", *REGION_FIELDS
            )
        }
        for announcement_id, after in canonical_by_announcement_id.items():
            row = pool_rows.get(announcement_id)
            if row is None:
                continue
            before = _current_values(row)
            after = dict(after)
            if all(before[field] == after[field] for field in REGION_FIELDS[:6]):
                continue
            if before != after:
                pool_changes.append({
                    "id": announcement_id,
                    "before": before,
                    "after": after,
                })

        changes = {"archives": archive_changes, "pool": pool_changes}
        fingerprint_source = {"revision": snapshot.revision, "changes": _as_json(changes)}
        fingerprint = hashlib.sha256(json.dumps(
            fingerprint_source, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        report = {
            "revision": snapshot.revision,
            "scannedArchiveCount": archives.count(),
            "archiveChangeCount": len(archive_changes),
            "poolChangeCount": len(pool_changes),
            "unresolvedProvinceCounts": dict(sorted(unresolved.items())),
            "fingerprint": fingerprint,
            "changes": changes,
            "applied": False,
        }

        if options.get("apply"):
            if not options.get("expected_fingerprint") or options["expected_fingerprint"] != fingerprint:
                raise CommandError("预览指纹缺失或已变化，未写入；请重新生成预览并核对")
            self._apply_changes(archive_changes, pool_changes)
            report["applied"] = True

        path = Path(options["output"])
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as stream:
                os.chmod(path, 0o600)
                json.dump(report, stream, ensure_ascii=False, indent=2, default=str)
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError as exc:
            raise CommandError(f"报告文件已存在，不会覆盖：{path}") from exc

        summary = {key: value for key, value in report.items() if key != "changes"}
        self.stdout.write(json.dumps(summary, ensure_ascii=False))
        if not options.get("apply"):
            self.stdout.write("当前为只读预览；核对报告后，使用相同指纹和新的 --output 路径添加 --apply 执行。")

    @staticmethod
    def _apply_changes(archive_changes, pool_changes):
        archive_ids = [change["id"] for change in archive_changes]
        pool_ids = [change["id"] for change in pool_changes]
        with transaction.atomic():
            locked_archives = {
                row.pk: row
                for row in CrmProcurementAnnouncementArchive.objects.select_for_update().filter(pk__in=archive_ids)
            }
            locked_pool = {
                row.announcement_id: row
                for row in CrmProcurementAnnouncement.objects.select_for_update().filter(announcement_id__in=pool_ids)
            }
            for change in archive_changes:
                row = locked_archives.get(change["id"])
                if row is None or _current_values(row) != change["before"]:
                    raise CommandError(f"归档已被并发修改，未写入：{change['source']}/{change['announcementId']}")
            for change in pool_changes:
                row = locked_pool.get(change["id"])
                if row is None or _current_values(row) != change["before"]:
                    raise CommandError(f"情报池记录已被并发修改，未写入：{change['id']}")

            for change in archive_changes:
                for field, value in change["after"].items():
                    setattr(locked_archives[change["id"]], field, value)
            for change in pool_changes:
                for field, value in change["after"].items():
                    setattr(locked_pool[change["id"]], field, value)

            CrmProcurementAnnouncementArchive.objects.bulk_update(
                [locked_archives[change["id"]] for change in archive_changes],
                REGION_FIELDS,
                batch_size=200,
            )
            CrmProcurementAnnouncement.objects.bulk_update(
                [locked_pool[change["id"]] for change in pool_changes],
                REGION_FIELDS,
                batch_size=200,
            )
