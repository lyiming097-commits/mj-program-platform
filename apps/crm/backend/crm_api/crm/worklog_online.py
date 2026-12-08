"""Online activities share the registration model, field normalization and contacts."""
from copy import deepcopy
from django.db.models import Q
from ..models import CrmWorkLogVisitDetail


def serialize_entries(work_log):
    from . import worklogs as logs
    return [{**logs._serialize_visit_detail(row), "activityType": "online", "sourceVisitIds": [],
             "content": (row.entry_details or {}).get("otherContent", "")}
            for row in work_log.visit_details.all() if row.activity_type == "online"]


def normalize_entries(value):
    from . import worklogs as logs
    if not isinstance(value, list) or len(value) > 100:
        raise logs.WorkLogPayloadError("线上工作日志最多100条")
    result, seen = [], set()
    for index, row in enumerate(value):
        if not isinstance(row, dict):
            raise logs.WorkLogPayloadError("线上工作日志格式错误")
        entry_id = logs._normalized_detail_id(row.get("id"))
        if not entry_id or entry_id in seen:
            raise logs.WorkLogPayloadError("线上工作日志标识缺失或重复")
        seen.add(entry_id)
        if row.get("activityType", "online") != "online":
            raise logs.WorkLogPayloadError("线上交流类型无效")
        if row.get("sourceVisitId") or row.get("sourceVisitIds") or row.get("checkins"):
            raise logs.WorkLogPayloadError("线上交流不能绑定打卡记录")
        item = {"id": entry_id, "customerId": logs._text(row.get("customerId"), "客户标识", 64),
                       "customerName": logs._text(row.get("customerName"), "客户名称", 255),
                       "content": logs._text(row.get("content"), "线上工作内容")}
        if "entryDetails" in row:
            shared = logs._normalize_visit_item({**row, "sourceVisitId": ""}, index)
            item.update(purpose=shared["purpose"], result=shared["result"], problems=shared["problems"],
                nextActions=shared["next_actions"], entryDetails=shared["entry_details"], activityType="online")
            item["content"] = (item["entryDetails"] or {}).get("otherContent", "")
        result.append(item)
    return result


def validate_entries(request, employee_id, work_date, entries, existing=None, submitting=False):
    from . import worklogs as logs
    previous = {row["id"]: row for row in normalize_entries(serialize_entries(existing))} if existing else {}
    for row in entries:
        saved = previous.get(row["id"])
        if saved and saved["customerId"] != row["customerId"]:
            raise logs.WorkLogPayloadError("已保存的线上交流不能更换客户，请删除原记录后新增")

    def comparable(row):
        # Old/mobile clients only know the original four fields. Compare that
        # projection, not a full record, so unchanged history stays preservable.
        old = previous.get(row["id"], {})
        return {key: old.get(key) for key in row}

    changed = [row for row in entries if row != comparable(row)]
    customers = logs._validate_customers(request, employee_id, work_date,
        [{"customer_id": row["customerId"]} for row in changed])
    for row in entries:
        # Preserve old customer snapshots when an unchanged client lacks today's customer access.
        if row in changed:
            if not row["customerId"] or row["customerId"] not in customers:
                raise logs.WorkLogPayloadError("请为线上工作日志选择客户")
            row["customerName"] = customers[row["customerId"]].name
        if submitting and not row["content"]:
            raise logs.WorkLogPayloadError("请填写线上工作日志内容后提交")
    ids = [row["id"] for row in entries]
    if CrmWorkLogVisitDetail.objects.filter(pk__in=ids).exclude(Q(work_log=existing) & Q(activity_type="online")).exists():
        raise logs.WorkLogPayloadError("线上工作日志标识已被使用，请重新新增")


def replace_entries(request, work_log, entries, *, replace=True):
    from . import worklogs as logs
    previous = {row.pk: row for row in work_log.visit_details.filter(activity_type="online").select_for_update()}
    if replace:
        removed = work_log.visit_details.filter(activity_type="online").exclude(pk__in=[row["id"] for row in entries])
        paths = list(logs.CrmWorkLogAttachment.objects.filter(visit_detail__in=removed).values_list("stored_path", flat=True))
        removed.delete()
        logs._schedule_attachment_file_deletions(paths)
    for index, raw in enumerate(entries):
        row = previous.get(raw["id"])
        if row:
            stored = normalize_entries([{**logs._serialize_visit_detail(row), "content": (row.entry_details or {}).get("otherContent", "")}])[0]
            if all(value == stored.get(key) for key, value in raw.items()):
                if replace and row.sort_order != index:
                    row.sort_order = index
                    row.save(update_fields=["sort_order"])
                continue
        if "entryDetails" not in raw:
            # Old/mobile writes may edit the text, never erase the new structured form.
            entry = deepcopy(row.entry_details) if row else {}
            entry["otherContent"] = raw["content"]
            values = {"customer_id": raw["customerId"] or None, "customer_name": raw["customerName"],
                      "entry_details": entry, "sort_order": index if replace else getattr(row, "sort_order", len(previous))}
        else:
            item = logs._normalize_visit_item({**raw, "sourceVisitId": ""}, index)
            customers = logs._validate_customers(request, work_log.employee_user_id, work_log.work_date, [item])
            logs.sync_contacts(request, item, customers.get(item["customer_id"]), row)
            # Only the common registration fields are editable online. Keep
            # any other stored historical fields untouched.
            common = logs._detail_model_values(item, {}, customers)
            values = {key: common[key] for key in ("customer", "customer_name", "purpose", "result", "problems", "next_actions", "entry_details")}
            values["sort_order"] = index if replace else getattr(row, "sort_order", len(previous))
        if row is None:
            CrmWorkLogVisitDetail.objects.create(detail_id=raw["id"], work_log=work_log, activity_type="online", **values)
        else:
            for key, value in values.items():
                setattr(row, key, value)
            row.save(update_fields=[*values, "updated_at"])
