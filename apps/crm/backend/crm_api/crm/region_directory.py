"""Read-only, versioned CRM snapshot of Auth's administrative region directory."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import timedelta

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger(__name__)
_lock = threading.RLock()
_memory = None
_memory_until = 0
REFRESH_SECONDS = 86400
_PROVINCE_SUFFIXES = tuple(sorted((
    "壮族自治区",
    "回族自治区",
    "维吾尔自治区",
    "特别行政区",
    "自治区",
    "省",
    "市",
), key=len, reverse=True))


class RegionDirectoryError(ValueError):
    def __init__(self, message, *, status=503, code="REGION_DIRECTORY_UNAVAILABLE"):
        super().__init__(message)
        self.status, self.code = status, code


class RegionDirectoryErrorMiddleware(MiddlewareMixin):
    def process_exception(self, request, exception):
        if isinstance(exception, RegionDirectoryError):
            return JsonResponse({"error": str(exception), "code": exception.code}, status=exception.status)


def clear_memory():
    global _memory, _memory_until
    _memory, _memory_until = None, 0


def query_platform_regions(payload, *, countries=False):
    url = (os.getenv("AUTH_COUNTRY_DIRECTORY_URL", "http://auth-backend:8000/api/internal/directory/countries") if countries
           else os.getenv("AUTH_REGION_DIRECTORY_URL", "http://auth-backend:8000/api/internal/directory/administrative-regions"))
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "")
    if not secret:
        raise RegionDirectoryError("平台区域接口尚未配置")
    request = urllib.request.Request(url, method="POST", data=json.dumps(payload).encode(), headers={
        "Content-Type": "application/json", "X-Internal-Service": os.getenv("SERVICE_NAME", "crm-backend"),
        "X-Internal-Auth-Secret": secret, "X-Request-Id": uuid.uuid4().hex,
    })
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            result = json.loads(response.read().decode())
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        raise RegionDirectoryError("后台区域目录暂不可用，请稍后重试") from exc
    if not isinstance(result, dict) or result.get("ok") is not True or not result.get("revision"):
        raise RegionDirectoryError("后台区域目录返回格式错误")
    return result


class RegionSnapshot:
    def __init__(self, revision, tree, *, fetched_at=None, checked_at=None):
        self.revision, self.tree = str(revision), tree
        self.fetched_at, self.checked_at = fetched_at, checked_at
        self.items, self.by_code = [], {}
        if not isinstance(tree, list) or not tree:
            raise RegionDirectoryError("后台区域目录为空")

        def add(rows, level, parent=None, province=None, city=None):
            if not isinstance(rows, list):
                raise RegionDirectoryError("后台区域目录层级错误")
            for row in rows:
                if (not isinstance(row, dict) or not isinstance(row.get("code"), str)
                        or not re.fullmatch(r"[0-9]{6}", row["code"]) or row["code"] in self.by_code
                        or not all(isinstance(row.get(key), str) and row[key] for key in ("name", "pinyin", "pinyinInitials"))):
                    raise RegionDirectoryError("后台区域目录记录不完整")
                item = {key: row[key] for key in ("code", "name", "pinyin", "pinyinInitials")}
                item.update(level=level, parentCode=parent["code"] if parent else "",
                            provinceCode=province["code"] if province else row["code"],
                            cityCode=city["code"] if city else row["code"] if level == "city" else "",
                            path=f"{parent['path']} / {row['name']}" if parent else row["name"])
                self.items.append(item)
                self.by_code[item["code"]] = item
                if level == "province":
                    add(row.get("cities"), "city", item, item)
                elif level == "city":
                    add(row.get("districts"), "district", item, province, item)
        add(tree, "province")
        self.by_level = {level: [] for level in ("province", "city", "district")}
        self.children = {}
        for row in self.items:
            self.by_level[row["level"]].append(row)
            self.children.setdefault(row["parentCode"], []).append(row)
        self.names = {}
        for row in self.items:
            for parent in (None, row["parentCode"]):
                self.names.setdefault((row["level"], parent, row["name"]), []).append(row)
        self.stats = {f"{level}s": sum(row["level"] == level for row in self.items)
                      for level in ("province", "city", "district")}
        self.stats["cities"] = self.stats.pop("citys")

    def resolve(self, value, level, parent_code=None):
        value = str(value or "").strip()
        if not value:
            return None
        code_match = self.by_code.get(value)
        if code_match and code_match["level"] == level and (parent_code is None or code_match["parentCode"] == parent_code):
            return code_match
        exact = self.names.get((level, parent_code, value), [])
        if len(exact) == 1:
            return exact[0]
        return None

    def reference(self, province, city="", district=""):
        p = self.resolve(province, "province")
        c = self.resolve(city, "city", p["code"]) if p else None
        d = self.resolve(district, "district", c["code"]) if c else None
        return {"province": p, "city": c, "district": d}

    def compatibility_tree(self):
        def convert(row, level, parent=""):
            return {**row, "id": row["code"], "key": row["code"], "parentId": parent, "level": level,
                    "cities": [convert(c, "city", row["code"]) for c in row.get("cities", [])],
                    "districts": [convert(d, "district", row["code"]) for d in row.get("districts", [])]}
        return [convert(row, "province") for row in self.tree]


def local_snapshot():
    """Never make network calls from model saves or historical reads."""
    global _memory, _memory_until
    if _memory is not None and time.monotonic() < _memory_until:
        return _memory
    from ..models import CrmAdministrativeRegionSnapshot
    row = CrmAdministrativeRegionSnapshot.objects.filter(pk="auth").first()
    if row is None:
        return None
    _memory = RegionSnapshot(row.revision, row.items, fetched_at=row.fetched_at, checked_at=row.checked_at)
    _memory_until = time.monotonic() + 30
    return _memory


def get_snapshot(*, refresh=False):
    from ..models import CrmAdministrativeRegionSnapshot
    with _lock:
        snapshot = local_snapshot()
        if not refresh and snapshot and snapshot.checked_at > timezone.now() - timedelta(seconds=REFRESH_SECONDS):
            return snapshot
        # Serialize publication across web workers; an intact prior snapshot
        # stays available if Auth is temporarily unreachable.
        with transaction.atomic():
            row, _ = CrmAdministrativeRegionSnapshot.objects.get_or_create(pk="auth")
            row = CrmAdministrativeRegionSnapshot.objects.select_for_update().get(pk=row.pk)
            if not refresh and row.items and row.checked_at and row.checked_at > timezone.now() - timedelta(seconds=REFRESH_SECONDS):
                clear_memory()
                return local_snapshot()
            try:
                result = query_platform_regions({"ifRevision": row.revision} if row.revision else {})
                if result.get("notModified"):
                    if not row.items or result["revision"] != row.revision:
                        raise RegionDirectoryError("区域快照版本不一致")
                else:
                    next_snapshot = RegionSnapshot(result["revision"], result.get("items"))
                    if next_snapshot.stats != result.get("stats"):
                        raise RegionDirectoryError("后台区域目录数量不完整")
                    row.items, row.revision = next_snapshot.tree, next_snapshot.revision
                    row.fetched_at = timezone.now()
                row.checked_at = timezone.now()
                row.save()
            except RegionDirectoryError:
                if refresh or not row.items:
                    raise
                logger.warning("Region refresh failed; using last published Auth snapshot")
                # Retry after five minutes, without delaying every user request.
                row.checked_at = timezone.now() - timedelta(seconds=REFRESH_SECONDS - 300)
                row.save(update_fields=["checked_at"])
        clear_memory()
        return local_snapshot()


def _province_name_key(value):
    text = "".join(str(value or "").split())
    for suffix in _PROVINCE_SUFFIXES:
        if text.endswith(suffix):
            return text[:-len(suffix)]
    return text


def resolve_source_province(value, *, snapshot=None):
    """Resolve upstream province names that omit only the official suffix."""
    snapshot = snapshot or get_snapshot()
    exact = snapshot.resolve(value, "province")
    if exact:
        return exact
    key = _province_name_key(value)
    if not key:
        return None
    matches = [row for row in snapshot.by_level["province"] if _province_name_key(row["name"]) == key]
    return matches[0] if len(matches) == 1 else None


def resolve_source_city(value, province_code, *, snapshot=None):
    """Resolve an upstream city abbreviation only when unique within its province."""
    snapshot = snapshot or get_snapshot()
    province_code = str(province_code or "").strip()
    exact = snapshot.resolve(value, "city", province_code) if province_code else None
    if exact:
        return exact
    text = "".join(str(value or "").split())
    key = text[:-1] if text.endswith("市") else text
    if not key or not province_code:
        return None
    matches = [
        row for row in snapshot.by_level["city"]
        if row["provinceCode"] == province_code
        and (row["name"][:-1] if row["name"].endswith("市") else row["name"]) == key
    ]
    return matches[0] if len(matches) == 1 else None


def normalize_names(province, city="", district="", *, strict=False, snapshot=None):
    snapshot = snapshot or get_snapshot()
    refs = snapshot.reference(province, city, district)
    values = [str(province or "").strip(), str(city or "").strip(), str(district or "").strip()]
    for index, level in enumerate(("province", "city", "district")):
        ref = refs[level]
        if values[index] and not ref and strict:
            raise RegionDirectoryError(f"区域无法匹配后台目录：{' / '.join(values)}", status=400, code="INVALID_REGION")
        values[index] = ref["name"] if ref else ""
    return tuple(values)


def province_names(values, *, strict=False, snapshot=None):
    snapshot = snapshot or get_snapshot()
    result = []
    for value in values:
        row = snapshot.resolve(value, "province")
        if strict and not row:
            raise RegionDirectoryError(f"省份不在后台区域目录中：{value}", status=400, code="INVALID_REGION")
        name = row["name"] if row else ""
        if name and name not in result:
            result.append(name)
    return result


def bind_model_regions(instance, update_fields=None):
    """Only current directory names/codes may enter structured business fields."""
    if hasattr(instance, "address_scope"):
        from .country_directory import bind_customer_country
        update_fields = bind_customer_country(instance, update_fields)
        if instance.address_scope == "overseas":
            return update_fields
    fields = instance.REGION_NAME_FIELDS
    code_fields = ("province_code", "city_code", "district_code")
    if update_fields is not None and not set((*fields, *code_fields)).intersection(update_fields):
        return update_fields
    snapshot = local_snapshot()
    names = [getattr(instance, field, "") for field in fields]
    # Explicit code writes are resolved through the same hierarchy. Ordinary
    # name-field edits (including clearing a parent) must not resurrect old codes.
    code_write = (update_fields is not None and set(code_fields).intersection(update_fields)
                  and not set(fields).intersection(update_fields))
    if code_write or (instance._state.adding and not any(names)):
        names = [getattr(instance, field, "") for field in code_fields]
    if not snapshot:
        if any(names) or any(getattr(instance, level + "_code", "") for level in ("province", "city", "district")):
            raise RegionDirectoryError("后台区域快照尚未就绪，请刷新区域目录")
        return update_fields
    refs = snapshot.reference(*names)
    changed = []
    normalized = normalize_names(*names, strict=True, snapshot=snapshot)
    for field, value in zip(fields, normalized):
        if hasattr(instance, field):
            setattr(instance, field, value)
            changed.append(field)
    for level in ("province", "city", "district"):
        field = f"{level}_code"
        setattr(instance, field, refs[level]["code"] if refs[level] else "")
        changed.append(field)
    instance.region_revision = snapshot.revision
    changed.append("region_revision")
    return set(update_fields) | set(changed) if update_fields is not None else None


def province_query(values, *, prefix=""):
    """Keep province-based business access tied to authoritative codes."""
    from django.db.models import Q
    snapshot = local_snapshot()
    names = {str(value).strip() for value in values if str(value).strip()}
    codes = {row["code"] for value in names if snapshot and (row := snapshot.resolve(value, "province"))}
    return Q(**{prefix + "province_code__in": codes})
