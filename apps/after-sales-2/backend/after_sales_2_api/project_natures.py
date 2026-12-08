"""Read-only nature labels and CRM sales combinations; never rewrite source data."""

NATURES = ("设备", "家具", "工程", "图文", "集成", "其他")
CRM_WORK_TYPE_ORDER = ("工程", "布线", "设备", "家具")


def tags(value):
    rows = value if isinstance(value, list) else [value] if isinstance(value, str) else []
    return list(dict.fromkeys(row.strip() for row in rows if isinstance(row, str) and row.strip()))


def nature_label(value):
    return {"设备类项目": "设备", "装修": "工程"}.get(value, value)


def nature_labels(value):
    return list(dict.fromkeys(nature_label(row) for row in tags(value)))


def crm_work_types(value):
    rows = tags(value)
    return [row for row in CRM_WORK_TYPE_ORDER if row in rows] + [
        row for row in rows if row not in CRM_WORK_TYPE_ORDER
    ]


def crm_sales_content(value):
    return "+".join(crm_work_types(value))
