"""Explicit background dispatch; browsing and preview never enqueue notifications."""
from django.db import transaction
from django.utils import timezone
from platform_auth.robot_messages import RobotMessageClient, RobotMessageError

from ..models import CrmCustomer, CrmCustomerCompletionNotice, Employee, DepartmentEmployee
from . import permissions
from .customer_completion import customer_queryset, progress_rows, visit_time


def recipients():
    scope = permissions.build_crm_sales_org_scope()
    active = set(Employee.objects.filter(status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED).values_list("user_id", flat=True))
    leaders = {}
    if scope["configured"]:
        enabled = active & set(scope["user_ids"])
        for leader, members in scope["leader_user_ids_by_user"].items():
            if leader in active:
                for member in members:
                    if member != leader:
                        leaders.setdefault(member, set()).add(leader)
    else:
        memberships = DepartmentEmployee.objects.filter(department_id__in=permissions.get_crm_enabled_department_ids()).select_related("department")
        enabled = set()
        for membership in memberships:
            if membership.employee_id in active:
                enabled.add(membership.employee_id)
                leader = str(membership.department.manager_user_id or "")
                if leader in active and leader != membership.employee_id:
                    leaders.setdefault(membership.employee_id, set()).add(leader)
    return enabled, leaders


def dispatch(*, since, send=False, now=None, client=None):
    """since is an explicit rollout boundary, to avoid accidentally notifying years of history."""
    now = now or timezone.now()
    if not since or since.tzinfo is None:
        raise ValueError("必须指定带时区的提醒生效时间")
    enabled, leaders = recipients()
    result = {"dryRun": not send, "candidates": 0, "queued": 0, "accepted": 0, "failed": 0, "withoutLeader": 0}
    ids = CrmCustomer.objects.filter(deleted_at__isnull=True, owner_user_id__in=enabled,
        visits__isnull=False, visits__deleted_at__isnull=True).order_by("pk").values_list("pk", flat=True).distinct()
    client = client or (RobotMessageClient() if send else None)
    batch = []

    def process(customer_ids):
        for row in progress_rows(customer_queryset(CrmCustomer.objects.filter(pk__in=customer_ids, deleted_at__isnull=True)), now=now):
            owner = row["ownerUserId"]
            if owner not in enabled:
                continue
            for stage in row["stages"]:
                if stage["status"] == "met" or visit_time(stage["visitedAt"]) < since:
                    continue
                targets = [("owner", owner)]
                if stage["status"] == "overdue":
                    target_leaders = leaders.get(owner, set())
                    if not target_leaders:
                        result["withoutLeader"] += 1
                    targets += [("leader", uid) for uid in sorted(target_leaders)]
                for kind, recipient in targets:
                    result["candidates"] += 1
                    if not send:
                        continue
                    prefix = "客户资料补全逾期，请督促业务员完成。" if kind == "leader" else "拜访客户后请及时补全客户资料。"
                    content = (f'{prefix}\n客户：{row["customerName"]}\n业务员：{row["ownerName"] or owner}'
                        f'\n第{stage["stage"]}次拜访要求：{stage["targetPercent"]}%'
                        f'\n提醒生成时完善度：{row["completeness"]["percent"]}%'
                        f'\n截止时间：{visit_time(stage["dueAt"]).strftime("%Y-%m-%d %H:%M")}'
                        '\n请在 CRM 工作日志的“客户待完善”中处理，补全后自动解除。')
                    notice, _ = CrmCustomerCompletionNotice.objects.get_or_create(customer_id=row["customerId"],
                        stage=stage["stage"], kind=kind, recipient_user_id=recipient,
                        defaults={"payload": {"content": content, "user_ids": [recipient],
                            "business_key": f'crm:customer-completion:{row["customerId"]}:{stage["stage"]}:{kind}'[:200]}})
                    with transaction.atomic():
                        notice = CrmCustomerCompletionNotice.objects.select_for_update().get(pk=notice.pk)
                        if notice.status in {"accepted", "failed", "partial", "unknown"}:
                            continue
                        # Resolve before retry, preserving the original immutable payload/UUID even after edits.
                        try:
                            try:
                                response = client.get(str(notice.message_request_id))
                            except RobotMessageError as error:
                                if error.status_code != 404:
                                    raise
                                # Recheck the live customer before a first send or a retry that
                                # Auth has not accepted. Edits/transfers must stop stale reminders.
                                fresh = progress_rows(customer_queryset(CrmCustomer.objects.filter(
                                    pk=row["customerId"], deleted_at__isnull=True, owner_user_id=owner)), now=now)
                                current_enabled, current_leaders = recipients()
                                if (not fresh or owner not in current_enabled
                                    or (kind == "leader" and recipient not in current_leaders.get(owner, set()))
                                    or not any(item["stage"] == stage["stage"] and item["status"] != "met"
                                        and (kind != "leader" or item["status"] == "overdue")
                                        for item in fresh[0]["stages"])):
                                    continue
                                response = client.send(message_request_id=str(notice.message_request_id), **notice.payload)
                            notice.status = response.get("status") or "sending"
                            notice.error_code = ""
                            result["accepted" if notice.status == "accepted" else "queued"] += 1
                        except RobotMessageError as error:
                            notice.error_code = error.code
                            # Keep uncertain requests queryable with their original ID; never mint a retry ID.
                            result["failed"] += 1
                        notice.checked_at = now
                        notice.save(update_fields=["status", "error_code", "checked_at"])

    for customer_id in ids.iterator(chunk_size=100):
        batch.append(customer_id)
        if len(batch) == 100:
            process(batch)
            batch = []
    if batch:
        process(batch)
    return result
