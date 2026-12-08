"""Supported configurable procurement settings.

The backend owns the persisted shape so the API remains usable when the frontend
image is deployed without the source tree. Fixed business dictionaries and
document templates live in shared.business_definitions, outside this contract.
"""


def _options(values, *, prefix):
    return [
        {"id": f"{prefix}-{index + 1}", "label": value, "enabled": True, "sortOrder": index}
        for index, value in enumerate(values)
    ]


def default_data():
    return {
        "schemaVersion": 2,
        "options": {
            "demandTypes": _options(
                ["销售任务单采购", "研发采购", "车间辅材采购", "临时采购"],
                prefix="demand",
            ),
            "materialTypes": _options(
                ["原材料", "零部件", "外协加工", "办公及耗材"], prefix="material"
            ),
        },
        "productRules": {"categoryPurchasers": [], "materialPurchasers": []},
        "workflow": {
            "nodeDays": {
                "request": 1,
                "approval": 1,
                "pending": 1,
                "purchase": 4,
                "assembly": 3,
                "quality": 1,
                "shipping": 2,
                "quote": 3,
                "order": 2,
                "placed": 5,
                "arrival": 2,
                "inspect": 1,
                "warehouse": 1,
                "invoice": 2,
                "payment": 2,
                "expense": 1,
                "archive": 1,
            },
            "reminderRules": {"dueSoonDays": 2, "overdueGraceDays": 1},
            "targetDateRules": {
                "salesProductionDays": 7,
                "salesReserveDays": 3,
                "stockReserveDays": 5,
                "departmentReserveDays": 2,
                "rdReserveDays": 5,
            },
        },
        "supplier": {
            "statuses": _options(
                ["合作中", "待开发", "暂停合作", "已停用"], prefix="supplier-status"
            ),
            "matching": {
                "matchByCode": True,
                "matchByName": True,
                "matchByTaxNumber": True,
                "requireActiveSupplier": True,
            },
        },
    }


def default_metadata():
    return {
        "schemaVersion": 2,
        "retiredSectionsRemoved": True,
        "groups": [
            {"id": "options", "label": "基础资料"},
            {"id": "productRules", "label": "产品与采购分工"},
            {"id": "workflow", "label": "流程与时效"},
            {"id": "supplier", "label": "供应商与匹配"},
        ],
        "fieldCatalog": {
            "options": [
                {"key": "demandTypes", "label": "需求类型", "kind": "list"},
                {"key": "materialTypes", "label": "采购物料类型", "kind": "list"},
            ],
            "productRules": [
                {"key": "categoryPurchasers", "label": "分类采购负责人", "kind": "directory-list"},
            ],
            "workflow": [{"key": "nodeDays", "label": "采购节点标准工期", "kind": "number-map"}, {"key": "reminderRules", "label": "提醒规则", "kind": "number-map"}, {"key": "targetDateRules", "label": "倒排规则", "kind": "number-map"}],
            "supplier": [{"key": "statuses", "label": "供应商状态", "kind": "list"}, {"key": "matching", "label": "供应商匹配规则", "kind": "boolean-map"}],
        },
    }
