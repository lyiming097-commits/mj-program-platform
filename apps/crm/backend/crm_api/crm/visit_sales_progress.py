"""Sales calendar events backed by the CRM business audit trail."""

import json
import re
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from ..models import CrmCustomer, CrmCustomerContact, CrmHistoryLog, CrmOpportunity, Employee
from . import worklogs


BUSINESS_ZONE = ZoneInfo("Asia/Shanghai")
STAGES = ("在跟线索", "确认商机", "方案渗透", "标前准备", "挂网投标", "中标待签", "待审合同", "已签合同")
STAGE_KINDS = dict(zip(STAGES, ("lead", "confirmed", "solution", "prebid", "bid", "won", "", "contract")))
CHANNEL_KINDS = {"普通经销商": "ordinary", "重要经销商": "important", "核心经销商": "core"}
KINDS = (
    ("lead", "新增商机线索", "项"), ("confirmed", "新增确认商机", "项"),
    ("solution", "新增方案渗透", "万"), ("prebid", "新增标前准备", "万"),
    ("bid", "新增挂网投标", "万"), ("won", "恭喜中标", "万"), ("contract", "新增合同", "万"),
    ("ordinary", "新增普通渠道", "个"), ("important", "新增重要渠道", "个"),
    ("core", "新增核心渠道", "个"), ("contact", "新增完整联系人", "个"),
)
CHANGE_LINE = re.compile(r"^【([^】]+)】\s*(.*?)\s*>\s*(.*?)\s*$")
CONTACT_ACTIONS = ("日志联系人收录", "日志联系人编辑")


def _changes(summary):
    return {match[1]: tuple("" if value == "-" else value for value in match.groups()[1:])
            for line in summary.splitlines() if (match := CHANGE_LINE.fullmatch(line))}


def _amount(value):
    try:
        amount = Decimal(str(value).replace(",", "").replace("￥", "").strip())
    except InvalidOperation:
        return None
    return amount if amount.is_finite() else None


def _rank(value, choices):
    if value in choices:
        return choices.index(value)
    return -1


def _contact_complete(person):
    if not isinstance(person, dict):
        return False
    def usable(value):
        return str(value or "").strip() not in {"", "-", "—", "无", "未知", "暂无", "未填写"}
    return all(usable(person.get(key)) for key in ("name", "position", "remark")) and any(
        usable(person.get(key)) for key in ("phone", "wechat"))


def _record_history(module, candidates, before):
    return CrmHistoryLog.objects.filter(module=module, target_id__in=candidates).filter(
        Q(created_at__lt=before) | Q(summary__contains="【业务员】") | Q(summary__contains="【商机阶段】") |
        Q(summary__contains="【我方金额】") | Q(summary__contains="【中标记录】") |
        Q(summary__contains="【客户一级分类】") | Q(summary__contains="【客户二级分类】")
    ).exclude(action__in=CONTACT_ACTIONS).order_by("-created_at", "-id")


def _audited_events(request, employee_id, first, through):
    from .views import (
        _contract_info_has_content, _filter_customer_management_queryset_for_crm,
        _filter_opportunity_queryset_for_crm, _normalize_opportunity_stage,
    )

    customer_module = CrmHistoryLog.MODULE_CUSTOMER
    opportunity_module = CrmHistoryLog.MODULE_OPPORTUNITY
    history = CrmHistoryLog.objects.filter(created_at__gte=first, created_at__lt=through)
    opportunity_ids = history.filter(module=opportunity_module).filter(
        Q(summary__contains="【商机阶段】") | Q(summary__contains="【中标记录】")).order_by().values("target_id")
    customer_ids = history.filter(module=customer_module).filter(
        Q(summary__contains="【客户二级分类】") | Q(action__in=CONTACT_ACTIONS)).order_by().values("target_id")
    customers_scope = _filter_customer_management_queryset_for_crm(request, CrmCustomer.objects.filter(deleted_at__isnull=True))
    opportunities_scope = _filter_opportunity_queryset_for_crm(
        request, CrmOpportunity.objects.filter(deleted_at__isnull=True).exclude(status="失败/放弃"))
    opportunities = {item.pk: item for item in opportunities_scope.filter(pk__in=opportunity_ids).filter(
        Q(customer_id__isnull=True) | Q(customer_id__in=customers_scope.order_by().values("pk"))).select_related("customer")
        .only("opportunity_id", "name", "status", "customer_id", "customer_name", "customer__name", "owner_user_id",
              "stage", "our_amount", "win_record")}
    customers = {item.pk: item for item in customers_scope.filter(pk__in=customer_ids)
                 .only("customer_id", "name", "owner_user_id", "category_level1", "category_level2")}
    name_ids = defaultdict(list)
    for user_id, name in Employee.objects.values_list("user_id", "name"):
        name_ids[name].append(user_id)
    latest = {}
    for module, records in ((opportunity_module, opportunities), (customer_module, customers)):
        state = {}
        for audit in _record_history(module, records.keys(), through):
            item = records[audit.target_id]
            delta = _changes(audit.summary)
            if module == opportunity_module:
                current = state.setdefault(item.pk, {"owner": item.owner_user_id, "stage": item.stage,
                    "amount": item.our_amount if item.our_amount else None,
                    "win": _contract_info_has_content(item.win_record)})
                before, after = delta.get("商机阶段", ("", current["stage"]))
                before = _normalize_opportunity_stage(before, default="")
                after = _normalize_opportunity_stage(after, default="")
                kind = ""
                if "商机阶段" in delta and _rank(after, STAGES) > _rank(before, STAGES) and (after != "中标待签" or current["win"]):
                    kind = STAGE_KINDS.get(after, "")
                elif after == "中标待签" and "中标记录" in delta and not delta["中标记录"][0] and delta["中标记录"][1]:
                    kind = "won"
                amount = _amount(delta["我方金额"][1]) if "我方金额" in delta else current["amount"]
                row = {"id": item.pk, "name": item.name, "customerName": item.customer.name if item.customer else item.customer_name,
                       "amount": amount, "stage": after, "previousStage": before, "source": "商机管理历史"}
                if "我方金额" in delta:
                    current["amount"] = _amount(delta["我方金额"][0])
                if "商机阶段" in delta:
                    current["stage"] = before
                if "中标记录" in delta:
                    current["win"] = bool(delta["中标记录"][0])
            else:
                current = state.setdefault(item.pk, {"owner": item.owner_user_id,
                    "category1": item.category_level1, "category2": item.category_level2})
                category1 = delta.get("客户一级分类", ("", current["category1"]))[1]
                before, after = delta.get("客户二级分类", ("", current["category2"]))
                categories = tuple(CHANNEL_KINDS)
                kind = CHANNEL_KINDS.get(after, "") if category1 == "经销商" and _rank(after, categories) > _rank(before, categories) and "客户二级分类" in delta else ""
                row = {"id": item.pk, "name": item.name, "customerName": item.name, "amount": None,
                       "source": "客户管理历史"}
                if "客户一级分类" in delta:
                    current["category1"] = delta["客户一级分类"][0]
                if "客户二级分类" in delta:
                    current["category2"] = before
            owner_id = current["owner"]
            if "业务员" in delta:
                before_owner, after_owner = delta["业务员"]
                matches_after = name_ids[after_owner]
                if len(matches_after) == 1:
                    owner_id = matches_after[0]
                matches_before = name_ids[before_owner]
                current["owner"] = matches_before[0] if len(matches_before) == 1 else ""
            if kind and audit.created_at < through:
                # Reverse replay replaces later duplicates with the first audited entry.
                latest[(kind, item.pk)] = (audit.created_at, owner_id, row)

    contact_rows = []
    for audit in CrmHistoryLog.objects.filter(module=customer_module, action__in=CONTACT_ACTIONS,
            target_id__in=customers, created_at__lt=through).order_by("created_at", "pk"):
        try:
            changes = json.loads(audit.summary)
        except json.JSONDecodeError:
            continue
        # Structured before-and-after rows are safe to match to the actual contact ID.
        if not isinstance(changes, list):
            continue
        for change in changes:
            if isinstance(change, dict) and change.get("id") and _contact_complete(change.get("after")) and not _contact_complete(change.get("before")):
                contact_rows.append((audit, change))
    live_contacts = set(CrmCustomerContact.objects.filter(pk__in={change["id"] for _, change in contact_rows},
                         customer_id__in=customers).values_list("pk", flat=True))
    for audit, change in contact_rows:
        contact_id = change["id"]
        if contact_id in live_contacts:
            row = {"id": contact_id, "name": change["after"]["name"], "customerName": customers[audit.target_id].name,
                   "amount": None, "source": "工作日志收录历史"}
            latest.setdefault(("contact", contact_id), (audit.created_at, audit.actor_user_id, row))
    return sorted(((created, kind, row) for (kind, _), (created, owner, row) in latest.items()
                   if first <= created < through and owner == employee_id), key=lambda event: event[0])


@require_GET
def visit_sales_progress(request):
    context = worklogs._request_context(request)
    if not context.get("can_access_crm"):
        return worklogs._json_response_error("当前账号无权查看拜访", 403)
    employee_id = request.GET.get("employeeUserId", "").strip()
    if not employee_id or len(employee_id) > 64:
        return worklogs._json_response_error("请选择员工")
    if not context.get("can_view_all_visits") and not worklogs._can_view_employee_work_logs(request, employee_id):
        return worklogs._json_response_error("无权查看该人员的销售进展", 403)
    try:
        first_day = worklogs._parse_work_date(f"{request.GET.get('month', '')}-01")
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))
    next_month = (first_day.replace(day=28) + timedelta(days=4)).replace(day=1)
    tomorrow = timezone.localdate(timezone=BUSINESS_ZONE) + timedelta(days=1)
    first = datetime.combine(first_day, time.min, BUSINESS_ZONE)
    through = datetime.combine(min(tomorrow, next_month), time.min, BUSINESS_ZONE)
    day_groups = defaultdict(lambda: defaultdict(list))
    if through > first:
        for created, kind, row in _audited_events(request, employee_id, first, through):
            day_groups[created.astimezone(BUSINESS_ZONE).date().isoformat()][kind].append(row)
    days = {}
    for day, groups in day_groups.items():
        days[day] = []
        for kind, label, unit in KINDS:
            if not (items := groups.get(kind)):
                continue
            amounts = [item["amount"] for item in items if item["amount"] is not None]
            days[day].append({"kind": kind, "label": label, "unit": unit, "count": len(items),
                              "amount": str(sum(amounts)) if amounts else None,
                              "unknownAmounts": len(items) - len(amounts), "items": items})
    return JsonResponse({"days": days}, headers={"Cache-Control": "private, no-store"})
