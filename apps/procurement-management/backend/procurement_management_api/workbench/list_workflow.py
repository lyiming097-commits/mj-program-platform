"""Workflow list semantics shared by filtering, counts and export."""
from datetime import date, datetime, time, timedelta
from math import ceil
from zoneinfo import ZoneInfo

from django.utils import timezone

NODES = [("pending", "任务接收"), ("purchase", "备料"), ("assembly", "装配"),
         ("quality", "检验"), ("warehouse", "入库"), ("shipping", "出库"),
         ("expense", "辅费登记"), ("invoice", "发票"), ("payment", "付款"), ("archive", "归档")]
TABS = [("all", "全部执行中"), ("review", "接单审批"), ("pending", "待接收"),
        ("purchase", "备料中"), ("assembly", "装配中"), ("quality", "检验中"),
        ("warehouse", "入库中"), ("shipping", "发货中"), ("expense", "辅费登记"),
        ("invoice", "发票处理中"), ("payment", "付款处理中"), ("archive", "待归档"), ("completed", "全部已完成")]
STANDARDS = dict(zip((key for key, _ in NODES), [1, 4, 3, 1, 1, 2, 1, 2, 2, 1]))


def applicable_nodes(task):
    return [(key, label) for key, label in NODES
            if task.get('executionMode') != 'direct_purchase' or key not in {'purchase', 'assembly'}]


def iso(value):
    return value.isoformat() if isinstance(value, (date, datetime)) else str(value or "")


def clamp(value):
    return max(0, min(1, float(value or 0)))


def stage(task, product):
    if task["stage"] == "completed":
        return "archive"
    if not product["received"]:
        return "pending"
    step = max(0, min(6, int(product.get("stepIndex", product.get("step", 1)) or 0)))
    mapped = ["pending", "purchase", "assembly", "quality", "warehouse", "shipping", "shipping"][step]
    if product.get("reworkActive") and step < 4:
        return mapped
    if product["ratios"]["shipping"] >= 1 or step >= 6 and product.get("shipmentComplete") or task.get("prototypeStage") == "closing":
        closeout = task.get("closeout", {})
        return next((key for key in ["expense", "invoice", "payment"] if not closeout.get(key + "Done")), "archive")
    if product.get("shipments") or product.get("shipmentRecords") or step >= 5 or product["ratios"]["warehouse"] >= 1:
        return "shipping"
    return mapped


def completion_nodes(task):
    """Each received product advances independently; closeout belongs to the order."""
    if task["stage"] == "completed":
        return []
    active = {"pending"} if task["pending"] else set()
    for product in task["products"]:
        operational = ["quality", "warehouse", "shipping"] if product.get("executionMode", task.get("executionMode")) == "direct_purchase" else [key for key, _ in NODES[1:6]]
        if not product["received"]:
            continue
        current = next((key for key in operational if product["ratios"][key] < 1), None)
        if current:
            active.add(current)
        active.update(key for key in operational if 0 < product["ratios"][key] < 1)
    if task["receivedAt"] and not active and task["products"]:
        completion = task["completion"]
        active.add(next((key for key in ["expense", "invoice", "payment"] if completion[key] < 1), "archive"))
    return [{"id": key, "label": "待归档" if key == "archive" else label, "timeLabel": "", "deadline": "", "tone": "pool"}
            for key, label in applicable_nodes(task) if key in active]


def active_nodes(task):
    if not task["historical"]:
        return completion_nodes(task)
    active = {"pending"} if not task["receivedAt"] or task["pending"] else set()
    for product in task["products"] if task["receivedAt"] else []:
        current = stage(task, product)
        if current not in ["pending", "archive"]:
            active.add(current)
        for key, _ in NODES[:6]:
            if product["ratios"][key] >= 1:
                continue
            if any(action.get("stepId") == key and not action.get("inactive") and not action.get("done")
                   and not action.get("supersededByRestart") and any(action.get(field) for field in ["savedAt", "actionRecords", "note", "files"])
                   for target in product.get("execution", {}).get("targets", []) for action in target.get("actions", [])):
                active.add(key)
    if task["receivedAt"] and task.get("shipmentRecords") and any(p["ratios"]["shipping"] < 1 for p in task["products"]):
        active.add("shipping")
    result = []
    for index, (key, label) in enumerate(NODES):
        if key not in active:
            continue
        legacy = {"invoice": "purchase_invoice", "payment": "purchase_payment"}.get(key, key)
        due = task.get("due")
        plan = (task.get("stagePlanDates", {}).get(legacy) or task.get("stageSchedule", {}).get(key)
                or task.get("schedule", {}).get(key) or task.get("nodePlanDates", {}).get(key)
                or (iso(date.fromisoformat(due) - timedelta(days=sum(STANDARDS[k] for k, _ in NODES[index + 1:]))) if due else ""))
        remaining = (date.fromisoformat(plan[:10]) - timezone.localdate()).days if plan else None
        result.append({"id": key, "label": label, "deadline": plan, "tone": "pool" if remaining is None else "urgent" if remaining < 0 else "ok",
                       "timeLabel": "--" if remaining is None else f"+{abs(remaining)}" if remaining < 0 else f"-{remaining}" if remaining else "0"})
    return result


def matches_tab(task, tab):
    if task["cancelled"] or task.get("sourcingOnly"):
        return False
    if tab == "completed":
        return task["stage"] == "completed"
    if task["stage"] == "completed" or task.get("prototypeStage") == "shipping":
        return False
    if tab == "all":
        return True
    if tab == "review":
        return not task["receivedAt"] and task["review"] == "pending"
    if tab == "pending":
        return bool(task["pending"]) and (bool(task["receivedAt"]) or task["review"] == "approved")
    if not task["receivedAt"]:
        return False
    if not task["historical"]:
        return any(node["id"] == tab for node in task["activeNodes"])
    if tab in ["purchase", "assembly", "quality", "warehouse"]:
        for p in task["products"]:
            if not p["received"] or p["ratios"][tab] >= 1:
                continue
            targets = p.get("execution", {}).get("targets", [])
            if p["ratios"][tab] > 0 or tab == "purchase":
                return True
            if tab == "assembly" and any(t.get("kit", {}).get("remaining", 0) > 0 for t in targets):
                return True
            fact = "arrived" if tab == "quality" else "qualified"
            if tab in ["quality", "warehouse"] and any(float(t.get("finished", {}).get(fact, 0) or 0) > 0 or any(float(m.get(fact, 0) or 0) > 0 for m in t.get("materials", [])) for t in targets):
                return True
        return False
    if tab == "shipping":
        return any(int(p.get("stepIndex", p.get("step", 0)) or 0) >= 5 and p["ratios"]["shipping"] < 1 for p in task["products"]) or bool(task.get("shipmentRecords")) and any(p["ratios"]["shipping"] < 1 for p in task["products"])
    ready = task.get("prototypeStage") == "closing" or task.get("closeout", {}).get("operationalDone") or any(p["ratios"]["shipping"] >= 1 or int(p.get("stepIndex", p.get("step", 0)) or 0) >= 6 and p.get("shipmentComplete") for p in task["products"])
    closeout = task.get("closeout", {})
    return bool(ready and {"expense": not closeout.get("expenseDone"), "invoice": closeout.get("expenseDone") and not closeout.get("invoiceDone"),
                          "payment": closeout.get("expenseDone") and closeout.get("invoiceDone") and not closeout.get("paymentDone"),
                          "archive": closeout.get("expenseDone") and closeout.get("invoiceDone") and closeout.get("paymentDone") and not task.get("procurementCloseout", {}).get("archivedAt")}.get(tab))


def delivery(task, product):
    if task["stage"] == "completed":
        return "已完成", None
    shipped = (int(product.get("stepIndex", product.get("step", 0)) or 0) >= 6
               if task["historical"] else product["ratios"]["shipping"] >= 1)
    if shipped:
        return "已交付", None
    due = product.get("due") or task.get("due")
    if not due:
        return "交期待确认", None
    boundary = datetime.combine(date.fromisoformat(due[:10]), time(18), tzinfo=ZoneInfo("Asia/Shanghai"))
    days = ceil((boundary - timezone.now()).total_seconds() / 86400)
    return (f"逾期 {abs(days)} 天" if days < 0 else f"剩 {days} 天"), days


def operations(task, tab="all"):
    if task["stage"] == "completed":
        return []
    receipt = "接收产品" if task["canReceive"] else "查看接收明细"
    if not task["receivedAt"]:
        return [receipt if task["review"] == "approved" else "查看修改要求" if task["review"] == "returned" else "接单审批"]
    labels = {"pending": receipt, "purchase": "去备料", "assembly": "去装配", "expense": "辅费登记", "invoice": "查看发票", "payment": "查看付款", "archive": "归档完成"}
    if not task["historical"]:
        labels.update(quality="查看检验", warehouse="查看入库", shipping="查看出库")
    return list(dict.fromkeys(labels[key] for key in ([n["id"] for n in task["activeNodes"]] if tab == "all" else [tab]) if key in labels))


def time_progress(task):
    if not task["historical"] or not task["receivedAt"]:
        return {"started": False}
    def day(value):
        try:
            return date.fromisoformat(str(value)[:10])
        except (ValueError, TypeError):
            return None
    actual = task.get("stageActualDates", {})
    records = sorted(filter(None, (day(row.get("time")) for row in task.get("activity", []))))
    due = day(task.get("due"))
    contract = task.get("contract") or {}
    fallback = day(actual.get("contract") or contract.get("signedAt") or contract.get("signDate") or actual.get("pending")) or (records[0] if records else None) or (due - timedelta(days=18) if due else timezone.localdate())
    start = day(actual.get("pending")) or day(task.get("nodeDates", {}).get("pending")) or day(task["receivedAt"]) or (records[0] if records else fallback)
    ids = ["contract"] + [key for key, _ in NODES[:6]] + ["invoice", "payment", "expense", "archive"]
    index = max(1, min(6, min((ids.index(stage(task, p)) for p in task["products"]), default=1)))
    key = ids[index]
    total = max(1, ((due - start).days if due else 0) or 12)
    elapsed = max(0, (timezone.localdate() - start).days)
    before = sum(STANDARDS[k] for k in ids[1:index])
    begin, end = before * total / 12, (before + STANDARDS[key]) * total / 12
    percent = lambda value: max(0, min(100, value))
    rounded = lambda value: int(value + .5)
    return {"started": True, "startDate": iso(start), "shipDate": iso(due), "totalDays": total,
            "elapsedDays": elapsed, "remainingDays": total - elapsed, "elapsedPercent": percent(elapsed / total * 100),
            "elapsedUrgent": elapsed > total, "nodeLabel": dict(NODES)[key], "nodeDays": max(1, rounded(end - begin)),
            "nodeLeftPercent": percent(begin / total * 100), "nodePercent": max(1, percent((end - begin) / total * 100)),
            "nodeStartDate": iso(start + timedelta(days=max(0, rounded(begin)))), "nodeEndDate": iso(start + timedelta(days=max(0, rounded(end))))}
