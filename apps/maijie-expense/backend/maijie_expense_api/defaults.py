from copy import deepcopy


DOCUMENT_TYPES = ("普通报销单", "专用报销单")
SPECIAL_DOCUMENT_CATEGORY_CODES = {
    "BUSINESS_TRAVEL",
    "TRAVEL_TRAFFIC",
    "AIR_TRAVEL",
    "RAIL_TRAVEL",
    "HIGH_SPEED_RAIL",
    "LONG_DISTANCE_BUS",
    "ACCOMMODATION",
    "SELF_DRIVING",
}
SPECIAL_DOCUMENT_CATEGORY_NAMES = {"差旅费", "交通费", "飞机", "火车", "高铁票", "长途汽车", "住宿费", "自驾油费补贴"}


def category_document_type(category: dict) -> str:
    explicit = str(category.get("documentType") or "").strip()
    if explicit in DOCUMENT_TYPES:
        return explicit
    code = str(category.get("code") or "").strip().upper()
    name = str(category.get("name") or "").strip()
    return "专用报销单" if code in SPECIAL_DOCUMENT_CATEGORY_CODES or name in SPECIAL_DOCUMENT_CATEGORY_NAMES else "普通报销单"


EXPENSE_CATEGORIES = [
    ("差旅费", "BUSINESS_TRAVEL", "因公出差产生的综合费用", True),
    ("交通费", "TRAVEL_TRAFFIC", "公共交通、出租车及网约车费用", True),
    ("住宿费", "ACCOMMODATION", "因公出差期间产生的住宿费用", True),
    ("自驾油费补贴", "SELF_DRIVING", "按有效里程和生效标准计算", False),
    ("办公费", "OFFICE_EXPENSE", "日常办公用品与办公服务费用", True),
    ("餐费", "MEAL_EXPENSE", "因公产生的工作餐费用", True),
    ("业务招待费", "BUSINESS_MEAL", "业务接待产生的餐饮及相关费用", True),
    ("通讯费", "COMMUNICATION", "因工作产生的电话及网络费用", True),
    ("其他", "OTHER_EXPENSE", "无法归入现有分类的必要业务费用", True),
    ("飞机", "AIR_TRAVEL", "航空运输电子客票及行程单", True),
    ("火车", "RAIL_TRAVEL", "铁路电子客票及火车票", True),
    ("高铁票", "HIGH_SPEED_RAIL", "高铁及动车铁路电子客票", True),
    ("长途汽车", "LONG_DISTANCE_BUS", "道路客运及长途汽车票", True),
]

INVOICE_TITLES = [
    ("杭州迈杰教育科技有限公司", "91330110685829101A", "0571-57898509", "招商银行股份有限公司杭州余杭支行", "0606"),
    ("杭州德昌视讯科技有限公司", "9133011068909048XK", "0571-57889226", "招商银行股份有限公司杭州余杭支行", "0907"),
    ("杭州宝诺智能科技有限公司", "91330110MA27X5FG7A", "0571-57889225", "招商银行股份有限公司杭州余杭支行", "0302"),
    ("杭州智学未来科技有限公司", "91330110MABNJFH86U", "0571-57898509", "招商银行杭州余杭支行", "0908"),
    ("浙江优学时代教育装备有限公司", "91330185MACAQLTH04", "0571-57898509", "招商银行股份有限公司杭州余杭支行", "0110"),
]

DEFAULT_CONFIGURATIONS = {
    "expense-categories": [
        {
            "id": f"category-{index}",
            "name": name,
            "code": code,
            "description": description,
            "requiresInvoice": requires_invoice,
            "documentType": category_document_type({"name": name, "code": code}),
            "enabled": True,
        }
        for index, (name, code, description, requires_invoice) in enumerate(EXPENSE_CATEGORIES, 1)
    ],
    "invoice-titles": [
        {
            "id": f"invoice-title-{index}",
            "name": name,
            "taxNumber": tax_number,
            "phone": phone,
            "bank": bank,
            "accountSuffix": account_suffix,
            "enabled": True,
        }
        for index, (name, tax_number, phone, bank, account_suffix) in enumerate(INVOICE_TITLES, 1)
    ],
    "workflow": [
        {"id": "apply", "name": "报销申请", "owner": "申请人", "type": "start", "description": "提交报销单", "required": True},
        {"id": "department", "name": "部门负责人审批", "owner": "审批人", "type": "approval", "mode": "或签", "description": "审批人审核", "required": False},
        {"id": "finance", "name": "财务审核", "owner": "财务", "type": "approval", "mode": "或签", "description": "财务审核", "required": False},
        {"id": "payment", "name": "付款确认", "owner": "财务", "type": "approval", "mode": "或签", "description": "财务付款确认", "required": False},
        {"id": "result-cc", "name": "审批结果抄送", "owner": "抄送人", "type": "cc", "description": "审批完成后只读接收结果", "required": False},
        {"id": "archive", "name": "完成", "owner": "系统", "type": "end", "description": "审批完成", "required": True},
    ],
}


def default_configuration(key: str):
    if key == "expense-categories":
        from .expense_categories import CATEGORY_DEFINITIONS
        return deepcopy(CATEGORY_DEFINITIONS)
    return deepcopy(DEFAULT_CONFIGURATIONS[key])
