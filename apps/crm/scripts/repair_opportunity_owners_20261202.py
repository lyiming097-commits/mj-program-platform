"""Run with CRM manage.py shell; defaults to a read-only repair preview.

Apply only after the preview and a verified database dump have been saved to
the platform backup pool. The preview SHA-256 guards every field against edits
between review and application. This is a one-time data repair, not a migration.
"""
import hashlib
import json
import os

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction

from crm_api.models import CrmHistoryLog, CrmOpportunity, Employee


DECISIONS = {
    "opp-stat260929ng-1c440f05e64f10d186d27f67": {
        "name": "MJ-2026-01-017阜阳职业技术学院",
        "previous_owner": "杨惠涵、陈足辉",
        "owner": "陈足辉",
        "owner_user_id": "5062202838132862",
        "reason": "用户于2026-12-02明确指定保留陈足辉为主业务员。",
    },
    "opp-stat260929ng-4c3561d55a9f4df48cacd695": {
        "name": "MJ-2026-07-015上海海事大学-讲台+机柜",
        "previous_owner": "肖春蕾、张新楠",
        "owner": "张新楠",
        "owner_user_id": "143333401224236240",
        "reason": "同合同号订单档案商机opp-excel26-92d744c42cdf9bbed9ac26ad明确为张新楠，经销商和终端客户的负责人也均为张新楠。",
    },
    "opp-stat260929ng-6f7db22598b9cc37748bebc4": {
        "name": "MJ-2026-07-024-弘益中学",
        "previous_owner": "王坚、张策",
        "owner": "王坚",
        "owner_user_id": "0127363269939311",
        "reason": "合并前商机opp-import-final-1d80ef82392e49fb9b89c32a明确为王坚，经销商杭州云颂科技有限公司的负责人也为王坚。",
    },
    "opp-stat260929ng-e662017cd93756d1bc48569a": {
        "name": "MJ-2026-08-007重庆师范大学",
        "previous_owner": "李健康、肖春蕾",
        "owner": "李健康",
        "owner_user_id": "0553246826076864",
        "reason": "用户于2026-12-02明确指定保留李健康为主业务员。",
    },
}


def snapshot(item):
    return {field.attname: getattr(item, field.attname) for field in item._meta.concrete_fields}


def encode(value):
    return json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True)


apply = os.environ.get("CRM_OWNER_REPAIR_APPLY") == "1"
backup = os.environ.get("CRM_OWNER_REPAIR_BACKUP", "")
expected = os.environ.get("CRM_OWNER_REPAIR_EXPECTED_SHA256", "")
if apply and (not backup.startswith("/data/backup-pool/mj_program_platform/") or len(expected) != 64):
    raise RuntimeError("Apply requires a verified pool backup and preview SHA-256")

with transaction.atomic():
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = '5s'")
        if not apply:
            cursor.execute("SET TRANSACTION READ ONLY")
    query = CrmOpportunity.objects.filter(pk__in=DECISIONS).order_by("opportunity_id")
    if apply:
        query = query.select_for_update()
    items = list(query)
    if len(items) != len(DECISIONS):
        raise RuntimeError("Repair target set changed")
    before = [snapshot(item) for item in items]
    digest = hashlib.sha256(encode(before).encode()).hexdigest()
    if apply and digest != expected:
        raise RuntimeError("Records changed since preview; obtain a new backup and review")
    for item in items:
        decision = DECISIONS[item.pk]
        if (item.name != decision["name"] or item.deleted_at is not None
                or item.owner != decision["previous_owner"] or item.owner_user_id):
            raise RuntimeError(f"Unexpected ownership state: {item.pk}")
        if decision["owner"] not in item.participants or decision["owner_user_id"] not in item.participant_user_ids:
            raise RuntimeError(f"Chosen owner is not an existing participant: {item.pk}")
        if not Employee.objects.filter(
            pk=decision["owner_user_id"], name=decision["owner"],
            status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED,
        ).exists():
            raise RuntimeError(f"Chosen employee identity is not active: {item.pk}")
    report = {"mode": "apply" if apply else "preview", "before_sha256": digest,
              "decisions": DECISIONS, "before": before}
    if apply:
        log_ids = []
        for item, original in zip(items, before):
            decision = DECISIONS[item.pk]
            item.owner = decision["owner"]
            item.owner_user_id = decision["owner_user_id"]
            item.save(update_fields=["owner", "owner_user_id", "updated_at"])
            item.refresh_from_db()
            changed = {key for key, value in snapshot(item).items() if value != original[key]}
            if changed != {"owner", "owner_user_id", "updated_at"}:
                raise RuntimeError(f"Unexpected changed fields: {item.pk}: {changed}")
            log = CrmHistoryLog.objects.create(
                module="opportunity", target_id=item.pk, target_name=item.name, action="update",
                actor_user_id="crm-owner-repair", actor_name="商机业务员数据修复",
                summary=(f"修复历史导入的多业务员：{decision['previous_owner']} → {item.owner}；"
                         f"补齐业务员ID：{item.owner_user_id}。参与人员及金额保持原值。\n"
                         f"依据：{decision['reason']}\n"
                         f"批次：single-owner-20261202；备份：{backup}；快照SHA256：{digest}"),
            )
            log_ids.append(log.pk)
        report.update(after=[snapshot(item) for item in items], history_ids=log_ids, backup=backup)
        from crm_api.crm.views import _bump_customer_list_cache_version, _bump_opportunity_list_cache_version
        transaction.on_commit(_bump_opportunity_list_cache_version)
        transaction.on_commit(_bump_customer_list_cache_version)

print(encode(report))
