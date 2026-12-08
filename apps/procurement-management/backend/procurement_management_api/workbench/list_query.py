"""One read engine for pages, global metrics, candidates and CSV exports."""
from ..access.permissions import visible_tasks, visible_purchases
from ..catalogs.models import Ledger
from ..shared.errors import require
from .list_projection import project, workflow_row, workflow_display
from .list_read_model import list_tasks
from .list_workflow import TABS, matches_tab, time_progress
from .list_rules import text, view_matches, filter_matches, sort_rows, group_metadata
from .list_grouping import node_product, grouped_row, ordered_groups, metadata as workflow_metadata


def read(ctx, params):
    ctx.require_business()
    query = visible_tasks(ctx).exclude(status="cancelled")
    if params["ledgerId"]:
        require(Ledger.objects.filter(pk=params["ledgerId"], enabled=True).exists(), "账套不存在或已停用")
        query = query.filter(ledger_id=params["ledgerId"])
    tasks = [t for t in project(list_tasks(query), ctx) if not t.get("sourcingOnly")]
    all_rows = [p["progressRow"] for t in tasks for p in t["products"]]
    summary = {"total": len(all_rows), "pending": sum(r["production"] != "已完成" for r in all_rows), "completed": sum(r["production"] == "已完成" for r in all_rows), "overdue": sum(r["warning"] == "已逾期" for r in all_rows)}
    summary["taskTotal"] = len(tasks)
    pending_purchases = visible_purchases(ctx).filter(status="pending")
    if params["ledgerId"]:
        pending_purchases = pending_purchases.filter(ledger_id=params["ledgerId"])
    summary["purchasePending"] = pending_purchases.count()
    tabs = [{"id": key, "label": label, "count": sum(matches_tab(t, key) for t in tasks)} for key, label in TABS]
    grouped = params.get("workflowGrouping") == "owner_product"
    if grouped:
        for tab in tabs:
            if tab["id"] in {"pending", "purchase"}:
                tab["count"] = sum(any(node_product(t, p, tab["id"]) for p in t["products"]) for t in tasks)
    views = params["table"].get("views", [])
    view_counts = {view.get("id", ""): sum(view_matches(row, view, params) for row in all_rows) for view in views}
    view = next((v for v in views if v.get("id") == params["viewId"]), {})
    if params["mode"] == "workflow":
        if grouped:
            candidates = [grouped_row(workflow_row(t, p, params["workflowTab"]), p)
                          for t in tasks for p in t["products"] if node_product(t, p, params["workflowTab"])]
        else:
            candidates = [workflow_row(t, p, params["workflowTab"]) for t in tasks for p in t["products"]]
        ids = {t["id"] for t in tasks if matches_tab(t, params["workflowTab"])}
        q = text(params["q"])
        rows = [r for r in candidates if r["taskId"] in ids and (not q or q in " ".join(text(r.get(key)) for key in ["taskId", "customer", "code", "name", "buyer", "ledgerName"])) and filter_matches(r, params["filters"], params["definitions"], "workflow",params["timeZone"])]
        units = list(dict.fromkeys(r["taskId"] for r in rows))
        if grouped:
            rows = [row for group in ordered_groups(rows, ctx.user_id) for row in group]
            units = list(dict.fromkeys(r["productGroupKey"] for r in rows))
    else:
        candidates = all_rows
        rows = sort_rows([r for r in all_rows if view_matches(r, view, params, params["q"])], view)
        units = [r["id"] for r in rows]
    total, page_size = len(units), params["pageSize"]
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(params["page"], total_pages)
    page_ids = set(units[(page - 1) * page_size:page * page_size])
    page_rows = [r for r in rows if r["taskId"] in page_ids] if params["mode"] == "workflow" else rows[(page - 1) * page_size:page * page_size]
    if grouped:
        page_rows = [row for row in rows if row["productGroupKey"] in page_ids]
    if params["mode"] == "workflow":
        current_ids = {row["taskId"] for row in page_rows}
        current_tasks = {task["id"]: task for task in tasks if task["id"] in current_ids}
        current_products = {p["id"]: p for task in current_tasks.values() for p in task["products"]}
        tracks = {key: time_progress(task) for key, task in current_tasks.items()}
        page_rows = [workflow_display(row,current_tasks[row["taskId"]],current_products[row["productId"]],tracks[row["taskId"]]) for row in page_rows]
    metadata = group_metadata(rows, view.get("groups", [])) if params["mode"] == "progress" else {}
    page_groups = set(group_metadata(page_rows, view.get("groups", [])))
    return {"ok": True, "items": page_rows, "page": page, "pageSize": page_size, "total": total, "totalPages": total_pages,
            "productTotal": len(rows), "summary": summary, "tabs": tabs, "viewCounts": view_counts,
            "groupMeta": workflow_metadata(rows, page_rows) if grouped else {key: value for key, value in metadata.items() if key in page_groups},
            **({"workflowGrouping": "owner_product", "paginationUnit": "productGroup",
                "orderTotal": len({r["taskId"] for r in rows})} if grouped else {})}, rows, candidates
