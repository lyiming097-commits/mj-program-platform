"""Opt-in workflow grouping; identities come from frozen product assignments."""
import json

from .list_workflow import matches_tab


def node_product(task, product, tab):
    if not matches_tab(task, tab):
        return False
    if tab == "pending":
        return not product["received"]
    # Purchase is the first operational node. Partially prepared products stay
    # here even when downstream work has begun; direct purchases bypass it.
    return (product["received"] and product["executionMode"] != "direct_purchase"
            and product["ratios"]["purchase"] < 1)


def key(parts):
    return json.dumps(parts, ensure_ascii=False, separators=(",", ":"))


def grouped_row(row, product):
    obj = product["object"]
    identity = (["catalog", obj.source_product_id] if obj.source_product_id is not None else
                ["item", str(obj.item_id)] if obj.item_id else ["line", product["id"]])
    owner = key(["owner", product["buyerUserId"]])
    variant = [*identity, product["model"], obj.brand, product["unit"]]
    return {**row, "code": product["code"], "buyerUserId": product["buyerUserId"],
            "buyer": product["buyer"] or "未分配负责人", "ownerGroupKey": owner,
            "productGroupKey": key([owner, *variant]), "model": product["model"],
            "brand": obj.brand, "unit": product["unit"]}


def ordered_groups(rows, user_id):
    groups, owners = {}, {}
    for row in rows:
        groups.setdefault(row["productGroupKey"], []).append(row)
    for group in groups.values():
        owners.setdefault(group[0]["ownerGroupKey"], []).append(group)
    def owner_ordering(owner_groups):
        row = owner_groups[0][0]
        owner = row["buyerUserId"]
        return (0 if owner and owner == user_id else 2 if not owner else 1,
                row["buyer"].casefold(), owner)
    def product_ordering(group):
        row = group[0]
        return (row["name"].casefold(), row["model"], row["brand"], row["unit"], row["productGroupKey"])
    return [group for owner_groups in sorted(owners.values(), key=owner_ordering)
            for group in sorted(owner_groups, key=product_ordering)]


def metadata(rows, page_rows):
    groups, tasks, products = {}, {}, {}
    for row in rows:
        for group_key, depth in [(row["ownerGroupKey"], 0), (row["productGroupKey"], 1)]:
            groups.setdefault(group_key, {"depth": depth, "count": 0, "groupTotal": 0,
                "buyerUserId": row["buyerUserId"], "label": row["buyer"] if depth == 0 else row["name"],
                **({"model": row["model"], "code": row["code"], "brand": row["brand"], "unit": row["unit"],
                    "ancestors": [row["ownerGroupKey"]]} if depth else {"ancestors": []})})
            groups[group_key]["count"] += 1
            tasks.setdefault(group_key, set()).add(row["taskId"])
            products.setdefault(group_key, set()).add(row["productGroupKey"])
    page_tasks, page_products = {}, {}
    for row in page_rows:
        for group_key in [row["ownerGroupKey"], row["productGroupKey"]]:
            group = groups[group_key]
            group["pageCount"] = group.get("pageCount", 0) + 1
            page_tasks.setdefault(group_key, set()).add(row["taskId"])
            page_products.setdefault(group_key, set()).add(row["productGroupKey"])
    for group_key, product_keys in products.items():
        groups[group_key]["groupTotal"] = len(product_keys)
    return {k: {**groups[k], "orderTotal": len(tasks[k]), "pageOrderTotal": len(page_tasks[k]),
                "pageGroupTotal": len(page_products[k])} for k in page_tasks}
