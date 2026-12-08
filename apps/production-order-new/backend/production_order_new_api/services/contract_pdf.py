from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from html import escape
from io import BytesIO
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .money import format_chinese_amount, manual_contract_amount
from .settings import (
    CONTRACT_TEMPLATE_SECTION_KEYS,
    CONTRACT_TEMPLATE_SECTION_TITLES,
    DEFAULT_CONTRACT_SECTION_TEMPLATES,
    contract_template_snapshot,
    normalize_contract_template_snapshot,
)


PDF_FONT_NAME = "STSong-Light"
pdfmetrics.registerFont(UnicodeCIDFont(PDF_FONT_NAME))

# These widths match the CRM contract template's 182 mm content area.
PRODUCT_COL_WIDTHS = [
    25.5 * mm, 25 * mm, 11 * mm, 10.5 * mm, 18.5 * mm,
    16 * mm, 20 * mm, 17 * mm, 38.5 * mm,
]


def _text(value) -> str:
    return str(value or "").strip()


def _paragraph_text(value) -> str:
    return escape(_text(value)).replace("\n", "<br/>")


def _resolve_contract_tokens(value, fields: dict) -> str:
    text = _text(value)
    for key, replacement in fields.items():
        replacement_text = _text(replacement)
        text = text.replace(f"〔{key}〕", replacement_text)
        text = text.replace(f"{{{{{key}}}}}", replacement_text)
    return text


def _decimal(value) -> Decimal:
    try:
        number = Decimal(str(value or 0).replace(",", "").strip())
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")
    return number if number.is_finite() else Decimal("0")


def _money(value) -> str:
    number = _decimal(value).quantize(Decimal("0.01"))
    if number == number.to_integral_value():
        return str(int(number))
    return f"{number:.2f}"


def _date(value) -> str:
    raw = _text(value)
    try:
        parsed = datetime.strptime(raw, "%Y-%m-%d")
    except ValueError:
        return raw.replace("-", "/")
    return f"{parsed.year}/{parsed.month}/{parsed.day}"


def _party_name(payload: dict, details: dict) -> str:
    return (
        _text(details.get("buyerName"))
        or _text(payload.get("dealerCustomerName"))
        or _text(payload.get("customerName"))
        or "甲方"
    )


def _fee_terms(rows) -> str:
    party_names = {"客户承担": "甲方", "我方承担": "乙方"}
    parts = []
    for row in rows if isinstance(rows, list) else []:
        name = _text(row.get("name"))
        payer = party_names.get(_text(row.get("payer")))
        if name and payer:
            parts.append(f"{name}由{payer}承担")
    return "；".join(parts) + "。" if parts else "运输、卸货、搬楼、安装及调试费用按双方约定执行。"


def _bank_account(value) -> str:
    raw = _text(value)
    if not raw:
        return ""
    compact = re.sub(r"\s+", "", raw)
    if compact.isdigit():
        return " ".join(compact[index:index + 4] for index in range(0, len(compact), 4))
    return re.sub(r"\s+", " ", raw)


def _warranty_details(details: dict) -> tuple[str, str]:
    """Resolve the warranty switch while retaining compatibility with legacy rows."""
    has_explicit_status = "warrantyStatus" in details
    status = _text(details.get("warrantyStatus")) if has_explicit_status else ""
    raw_years = details.get("warrantyYears")
    try:
        if isinstance(raw_years, bool) or _text(raw_years) == "":
            raise InvalidOperation
        years = Decimal(_text(raw_years))
        if not years.is_finite() or years != years.to_integral_value() or not 1 <= years <= 100:
            raise InvalidOperation
        normalized_years = str(int(years))
    except (InvalidOperation, TypeError, ValueError):
        normalized_years = ""

    if has_explicit_status:
        if status == "无":
            return "无", ""
        if status == "有":
            return "有", normalized_years
        return "无", ""
    if normalized_years:
        return "有", normalized_years
    return "无", ""


def build_contract_pdf(payload: dict, seller: dict) -> bytes:
    """Render the same standard sales-contract document used by CRM."""
    details = payload.get("contractDetails") if isinstance(payload.get("contractDetails"), dict) else {}
    payment = details.get("payment") if isinstance(details.get("payment"), dict) else {}
    delivery = details.get("delivery") if isinstance(details.get("delivery"), dict) else {}
    section_overrides = details.get("sectionOverrides") if isinstance(details.get("sectionOverrides"), dict) else {}
    template_snapshot_value = normalize_contract_template_snapshot(details.get("templateSnapshot"))
    snapshot_sections = template_snapshot_value.get("sectionTemplates", {})
    needs_current_templates = any(
        key not in section_overrides and key not in snapshot_sections
        for key in CONTRACT_TEMPLATE_SECTION_KEYS
    )
    current_sections = (
        contract_template_snapshot().get("sectionTemplates", {})
        if needs_current_templates
        else {}
    )
    products = details.get("productLines") if isinstance(details.get("productLines"), list) else []

    buyer_business = details.get("buyerBusinessInfo") if isinstance(details.get("buyerBusinessInfo"), dict) else {}
    seller_business = details.get("sellerBusinessInfo") if isinstance(details.get("sellerBusinessInfo"), dict) else {}
    seller_profile = {**seller, **{key: value for key, value in seller_business.items() if _text(value)}}
    seller_name = _text(seller.get("companyName")) or _text(payload.get("signingCompany")) or "乙方"
    buyer_name = _party_name(payload, details)
    signing_date = _date(payload.get("contractSigningDate"))
    contract_no = _text(details.get("contractNo"))
    warranty_status, warranty_years = _warranty_details(details)
    product_total = sum(
        (
            (
                _decimal(row.get("quantity"))
                * _decimal(row.get("salePrice", row.get("unitPrice", row.get("price"))))
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            for row in products
        ),
        Decimal("0"),
    )
    override = manual_contract_amount(details)
    contract_amount = product_total if override is None else override
    amount_uppercase = format_chinese_amount(contract_amount)
    advance_percent = _decimal(payment.get("advancePercent"))
    advance_amount = (contract_amount * advance_percent / Decimal("100")).quantize(Decimal("0.01"))
    balance_amount = contract_amount - advance_amount
    balance_percent = Decimal("100") - advance_percent
    delivery_days = delivery.get("standardLeadDays", "")
    delivery_date = _date(delivery.get("date"))
    delivery_time_text = _text(delivery.get("leadTimeText"))
    delivery_address = _text(delivery.get("address")) or "待定"
    package_requirement = _text(delivery.get("packageRequirement")) or "按双方约定执行"
    transport_requirement = _text(delivery.get("transportRequirement")) or "按双方约定执行"
    if _text(payment.get("mode")) == "manual":
        payment_term = _text(payment.get("manualTerm")) or "付款期限和方式由双方另行书面约定。"
    else:
        payment_term = (
            "根据双方约定，合同签订后3个工作日内，甲方支付合同总额的"
            f"{_money(advance_percent)}%货款，即{_money(advance_amount)}元，"
            f"剩余{_money(balance_percent)}%的货款{_money(balance_amount)}元在发货前一次性付清。"
        )
    delivery_terms = []
    if delivery_date:
        delivery_terms.append(f"交货日期：{delivery_date}")
    if delivery_days != "":
        delivery_terms.append(f"标准货期：{delivery_days}天")
    if delivery_time_text:
        delivery_terms.append(
            f"交货时间说明：{delivery_time_text.rstrip('。')}"
            if delivery_terms else delivery_time_text.rstrip("。")
        )
    delivery_summary = "；".join(delivery_terms) if delivery_terms else "待定"
    field_values = {
        "projectName": _text(payload.get("name")),
        "customerName": _text(payload.get("customerName")),
        "buyerName": buyer_name,
        "sellerName": seller_name,
        "contractAmount": _money(contract_amount),
        "contractAmountUppercase": amount_uppercase,
        "contractNo": contract_no,
        "signingDate": signing_date,
        "warrantyYears": (
            f"{warranty_years}年"
            if warranty_status == "有" and warranty_years
            else "无质保" if warranty_status == "无" else ""
        ),
        "warrantyClause": (
            f"质保{warranty_years}年。"
            if warranty_status == "有" and warranty_years
            else ""
        ),
        "advancePercent": f"{_money(advance_percent)}%",
        "advanceAmount": f"{_money(advance_amount)}元",
        "balancePercent": f"{_money(balance_percent)}%",
        "balanceAmount": f"{_money(balance_amount)}元",
        "sellerBankName": _text(seller_profile.get("bankName")),
        "sellerBankAccount": _bank_account(seller_profile.get("bankAccount")),
        "paymentTerm": payment_term,
        "deliveryDays": (delivery_time_text if delivery_days == "" and delivery_time_text else f"预付款到账后{delivery_days or '待定'}天左右"),
        "deliveryDate": delivery_date,
        "deliveryTimeText": delivery_time_text,
        "deliveryAddress": delivery_address,
        "packageRequirement": package_requirement,
        "transportRequirement": transport_requirement,
        "deliverySummary": delivery_summary,
        "feeTerms": _fee_terms(payload.get("auxiliaryExpenses")).rstrip("。"),
    }

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=13 * mm,
        bottomMargin=13 * mm,
        title=f"{buyer_name}-{contract_no or '销售合同'}",
        author=seller_name,
        subject="销售合同预览",
    )

    base_styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "ContractBody",
        parent=base_styles["BodyText"],
        fontName=PDF_FONT_NAME,
        fontSize=9,
        leading=14,
        textColor=colors.HexColor("#222222"),
        alignment=TA_LEFT,
        wordWrap="CJK",
        spaceAfter=2.5 * mm,
    )
    compact = ParagraphStyle(
        "ContractCompact",
        parent=body,
        fontSize=8.2,
        leading=11,
        spaceAfter=0,
    )
    centered = ParagraphStyle("ContractCentered", parent=compact, alignment=TA_CENTER)
    company_title = ParagraphStyle(
        "ContractCompanyTitle",
        parent=body,
        fontSize=16,
        leading=20,
        alignment=TA_CENTER,
        spaceAfter=0,
    )
    contract_title = ParagraphStyle(
        "ContractTitle",
        parent=body,
        fontSize=15,
        leading=19,
        alignment=TA_CENTER,
        spaceAfter=4 * mm,
    )
    section = ParagraphStyle(
        "ContractSection",
        parent=body,
        fontSize=9.5,
        leading=14,
        spaceBefore=1.5 * mm,
        spaceAfter=1.8 * mm,
    )

    def p(value, style=body):
        return Paragraph(_paragraph_text(value) or " ", style)

    def section_title(value):
        return Paragraph(_paragraph_text(value), section)

    def custom_body(value):
        return [p(line) for line in _text(value).split("\n") if _text(line)] or [p("")]

    def selected_section_template(key):
        if key in section_overrides:
            return section_overrides.get(key)
        return (
            snapshot_sections.get(key)
            or current_sections.get(key)
            or DEFAULT_CONTRACT_SECTION_TEMPLATES[key]
        )

    story = [
        Paragraph(_paragraph_text(seller_name), company_title),
        Paragraph("销售合同", contract_title),
    ]

    party_table = Table(
        [
            [p("甲方（买方）：", compact), p(buyer_name, compact), p("日期：", compact), p(signing_date, compact)],
            [p("乙方（卖方）：", compact), p(seller_name, compact), p("合同编号：", compact), p(contract_no, compact)],
        ],
        colWidths=[30 * mm, 77 * mm, 24 * mm, 51 * mm],
    )
    party_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([
        party_table,
        Spacer(1, 3 * mm),
        p("供需双方本着平等互利、诚实信用的原则，经友好协商，就下述产品买卖事宜达成一致，订立本合同。"),
        section_title("第一条  产品内容及金额："),
    ])

    headers = [
        "产品名称", "规格型号", "单位", "数量", "含税单价<br/>（元）", "税率<br/>（%）",
        "金额<br/>（元）", "品牌<br/>型号", "备注<br/>（定制要求等）",
    ]
    product_rows = [[Paragraph(item, centered) for item in headers]]
    for row in products:
        quantity = _decimal(row.get("quantity"))
        unit_price = _decimal(row.get("salePrice", row.get("unitPrice", row.get("price"))))
        product_rows.append([
            p(row.get("productName") or "-", centered),
            p(row.get("specModel") or "-", centered),
            p(row.get("unit") or "-", centered),
            p(_money(quantity), centered),
            p(_money(unit_price), centered),
            p(_money(row.get("taxRate")), centered),
            p(_money(unit_price * quantity), centered),
            p(row.get("brandModel") or "-", centered),
            p(row.get("remark") or "-", centered),
        ])
    if not products:
        product_rows.append([p("暂无产品明细", centered), "", "", "", "", "", "", "", ""])

    product_table = Table(
        product_rows,
        colWidths=PRODUCT_COL_WIDTHS,
        repeatRows=1,
        hAlign="LEFT",
    )
    product_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.7, colors.HexColor("#333333")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F7F7F7")),
        ("SPAN", (0, 1), (-1, 1)) if not products else ("LINEBELOW", (0, 0), (-1, 0), 0.7, colors.HexColor("#333333")),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
        ("TOPPADDING", (0, 0), (-1, 0), 5),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
        ("TOPPADDING", (0, 1), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 7),
    ]))
    total_table = Table(
        [[
            p("合同金额\n（大写）：", centered),
            p(amount_uppercase, centered), "", "", "",
            p("合同金额\n（￥）：", centered),
            p(_money(contract_amount), compact), "", "",
        ]],
        colWidths=PRODUCT_COL_WIDTHS,
        hAlign="LEFT",
    )
    total_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.7, colors.HexColor("#333333")),
        ("SPAN", (1, 0), (4, 0)),
        ("SPAN", (6, 0), (8, 0)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([product_table, total_table, Spacer(1, 1.5 * mm)])

    for section_key in CONTRACT_TEMPLATE_SECTION_KEYS:
        story.extend([
            section_title(CONTRACT_TEMPLATE_SECTION_TITLES[section_key]),
            *custom_body(_resolve_contract_tokens(
                selected_section_template(section_key),
                field_values,
            )),
        ])

    story.extend([Spacer(1, 4 * mm)])

    buyer_signature = (
        f"甲方（盖章）：{buyer_name}\n\n"
        "代表人（签字）：\n\n"
        f"开户银行：{_text(buyer_business.get('bankName'))}\n\n"
        f"税号：{_text(buyer_business.get('taxNumber'))}\n\n"
        f"账号：{_bank_account(buyer_business.get('bankAccount'))}\n\n"
        f"签约时间：{signing_date}"
    )
    seller_signature = (
        f"乙方（盖章）：{seller_name}\n\n"
        "代表人（签字）：\n\n"
        f"开户银行：{_text(seller_profile.get('bankName'))}\n\n"
        f"税号：{_text(seller_profile.get('taxNumber'))}\n\n"
        f"账号：{_bank_account(seller_profile.get('bankAccount'))}\n\n"
        f"签约时间：{signing_date}"
    )
    signature_table = Table(
        [[p(buyer_signature, compact), p(seller_signature, compact)]],
        colWidths=[91.25 * mm, 91.25 * mm],
        hAlign="LEFT",
    )
    signature_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(KeepTogether(signature_table))

    document.build(story)
    return buffer.getvalue()
