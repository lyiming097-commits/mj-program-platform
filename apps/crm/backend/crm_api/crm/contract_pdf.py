from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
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


PDF_FONT_NAME = "STSong-Light"
pdfmetrics.registerFont(UnicodeCIDFont(PDF_FONT_NAME))

# Keep the product detail table and its total row on the exact same grid.  The
# content width of the A4 document is 182mm (210 - 14 - 14), so every table
# that belongs to this section must use this single source of truth.
PRODUCT_COL_WIDTHS = [
    25.5 * mm, 25 * mm, 11 * mm, 10.5 * mm, 18.5 * mm,
    16 * mm, 20 * mm, 17 * mm, 38.5 * mm,
]


def _text(value) -> str:
    return str(value or "").strip()


def _paragraph_text(value) -> str:
    return escape(_text(value)).replace("\n", "<br/>")


def _resolve_contract_tokens(value, fields: dict) -> str:
    """Replace editable contract-body field tokens with the current values."""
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
    """Normalize numeric bank accounts into readable four-digit groups."""
    raw = _text(value)
    if not raw:
        return "待填写"
    compact = re.sub(r"\s+", "", raw)
    if compact.isdigit():
        return " ".join(compact[index:index + 4] for index in range(0, len(compact), 4))
    return re.sub(r"\s+", " ", raw)


DEFAULT_CUSTODY_CLAUSE = (
    "乙方货物到达甲方交货地点。如果甲乙双方对货物交接有异议，甲方有权拒绝接收，"
    "乙方货物的保管义务由乙方承担。如甲方同意接收，则默认货物下车即视同交接给甲方，"
    "甲方应当履行对货物的妥善保管义务。若因甲方未尽妥善保管义务，导致货物出现雨淋、"
    "人为损坏、丢失等情况，乙方不承担任何责任。\n"
    "甲方在收货后需及时对货物进行清点，并在货物明细签收单上签字。\n"
    "甲方需在货物交接时，按照发货清单上的包装数量进行清点，并在货物包装清单上签字"
    "（建议甲方对货物包装进行拍照留存）。在三个工作日内及时清点货物明细清单，并向乙方"
    "出具货物明细签收单。一周内未出具货物明细签收单且未提出书面异议，视为默认签收无异议。"
)
DEFAULT_OWNERSHIP_CLAUSE = (
    "乙方确认收到甲方的全额货款后，双方认同货物的物权完成交接（即货物的所有权由乙方交接给甲方，"
    "甲方同时拥有货物的保管权和物权）。\n"
    "如果乙方只收到甲方的部分货款，在能有效区分的前提下，甲方拥有实际支付部分货款的物权。"
    "如果无法有效区分，在甲方支付全部货款前，乙方拥有全部货物的物权。双方沟通无效的情况下，"
    "乙方有权收回甲方的货物保管权，取回全部货物。\n"
    "若因甲方未及时付款等原因导致乙方物权不能按时交接，乙方视情况对物权进行处置，包括但不限于"
    "收回物权、限制产品试用等，由此造成的损失由甲方承担。"
)
DEFAULT_BREACH_CLAUSE = (
    "甲乙双方在合同签订后，不得无故解除，违约解除合同的，须向对方支付合同金额的违约金。\n"
    "乙方逾期交付产品的，每逾期一日，乙方应按逾期交付产品总金额千分之一向甲方支付违约金。\n"
    "甲方逾期支付货款的，每逾期一日，甲方应按逾期支付货款总金额千分之一向乙方支付违约金。"
    "逾期超过【30】个工作日，乙方有权解除合同，并要求甲方支付合同总价款【20%】的违约金，"
    "且乙方有权到项目现场取回未付款项所对应的货物，甲方应予以配合。"
)
DEFAULT_DISPUTE_CLAUSE = "因本合同引起的或与本合同有关的任何争议，双方应友好协商解决；协商不成的，任何一方均有权向供方所在地有管辖权的人民法院提起诉讼。"
DEFAULT_OTHER_CLAUSE = (
    "本合同自双方盖章之日起生效。\n"
    "本合同壹式贰份，供需双方各执壹份，自双方签字盖章后回传日生效，传真、复印件具有同等效力。\n"
    "本合同履行过程中，如需变更，须经双方协商一致并签订书面补充协议。\n"
    "后附参数。"
)

LEGACY_CUSTODY_CLAUSES = {
    "货物到达甲方交货地点后，甲方应及时清点并在货物明细签收单或包装清单上签字；一周内未提出书面异议视为默认签收无异议。",
}
LEGACY_OWNERSHIP_CLAUSES = {
    "乙方确认收到甲方的全额货款后，双方认同货物的所有权完成交接；如仅收到部分货款，甲方仅拥有实际支付部分货款对应的物权。",
    "乙方确认收到甲方的全额货款后，货物所有权由乙方转移给甲方；如仅收到部分货款，甲方仅拥有实际支付部分货款对应的物权。",
}
LEGACY_BREACH_CLAUSES = {
    "任何一方违约，应承担继续履行、采取补救措施或赔偿损失等违约责任。",
}
LEGACY_DISPUTE_CLAUSES = {
    "因本合同引起的或与本合同有关的争议，双方应友好协商解决；协商不成的，向乙方所在地有管辖权的人民法院提起诉讼。",
    "因本合同发生争议，双方应友好协商；协商不成的，提交我方所在地人民法院处理。",
}
LEGACY_OTHER_CLAUSES = {
    "本合同自双方盖章之日起生效；本合同壹式贰份，供需双方各执壹份；履行过程中如需变更，须经双方协商一致并签订书面补充协议。",
}


def build_contract_pdf(payload: dict, seller: dict) -> bytes:
    details = payload.get("contractDetails") if isinstance(payload.get("contractDetails"), dict) else {}
    payment = details.get("payment") if isinstance(details.get("payment"), dict) else {}
    delivery = details.get("delivery") if isinstance(details.get("delivery"), dict) else {}
    contract_type = _text(payload.get("contractType"))
    use_modified_standard_template = (
        contract_type in {"标准合同（改）", "标准微调合同"}
        or contract_type == "标准合同" and _text(details.get("templateMode")) == "modified"
    )
    clauses = details.get("clauses") if use_modified_standard_template and isinstance(details.get("clauses"), dict) else {}
    section_overrides = details.get("sectionOverrides") if use_modified_standard_template and isinstance(details.get("sectionOverrides"), dict) else {}
    products = details.get("productLines") if isinstance(details.get("productLines"), list) else []

    buyer_business = details.get("buyerBusinessInfo") if isinstance(details.get("buyerBusinessInfo"), dict) else {}
    seller_business = details.get("sellerBusinessInfo") if isinstance(details.get("sellerBusinessInfo"), dict) else {}
    seller_profile = {**seller, **{key: value for key, value in seller_business.items() if _text(value)}}
    seller_name = _text(seller.get("companyName")) or _text(payload.get("signingCompany")) or "乙方"
    buyer_name = _party_name(payload, details)
    signing_date = _date(payload.get("contractSigningDate"))
    contract_no = _text(details.get("contractNo"))
    warranty_years = details.get("warrantyYears", "")
    warranty_status = _text(details.get("warrantyStatus"))
    if not warranty_status and warranty_years != "":
        warranty_status = "有"
    contract_amount = _decimal(payload.get("ourAmount"))
    amount_uppercase = _text(details.get("amountUppercase")) or "大写金额待填写"
    advance_percent = _decimal(payment.get("advancePercent"))
    advance_amount = (contract_amount * advance_percent / Decimal("100")).quantize(Decimal("0.01"))
    balance_amount = contract_amount - advance_amount
    balance_percent = Decimal("100") - advance_percent
    delivery_days = delivery.get("standardLeadDays", "")
    delivery_address = _text(delivery.get("address")) or "待定"
    field_values = {
        "projectName": _text(payload.get("name")),
        "customerName": _text(payload.get("customerName")),
        "buyerName": buyer_name,
        "sellerName": seller_name,
        "contractAmount": _money(contract_amount),
        "contractAmountUppercase": amount_uppercase,
        "contractNo": contract_no or "待填写",
        "signingDate": signing_date or "待填写",
        "warrantyYears": f"{warranty_years}年" if warranty_years != "" else "待填写",
        "advancePercent": f"{_money(advance_percent)}%",
        "advanceAmount": f"{_money(advance_amount)}元",
        "balancePercent": f"{_money(balance_percent)}%",
        "balanceAmount": f"{_money(balance_amount)}元",
        "sellerBankName": _text(seller_profile.get("bankName")) or "待填写",
        "sellerBankAccount": _bank_account(seller_profile.get("bankAccount")),
        "deliveryDays": f"预付款到账后{delivery_days or '待定'}天左右",
        "deliveryAddress": delivery_address,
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

    def p_markup(value, style=body):
        return Paragraph((value or " ").replace("\n", "<br/>"), style)

    def section_title(value):
        return Paragraph(_paragraph_text(value), section)

    def custom_body(value):
        return [p(line) for line in _text(value).split("\n") if _text(line)] or [p("")]

    story = [
        Paragraph(_paragraph_text(seller_name), company_title),
        Paragraph("销售合同", contract_title),
    ]

    party_table = Table(
        [
            [p("甲方（买方）：", compact), p(buyer_name, compact), p("日期：", compact), p(signing_date or "待填写", compact)],
            [p("乙方（卖方）：", compact), p(seller_name, compact), p("合同编号：", compact), p(contract_no or "待填写", compact)],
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
        unit_price = _decimal(row.get("salePrice"))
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
            p("总金额\n（大写）：", centered),
            p(amount_uppercase, centered), "", "", "",
            p("总金额\n（￥）：", centered),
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

    quality = _text(clauses.get("quality")) or "乙方提供的产品应符合本合同附件《产品清单》中约定的规格、型号、技术参数及配置要求。"
    if warranty_status == "有" and warranty_years != "":
        quality = f"{quality} 质保{warranty_years}年。"
    section2_override = section_overrides.get("section2") if "section2" in section_overrides else None
    if section2_override is not None:
        story.extend([
            section_title("第二条  质量与技术标准"),
            *custom_body(_resolve_contract_tokens(section2_override, field_values)),
        ])
    else:
        story.extend([section_title("第二条  质量与技术标准"), p(quality)])

    if _text(payment.get("mode")) == "manual":
        payment_term = _text(payment.get("manualTerm")) or "付款期限和方式由双方另行书面约定。"
    else:
        payment_term = (
            "根据双方约定，合同签订后3个工作日内，甲方支付合同总额的"
            f"{_money(advance_percent)}%货款即<b><u>&nbsp;&nbsp;{_money(advance_amount)}元&nbsp;&nbsp;</u></b>，"
            f"剩余{_money(balance_percent)}%的货款<b><u>&nbsp;&nbsp;{_money(balance_amount)}元&nbsp;&nbsp;</u></b>"
            "在发货前一次性付清。"
        )
    invoice_term = _text(clauses.get("invoice")) or "乙方发货后三个工作日内开具增值税专用发票，并交付给甲方。"
    section3_override = section_overrides.get("section3") if "section3" in section_overrides else None
    if section3_override is not None:
        story.extend([
            section_title("第三条  付款及结算期限、方式"),
            *custom_body(_resolve_contract_tokens(section3_override, field_values)),
        ])
    else:
        story.extend([
            section_title("第三条  付款及结算期限、方式"),
            p_markup(f"3.1 付款方式：{payment_term}" if _text(payment.get("mode")) != "manual" else f"3.1 付款方式：{escape(payment_term)}"),
            p(
                "乙方收款账户信息如下：\n"
                f"账户名：{seller_name}\n"
                f"开户行：{_text(seller.get('bankName')) or '待填写'}\n"
                f"账 号：{_bank_account(seller.get('bankAccount'))}"
            ),
            p(f"3.2 {invoice_term}"),
        ])

    custody = _text(clauses.get("custodySignoff"))
    custody_is_standard = not custody or custody in LEGACY_CUSTODY_CLAUSES or custody == DEFAULT_CUSTODY_CLAUSE
    if custody_is_standard:
        custody = DEFAULT_CUSTODY_CLAUSE
    ownership = _text(clauses.get("ownershipTransfer"))
    ownership_is_standard = not ownership or ownership in LEGACY_OWNERSHIP_CLAUSES or ownership == DEFAULT_OWNERSHIP_CLAUSE
    if ownership_is_standard:
        ownership = DEFAULT_OWNERSHIP_CLAUSE
    section4_override = section_overrides.get("section4") if "section4" in section_overrides else None
    if section4_override is not None:
        story.extend([
            section_title("第四条  交货时间、地点、验收及物权交付"),
            *custom_body(_resolve_contract_tokens(section4_override, field_values)),
        ])
    else:
        story.extend([
            section_title("第四条  交货时间、地点、验收及物权交付"),
            p(f"4.1 交货时间：预付款到账后{delivery_days or '待定'}天左右。"),
            p(f"4.2 交货地点：{delivery_address}"),
            p("（具体地址，避免有分校或因地址不明确发错货的情况）。若甲方因其他特殊情况变更交货地点，必须在乙方发货前及时告知乙方，甲方承担实际运费差价。"),
            p(f"4.3 费用承担：{_fee_terms(payload.get('auxiliaryExpenses'))}"),
        ])
        story.append(p("4.4 货物保管权交接及货物的签收："))
        if custody_is_standard:
            custody_parts = custody.split("\n")
            story.extend([
                p(f"4.4.1 货物的保管权交接：{custody_parts[0]}"),
                p("4.4.2 货物的签收："),
                p(f"4.4.2.1 货物清单比较容易的情况：{custody_parts[1]}"),
                p(f"4.4.2.2 货物数量较多，现场清点有困难的情况：{custody_parts[2]}"),
            ])
        else:
            story.append(p(f"4.4.1 货物的保管权交接及签收：{custody}"))
        story.append(p("4.5 货物物权交接约定："))
        if ownership_is_standard:
            ownership_parts = ownership.split("\n")
            story.extend([
                p(f"4.5.1 {ownership_parts[0]}"),
                p(f"4.5.2 {ownership_parts[1]}"),
                p(f"4.5.3 {ownership_parts[2]}"),
            ])
        else:
            story.append(p(f"4.5.1 {ownership}"))

    breach = _text(clauses.get("breach"))
    breach_is_standard = not breach or breach in LEGACY_BREACH_CLAUSES or breach == DEFAULT_BREACH_CLAUSE
    if breach_is_standard:
        breach = DEFAULT_BREACH_CLAUSE
    dispute = _text(clauses.get("dispute"))
    if not dispute or dispute in LEGACY_DISPUTE_CLAUSES or dispute == DEFAULT_DISPUTE_CLAUSE:
        dispute = DEFAULT_DISPUTE_CLAUSE
    other = _text(clauses.get("other"))
    other_is_standard = not other or other in LEGACY_OTHER_CLAUSES or other == DEFAULT_OTHER_CLAUSE
    if other_is_standard:
        other = DEFAULT_OTHER_CLAUSE

    section5_override = section_overrides.get("section5") if "section5" in section_overrides else None
    if section5_override is not None:
        story.extend([
            section_title("第五条  违约责任"),
            *custom_body(_resolve_contract_tokens(section5_override, field_values)),
        ])
    else:
        story.append(section_title("第五条  违约责任"))
        if breach_is_standard:
            breach_parts = breach.split("\n")
            story.extend([
                p(f"5.1 {breach_parts[0]}"),
                p(f"5.2 {breach_parts[1]}"),
                p(f"5.3 {breach_parts[2]}"),
            ])
        else:
            story.append(p(f"5.1 {breach}"))

    section6_override = section_overrides.get("section6") if "section6" in section_overrides else None
    if section6_override is not None:
        story.extend([
            section_title("第六条  争议解决"),
            *custom_body(_resolve_contract_tokens(section6_override, field_values)),
        ])
    else:
        story.extend([
            section_title("第六条  争议解决"),
            p(dispute),
        ])

    section7_override = section_overrides.get("section7") if "section7" in section_overrides else None
    if section7_override is not None:
        story.extend([
            section_title("第七条  其他约定"),
            *custom_body(_resolve_contract_tokens(section7_override, field_values)),
        ])
    else:
        story.append(section_title("第七条  其他约定"))
        if other_is_standard:
            for index, clause in enumerate(other.split("\n"), start=1):
                story.append(p(f"7.{index} {clause}"))
        else:
            story.append(p(f"7.1 {other}"))
    story.extend([Spacer(1, 4 * mm)])

    buyer_signature = (
        f"甲方（盖章）：{buyer_name}\n\n"
        "代表人（签字）：\n\n"
        f"开户银行：{_text(buyer_business.get('bankName')) or '待填写'}\n\n"
        f"税号：{_text(buyer_business.get('taxNumber')) or '待填写'}\n\n"
        f"账号：{_bank_account(buyer_business.get('bankAccount'))}\n\n"
        f"签约时间：{signing_date}"
    )
    seller_signature = (
        f"乙方（盖章）：{seller_name}\n\n"
        "代表人（签字）：\n\n"
        f"开户银行：{_text(seller_profile.get('bankName')) or '待填写'}\n\n"
        f"税号：{_text(seller_profile.get('taxNumber')) or '待填写'}\n\n"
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
