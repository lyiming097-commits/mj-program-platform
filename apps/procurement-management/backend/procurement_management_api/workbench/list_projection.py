"""Compact projections matching the existing workflow and progress tables."""
from collections import defaultdict

from django.db.models import OuterRef, Subquery
from django.utils import timezone

from ..access.permissions import visible_purchases
from ..purchases.models import PurchaseAllocation
from ..warehouse.models import WarehouseFeedback
from ..tasks.flow_progress import product_completion, task_completion
from ..workshops.progress import product_progress, progress_fields
from .list_workflow import NODES, active_nodes, applicable_nodes, clamp, delivery, iso, operations
from .serializers import FIELDS


def purchase_visibility(ctx, tasks):
    facts = WarehouseFeedback.objects.filter(order_line_id=OuterRef("order_line_id"), is_current=True)
    rows = PurchaseAllocation.objects.filter(task_id__in=[t.pk for t in tasks], order__in=visible_purchases(ctx)).exclude(order__status="merged")
    for field in ["received_quantity", "inspected_quantity", "qualified_quantity", "abnormal_quantity"]:
        rows = rows.annotate(**{field: Subquery(facts.values(field)[:1])})
    result = defaultdict(list)
    seen = set()
    for row in rows.values("task_product_id", "order_line_id", "order_line__quantity", "order__kind", "received_quantity", "inspected_quantity", "qualified_quantity", "abnormal_quantity"):
        key = row["task_product_id"], row["order_line_id"]
        if key not in seen:
            result[row["task_product_id"]].append(row)
            seen.add(key)
    return result


def visibility(product, original, purchases):
    if original and product.get("execution", {}).get("visibility"):
        view = product["execution"]["visibility"]
        return {"arrival": view.get("arrival", {}).get("label", ""), "materialQuality": view.get("materialQuality", {}).get("label", ""),
                "arrivalDetail": view.get("arrival", {}).get("detail", ""), "qualityDetail": view.get("materialQuality", {}).get("detail", ""),
                "materialStorage": view.get("materialStorage", {}).get("label", ""), "finishedInbound": view.get("storage", {}).get("label", ""),
                "finishedQuality": view.get("finishedQuality", {}).get("label", ""), "shipping": view.get("shipping", {}).get("label", "")}
    received = [row for row in purchases if (row["received_quantity"] or 0) > 0]
    all_received = bool(purchases) and all((row["received_quantity"] or 0) >= row["order_line__quantity"] for row in purchases)
    pending = any(row["order__kind"] != "outsource" and (row["received_quantity"] or 0) > (row["inspected_quantity"] or 0) for row in purchases)
    inspected = any(row["order__kind"] != "outsource" and (row["received_quantity"] or 0) > 0 and (row["received_quantity"] or 0) <= (row["inspected_quantity"] or 0) for row in purchases)
    facts = {row.kind: row for row in product["object"]._read_current_feedbacks}
    receipt, issue = facts.get("finished_receipt"), facts.get("finished_issue")
    return {"arrival": "全部到货" if all_received else "部分到货" if received else "未到货" if purchases else "暂无采购回执",
            "materialQuality": "质量异常" if any((row["abnormal_quantity"] or 0) > 0 for row in purchases) else "待检验" if pending else "已有质检事实" if inspected else "待回传",
            "arrivalDetail": "以采购行仓库快照为准", "qualityDetail": "",
            "materialStorage": "已有物料入库" if any((row["qualified_quantity"] or 0) > 0 for row in purchases) else "待回传",
            "finishedInbound": f"已入库 {receipt.qualified_quantity} {product['unit']}" if receipt else "待回传",
            "finishedQuality": "待回传", "shipping": f"已出库 {issue.qualified_quantity} {product['unit']}" if issue else "待回传"}


def project(tasks, ctx):
    names = {str(p.get("userId")): p.get("name") or p.get("rawName") or str(p.get("userId")) for p in ctx.employees}
    person = lambda user_id: names.get(str(user_id), str(user_id or ""))
    purchases = purchase_visibility(ctx, tasks)
    result = []
    for obj in tasks:
        from ..access.reserve_scope import product_ids
        allowed_products = product_ids(ctx, obj)
        original = obj._list_original or {}
        sources = list(obj.sources.all())
        source = sources[0].document if sources else None
        source_lines = obj._list_source_lines.get(source.pk, {}) if source else {}
        assignments = {row.task_product_id: row for row in obj.assignments.all()}
        reviews = list(obj.reviews.all())
        latest = reviews[-1] if reviews else None
        task = {**{key: original[key] for key in ["prototypeStage", "sourcingOnly", "closeout", "procurementCloseout", "shipmentRecords", "stagePlanDates", "stageSchedule", "schedule", "nodePlanDates", "stageActualDates", "nodeDates", "executionSchedule", "activity", "contract"] if key in original},
                "id": str(obj.pk), "executionMode": obj.execution_mode, "name": obj.title, "status": obj.status, "ledgerId": str(obj.ledger_id), "ledgerName": obj.ledger.name, "version": str(obj.row_version),
                "customer": source.customer_name if source else "",
                "sales": original.get("sales") or original.get("source", {}).get("sales") or person(source.sales_user_id if source else ""),
                "due": iso(obj.required_delivery_date or (source.requested_due_date if source else None)), "date": iso(source.document_date if source else obj.created_at)[:10],
                "receivedAt": iso(obj.received_at), "stage": "completed" if obj.status == "completed" else "purchase" if obj.received_at else "review",
                "review": "received" if obj.received_at else latest.status if latest and latest.status in ["approved", "returned"] else "pending",
                "historical": bool(original), "cancelled": obj.status == "cancelled", "products": [], "pending": 0,
                "reviewReturnOrigin": (original.get("review") or {}).get("returnOrigin", ""),
                "canReceive": ctx.can_use_business and any(not row.received_at and row.purchaser_user_id == ctx.user_id
                    for pk, row in assignments.items() if allowed_products is None or pk in allowed_products)}
        # Imported historical titles/customers use the same explicit display facts.
        display_source = original.get("source") or {}
        for index, product in enumerate(obj.products.all()):
            if allowed_products is not None and product.pk not in allowed_products:
                continue
            sample = (original.get("products") or [])[index] if index < len(original.get("products", [])) else {}
            line = source_lines.get(product.line_no, {})
            assignment = assignments.get(product.pk)
            received = bool(assignment.received_at) if assignment else bool(obj.received_at and obj.status != "partially_received")
            facts = product_progress(product)
            ratios = {key: 0 for key, _ in NODES}
            completion = product_completion(product, workshops=facts) if obj.received_at and not original else None
            if completion is not None:
                ratios.update(completion["ratios"])
            if original:
                for key, _ in NODES:
                    value = sample.get("execution", {}).get("ratios", {}).get(key)
                    ratios[key] = clamp(value if value is not None else 1 if task["stage"] == "completed" else original.get("executionSchedule", {}).get(key, {}).get("percent", 0) / 100)
            ratios["pending"] = int(received)
            p = {**sample, "id": str(product.pk), "executionMode": product.execution_mode, "object": product, "completion": completion, "received": received, "ratios": ratios,
                 "code": line.get("item_code") or product.item_code, "name": line.get("item_name") or product.item_name,
                 "model": line.get("model") or product.model, "unit": line.get("unit") or product.unit,
                 "quantity": str(line.get("quantity") or product.quantity), "due": iso(line.get("requested_due_date") or product.required_date),
                 "category": sample.get("category") if original else line.get("material_attribute") or {"buy": "外购", "make": "自制", "outsource": "外协"}.get(product.supply, "外购"),
                 "custom": "定制" in line["sales_type"] if line.get("sales_type") else product.is_custom,
                 "buyerUserId": assignment.purchaser_user_id if assignment else "",
                 "buyer": (assignment.purchaser_name or person(assignment.purchaser_user_id)) if assignment else ""}
            task["pending"] += not received
            task["products"].append(p)
            p["visibility"] = visibility(p, original, purchases[product.pk])
            if product.execution_mode == "direct_purchase":
                direct = completion['directPurchase'] if completion else None
                p["visibility"].update(finishedQuality="检验完成" if ratios['quality'] >= 1 else "检验中" if ratios['quality'] > 0 else "待检验",
                    shipping="已发货" if ratios['shipping'] >= 1 else "部分发货" if ratios['shipping'] > 0 else "未发货",
                    finishedInbound=f"已入库 {direct['postedQuantity']} {p['unit']}" if direct else "未入库")
            due = p["due"] or task["due"]
            remaining = (timezone.datetime.fromisoformat(due).date() - timezone.localdate()).days if due else 999
            done = task["stage"] == "completed" or ratios["shipping"] >= 1
            started = any(ratios[key] > 0 for key in ["purchase", "assembly"]) or any(a.get("stepId") in ["purchase", "assembly"] and any(a.get(k) for k in ["savedAt", "done", "actionRecords"]) for target in p.get("execution", {}).get("targets", []) for a in target.get("actions", []))
            production = ("待订单修改" if task.get("reviewReturnOrigin") == "procurement" else "已退回修改") if task["review"] == "returned" else "待接收" if task["review"] == "approved" or obj.status == "partially_received" else "待接单审批"
            if received:
                production = "已完成" if ratios["assembly"] >= 1 or done else "进行中" if started else "未开始"
                if completion is not None and completion['assembly']['skipped'] and not facts['tasks']:
                    production = '无需生产'
            row = {field["key"]: None for field in FIELDS}
            row.update(executionLabel="直接采购" if product.execution_mode == "direct_purchase" else "产品执行", executionMode=product.execution_mode, demandExecutionMode=obj.execution_mode, demandType={"product_flow":"产品需求", "direct_purchase":"辅料直接采购", "mixed":"混合需求"}[obj.execution_mode], id=f"{obj.pk}|{product.pk}", taskId=str(obj.pk), productId=str(product.pk), ledgerId=str(obj.ledger_id), version=str(obj.row_version),
                       orderDate=display_source.get("date") or task["date"], customer=display_source.get("customer") or task["customer"],
                       business=display_source.get("maker") or (source.requester_name or person(source.requester_user_id) if source else ""),
                       sales=task["sales"], docNo=display_source.get("number") or (source.number if source else obj.number),
                       code=p["code"], product=p["name"], model=p["model"], unit=p["unit"], quantity=p["quantity"], due=due,
                       buyer=p["buyer"] or "未分配", production=production,
                       expectedDelivery=p.get("expectedDelivery") or original.get("procurementTracking", {}).get("plan", {}).get("expected", ""),
                       warning="正常" if done else "已逾期" if remaining < 0 else "临近交期" if remaining <= 3 else "正常",
                       forecast="正常交付" if done else "已延期" if remaining < 0 else "存在风险" if remaining <= 3 else "正常交付",
                       custom="是" if p["custom"] else "否", category=p["category"], parent=str(obj.pk),
                       assemblyProgress="未开始" if not received else "已完成" if ratios["assembly"] >= 1 else "进行中" if ratios["assembly"] > 0 else "未开始",
                       **p["visibility"])
            shipping = row["shipping"]
            row["shipping"] = "已签收" if "签收" in shipping else "部分发货" if "部分" in shipping else "已发货" if "已发货" in shipping else "未发货"
            snapshot = (sample.get("progressSnapshot") or {}) if original else progress_fields(product, facts=facts) if facts["tasks"] else {}
            row.update({key: value for key, value in snapshot.items() if key in row or key.startswith("custom_")})
            if completion is not None and completion['assembly']['skipped']:
                row['assemblyProgress'] = '无需装配'
            if product.execution_mode == "direct_purchase":
                row['executionMode'] = product.execution_mode
                row['category'] = '辅料直接采购'
                row['production'] = '无需生产' if received else production
                row['assemblyProgress'] = '无需装配'
                direct = completion['directPurchase'] if completion else None
                if direct:
                    row['finishedInbound'] = f"已入库 {direct['postedQuantity']} {p['unit']}"
            if not received and original and assignments:
                row["production"], row["assemblyProgress"] = production, "未开始"
            p["progressRow"] = row
        if obj.received_at and not original:
            completion = task_completion(obj, products=[p["completion"] for p in task["products"]],
                checks=obj._read_financial_checks)
            task["completion"] = completion
            if completion["archive"] >= 1:
                task["stage"] = "completed"
            for product in task["products"]:
                product["ratios"].update({key: completion[key] for key in ["expense", "invoice", "payment", "archive"]})
        task["activeNodes"] = active_nodes(task)
        result.append(task)
    return result


def workflow_row(task, product, tab="all"):
    delivery_label, days = delivery(task, product)
    label = "部分接收" if task["status"] == "partially_received" else {"pending": "待接单审批", "returned": "已退回修改", "approved": "审批通过 · 待接单", "received": "已接单"}[task["review"]]
    if task["receivedAt"]:
        label = "已完成" if task["stage"] == "completed" else " / ".join(f"{node['label']} {node['timeLabel']}".strip() for node in task["activeNodes"]) or "待归档"
    actions = operations(task, tab)
    skipped = bool(product['completion'] and product['completion']['assembly']['skipped'])
    applicable = [product['ratios'][key] for key, _ in applicable_nodes({"executionMode": product["executionMode"]}) if key != 'assembly' or not skipped]
    progress = 100 if all(value >= 1 for value in applicable) else min(99, int(float(sum(applicable)) * 100 / len(applicable) + .5))
    return {"id": product["progressRow"]["id"], "taskId": task["id"], "productId": product["id"], "customer": task["customer"], "ledgerId": task["ledgerId"], "ledgerName": task["ledgerName"],
            "code": product["code"] or product["id"], "name": product["name"], "quantity": f"{product['quantity']} {product['unit'] or '件'}", "quantityValue": product["quantity"],
            "executionLabel": "直接采购" if product["executionMode"] == "direct_purchase" else "产品执行", "executionMode": product["executionMode"], "demandExecutionMode": task["executionMode"], "demandType": {"product_flow":"产品需求","direct_purchase":"辅料直接采购","mixed":"混合需求"}[task["executionMode"]], "due": product["due"] or task["due"], "category": "辅料直接采购" if product['executionMode'] == 'direct_purchase' else "定制产品" if product["custom"] else "标准产品", "buyer": product["buyer"] or "未分配", "sales": task["sales"],
            "delivery": delivery_label, "deliveryDays": days, **product["visibility"], "stageLabel": label, "activeNodes": task["activeNodes"],
            "operation": " / ".join(actions), "operations": actions, "view": "执行详情",
            "executionPercent": progress}


def workflow_display(row, task, product, time_track):
    """Presentation objects are assembled only for the current order page."""
    return {**row, "timeProgress": time_track,
            "task": {key: task[key] for key in ["id", "ledgerId", "ledgerName", "executionMode", "name", "stage", "receivedAt", "canReceive", "review", "sales"]},
            "product": {key: product[key] for key in ["id", "name", "quantity", "unit", "custom"]}}
