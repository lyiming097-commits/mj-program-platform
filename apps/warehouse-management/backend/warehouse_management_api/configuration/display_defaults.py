"""Read-only aggregate display, independent of any company's edited configuration."""
from .catalog import DEFAULTS


def display_defaults(resource):
    rows = []
    if resource in ("inventory-query-fields", "movement-list-fields"):
        name = "inventoryQueryFields" if resource == "inventory-query-fields" else "movementListFields"
        rows = [{**row, "fieldKey": row["key"]} for row in DEFAULTS[name]]
    elif resource == "dashboard-widgets":
        rows = [{**row, "widgetKey": row["id"], "roleKey": "manager", "widgetType": "builtin", "displayValue": "0"} for row in DEFAULTS["dashboardMetrics"]]
    elif resource == "parameters":
        rows = [{**row, "moduleKey": module, "isBuiltin": True} for module, entries in DEFAULTS["parameters"].items() for row in entries]
    return [{**row, "id": f"default:{resource}:{index}", "sortOrder": index, "companyId": "all"} for index, row in enumerate(rows, 1)]
