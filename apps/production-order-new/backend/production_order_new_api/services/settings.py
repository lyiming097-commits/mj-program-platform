from copy import deepcopy
import math
import re

from django.db import transaction

from ..models import BusinessSetting
from . import DomainError


CONTRACT_TEMPLATE_SECTION_KEYS = (
    "section2",
    "section3",
    "section4",
    "section5",
    "section6",
    "section7",
)
CONTRACT_TEMPLATE_SECTION_TITLES = {
    "section2": "第二条 质量与技术标准",
    "section3": "第三条 付款及结算期限、方式",
    "section4": "第四条 交货时间、地点、验收及物权交付",
    "section5": "第五条 违约责任",
    "section6": "第六条 争议解决",
    "section7": "第七条 其他约定",
}
CONTRACT_TEMPLATE_ALLOWED_TOKENS = {
    "projectName",
    "customerName",
    "buyerName",
    "sellerName",
    "contractAmount",
    "contractAmountUppercase",
    "contractNo",
    "signingDate",
    "warrantyYears",
    "warrantyClause",
    "advancePercent",
    "advanceAmount",
    "balancePercent",
    "balanceAmount",
    "sellerBankName",
    "sellerBankAccount",
    "paymentTerm",
    "deliveryDays",
    "deliveryDate",
    "deliveryTimeText",
    "deliveryAddress",
    "packageRequirement",
    "transportRequirement",
    "deliverySummary",
    "feeTerms",
}
CONTRACT_TEMPLATE_TOKEN_PATTERN = re.compile(r"(?:〔([^〔〕]+)〕|\{\{([^{}]+)\}\})")
CONTRACT_TEMPLATE_SECTION_MAX_LENGTH = 30000
DEFAULT_CONTRACT_SECTION_TEMPLATES = {
    "section2": (
        "乙方提供的产品应符合本合同附件《产品清单》中约定的规格、型号、技术参数及配置要求。\n"
        "〔warrantyClause〕"
    ),
    "section3": (
        "3.1 付款方式：〔paymentTerm〕\n"
        "乙方收款账户信息如下：\n"
        "账户名：〔sellerName〕\n"
        "开户行：〔sellerBankName〕\n"
        "账  号：〔sellerBankAccount〕\n"
        "3.2 乙方发货后三个工作日内开具增值税专用发票，并交付给甲方。"
    ),
    "section4": (
        "4.1 交货时间：〔deliverySummary〕。\n"
        "4.2 交货地点：〔deliveryAddress〕\n"
        "（具体地址，避免有分校或因地址不明确发错货的情况）。若甲方因其他特殊情况变更交货地点，必须在乙方发货前及时告知乙方，甲方承担实际运费差价。\n"
        "4.3 包装、运输及费用承担：包装要求：〔packageRequirement〕；运输要求：〔transportRequirement〕；费用承担：〔feeTerms〕。\n"
        "4.4 货物保管权交接及货物的签收：\n"
        "4.4.1 货物的保管权交接：乙方货物到达甲方交货地点。如果甲乙双方对货物交接有异议，甲方有权拒绝接收，乙方货物的保管义务由乙方承担。如甲方同意接收，则默认货物下车即视同交接给甲方，甲方应当履行对货物的妥善保管义务。若因甲方未尽妥善保管义务，导致货物出现雨淋、人为损坏、丢失等情况，乙方不承担任何责任。\n"
        "4.4.2 货物的签收：\n"
        "4.4.2.1 货物清单比较容易的情况：甲方在收货后需及时对货物进行清点，并在货物明细签收单上签字。\n"
        "4.4.2.2 货物数量较多，现场清点有困难的情况：甲方需在货物交接时，按照发货清单上的包装数量进行清点，并在货物包装清单上签字（建议甲方对货物包装进行拍照留存）。在三个工作日内及时清点货物明细清单，并向乙方出具货物明细签收单。一周内未出具货物明细签收单且未提出书面异议，视为默认签收无异议。\n"
        "4.5 货物物权交接约定：\n"
        "4.5.1 乙方确认收到甲方的全额货款后，双方认同货物的物权完成交接（即货物的所有权由乙方交接给甲方，甲方同时拥有货物的保管权和物权）。\n"
        "4.5.2 如果乙方只收到甲方的部分货款，在能有效区分的前提下，甲方拥有实际支付部分货款的物权。如果无法有效区分，在甲方支付全部货款前，乙方拥有全部货物的物权。双方沟通无效的情况下，乙方有权收回甲方的货物保管权，取回全部货物。\n"
        "4.5.3 若因甲方未及时付款等原因导致乙方物权不能按时交接，乙方视情况对物权进行处置，包括但不限于收回物权、限制产品试用等，由此造成的损失由甲方承担。"
    ),
    "section5": (
        "5.1 甲乙双方在合同签订后，不得无故解除，违约解除合同的，须向对方支付合同金额的违约金。\n"
        "5.2 乙方逾期交付产品的，每逾期一日，乙方应按逾期交付产品总金额千分之一向甲方支付违约金。\n"
        "5.3 甲方逾期支付货款的，每逾期一日，甲方应按逾期支付货款总金额千分之一向乙方支付违约金。逾期超过【30】个工作日，乙方有权解除合同，并要求甲方支付合同总价款【20%】的违约金，且乙方有权到项目现场取回未付款项所对应的货物，甲方应予以配合。"
    ),
    "section6": "因本合同引起的或与本合同有关的任何争议，双方应友好协商解决；协商不成的，任何一方均有权向供方所在地有管辖权的人民法院提起诉讼。",
    "section7": (
        "7.1 本合同自双方盖章之日起生效。\n"
        "7.2 本合同壹式贰份，供需双方各执壹份，自双方签字盖章后回传日生效，传真、复印件具有同等效力。\n"
        "7.3 本合同履行过程中，如需变更，须经双方协商一致并签订书面补充协议。\n"
        "7.4 后附参数。"
    ),
}


DEFAULT_SETTINGS = [
    ("expense_subjects", "finance", "费用科目", "list", ["搬运费", "安装费", "差旅费", "包装费", "临时采购费", "现场服务费", "其他费用"]),
    ("expense_categories", "finance", "订单费用类别", "list", ["运输费用", "搬运费用", "卸货费用", "安装费用", "调试费用", "维修费用", "设计费", "利息费", "其他订单费用"]),
    ("invoice_attributes", "finance", "开票属性", "list", ["房屋租赁", "废品交易", "水电费", "服务费", "材料费", "其他"]),
    ("payment_attributes", "finance", "收款属性", "list", ["房屋租赁", "废品交易", "水电费", "服务费", "材料费", "其他"]),
    ("payment_methods", "finance", "收款方式", "list", ["银行转账", "承兑汇票", "现金", "其他"]),
    ("invoice_types", "finance", "发票类型", "list", ["电子发票", "纸质发票"]),
    ("logistics_modes", "shipping", "物流方式", "list", ["物流发货", "专车送达", "快递寄送", "业务员带货", "客户自提"]),
    ("arrival_package_statuses", "shipping", "到货包装状态", "list", ["包装完整", "轻微破损", "严重破损", "数量异常", "其他异常"]),
    ("non_order_shipment_content_modes", "shipping", "非订单发货内容类型", "list", ["拆单", "售后补寄", "样品寄送", "临时物料"]),
    ("payment_terms", "order", "订单付款方式", "list", ["30%预付款，70%到货验收后", "款到发货", "月结30天", "按合同节点付款"]),
    ("internal_order_attributes", "order", "内部订单属性", "list", ["样品备货", "内部研发", "售后补件", "展厅备样", "库存补充"]),
    ("unload_requirements", "order", "卸货要求", "list", ["无需卸货", "需要卸货，费用客户承担", "需要卸货，费用供方承担"]),
    ("upstairs_requirements", "order", "上楼要求", "list", ["无需上楼", "需要上楼，费用客户承担", "需要上楼，费用供方承担"]),
    ("installation_requirements", "order", "安装要求", "list", ["无需安装", "需要安装，费用客户承担", "需要安装，费用供方承担"]),
    ("shipping_fee_owners", "order", "运费承担", "list", ["客户承担", "供方承担"]),
    ("contract_product_types", "contract", "合同产品类型", "list", ["标准产品", "定制产品"]),
    ("contract_fee_owners", "contract", "合同费用承担", "list", ["客户承担", "我方承担", "费用暂不确定"]),
    # Contract fee defaults are deliberately stored as settings rather than
    # copied into every order.  The contract service snapshots the calculated
    # amount/formula at save time, so changing these values only affects new
    # drafts and never rewrites historical contracts.
    ("contract_fee_budget_defaults", "contract", "合同费用预算默认单价", "object", {
        "transportKmPrice": 4.5,
        "unloadUnitPrice": 120,
        "stairsUnitPrice": 180,
        "installUnitPrice": 30,
        "debugUnitPrice": 20,
        "debugTravelFee": 0,
    }),
    ("contract_payment_terms", "contract", "合同付款方式", "list", ["发货前付清全款", "30%预付款，70%到货验收后", "款到发货", "月结30天", "按合同节点付款"]),
    ("contract_signing_units", "contract", "合同签约单位", "list", ["迈杰教育", "宝诺智能", "优学时代"]),
    # Legal entity data is kept in a separate structured setting so the
    # contract editor can select a short signing-unit label while exports use
    # the complete seller identity and settlement account.  A contract stores
    # the selected profile as a snapshot when it is saved/submitted.
    ("contract_signing_unit_profiles", "contract", "合同签约主体资料", "object", {
        "迈杰教育": {
            "fullName": "杭州迈杰教育科技有限公司",
            "title": "销售合同",
            "taxNo": "91330110685829101A",
            "bank": "中国农业银行股份有限公司杭州海创支行",
            "account": "19053301040012328",
            "bankLine": "单位名称：杭州迈杰教育科技有限公司；账号：19053301040012328；开户行：中国农业银行股份有限公司杭州海创支行；行号：103331005335",
            "deliveryLeadTime": "预付款到账后25天左右。",
            "productMode": "standard",
        },
        "宝诺智能": {
            "fullName": "杭州宝诺智能科技有限公司",
            "title": "销售合同",
            "taxNo": "91330110MA27X5FG7A",
            "bank": "招商银行股份有限公司杭州余杭支行",
            "account": "5719 0935 6510 302",
            "bankLine": "开户行及账号：招商银行股份有限公司杭州余杭支行 5719 0935 6510 302",
            "deliveryLeadTime": "货款到账后20天左右。",
            "productMode": "baonuo",
        },
        "优学时代": {
            "fullName": "浙江优学时代教育装备有限公司",
            "title": "销售合同",
            "taxNo": "91330185MACAQLTH04",
            "bank": "招商银行股份有限公司杭州余杭支行",
            "account": "5719 1905 6410 110",
            "bankLine": "账户名：浙江优学时代教育装备有限公司；开户银行及账号：招商银行股份有限公司杭州余杭支行 5719 1905 6410 110",
            "deliveryLeadTime": "预付款到账后25天左右。",
            "productMode": "standard",
        },
    }),
    ("contract_template", "contract", "标准合同模板与条款", "object", {
        "version": "MJ-STD-2026",
        "templateName": "迈杰标准销售合同",
        "templateBody": "一、产品与价格按双方确认的订单明细执行。\n二、交付、安装、调试和费用承担按合同结构化字段执行。\n三、付款方式、违约责任、不可抗力和争议解决按标准条款执行。",
        "sectionTemplates": deepcopy(DEFAULT_CONTRACT_SECTION_TEMPLATES),
        "externalSections": ["合同基础信息", "订单明细信息", "订单辅助费用信息", "发货信息", "付款信息", "其他格式条款"],
        "internalSections": ["合同毛利", "合同审核", "价格低于出厂价说明", "内部审批记录"],
        "clauses": {
            "quality": "乙方提供的产品应符合本合同附件《产品清单》中约定的规格、型号、技术参数及配置要求。",
            "invoice": "乙方发货后三个工作日内开具增值税专用发票，并交付给甲方。",
            "custodySignoff": "货物到达甲方交货地点后，甲方应及时清点并在货物明细签收单或包装清单上签字；一周内未提出书面异议视为默认签收无异议。",
            "ownershipTransfer": "乙方确认收到甲方的全额货款后，双方认同货物的所有权完成交接；如仅收到部分货款，甲方仅拥有实际支付部分货款对应的物权。",
            "breach": "任何一方违约，应承担继续履行、采取补救措施或赔偿损失等违约责任。",
            "forceMajeure": "因不可抗力导致不能履行合同的，受影响方应及时通知对方并在合理期限内提供证明。",
            "dispute": "因本合同发生争议，双方应友好协商；协商不成的，提交我方所在地人民法院处理。",
            "other": "本合同自双方盖章之日起生效；本合同壹式贰份，供需双方各执壹份；履行过程中如需变更，须经双方协商一致并签订书面补充协议。",
        },
    }),
    ("contract_void", "contract", "合同作废规则", "object", {
        "operatorRoles": ["handler", "manager"],
        "levels": [
            {"code": "business", "name": "商务审核", "approvers": "商务", "mode": "代表公司审批"},
            {"code": "business-leader", "name": "商务主管审核", "approvers": "商务主管", "mode": "上级同意"},
        ],
    }),
    ("standard_lead_days", "product", "产品标准货期", "object", {"default": 25, "byProduct": {}}),
    ("workflow_timing", "product", "节点标准工期与提醒", "object", {
        "standardDays": {"contract": 2, "pending": 1, "purchase": 5, "assembly": 5, "quality": 2, "warehouse": 1, "shipping": 3, "invoice": 3, "payment": 7, "expense": 2, "archive": 2},
        "reminderDays": [7, 3, 1],
        "statisticalYears": [2025, 2026, 2027],
    }),
    ("product_catalog", "product", "产品目录与 BOM", "object", {"categories": [], "products": []}),
    # Product-level service prices are keyed by the catalog display name.  An
    # empty default keeps a fresh production database free of demo products;
    # operators can add rows from the settings UI as the catalog is onboarded.
    ("product_library_service_defaults", "product", "产品安装/调试单价", "object", {}),
    ("product_brands", "product", "产品品牌", "list", ["迈杰", "优学", "智学", "希沃"]),
    ("reward_rates", "bonus", "提成比例", "object", {"sales": 1.2, "ownProduct": 2, "netProfit": 5}),
    ("workshop_capacity", "workshop", "车间产能", "object", {
        "sheet": {"totalStaff": 8, "dailyHours": 8, "continuationDays": 0.5},
        "wood": {"totalStaff": 6, "dailyHours": 8, "continuationDays": 0.5},
        "assembly": {"totalStaff": 10, "dailyHours": 8, "groups": ["装配1组", "装配2组", "装配3组"]},
        "completionRatio": {"minPercent": 100, "maxPercent": 105},
    }),
    ("contract_approval", "contract", "合同审批规则", "object", {
        "sameLevelRule": "多人同级时需全部同意",
        "multiLevelRule": "逐级审批，所有级别通过后生效",
        "allowEscalation": True,
        "defaultLevels": [
            {"code": "handler", "name": "组长审批", "approvers": "业务员直属组长", "mode": "直属领导审批"},
            {"code": "leader", "name": "商务审批", "approvers": "商务代表", "mode": "代表公司审批"},
        ],
    }),
]

DEFAULT_BY_KEY = {item[0]: item[4] for item in DEFAULT_SETTINGS}
LIST_KEYS = {item[0] for item in DEFAULT_SETTINGS if item[3] == "list"}
WORKFLOW_STEPS = {"contract", "pending", "purchase", "assembly", "quality", "warehouse", "shipping", "invoice", "payment", "expense", "archive"}
WORKSHOPS = {"sheet", "wood", "assembly"}
CONTRACT_ROLES = {"sales", "handler", "production", "finance", "manager"}
_OPTION_UNSET = object()


def _merge_missing(value, default):
    if not isinstance(value, dict) or not isinstance(default, dict):
        return value, False
    merged = deepcopy(value)
    changed = False
    for key, default_value in default.items():
        if key not in merged:
            merged[key] = deepcopy(default_value)
            changed = True
        elif isinstance(merged[key], dict) and isinstance(default_value, dict):
            merged[key], nested_changed = _merge_missing(merged[key], default_value)
            changed = changed or nested_changed
    return merged, changed


def setting_value(key, default=None):
    ensure_default_settings()
    value = BusinessSetting.objects.filter(key=key).values_list("value", flat=True).first()
    if value is None:
        value = DEFAULT_BY_KEY.get(key, default)
    return deepcopy(value)


def contract_signing_unit_profile(unit, *, profiles=None):
    """Return a normalized legal-entity profile for a signing-unit label.

    Older databases only have ``contract_signing_units`` and historical
    contracts may not have a profile snapshot.  Keep those records usable by
    returning a conservative label-based fallback while preferring the
    structured profile setting whenever it is available.
    """
    label = str(unit or "").strip()
    if profiles is None:
        profiles = setting_value("contract_signing_unit_profiles", {})
    source = profiles.get(label) if isinstance(profiles, dict) and label else None
    if not isinstance(source, dict):
        source = {}
    fallback = {
        "fullName": label,
        "title": "销售合同",
        "taxNo": "",
        "bank": "",
        "account": "",
        "bankLine": "",
        "deliveryLeadTime": "",
        "productMode": "standard",
    }
    return {
        key: str(source.get(key, fallback[key]) or fallback[key]).strip()
        for key in fallback
    }


def contract_signing_unit_profiles():
    """Return profiles keyed by the currently configured signing-unit labels."""
    configured = setting_value("contract_signing_unit_profiles", {})
    labels = contract_signing_unit_options()
    return {
        str(label).strip(): contract_signing_unit_profile(label, profiles=configured)
        for label in labels
        if str(label).strip()
    }


def contract_signing_unit_options():
    """Return the selectable seller labels in stable configuration order.

    ``contract_signing_units`` predates the structured profile setting and is
    still kept as the compatibility list.  A newly-created profile should be
    usable immediately, however, so include profile-only labels after the
    legacy list instead of making operators maintain the same name twice.
    Historical labels without a profile remain valid and use the conservative
    fallback returned by :func:`contract_signing_unit_profile`.
    """
    units = setting_value("contract_signing_units", [])
    profiles = setting_value("contract_signing_unit_profiles", {})
    result = []
    seen = set()
    for source in (units if isinstance(units, list) else [], profiles.keys() if isinstance(profiles, dict) else []):
        for raw_label in source:
            label = str(raw_label or "").strip()
            if label and label not in seen:
                seen.add(label)
                result.append(label)
    return result or ["迈杰教育"]


def workshop_capacity_snapshot(workshop, standard_hours=0, quantity=1):
    capacity = setting_value("workshop_capacity", {})
    source = capacity.get(workshop) if isinstance(capacity, dict) else {}
    source = source if isinstance(source, dict) else {}
    total_staff = max(0, int(source.get("totalStaff") or 0))
    daily_hours = float(source.get("dailyHours") or 0)
    estimated_hours = float(standard_hours or 0) * float(quantity or 0)
    production_days = estimated_hours / (total_staff * daily_hours) if total_staff and daily_hours else 0
    continuation_days = float(source.get("continuationDays") or 0) if workshop in {"sheet", "wood"} else 0
    return {
        "workshop": workshop,
        "totalStaff": total_staff,
        "dailyHours": daily_hours,
        "groups": list(source.get("groups") or []) if workshop == "assembly" else [],
        "continuationDays": continuation_days,
        "standardHoursPerUnit": float(standard_hours or 0),
        "quantity": float(quantity or 0),
        "estimatedHours": round(estimated_hours, 4),
        "productionDays": round(production_days, 4),
        "estimatedDays": round(production_days + continuation_days, 4),
    }


def validate_setting_option(key, value, label, *, previous=_OPTION_UNSET, code="INVALID_SETTING_OPTION", allow_blank=False):
    text = str(value or "").strip()
    if not text and allow_blank:
        return ""
    if previous is not _OPTION_UNSET and text == str(previous or "").strip():
        return text
    if text not in setting_value(key, []):
        raise DomainError(f"{label}不在当前设置选项中", code=code)
    return text


def validate_contract_signing_unit(value, *, previous=_OPTION_UNSET):
    """Validate a seller label against both legacy and profile settings."""
    text = str(value or "").strip()
    if previous is not _OPTION_UNSET and text == str(previous or "").strip():
        return text
    if text not in contract_signing_unit_options():
        raise DomainError("合同签约单位不在当前设置选项中", code="INVALID_CONTRACT_SIGNING_UNIT")
    return text


def contract_product_type_options():
    options = {}
    for label in setting_value("contract_product_types", []):
        text = str(label or "").strip()
        normalized = text.lower()
        if normalized == "standard" or "标准" in text:
            code = "standard"
        elif normalized == "custom" or "定制" in text:
            code = "custom"
        else:
            continue
        options.setdefault(code, text)
    return options


def _contract_product_type_list(value, label):
    result = _text_list(value, label)
    codes = []
    for item in result:
        normalized = item.lower()
        if normalized == "standard" or "标准" in item:
            code = "standard"
        elif normalized == "custom" or "定制" in item:
            code = "custom"
        else:
            raise DomainError("合同产品类型必须明确标识标准或定制", code="INVALID_SETTING_VALUE")
        if code in codes:
            raise DomainError("标准产品和定制产品各只能保留一个选项", code="INVALID_SETTING_VALUE")
        codes.append(code)
    return result


def validate_contract_product_type(value, *, previous=_OPTION_UNSET):
    text = str(value or "standard").strip()
    aliases = {"标准产品": "standard", "定制产品": "custom"}
    code = aliases.get(text, text)
    previous_code = aliases.get(str(previous or "").strip(), str(previous or "").strip()) if previous is not _OPTION_UNSET else _OPTION_UNSET
    if previous_code is not _OPTION_UNSET and code == previous_code:
        return code
    if code not in contract_product_type_options():
        raise DomainError("产品类型不在当前合同设置选项中", code="INVALID_CONTRACT_PRODUCT_TYPE")
    return code


def _number(value, label, *, minimum=0, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DomainError(f"{label}必须是数值", code="INVALID_SETTING_VALUE")
    number = float(value)
    if not math.isfinite(number):
        raise DomainError(f"{label}必须是有限数值", code="INVALID_SETTING_VALUE")
    if number < minimum or (maximum is not None and number > maximum):
        suffix = f"，且不能超过 {maximum}" if maximum is not None else ""
        raise DomainError(f"{label}不能小于 {minimum}{suffix}", code="INVALID_SETTING_VALUE")
    return int(number) if number.is_integer() else number


def _text(value, label):
    text = str(value or "").strip()
    if not text:
        raise DomainError(f"{label}不能为空", code="INVALID_SETTING_VALUE")
    return text


def _text_list(value, label, *, minimum=1):
    if not isinstance(value, list):
        raise DomainError(f"{label}必须是列表", code="INVALID_SETTING_VALUE")
    result = []
    for item in value:
        text = _text(item, label)
        if text not in result:
            result.append(text)
    if len(result) < minimum:
        raise DomainError(f"{label}至少保留 {minimum} 项", code="SETTING_OPTION_REQUIRED")
    return result


def _bounded_text(value, label, *, maximum):
    text = _text(value, label)
    if len(text) > maximum:
        raise DomainError(
            f"{label}不能超过 {maximum} 个字符",
            code="INVALID_SETTING_VALUE",
        )
    return text


def _bounded_text_list(value, label, *, maximum_items, maximum_item_length):
    result = _text_list(value, label)
    if len(result) > maximum_items:
        raise DomainError(
            f"{label}不能超过 {maximum_items} 项",
            code="INVALID_SETTING_VALUE",
        )
    for item in result:
        if len(item) > maximum_item_length:
            raise DomainError(
                f"{label}单项不能超过 {maximum_item_length} 个字符",
                code="INVALID_SETTING_VALUE",
            )
    return result


def _contract_template_tokens(value):
    return {
        str(match.group(1) or match.group(2) or "").strip()
        for match in CONTRACT_TEMPLATE_TOKEN_PATTERN.finditer(value)
    }


def _contract_section_templates(value):
    if not isinstance(value, dict):
        raise DomainError("合同区块模板格式错误", code="INVALID_SETTING_VALUE")
    unknown_sections = sorted(
        str(key) for key in value if str(key) not in CONTRACT_TEMPLATE_SECTION_KEYS
    )
    if unknown_sections:
        raise DomainError(
            f"合同区块模板包含无效区块：{'、'.join(unknown_sections)}",
            code="INVALID_CONTRACT_TEMPLATE_SECTION",
        )
    missing_sections = [key for key in CONTRACT_TEMPLATE_SECTION_KEYS if key not in value]
    if missing_sections:
        labels = [CONTRACT_TEMPLATE_SECTION_TITLES[key] for key in missing_sections]
        raise DomainError(
            f"合同区块模板缺少：{'、'.join(labels)}",
            code="CONTRACT_TEMPLATE_SECTION_REQUIRED",
        )

    result = {}
    for key in CONTRACT_TEMPLATE_SECTION_KEYS:
        label = CONTRACT_TEMPLATE_SECTION_TITLES[key]
        text = _bounded_text(
            value.get(key),
            label,
            maximum=CONTRACT_TEMPLATE_SECTION_MAX_LENGTH,
        )
        invalid_tokens = sorted(_contract_template_tokens(text) - CONTRACT_TEMPLATE_ALLOWED_TOKENS)
        if invalid_tokens:
            raise DomainError(
                f"{label}包含不支持的字段：{'、'.join(invalid_tokens)}",
                code="INVALID_CONTRACT_TEMPLATE_TOKEN",
            )
        result[key] = text
    return result


def normalize_contract_template_snapshot(value):
    """Return a safe, complete snapshot from persisted legacy JSON.

    A historical snapshot must never fill a missing or malformed section from
    the mutable current setting.  Older rows may contain only the sections
    that were customized, so complete those rows with the stable code default.
    """
    if not isinstance(value, dict):
        return {}
    raw_sections = value.get("sectionTemplates")
    if not isinstance(raw_sections, dict):
        raw_sections = value.get("sections")
    if not isinstance(raw_sections, dict):
        return {}

    sections = {}
    for key in CONTRACT_TEMPLATE_SECTION_KEYS:
        raw_text = raw_sections.get(key)
        text = raw_text.strip() if isinstance(raw_text, str) else ""
        sections[key] = (
            text
            if text
            and len(text) <= CONTRACT_TEMPLATE_SECTION_MAX_LENGTH
            and not (_contract_template_tokens(text) - CONTRACT_TEMPLATE_ALLOWED_TOKENS)
            else deepcopy(DEFAULT_CONTRACT_SECTION_TEMPLATES[key])
        )

    default = DEFAULT_BY_KEY["contract_template"]
    return {
        "version": str(value.get("version") or default["version"]).strip()[:64],
        "templateName": str(
            value.get("templateName") or default["templateName"]
        ).strip()[:128],
        "sectionTemplates": sections,
    }


def default_contract_template_snapshot():
    """Return the immutable baseline used by contracts created before snapshots."""
    default = DEFAULT_BY_KEY["contract_template"]
    return {
        "version": str(default["version"]),
        "templateName": str(default["templateName"]),
        "sectionTemplates": deepcopy(DEFAULT_CONTRACT_SECTION_TEMPLATES),
    }


def contract_template_snapshot():
    """Snapshot the effective templates without trusting malformed stored JSON."""
    default = DEFAULT_BY_KEY["contract_template"]
    configured = setting_value("contract_template", default)
    configured = configured if isinstance(configured, dict) else {}
    raw_sections = configured.get("sectionTemplates")
    if not isinstance(raw_sections, dict):
        raw_sections = configured.get("sections")
    try:
        sections = _contract_section_templates(raw_sections)
    except DomainError:
        sections = deepcopy(DEFAULT_CONTRACT_SECTION_TEMPLATES)
    return {
        "version": str(configured.get("version") or default["version"]).strip()[:64],
        "templateName": str(
            configured.get("templateName") or default["templateName"]
        ).strip()[:128],
        "sectionTemplates": sections,
    }


def _approval_levels(value, label):
    if not isinstance(value, list) or not value:
        raise DomainError(f"{label}至少保留一级", code="SETTING_OPTION_REQUIRED")
    result = []
    codes = set()
    for index, item in enumerate(value, 1):
        if not isinstance(item, dict):
            raise DomainError(f"{label}第 {index} 级格式错误", code="INVALID_SETTING_VALUE")
        code = _text(item.get("code") or f"level-{index}", f"{label}级别编码")
        if code in codes:
            raise DomainError(f"{label}级别编码不能重复", code="INVALID_SETTING_VALUE")
        codes.add(code)
        assignees = item.get("assignees") if isinstance(item.get("assignees"), list) else []
        normalized_assignees = []
        assignee_ids = set()
        for assignee_index, assignee in enumerate(assignees, 1):
            if not isinstance(assignee, dict):
                raise DomainError(f"{label}第 {index} 级第 {assignee_index} 个审批人格式错误", code="INVALID_SETTING_VALUE")
            assignee_id = _text(assignee.get("id"), f"{label}审批人ID")
            if assignee_id in assignee_ids:
                continue
            assignee_ids.add(assignee_id)
            normalized_assignees.append({
                "id": assignee_id,
                "name": _text(assignee.get("name"), f"{label}审批人姓名"),
            })
        approvers = str(item.get("approvers") or "").strip()
        if not approvers and normalized_assignees:
            approvers = "、".join(assignee["name"] for assignee in normalized_assignees)
        result.append({
            "code": code,
            "name": _text(item.get("name"), f"{label}级别名称"),
            "approvers": _text(approvers, f"{label}审批人"),
            "mode": _text(item.get("mode"), f"{label}审批方式"),
            "assignees": normalized_assignees,
        })
    return result


def validate_setting_approval_assignees(value, employees):
    if not isinstance(value, dict):
        return
    active = {
        str(employee.get("userId") or employee.get("id") or "").strip(): str(employee.get("rawName") or employee.get("name") or "").strip()
        for employee in employees
        if isinstance(employee, dict)
        and str(employee.get("status") or "").strip().lower() in {"", "active", "在职"}
        and str(employee.get("accountStatus") or employee.get("account_status") or "").strip().lower() in {"", "enabled", "启用"}
    }
    levels = value.get("defaultLevels") if isinstance(value.get("defaultLevels"), list) else value.get("levels")
    for level in levels if isinstance(levels, list) else []:
        assignees = level.get("assignees") if isinstance(level, dict) and isinstance(level.get("assignees"), list) else []
        for assignee in assignees:
            assignee_id = str(assignee.get("id") or "").strip() if isinstance(assignee, dict) else ""
            if not assignee_id or assignee_id not in active:
                raise DomainError("审批人员不存在、已离职或账号已停用", code="INVALID_APPROVAL_ASSIGNEE")
            assignee["name"] = active[assignee_id] or str(assignee.get("name") or assignee_id)


def _validate_object(key, value):
    value = deepcopy(value)
    if key == "contract_signing_unit_profiles":
        if not isinstance(value, dict) or not value:
            raise DomainError("合同签约主体资料至少保留一个主体", code="SETTING_OPTION_REQUIRED")
        normalized = {}
        for raw_unit, raw_profile in value.items():
            unit = _text(raw_unit, "合同签约单位")
            if not isinstance(raw_profile, dict):
                raise DomainError(f"合同签约主体 {unit} 资料格式错误", code="INVALID_SETTING_VALUE")
            # Legal identity fields are intentionally text rather than a
            # database relation: settings can be edited before CRM/company
            # entities are provisioned, and the chosen values are snapshotted
            # into each contract for auditability.
            normalized[unit] = {
                "fullName": _text(raw_profile.get("fullName") or unit, f"合同签约主体 {unit} 全称"),
                "title": str(raw_profile.get("title") or "销售合同").strip() or "销售合同",
                "taxNo": str(raw_profile.get("taxNo") or "").strip(),
                "bank": str(raw_profile.get("bank") or "").strip(),
                "account": str(raw_profile.get("account") or "").strip(),
                "bankLine": str(raw_profile.get("bankLine") or "").strip(),
                "deliveryLeadTime": str(raw_profile.get("deliveryLeadTime") or "").strip(),
                "productMode": str(raw_profile.get("productMode") or "standard").strip() or "standard",
            }
        return normalized
    if key == "contract_fee_budget_defaults":
        if not isinstance(value, dict):
            raise DomainError("合同费用预算默认单价格式错误", code="INVALID_SETTING_VALUE")
        defaults = DEFAULT_BY_KEY["contract_fee_budget_defaults"]
        labels = {
            "transportKmPrice": "运输每公里单价",
            "unloadUnitPrice": "卸货体积单价",
            "stairsUnitPrice": "搬楼体积单价",
            "installUnitPrice": "安装默认单价",
            "debugUnitPrice": "上门调试默认单价",
            "debugTravelFee": "上门调试默认差旅费",
        }
        return {
            field: _number(value.get(field, defaults[field]), labels[field], maximum=100000000)
            for field in labels
        }
    if key == "product_library_service_defaults":
        if not isinstance(value, dict):
            raise DomainError("产品安装/调试单价配置格式错误", code="INVALID_SETTING_VALUE")
        normalized = {}
        for raw_name, raw_prices in value.items():
            name = _text(raw_name, "产品名称")
            if not isinstance(raw_prices, dict):
                raise DomainError(f"产品 {name} 的服务单价格式错误", code="INVALID_SETTING_VALUE")
            prices = {}
            if "installUnitPrice" in raw_prices and raw_prices["installUnitPrice"] is not None and raw_prices["installUnitPrice"] != "":
                prices["installUnitPrice"] = _number(raw_prices["installUnitPrice"], f"产品 {name} 安装单价", maximum=100000000)
            if "debugUnitPrice" in raw_prices and raw_prices["debugUnitPrice"] is not None and raw_prices["debugUnitPrice"] != "":
                prices["debugUnitPrice"] = _number(raw_prices["debugUnitPrice"], f"产品 {name} 上门调试单价", maximum=100000000)
            if not prices:
                raise DomainError(f"产品 {name} 至少需要一个服务单价", code="INVALID_SETTING_VALUE")
            normalized[name] = prices
        return normalized
    if key == "reward_rates":
        return {
            "sales": _number(value.get("sales"), "销售额提成比例", maximum=100),
            "ownProduct": _number(value.get("ownProduct"), "自有产品奖励比例", maximum=100),
            "netProfit": _number(value.get("netProfit"), "净利润提成比例", maximum=100),
        }
    if key == "standard_lead_days":
        by_product = value.get("byProduct") or {}
        if not isinstance(by_product, dict):
            raise DomainError("产品标准货期明细格式错误", code="INVALID_SETTING_VALUE")
        return {
            "default": _number(value.get("default"), "默认标准货期", minimum=1, maximum=3650),
            "byProduct": {_text(code, "产品编码"): _number(days, "产品标准货期", minimum=1, maximum=3650) for code, days in by_product.items()},
        }
    if key == "workflow_timing":
        days = value.get("standardDays") or {}
        if not isinstance(days, dict):
            raise DomainError("节点标准工期格式错误", code="INVALID_SETTING_VALUE")
        normalized_days = {}
        for step in WORKFLOW_STEPS:
            normalized_days[step] = _number(days.get(step, 0), f"{step}节点标准工期", maximum=3650)
        reminders = value.get("reminderDays") or []
        years = value.get("statisticalYears") or []
        if not isinstance(reminders, list) or not reminders:
            raise DomainError("提醒天数至少保留一项", code="SETTING_OPTION_REQUIRED")
        if not isinstance(years, list) or not years:
            raise DomainError("统计年份至少保留一项", code="SETTING_OPTION_REQUIRED")
        return {
            "standardDays": normalized_days,
            "reminderDays": sorted({_number(item, "提醒天数", maximum=3650) for item in reminders}, reverse=True),
            "statisticalYears": sorted({_number(item, "统计年份", minimum=2000, maximum=2100) for item in years}),
        }
    if key == "workshop_capacity":
        result = {}
        for workshop in WORKSHOPS:
            source = value.get(workshop) or {}
            if not isinstance(source, dict):
                raise DomainError(f"{workshop}车间配置格式错误", code="INVALID_SETTING_VALUE")
            result[workshop] = {
                "totalStaff": _number(source.get("totalStaff"), f"{workshop}可用人数或设备数", maximum=10000),
                "dailyHours": _number(source.get("dailyHours"), f"{workshop}每日工时", minimum=0.01, maximum=24),
            }
            if workshop in {"sheet", "wood"}:
                result[workshop]["continuationDays"] = _number(source.get("continuationDays", 0), f"{workshop}延续天数", maximum=3650)
            if workshop == "assembly":
                result[workshop]["groups"] = _text_list(source.get("groups") or ["装配1组"], "装配班组")
        ratio = value.get("completionRatio") or {}
        minimum = _number(ratio.get("minPercent", 100), "完成比例下限", minimum=0.01, maximum=1000)
        maximum = _number(ratio.get("maxPercent", 105), "完成比例上限", minimum=0.01, maximum=1000)
        if maximum <= minimum:
            raise DomainError("完成比例上限必须大于下限", code="INVALID_SETTING_VALUE")
        result["completionRatio"] = {"minPercent": minimum, "maxPercent": maximum}
        return result
    if key == "contract_approval":
        return {
            "sameLevelRule": _text(value.get("sameLevelRule"), "同级审批规则"),
            "multiLevelRule": _text(value.get("multiLevelRule"), "多级审批规则"),
            "allowEscalation": bool(value.get("allowEscalation")),
            "defaultLevels": _approval_levels(value.get("defaultLevels"), "合同审批"),
        }
    if key == "contract_void":
        roles = _text_list(value.get("operatorRoles"), "合同作废角色")
        if any(role not in CONTRACT_ROLES for role in roles):
            raise DomainError("合同作废角色无效", code="INVALID_SETTING_VALUE")
        levels = value.get("levels")
        if levels and all(isinstance(item, str) for item in levels):
            levels = [{"code": f"void-{index}", "name": item, "approvers": item, "mode": "逐级审批"} for index, item in enumerate(levels, 1)]
        return {"operatorRoles": roles, "levels": _approval_levels(levels, "合同作废审批")}
    if key == "contract_template":
        clauses = value.get("clauses") or {}
        if not isinstance(clauses, dict):
            raise DomainError("合同条款格式错误", code="INVALID_SETTING_VALUE")
        required_clauses = DEFAULT_BY_KEY["contract_template"]["clauses"]
        return {
            "version": _bounded_text(value.get("version"), "合同模板版本", maximum=64),
            "templateName": _bounded_text(value.get("templateName"), "合同模板名称", maximum=128),
            "templateBody": _bounded_text(value.get("templateBody"), "合同模板正文", maximum=100000),
            "sectionTemplates": _contract_section_templates(value.get("sectionTemplates")),
            "externalSections": _bounded_text_list(
                value.get("externalSections"),
                "合同外部区块",
                maximum_items=50,
                maximum_item_length=128,
            ),
            "internalSections": _bounded_text_list(
                value.get("internalSections"),
                "合同内部区块",
                maximum_items=50,
                maximum_item_length=128,
            ),
            "clauses": {
                clause: _bounded_text(
                    clauses.get(clause),
                    f"合同条款 {clause}",
                    maximum=30000,
                )
                for clause in required_clauses
            },
        }
    if key == "product_catalog":
        categories = value.get("categories") or []
        products = value.get("products") or []
        if not isinstance(categories, list) or not isinstance(products, list):
            raise DomainError("产品目录格式错误", code="INVALID_SETTING_VALUE")
        normalized_categories = []
        category_ids = set()
        for index, item in enumerate(categories, 1):
            if not isinstance(item, dict):
                raise DomainError(f"第 {index} 个产品分类格式错误", code="INVALID_SETTING_VALUE")
            category_id = _text(item.get("id"), "产品分类编码")
            if category_id in category_ids:
                raise DomainError("产品分类编码不能重复", code="INVALID_SETTING_VALUE")
            category_ids.add(category_id)
            normalized_categories.append({"id": category_id, "label": _text(item.get("label"), "产品分类名称"), "children": _text_list(item.get("children") or ["默认分类"], "产品二级分类")})
        normalized_products = []
        product_codes = set()
        for index, item in enumerate(products, 1):
            if not isinstance(item, dict):
                raise DomainError(f"第 {index} 个产品格式错误", code="INVALID_SETTING_VALUE")
            code = _text(item.get("code"), "产品编码")
            if code in product_codes:
                raise DomainError("产品编码不能重复", code="INVALID_SETTING_VALUE")
            category_id = _text(item.get("categoryId"), "产品分类")
            if category_ids and category_id not in category_ids:
                raise DomainError(f"产品 {code} 的分类不存在", code="INVALID_SETTING_VALUE")
            process_hours = item.get("processHours") or {}
            if not isinstance(process_hours, dict):
                raise DomainError(f"产品 {code} 的 BOM 工时格式错误", code="INVALID_SETTING_VALUE")
            normalized_products.append({
                "code": code,
                "name": _text(item.get("name"), "产品名称"),
                "categoryId": category_id,
                "subCategory": str(item.get("subCategory") or "").strip(),
                "brand": str(item.get("brand") or "").strip(),
                "unit": _text(item.get("unit") or "件", "产品单位"),
                "standardLeadDays": _number(item.get("standardLeadDays", 0), "产品标准货期", maximum=3650),
                "processHours": {workshop: _number(process_hours.get(workshop, 0), f"{workshop}工时", maximum=100000) for workshop in WORKSHOPS},
            })
        return {"categories": normalized_categories, "products": normalized_products}
    return value


def ensure_default_settings():
    for order, (key, group, label, value_type, value) in enumerate(DEFAULT_SETTINGS):
        setting, created = BusinessSetting.objects.get_or_create(
            key=key,
            defaults={"group": group, "label": label, "value_type": value_type, "value": value, "sort_order": order},
        )
        if not created and value_type == "object" and key != "contract_signing_unit_profiles":
            stored_value = setting.value
            migrated_legacy_sections = False
            if (
                key == "contract_template"
                and isinstance(stored_value, dict)
                and "sectionTemplates" not in stored_value
                and isinstance(stored_value.get("sections"), dict)
            ):
                stored_value = deepcopy(stored_value)
                stored_value["sectionTemplates"] = normalize_contract_template_snapshot({
                    "sections": stored_value["sections"],
                })["sectionTemplates"]
                migrated_legacy_sections = True
            merged, changed = _merge_missing(stored_value, value)
            changed = changed or migrated_legacy_sections
            if changed:
                setting.value = merged
                setting.save(update_fields=["value", "updated_at"])


@transaction.atomic
def update_setting(key, value, *, actor=""):
    setting = BusinessSetting.objects.select_for_update().get(key=key)
    if setting.value_type == "list":
        value = _text_list(value, setting.label)
        if key == "contract_product_types":
            value = _contract_product_type_list(value, setting.label)
    if setting.value_type == "object" and not isinstance(value, dict):
        raise DomainError("该配置必须是结构化对象", code="INVALID_SETTING_VALUE")
    if setting.value_type == "object":
        if key == "contract_template" and "sectionTemplates" not in value:
            value = deepcopy(value)
            legacy_sections = value.get("sections")
            current = setting.value if isinstance(setting.value, dict) else {}
            current_sections = current.get("sectionTemplates")
            if not isinstance(current_sections, dict):
                current_sections = DEFAULT_CONTRACT_SECTION_TEMPLATES
            value["sectionTemplates"] = {
                key: deepcopy(
                    legacy_sections.get(key, current_sections.get(key, DEFAULT_CONTRACT_SECTION_TEMPLATES[key]))
                    if isinstance(legacy_sections, dict)
                    else current_sections.get(key, DEFAULT_CONTRACT_SECTION_TEMPLATES[key])
                )
                for key in CONTRACT_TEMPLATE_SECTION_KEYS
            }
        value = _validate_object(key, value)
    if setting.value_type == "number" and not isinstance(value, (int, float)):
        raise DomainError("该配置必须是数值", code="INVALID_SETTING_VALUE")
    setting.value = value
    setting.updated_by = actor
    setting.save()
    # The legacy label list is the explicit allow-list for seller entities.
    # Keep profile-only labels supported when operators add them through the
    # structured profile setting, but do not let a label that was deliberately
    # removed from the list become selectable again merely because an old
    # profile row is still present.  Contracts already saved a profile
    # snapshot, so pruning this editable configuration cannot rewrite history.
    if key == "contract_signing_units":
        profiles = BusinessSetting.objects.select_for_update().filter(
            key="contract_signing_unit_profiles"
        ).first()
        if profiles and isinstance(profiles.value, dict):
            allowed = {str(label).strip() for label in value if str(label).strip()}
            retained = {
                label: profile
                for label, profile in profiles.value.items()
                if str(label).strip() in allowed
            }
            if retained != profiles.value:
                profiles.value = retained
                profiles.updated_by = actor
                profiles.save(update_fields=["value", "updated_by", "updated_at"])
    return setting
