from __future__ import annotations

import csv
import hashlib
import importlib.util
import os
import re
import sys
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from crm_api.crm.procurement_regions import procurement_region_values
from django.db import transaction
from django.utils import timezone

from crm_api.crm.permissions import (
    crm_sales_org_is_configured,
    get_crm_enabled_department_ids,
    get_crm_sales_org_related_users_by_province,
)
from crm_api import lecai as builtin_lecai
from crm_api.crm.region_directory import get_snapshot, bind_model_regions
from crm_api.models import CrmProcurementAnnouncement, CrmSalespersonPlannedRegion, Employee


LECAI_WORK_DIR = Path(os.getenv("LECAI_WORK_DIR", "/app/files/lecai"))
DEFAULT_LECAI_OUTPUT_DIR = Path(os.getenv("LECAI_OUTPUT_DIR", str(LECAI_WORK_DIR / "output")))
DEFAULT_LECAI_SPIDER_PATH = os.getenv("LECAI_SPIDER_PATH") or None
DEFAULT_LECAI_CREDENTIAL_FILE = Path(
    os.getenv("LECAI_CREDENTIALS_FILE")
    or os.getenv("LECAI_CREDENTIAL_FILE")
    or str(LECAI_WORK_DIR / "credentials.txt")
)
ALLOWED_FIRST_TYPES = {"采购预告", "采购公告", "采购结果"}
PRE_ANNOUNCEMENT_TYPES = {"采购预告", "采购公告"}
RESULT_TYPES = {"采购结果"}
UPDATE_FIELDS = [
    "region_resolution",
    "province_code", "city_code", "district_code", "district", "region_revision",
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
    "pool_stage",
    "process_status",
    "related_user_ids",
    "related_user_names",
    "pending_user_ids",
    "pending_user_names",
    "imported_at",
]
URL_PATTERN = re.compile(r"https?://")


def _text(row: dict, key: str) -> str:
    return str(row.get(key) or "").strip()


def _first_url(value: str) -> str:
    text = str(value or "").strip()
    match = URL_PATTERN.search(text)
    if not match:
        return ""
    next_match = URL_PATTERN.search(text, match.end())
    candidate = text[match.start():next_match.start() if next_match else len(text)].strip().rstrip(",，")
    if "{" not in candidate and "," in candidate:
        candidate = candidate.split(",", 1)[0].strip()
    return candidate.strip().strip("\"'")


def _datetime_or_none(value: str):
    normalized = str(value or "").strip()
    if not normalized:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(normalized, fmt)
            return timezone.make_aware(parsed, timezone.get_current_timezone())
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError:
        return None
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed.astimezone(timezone.get_current_timezone())


def _decimal_or_none(value: str):
    normalized = str(value or "").replace(",", "").strip()
    if not normalized:
        return None
    try:
        return Decimal(normalized)
    except (InvalidOperation, ValueError):
        return None


def _pool_stage(first_type: str) -> str:
    if first_type in PRE_ANNOUNCEMENT_TYPES:
        return CrmProcurementAnnouncement.POOL_PRE_ANNOUNCEMENT
    if first_type in RESULT_TYPES:
        return CrmProcurementAnnouncement.POOL_RESULT
    return ""


def _province_match_key(value: str) -> str:
    row = get_snapshot().resolve(value, "province")
    return row["code"] if row else ""


def _announcement_id(row: dict) -> str:
    explicit = _text(row, "announcementId")
    if explicit:
        return explicit
    seed = "|".join([
        _text(row, "announcementTitle"),
        _text(row, "projectCode"),
        _text(row, "releasedTime"),
        _text(row, "announcementUrl"),
    ])
    if not seed.strip("|"):
        return ""
    return f"lecai_{hashlib.sha1(seed.encode('utf-8')).hexdigest()}"


def _build_item(row: dict):
    first_type = _text(row, "firstAnnTypeName")
    if first_type not in ALLOWED_FIRST_TYPES:
        return None
    pool_stage = _pool_stage(first_type)
    if not pool_stage:
        return None
    announcement_id = _announcement_id(row)
    if not announcement_id:
        return None

    province = _text(row, "provinceFlagName") or _text(row, "districtProvinceName")
    if not province:
        return None
    city = _text(row, "cityFlagName") or _text(row, "districtCityName")
    title = _text(row, "announcementTitle") or _text(row, "annTitleHighLight")
    content = _text(row, "content") or _text(row, "annContentHighLight")
    purchaser = _text(row, "purchaserOrgName") or _text(row, "purchaserOrgNameKey")

    item = CrmProcurementAnnouncement(
        announcement_id=announcement_id,
        subscription_name=_text(row, "subscription_name"),
        title=title,
        project_code=_text(row, "projectCode"),
        project_name=_text(row, "projectName"),
        purchaser_org_name=purchaser,
        bid_supplier_org_name=_text(row, "bidSupplierOrgName"),
        purchase_way_name=_text(row, "purchaseWayName"),
        first_ann_type_name=first_type,
        second_ann_type_name=_text(row, "secondAnnTypeName"),
        **procurement_region_values(province, city, title=title, purchaser=purchaser),
        announcement_url=_first_url(_text(row, "announcementUrl")),
        released_time=_datetime_or_none(_text(row, "releasedTime")),
        apply_expire_time=_datetime_or_none(_text(row, "applyExpireTime")),
        tender_expire_time=_datetime_or_none(_text(row, "tenderExpireTime")),
        budget_amount=_decimal_or_none(_text(row, "budgetAmount")),
        bid_amount=_decimal_or_none(_text(row, "bidAmount")),
        content=content,
        pool_stage=pool_stage,
        process_status=CrmProcurementAnnouncement.PROCESS_PENDING,
    )
    return item


def _legacy_related_users_by_province() -> dict[str, list[dict]]:
    department_ids = get_crm_enabled_department_ids()
    if not department_ids:
        return {}
    rows = (
        CrmSalespersonPlannedRegion.objects
        .filter(department_id__in=department_ids, employee__status=Employee.STATUS_ACTIVE)
        .select_related("employee")
        .order_by("department_id", "sort_order", "employee_name", "employee_id")
    )
    related_by_province: dict[str, list[dict]] = {}
    seen_by_province: dict[str, set[str]] = {}
    for row in rows:
        province = str(row.province or "").strip()
        user_id = str(row.employee_id or "").strip()
        if not province or not user_id:
            continue
        if user_id in seen_by_province.setdefault(province, set()):
            continue
        seen_by_province[province].add(user_id)
        related_by_province.setdefault(province, []).append({
            "userId": user_id,
            "name": row.employee.name or row.employee_name or user_id,
        })
    return related_by_province


def _related_users_by_province() -> dict[str, list[dict]]:
    if crm_sales_org_is_configured():
        raw_map = get_crm_sales_org_related_users_by_province()
    else:
        raw_map = _legacy_related_users_by_province()

    related_by_province: dict[str, list[dict]] = {}
    seen_by_province: dict[str, set[str]] = {}
    for province, users in raw_map.items():
        keys = {str(province or "").strip(), _province_match_key(province)}
        for key in keys:
            if not key:
                continue
            for user in users:
                user_id = str(user.get("userId") or "").strip()
                name = str(user.get("name") or user_id).strip()
                if not user_id or user_id in seen_by_province.setdefault(key, set()):
                    continue
                seen_by_province[key].add(user_id)
                related_by_province.setdefault(key, []).append({"userId": user_id, "name": name})
    return related_by_province


def _assign_related_users(items: list[CrmProcurementAnnouncement]) -> None:
    from crm_api.models import CrmSalesOrgSetting, Employee
    from crm_api.crm.sales_territories import assignment_map, related_users_for_regions
    from crm_api.crm.permissions import get_crm_sales_org_user_ids_for_department_ids
    from crm_api.crm.region_directory import local_snapshot
    use_territories = CrmSalesOrgSetting.objects.filter(setting_key='sales-territories').exists()
    directory = local_snapshot() if use_territories else None
    assignments = assignment_map(directory) if use_territories else {}
    employees = list(Employee.objects.filter(user_id__in=get_crm_sales_org_user_ids_for_department_ids(),
        status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED)) if use_territories else []
    related_by_province = _related_users_by_province()
    for item in items:
        province = str(item.province_name or "").strip()
        related_users = related_users_for_regions(province, item.city_name, item.district,
            directory=directory, assignments=assignments, employees=employees) if use_territories else (
            related_by_province.get(province) or related_by_province.get(_province_match_key(province), []))
        item.related_user_ids = [str(user.get("userId") or "").strip() for user in related_users if str(user.get("userId") or "").strip()]
        item.related_user_names = [str(user.get("name") or "").strip() for user in related_users if str(user.get("name") or "").strip()]
        item.pending_user_ids = list(item.related_user_ids)
        item.pending_user_names = list(item.related_user_names)


def _converted_user_ids_by_announcement_ids(announcement_ids) -> dict[str, set[str]]:
    from crm_api.models import CrmOpportunity

    normalized_ids = {
        str(announcement_id or "").strip()
        for announcement_id in announcement_ids
        if str(announcement_id or "").strip()
    }
    result: dict[str, set[str]] = {}
    if not normalized_ids:
        return result
    for announcement_id, owner_user_id in (
        CrmOpportunity.objects
        .filter(
            deleted_at__isnull=True,
            lead_source="乐采",
            lecai_announcement_id__in=normalized_ids,
        )
        .exclude(owner_user_id="")
        .values_list("lecai_announcement_id", "owner_user_id")
    ):
        result.setdefault(str(announcement_id), set()).add(str(owner_user_id))
    return result


def _closed_status_for_empty_pending(announcement_id: str, converted_user_ids: dict[str, set[str]]) -> str:
    if converted_user_ids.get(str(announcement_id or "").strip()):
        return CrmProcurementAnnouncement.PROCESS_CONVERTED
    return CrmProcurementAnnouncement.PROCESS_INVALID


def _delete_empty_province_items() -> int:
    deleted, _ = CrmProcurementAnnouncement.objects.filter(province_name="").delete()
    return int(deleted or 0)


def _has_related_users(item: CrmProcurementAnnouncement) -> bool:
    return any(str(user_id or "").strip() for user_id in (item.related_user_ids or []))


def _csv_paths(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    if not path.exists():
        raise CommandError(f"Path does not exist: {path}")
    preferred = path / "lecai_subscription_all.csv"
    if preferred.exists():
        return [preferred]
    return sorted(item for item in path.glob("*.csv") if item.is_file())


def _upsert_items(
    items: list[CrmProcurementAnnouncement],
    batch_size: int,
    *,
    skip_existing: bool = False,
):
    batch_size = max(1, int(batch_size or 500))
    _assign_related_users(items)
    discarded_ids = [
        item.announcement_id
        for item in items
        if item.announcement_id and not _has_related_users(item)
    ]
    items = [item for item in items if _has_related_users(item)]
    now = timezone.now()
    existing_map = CrmProcurementAnnouncement.objects.in_bulk([item.announcement_id for item in items])
    converted_user_ids = _converted_user_ids_by_announcement_ids(item.announcement_id for item in items)
    create_items = []
    update_items = []
    for item in items:
        bind_model_regions(item)
        item.imported_at = now
        existing = existing_map.get(item.announcement_id)
        if existing is None:
            create_items.append(item)
            continue
        if skip_existing:
            continue
        if existing.process_status != CrmProcurementAnnouncement.PROCESS_PENDING:
            item.process_status = existing.process_status
            item.pending_user_ids = list(existing.pending_user_ids or [])
            item.pending_user_names = list(existing.pending_user_names or [])
        else:
            ignored_ids = {
                str(row.get("userId") or "").strip()
                for row in (existing.ignore_reasons or [])
                if isinstance(row, dict)
            }
            ignored_ids.update(converted_user_ids.get(item.announcement_id, set()))
            item.pending_user_ids = [
                user_id for user_id in item.related_user_ids
                if str(user_id or "").strip() and str(user_id or "").strip() not in ignored_ids
            ]
            name_by_id = {
                str(user_id or "").strip(): str(name or "").strip()
                for user_id, name in zip(item.related_user_ids, item.related_user_names)
                if str(user_id or "").strip()
            }
            item.pending_user_names = [name_by_id.get(user_id, user_id) for user_id in item.pending_user_ids]
            if not item.pending_user_ids:
                item.process_status = _closed_status_for_empty_pending(item.announcement_id, converted_user_ids)
        for field in UPDATE_FIELDS:
            setattr(existing, field, getattr(item, field))
        update_items.append(existing)

    with transaction.atomic():
        if discarded_ids and not skip_existing:
            CrmProcurementAnnouncement.objects.filter(announcement_id__in=discarded_ids).delete()
        if create_items:
            CrmProcurementAnnouncement.objects.bulk_create(create_items, batch_size=batch_size)
        if update_items:
            CrmProcurementAnnouncement.objects.bulk_update(update_items, UPDATE_FIELDS, batch_size=batch_size)

    counts = {
        "采购预公告池": CrmProcurementAnnouncement.objects.filter(
            pool_stage=CrmProcurementAnnouncement.POOL_PRE_ANNOUNCEMENT,
        ).count(),
        "采购结果池": CrmProcurementAnnouncement.objects.filter(
            pool_stage=CrmProcurementAnnouncement.POOL_RESULT,
        ).count(),
    }
    return create_items, update_items, counts


def _refresh_existing_related_users(batch_size: int) -> int:
    batch_size = max(1, int(batch_size or 500))
    items = list(CrmProcurementAnnouncement.objects.all().only(
        "announcement_id",
        "process_status",
        "province_name",
        "related_user_ids",
        "related_user_names",
        "pending_user_ids",
        "pending_user_names",
        "ignore_reasons",
    ))
    if not items:
        return 0
    converted_user_ids = _converted_user_ids_by_announcement_ids(item.announcement_id for item in items)
    existing_pending_by_id = {
        item.announcement_id: (
            list(item.pending_user_ids or []),
            list(item.pending_user_names or []),
        )
        for item in items
        if item.process_status != CrmProcurementAnnouncement.PROCESS_PENDING
    }
    _assign_related_users(items)
    discarded_items = [item for item in items if not _has_related_users(item)]
    items = [item for item in items if _has_related_users(item)]
    for item in items:
        if item.process_status == CrmProcurementAnnouncement.PROCESS_PENDING:
            ignored_ids = {
                str(row.get("userId") or "").strip()
                for row in (item.ignore_reasons or [])
                if isinstance(row, dict)
            }
            ignored_ids.update(converted_user_ids.get(item.announcement_id, set()))
            item.pending_user_ids = [
                user_id for user_id in item.related_user_ids
                if str(user_id or "").strip() and str(user_id or "").strip() not in ignored_ids
            ]
            name_by_id = {
                str(user_id or "").strip(): str(name or "").strip()
                for user_id, name in zip(item.related_user_ids, item.related_user_names)
                if str(user_id or "").strip()
            }
            item.pending_user_names = [name_by_id.get(user_id, user_id) for user_id in item.pending_user_ids]
            if not item.pending_user_ids:
                item.process_status = _closed_status_for_empty_pending(item.announcement_id, converted_user_ids)
            else:
                item.process_status = CrmProcurementAnnouncement.PROCESS_PENDING
        else:
            item.pending_user_ids, item.pending_user_names = existing_pending_by_id.get(
                item.announcement_id,
                (list(item.pending_user_ids or []), list(item.pending_user_names or [])),
            )
    with transaction.atomic():
        if discarded_items:
            CrmProcurementAnnouncement.objects.filter(
                announcement_id__in=[item.announcement_id for item in discarded_items],
            ).delete()
        if items:
            CrmProcurementAnnouncement.objects.bulk_update(
                items,
                ["process_status", "related_user_ids", "related_user_names", "pending_user_ids", "pending_user_names"],
                batch_size=batch_size,
            )
    return len(items)


def _load_lecai_spider(path: Path | None):
    if path is None:
        return builtin_lecai
    if not path.exists():
        raise CommandError(f"Lecai spider does not exist: {path}")
    module_name = "mj_lecai_subscription_spider"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise CommandError(f"Cannot load Lecai spider: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _crawl_lecai_items(options, stdout) -> tuple[list[CrmProcurementAnnouncement], int, int]:
    spider_path = Path(options["spider_path"]) if options.get("spider_path") else None
    spider = _load_lecai_spider(spider_path)
    credential_file = Path(options["credential_file"]) if options["credential_file"] else None
    if credential_file and not credential_file.exists():
        credential_file = None
    credentials = spider.read_credentials(credential_file)
    client = spider.LecaiClient(
        base_url=options["base_url"],
        timeout=float(options["timeout"] or 30),
        trust_env=bool(options["trust_env"]),
    )
    client.login(credentials)
    sleep_seconds = max(0, float(options["sleep"] or 0))

    def polite_sleep() -> None:
        if sleep_seconds > 0:
            time.sleep(sleep_seconds)

    subscriptions = client.subscriptions()
    polite_sleep()
    wanted_subscription_ids = {str(value) for value in (options.get("subscription_id") or [])}
    if wanted_subscription_ids:
        subscriptions = [sub for sub in subscriptions if str(sub.get("id")) in wanted_subscription_ids]
    if not subscriptions:
        raise CommandError("No Lecai subscription rules found.")

    first_types = set(options.get("first_ann_type") or [])
    if options.get("purchase_forecast_and_notice"):
        first_types.update(PRE_ANNOUNCEMENT_TYPES)

    seen = set()
    scanned = 0
    skipped = 0
    items = []
    for sub in subscriptions:
        sub_id = str(sub.get("id") or "")
        sub_name = sub.get("name") or sub_id
        detail = client.subscription_detail(sub_id)
        polite_sleep()
        stdout.write(f"Subscription {sub_name} ({sub_id})")

        total_pages = 1
        page = 1
        while page <= total_pages:
            payload = spider.build_page_payload(
                subscription=sub,
                detail=detail,
                page=page,
                page_size=int(options["page_size"] or 100),
                only_unread=bool(options["only_unread"]),
                is_released_time_desc=not bool(options["oldest_first"]),
                released_time_range=options.get("released_time_range"),
                keep_config_released_time_range=bool(options["keep_config_released_time_range"]),
            )
            page_data = client.subscription_items(payload)
            polite_sleep()
            page_items = page_data.get("data") or []
            total_pages = max(1, spider.to_int(page_data.get("totalPages"), 1))
            stdout.write(f"  page {page}/{total_pages}, items {len(page_items)}, total {page_data.get('totalElements')}")

            for raw_item in page_items:
                scanned += 1
                first_type = str(raw_item.get("firstAnnTypeName") or "")
                if first_types and first_type not in first_types:
                    skipped += 1
                    continue
                row = spider.flatten_item(raw_item, sub)
                item = _build_item(row)
                if item is None or item.announcement_id in seen:
                    skipped += 1
                    continue
                seen.add(item.announcement_id)
                items.append(item)

            if options["max_pages"] and page >= int(options["max_pages"]):
                break
            page += 1
    return items, scanned, skipped


class Command(BaseCommand):
    help = "Import Lecai crawler CSV rows into CRM procurement announcement pools."

    def add_arguments(self, parser):
        parser.add_argument(
            "path",
            nargs="?",
            default=str(DEFAULT_LECAI_OUTPUT_DIR),
            help="CSV file or output directory. Defaults to /app/files/lecai/output.",
        )
        parser.add_argument("--clear", action="store_true", help="Clear existing procurement announcements before import.")
        parser.add_argument("--refresh-related-users", action="store_true", help="Only refresh related users for existing procurement announcements.")
        parser.add_argument("--batch-size", type=int, default=500)
        parser.add_argument(
            "--skip-existing",
            action="store_true",
            help="Only create missing announcements and leave every existing row unchanged.",
        )
        parser.add_argument("--crawl", action="store_true", help="Crawl Lecai APIs directly instead of reading CSV files.")
        parser.add_argument("--spider-path", type=Path, default=DEFAULT_LECAI_SPIDER_PATH)
        parser.add_argument("--credential-file", type=Path, default=DEFAULT_LECAI_CREDENTIAL_FILE)
        parser.add_argument("--base-url", default="https://bx.lecaiyun.com")
        parser.add_argument("--page-size", type=int, default=100)
        parser.add_argument("--max-pages", type=int, default=1, help="Max pages per subscription when --crawl is used; 0 means all pages.")
        parser.add_argument("--subscription-id", action="append", help="Only crawl this subscription id. Can repeat.")
        parser.add_argument("--first-ann-type", action="append", help="Only keep this firstAnnTypeName. Can repeat.")
        parser.add_argument("--purchase-forecast-and-notice", action="store_true", help="Only keep 采购预告 and 采购公告.")
        parser.add_argument("--only-unread", action="store_true")
        parser.add_argument("--oldest-first", action="store_true")
        parser.add_argument("--released-time-range", default=None)
        parser.add_argument("--keep-config-released-time-range", action="store_true")
        parser.add_argument("--sleep", type=float, default=0.5)
        parser.add_argument("--timeout", type=float, default=30)
        parser.add_argument("--trust-env", action="store_true")

    def handle(self, *args, **options):
        if not options["skip_existing"]:
            deleted_empty_province = _delete_empty_province_items()
            if deleted_empty_province:
                self.stdout.write(f"Deleted {deleted_empty_province} rows without province.")

        if options["refresh_related_users"]:
            updated = _refresh_existing_related_users(int(options["batch_size"] or 500))
            self.stdout.write(self.style.SUCCESS(f"Refreshed related users for {updated} procurement announcement rows."))
            return

        if options["crawl"]:
            if options["clear"]:
                deleted, _ = CrmProcurementAnnouncement.objects.all().delete()
                self.stdout.write(f"Cleared {deleted} existing rows.")
            items, total_rows, skipped = _crawl_lecai_items(options, self.stdout)
            if not items:
                self.stdout.write(f"No rows imported from Lecai APIs. scanned={total_rows}, skipped={skipped}")
                return
            create_items, update_items, counts = _upsert_items(
                items,
                int(options["batch_size"] or 500),
                skip_existing=bool(options["skip_existing"]),
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Crawled {len(items)} rows from Lecai APIs. created={len(create_items)}, updated={len(update_items)}, scanned={total_rows}, skipped={skipped}, counts={counts}"
                )
            )
            return

        paths = _csv_paths(Path(options["path"]))
        if not paths:
            raise CommandError("No CSV files found.")

        if options["clear"]:
            deleted, _ = CrmProcurementAnnouncement.objects.all().delete()
            self.stdout.write(f"Cleared {deleted} existing rows.")

        seen = set()
        total_rows = 0
        skipped = 0
        items = []
        for path in paths:
            with path.open("r", encoding="utf-8-sig", newline="") as fp:
                reader = csv.DictReader(fp)
                for row in reader:
                    total_rows += 1
                    item = _build_item(row)
                    if item is None:
                        skipped += 1
                        continue
                    if item.announcement_id in seen:
                        skipped += 1
                        continue
                    seen.add(item.announcement_id)
                    items.append(item)

        if not items:
            self.stdout.write(f"No rows imported. scanned={total_rows}, skipped={skipped}")
            return

        create_items, update_items, counts = _upsert_items(
            items,
            int(options["batch_size"] or 500),
            skip_existing=bool(options["skip_existing"]),
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {len(items)} rows from {len(paths)} file(s). created={len(create_items)}, updated={len(update_items)}, scanned={total_rows}, skipped={skipped}, counts={counts}"
            )
        )
