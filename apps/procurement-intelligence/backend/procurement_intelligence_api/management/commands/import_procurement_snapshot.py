from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from procurement_intelligence_api.models import ProcurementAnnouncement


UPDATE_FIELDS = [
    "source",
    "subscription_name",
    "title",
    "project_code",
    "project_name",
    "purchaser_org_name",
    "bid_supplier_org_name",
    "purchase_way_name",
    "first_ann_type_name",
    "second_ann_type_name",
    "province_name",
    "city_name",
    "announcement_url",
    "released_time",
    "apply_expire_time",
    "tender_expire_time",
    "budget_amount",
    "bid_amount",
    "content",
    "content_is_full",
    "content_fetched_at",
    "source_imported_at",
    "updated_at",
]


def _text(value) -> str:
    return str(value or "").strip()


def _datetime(value):
    normalized = _text(value)
    if not normalized:
        return None
    parsed = parse_datetime(normalized)
    if parsed is None:
        raise ValueError(f"无法识别时间：{normalized}")
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def _decimal(value):
    normalized = _text(value).replace(",", "")
    if not normalized:
        return None
    try:
        return Decimal(normalized)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"无法识别金额：{normalized}") from exc


def _money_in_yuan(value):
    amount = _decimal(value)
    return None if amount is None else amount / Decimal("100")


def _build_item(row: dict) -> ProcurementAnnouncement:
    fields = row.get("fields") if isinstance(row.get("fields"), dict) else row
    announcement_id = _text(row.get("pk") or fields.get("announcement_id"))
    if not announcement_id:
        raise ValueError("缺少公告 ID")
    content_is_full = bool(fields.get("content_is_full"))
    legacy_content = _text(fields.get("content"))
    return ProcurementAnnouncement(
        announcement_id=announcement_id,
        source="乐采",
        subscription_name=_text(fields.get("subscription_name")),
        title=_text(fields.get("title")),
        project_code=_text(fields.get("project_code")),
        project_name=_text(fields.get("project_name")),
        purchaser_org_name=_text(fields.get("purchaser_org_name")),
        bid_supplier_org_name=_text(fields.get("bid_supplier_org_name")),
        purchase_way_name=_text(fields.get("purchase_way_name")),
        first_ann_type_name=_text(fields.get("first_ann_type_name")),
        second_ann_type_name=_text(fields.get("second_ann_type_name")),
        province_name=_text(fields.get("province_name")),
        city_name=_text(fields.get("city_name")),
        announcement_url=_text(fields.get("announcement_url")),
        released_time=_datetime(fields.get("released_time")),
        apply_expire_time=_datetime(fields.get("apply_expire_time")),
        tender_expire_time=_datetime(fields.get("tender_expire_time")),
        budget_amount=_money_in_yuan(fields.get("budget_amount")),
        bid_amount=_money_in_yuan(fields.get("bid_amount")),
        content=legacy_content if content_is_full else "",
        content_is_full=content_is_full,
        content_fetched_at=_datetime(fields.get("content_fetched_at")),
        source_imported_at=_datetime(fields.get("imported_at") or fields.get("source_imported_at")),
    )


class Command(BaseCommand):
    help = "Import a read-only procurement announcement snapshot into this App's database."

    def add_arguments(self, parser):
        parser.add_argument("path", type=Path)
        parser.add_argument("--batch-size", type=int, default=500)

    def handle(self, *args, **options):
        path: Path = options["path"]
        if not path.is_file():
            raise CommandError(f"快照文件不存在：{path}")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CommandError(f"无法读取快照：{exc}") from exc
        if not isinstance(payload, list):
            raise CommandError("快照根节点必须是数组")

        items = []
        errors = []
        for index, row in enumerate(payload, start=1):
            if not isinstance(row, dict):
                errors.append(f"第 {index} 条不是对象")
                continue
            try:
                items.append(_build_item(row))
            except ValueError as exc:
                errors.append(f"第 {index} 条：{exc}")
        if errors:
            preview = "；".join(errors[:5])
            raise CommandError(f"快照包含 {len(errors)} 条无效记录：{preview}")

        batch_size = max(1, min(5000, int(options["batch_size"] or 500)))
        now = timezone.now()
        for item in items:
            item.updated_at = now
        with transaction.atomic():
            ProcurementAnnouncement.objects.bulk_create(
                items,
                batch_size=batch_size,
                update_conflicts=True,
                update_fields=UPDATE_FIELDS,
                unique_fields=["announcement_id"],
            )
        self.stdout.write(self.style.SUCCESS(
            f"Imported {len(items)} procurement announcements; database total={ProcurementAnnouncement.objects.count()}."
        ))
