"""Resumable, conservative customer normalization; paid requests never auto-page."""
import os
import re
import unicodedata
import uuid
from collections import Counter, defaultdict
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from .. import models as m
from .customer_merge import merge_reviewed_customers, snapshot
from .customer_names import sync_customer_references
from .customer_registry import valid_credit_no

ACTOR = "system:registry-normalization"


def name_key(value):
    # Typography only. Do not remove company suffixes, campuses or branch names.
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value or "")))


def local_name_keys(value, customer):
    keys = {name_key(value)}
    # Only the customer's explicit province/city prefix can omit 省/市/县.
    # No substring, brand, corporate-suffix or subsidiary approximation.
    for area in (customer.get("province", ""), customer.get("city", "")):
        area = name_key(area)
        if len(area) > 2 and area.endswith(("省", "市", "县")):
            for key in list(keys):
                if key.startswith(area):
                    keys.add(area[:-1] + key[len(area):])
    return keys


def append_original_names(remark, old_names, new_name):
    lines = str(remark or "").splitlines()
    for old in dict.fromkeys(old_names):
        line = "原公司名：" + old
        if old and old != new_name and line not in lines:
            lines.append(line)
    return "\n".join(lines)


def registry_call(operation, payload):
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    if not secret:
        raise RuntimeError("工商服务凭据未配置，未继续查询")
    base = os.getenv("AUTH_BUSINESS_REGISTRY_INTERNAL_URL", "http://auth-backend:8000/api/internal/business-registry").rstrip("/")
    try:
        response = requests.post(base + "/" + operation, json=payload, headers={
            "X-Internal-Service": os.getenv("SERVICE_NAME", "crm-backend"),
            "X-Internal-Auth-Secret": secret, "X-Request-Id": uuid.uuid4().hex,
        }, timeout=(5, 40), allow_redirects=False)
        if response.status_code == 404 and operation == "queries/get":
            return None
        data = response.json()
    except (requests.RequestException, ValueError):
        raise RuntimeError("工商服务连接中断，已保留原查询编号；下次先读取原结果") from None
    if response.status_code not in (200, 202) or not isinstance(data, dict) or not data.get("ok"):
        raise RuntimeError("工商服务拒绝请求，已停止本轮查询；未自动重试")
    return data


@contextmanager
def maintenance_lock():
    """Serializes every batch, including network time and query-limit reservation."""
    if connection.vendor != "postgresql":
        yield
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(742913069)")
        if not cursor.fetchone()[0]:
            raise ValueError("已有客户工商规范化任务正在运行")
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(742913069)")


def create_run(run_id, paid_limit):
    with transaction.atomic():
        if m.CrmCustomerRegistryRun.objects.filter(pk=run_id).exists():
            raise ValueError("任务已存在，请继续原任务，不重复创建查询")
        run = m.CrmCustomerRegistryRun.objects.create(run_id=run_id, paid_limit=paid_limit)
        profiles = {p.customer_id: p for p in m.CrmCustomerRegistryProfile.objects.all()}
        items = []
        for customer in m.CrmCustomer.objects.filter(deleted_at__isnull=True, merge_alias__isnull=True).order_by("pk"):
            profile = profiles.get(customer.pk)
            item = m.CrmCustomerRegistryRunItem(run=run, customer=customer, original=snapshot(customer),
                                               profile_before=snapshot(profile) if profile else None)
            item.original["_updated_at_exact"] = customer.updated_at.isoformat()
            if profile and profile.source == "registry" and profile.verification_status == "verified" and valid_credit_no(profile.credit_no):
                item.status = "existing"
                item.match = {"companyName": customer.name, "creditNo": profile.credit_no,
                              "evidenceId": profile.query_request_id or "existing-verified-profile"}
            else:
                code = (profile.credit_no if profile else "") or customer.tax_number.strip().upper()
                keyword = code if valid_credit_no(code) else name_key(customer.name)
                if not 2 <= len(keyword) <= 200:
                    item.status, item.outcome = "review", {"reason": "客户名称过短或过长，未收费查询"}
                else:
                    item.lookup, _ = m.CrmCustomerRegistryLookup.objects.get_or_create(
                        keyword=keyword, defaults={"request_id": uuid.uuid4(), "run": run})
            items.append(item)
        m.CrmCustomerRegistryRunItem.objects.bulk_create(items, batch_size=500)
    return run


def reliable_match(item, result):
    if result.get("status") != "succeeded" or result.get("truncated"):
        return None
    old = item.original
    profile = item.profile_before or {}
    known_code = profile.get("credit_no") or old.get("tax_number", "").strip().upper()
    known_code = known_code if valid_credit_no(known_code) else ""
    matches = {}
    for candidate in result.get("companies", []):
        name, code = candidate.get("companyName", "").strip(), candidate.get("creditNo", "").strip().upper()
        if not name or len(name) > 255 or not valid_credit_no(code):
            continue
        if known_code:
            acceptable = code == known_code
            basis = "credit_no"
        else:
            acceptable = bool(local_name_keys(name, old) & local_name_keys(old["name"], old))
            basis = "exact_name" if name_key(name) == name_key(old["name"]) else "administrative_suffix"
        if acceptable:
            matches[(name_key(name), code)] = {"companyName": name, "creditNo": code,
                "evidenceId": candidate.get("evidenceId") or result.get("queryRequestId", ""), "matchBasis": basis}
    return next(iter(matches.values())) if len(matches) == 1 else None


def populate_cache(run, call=registry_call):
    pending = list(m.CrmCustomerRegistryLookup.objects.filter(run_items__run=run, status="pending", attempted_at__isnull=True).distinct().order_by("pk"))
    for start in range(0, len(pending), 100):
        batch = pending[start:start + 100]
        response = call("companies/cached", {"keywords": [row.keyword for row in batch]})
        by_key = {row["keyword"]: row for row in response["items"]}
        for lookup in batch:
            cached = by_key.get(lookup.keyword, {})
            result = {"status": "succeeded", "companies": cached.get("companies", []), "truncated": cached.get("truncated", False)}
            items = list(m.CrmCustomerRegistryRunItem.objects.filter(run=run, lookup=lookup))
            if result["companies"] and all(reliable_match(item, result) for item in items):
                lookup.status, lookup.result = "cached", result
                lookup.save(update_fields=["status", "result", "updated_at"])


def query_run(run, max_new, *, call=registry_call, progress=None, workers=1):
    complete_frozen_timestamps(run)
    populate_cache(run, call=call)
    new_count = 0
    consecutive_failures = 0
    if not 1 <= workers <= 3:
        raise ValueError("并发范围须为1–3")
    lookups = iter(m.CrmCustomerRegistryLookup.objects.filter(run_items__run=run)
                   .exclude(status__in=["cached", "succeeded", "empty", "failed"]).distinct().order_by("request_id"))

    def fetch(lookup, resume):
        if resume:
            # A lost HTTP response must never allocate another paid query UUID.
            result = call("queries/get", {"queryRequestId": str(lookup.request_id)})
            if result is not None:
                return result
        return call("search", {"keyword": lookup.keyword, "pageNum": 1, "pageSize": 20,
                               "queryRequestId": str(lookup.request_id)})

    # Only network work runs in threads. Reservations and every receipt are
    # persisted by the lock-holding parent before scheduling the next window.
    with ThreadPoolExecutor(max_workers=workers) as executor:
        while True:
            window = {}
            for lookup in lookups:
                resume = bool(lookup.attempted_at)
                if not resume:
                    reserved = m.CrmCustomerRegistryLookup.objects.filter(run=run, attempted_at__isnull=False).count()
                    if new_count >= max_new or reserved >= run.paid_limit:
                        continue
                    lookup.attempted_at, lookup.status = timezone.now(), "uncertain"
                    lookup.save(update_fields=["attempted_at", "status", "updated_at"])
                    new_count += 1
                window[executor.submit(fetch, lookup, resume)] = lookup
                if len(window) >= workers:
                    break
            if not window:
                break
            failure = None
            for future in as_completed(window):
                lookup = window[future]
                try:
                    result = future.result()
                    if result.get("status") not in ("succeeded", "empty", "running", "failed"):
                        raise RuntimeError("工商返回状态不正确，保留原查询编号并停止")
                    lookup.status, lookup.result = result["status"], result
                    lookup.save(update_fields=["status", "result", "updated_at"])
                    consecutive_failures = consecutive_failures + 1 if lookup.status == "failed" else 0
                    if progress:
                        progress(lookup)
                    if consecutive_failures >= 3:
                        failure = RuntimeError("工商服务连续三次查询失败，已停止收费查询；原编号和失败结果已保存")
                except RuntimeError as error:
                    failure = error
            if failure:
                match_run(run)
                raise failure
    match_run(run)
    return run_report(run)


def match_run(run):
    for item in m.CrmCustomerRegistryRunItem.objects.filter(run=run, status__in=["pending", "matched", "review"]).select_related("lookup"):
        if not item.lookup_id or item.lookup.status in ("pending", "uncertain", "running"):
            continue
        match = reliable_match(item, item.lookup.result)
        item.match = match or {}
        item.status = "matched" if match else "review"
        item.outcome = {} if match else {"reason": "无完整信用代码、名称不精确匹配、候选歧义或查询失败", "queryStatus": item.lookup.status}
        item.save(update_fields=["match", "status", "outcome", "updated_at"])


def _assert_unchanged(item, customer):
    original = {key: value for key, value in item.original.items() if key != "_updated_at_exact"}
    if (snapshot(customer) != original
            or customer.updated_at.isoformat() != item.original.get("_updated_at_exact", customer.updated_at.isoformat())):
        raise ValueError("任务开始后客户已编辑或删除，保留现状待核对")
    profile = m.CrmCustomerRegistryProfile.objects.select_for_update().filter(customer=customer).first()
    if (snapshot(profile) if profile else None) != item.profile_before:
        raise ValueError("任务开始后客户规范信息已变化，保留现状待核对")


def complete_frozen_timestamps(run):
    """Upgrade pre-write snapshots only if all original data still matches."""
    changed = []
    for item in m.CrmCustomerRegistryRunItem.objects.filter(run=run).select_related("customer"):
        if "_updated_at_exact" not in item.original and snapshot(item.customer) == item.original:
            item.original["_updated_at_exact"] = item.customer.updated_at.isoformat()
            changed.append(item)
    m.CrmCustomerRegistryRunItem.objects.bulk_update(changed, ["original"], batch_size=500)


def apply_group(run, items, backup_dir):
    # The most recently updated original wins; program writes cannot change this order.
    items = sorted(items, key=lambda item: (item.original.get("_updated_at_exact", item.original["updated_at"]), item.customer_id), reverse=True)
    target_item, sources = items[0], items[1:]
    identity = dict(target_item.match)
    if len({item.match["creditNo"] for item in items}) != 1:
        raise ValueError("待合并客户的主体代码不一致，需人工核对")
    # Official renames can appear under both former/current names in purchased
    # snapshots. The reliable full code identifies the subject; the latest
    # original customer supplies the retained name and all evidence is archived.
    identity["supportingEvidence"] = [{"customerId": item.customer_id, **item.match} for item in items]
    with transaction.atomic():
        ids = [item.customer_id for item in items]
        customers = {c.pk: c for c in m.CrmCustomer.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
        for item in items:
            if customers[item.customer_id].business_info_locked:
                raise ValueError("客户工商信息已锁定，请先由 CRM 管理员解锁后再规范化")
            _assert_unchanged(item, customers[item.customer_id])
        # Nonempty profile codes also include deleted records. Never revive these automatically.
        if m.CrmCustomerRegistryProfile.objects.filter(credit_no=identity["creditNo"]).exclude(customer_id__in=ids).exists():
            raise ValueError("主体代码被任务外客户或已删除客户占用，需核对")
        target = customers[target_item.customer_id]
        if sources:
            plan = {"groups": [{"target": target.pk, "sources": [item.customer_id for item in sources],
                "expected": {item.customer_id: item.original["updated_at"] for item in items},
                "reason": f"工商接口可靠同主体核验，按任务前更新时间保留最新客户；任务 {run.pk}"}]}
            outcome = merge_reviewed_customers(plan, apply=True, backup_dir=backup_dir, verified_identity=identity)
        else:
            from .views import _normalize_customer_name_for_dedupe, _bump_crm_default_cache_versions
            normalized = _normalize_customer_name_for_dedupe(identity["companyName"])
            if not normalized or m.CrmCustomerNameKey.objects.filter(normalized_name=normalized).exclude(customer=target).exists():
                raise ValueError("名称索引与其他客户冲突，需核对")
            before = snapshot(target)
            target.name = identity["companyName"]
            target.remark = append_original_names(target.remark, [before["name"]], target.name)
            target.tax_number = identity["creditNo"]
            target.save()
            profile = m.CrmCustomerRegistryProfile.objects.filter(customer=target).first() or m.CrmCustomerRegistryProfile(customer=target, revision=0)
            profile.source, profile.credit_no = "registry", identity["creditNo"]
            profile.query_request_id, profile.verification_status = identity["evidenceId"], "verified"
            profile.verified_at, profile.updated_by = timezone.now(), ACTOR
            profile.revision += 1
            profile.save()
            m.CrmCustomerNameKey.objects.filter(customer=target).delete()
            m.CrmCustomerNameKey.objects.create(customer=target, normalized_name=normalized)
            sync_customer_references(target)
            m.CrmHistoryLog.objects.create(module="customer", target_id=target.pk, target_name=target.name,
                actor_user_id=ACTOR, actor_name="系统（工商规范化）", action="update",
                summary=f"工商核验：{before['name']} → {target.name}；代码 {identity['creditNo']}；任务 {run.pk}；查询证据 {identity['evidenceId']}")
            outcome = {"target": target.pk, "renamed": before["name"] != target.name, "before": before}
            transaction.on_commit(_bump_crm_default_cache_versions)
        # Receipt and customer changes share the transaction: retries cannot apply twice.
        for item in items:
            item.status = "applied" if item.customer_id == target.pk else "merged"
            item.outcome = {"target": target.pk, "details": outcome if item.customer_id == target.pk else {},
                            "renamed": item.original["name"] != identity["companyName"]}
            item.save(update_fields=["status", "outcome", "updated_at"])
    return target.pk


def apply_run(run, backup_dir):
    match_run(run)
    groups = defaultdict(list)
    for item in m.CrmCustomerRegistryRunItem.objects.filter(run=run, status__in=["matched", "existing"]):
        groups[item.match["creditNo"]].append(item)
    for code, items in groups.items():
        if not any(item.status == "matched" for item in items):
            continue
        # An unfinished or ambiguous customer might also be this subject. A later
        # resume may merge into the prior survivor, always using frozen timestamps.
        prior = list(m.CrmCustomerRegistryRunItem.objects.filter(run=run, status="applied", match__creditNo=code))
        if prior:
            # Partial applications are explicit conflicts, never silently pick a newer write.
            for item in items:
                item.status, item.outcome = "blocked", {"reason": "同主体已有本任务处理记录，需以冻结时间复核合并"}
                item.save(update_fields=["status", "outcome", "updated_at"])
            continue
        try:
            apply_group(run, items, backup_dir)
        except (ValueError, m.CrmCustomer.DoesNotExist) as error:
            for item in items:
                if item.status != "existing":
                    item.status, item.outcome = "blocked", {"reason": str(error)}
                    item.save(update_fields=["status", "outcome", "updated_at"])
    return run_report(run)


def run_report(run):
    items = list(m.CrmCustomerRegistryRunItem.objects.filter(run=run))
    lookups = list(m.CrmCustomerRegistryLookup.objects.filter(Q(run=run) | Q(run_items__run=run)).distinct())
    return {"runId": run.pk, "customers": len(items), "paidLimit": run.paid_limit,
            "paidRequestsReserved": sum(row.attempted_at is not None for row in lookups),
            "cacheKeywords": sum(row.status == "cached" for row in lookups),
            "uniqueKeywords": len(lookups), "queryStates": dict(Counter(row.status for row in lookups)),
            "customerStates": dict(Counter(item.status for item in items)),
            "renamed": sum(item.status in ("applied", "merged") and item.outcome.get("renamed", False) for item in items)}
