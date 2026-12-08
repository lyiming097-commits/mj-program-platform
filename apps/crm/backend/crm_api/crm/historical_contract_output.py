"""The customer-facing sections available in CRM workbench contract exports."""

from decimal import Decimal
from io import BytesIO
import logging
import re
from xml.etree import ElementTree as xml
from zipfile import ZIP_DEFLATED, ZipFile

from django.http import FileResponse, JsonResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .contract_pdf import PDF_FONT_NAME, _money, _paragraph_text


logger = logging.getLogger(__name__)
SECTIONS = {
    "products": "产品清单",
    "fees": "辅助费用承担",
    "payment": "付款方式",
    "delivery": "交货与收货",
    "clauses": "合同条款",
}
PRODUCT_COLUMNS = ["产品名称", "规格型号", "品牌", "单位", "含税单价", "数量", "税率（%）", "含税小计"]
DELIVERY_LABELS = {
    "date": "交付日期", "standardLeadDays": "标准货期（天）", "leadTimeText": "货期说明",
    "packageRequirement": "包装要求", "transportRequirement": "运输要求",
    "address": "交货地点", "consignee": "收货人", "phone": "联系电话",
}
CLAUSE_LABELS = {
    "quality": "质量与技术标准", "invoice": "发票开具", "custodySignoff": "保管权交接与签收",
    "ownershipTransfer": "货物物权交接", "breach": "违约责任", "forceMajeure": "不可抗力声明",
    "dispute": "纠纷解决方式", "other": "其他约定",
}
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
}


def _pairs(labels, values):
    return [f"{label}：{values[key]}" for key, label in labels.items() if values.get(key) not in ("", None)]


def _product_row(line):
    if line["salePrice"] == "" or line["quantity"] == "":
        subtotal = "—"
    else:
        subtotal = _money(Decimal(str(line["salePrice"])) * Decimal(str(line["quantity"])))
    return [
        str(line[key]) if line[key] != "" else "—"
        for key in ("productName", "specModel", "brandModel", "unit", "salePrice", "quantity", "taxRate")
    ] + [subtotal]


def output_options(data):
    file_format = data.get("format", "preview")
    if file_format not in ("preview", *CONTENT_TYPES):
        raise ValueError("合同导出格式不正确")
    sections = data.get("sections", list(SECTIONS))
    if not isinstance(sections, list) or any(not isinstance(key, str) or key not in SECTIONS for key in sections):
        raise ValueError("合同对外输出范围不正确")
    return file_format, sections


def contract_document(fields, sections):
    details = fields["contractDetails"]
    payment = details["payment"]
    products = [_product_row(line) for line in details["productLines"]]
    total = "—" if any(row[-1] == "—" for row in products) else _money(sum(
        (Decimal(str(line["salePrice"])) * Decimal(str(line["quantity"])) for line in details["productLines"]), Decimal(0),
    ))
    values = {
        "products": {
            "columns": PRODUCT_COLUMNS,
            "rows": products,
            "lines": [f"合同产品合计：{total} 元"] if products else [],
        },
        "fees": {"lines": [
            f"{row['name']}：{row['payer']}" for row in fields["auxiliaryExpenses"] if row["payer"]
        ]},
        "payment": {"lines": (
            [payment["manualTerm"]] if payment["manualTerm"] else []
        ) if payment["mode"] == "manual" else (
            [f"预付款 {payment['advancePercent']}%，余款于发货前付清。"] if payment["advancePercent"] not in ("", None) else []
        )},
        "delivery": {"lines": _pairs(DELIVERY_LABELS, details["delivery"])},
        "clauses": {"lines": _pairs(CLAUSE_LABELS, details["clauses"])},
    }
    return {
        "title": "销售合同（草稿）",
        "basics": _pairs({
            "contractNo": "合同编号", "contractSigningDate": "签订日期", "buyerName": "客户名称",
            "signingCompany": "签约单位", "name": "项目名称", "dealerCustomerName": "经销商",
        }, {**fields, "buyerName": details["buyerName"]}),
        "sections": [
            {"key": key, "title": title, **values[key]}
            for key, title in SECTIONS.items() if key in sections and (values[key]["lines"] or values[key].get("rows"))
        ],
    }


def _document_lines(document):
    yield document["title"]
    yield from document["basics"]
    for section in document["sections"]:
        yield ""
        yield section["title"]
        if section.get("rows"):
            yield "\t".join(section["columns"])
            yield from ("\t".join(row) for row in section["rows"])
        yield from section["lines"]


def _word_document(document):
    namespace = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    root = xml.Element("w:document", {"xmlns:w": namespace})
    body = xml.SubElement(root, "w:body")
    for line in _document_lines(document):
        for paragraph in line.split("\n"):
            run = xml.SubElement(xml.SubElement(body, "w:p"), "w:r")
            for index, value in enumerate(paragraph.split("\t")):
                if index:
                    xml.SubElement(run, "w:tab")
                xml.SubElement(run, "w:t", {"xml:space": "preserve"}).text = re.sub(
                    r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", value,
                )
    page_section = xml.SubElement(body, "w:sectPr")
    xml.SubElement(page_section, "w:pgSz", {"w:w": "11906", "w:h": "16838"})
    xml.SubElement(page_section, "w:pgMar", {"w:top": "1134", "w:right": "1134", "w:bottom": "1134", "w:left": "1134"})
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>"
        ))
        archive.writestr("_rels/.rels", (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            "</Relationships>"
        ))
        archive.writestr("word/document.xml", xml.tostring(root, encoding="utf-8", xml_declaration=True))
    return buffer.getvalue()


def _pdf_document(document):
    buffer = BytesIO()
    pdf = SimpleDocTemplate(
        buffer, pagesize=A4, title=document["title"],
        leftMargin=17 * mm, rightMargin=17 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
    )
    body = ParagraphStyle("HistoricalBody", fontName=PDF_FONT_NAME, fontSize=10, leading=16, wordWrap="CJK")
    title = ParagraphStyle("HistoricalTitle", parent=body, fontSize=18, leading=27, alignment=1, spaceAfter=7 * mm)
    heading = ParagraphStyle("HistoricalHeading", parent=body, fontSize=13, leading=19, spaceBefore=5 * mm, keepWithNext=True)
    cell = ParagraphStyle("HistoricalCell", parent=body, fontSize=8, leading=11)

    def paragraph(value, style=body):
        return Paragraph(_paragraph_text(value), style)

    story = [paragraph(document["title"], title), *(paragraph(line) for line in document["basics"])]
    for section in document["sections"]:
        story.append(paragraph(section["title"], heading))
        if section.get("rows"):
            table = Table(
                [[paragraph(value, cell) for value in row] for row in [section["columns"], *section["rows"]]],
                colWidths=[width * mm for width in (29, 30, 22, 12, 23, 12, 20, 26)],
                repeatRows=1, splitInRow=1,
            )
            table.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#64748b")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
            ]))
            story.extend([table, Spacer(1, 2 * mm)])
        story.extend(paragraph(line) for line in section["lines"])
    pdf.build(story)
    return buffer.getvalue()


def document_file(document, file_format):
    if file_format == "pdf":
        return _pdf_document(document)
    if file_format == "docx":
        return _word_document(document)
    return "\n".join(_document_lines(document)).encode("utf-8-sig")


def output_response(fields, file_format, sections):
    document = contract_document(fields, sections)
    if file_format == "preview":
        response = JsonResponse({"document": document})
    else:
        filename = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", fields["contractNo"] or fields["name"])[:100] or "销售合同"
        try:
            content = document_file(document, file_format)
        except Exception:
            logger.exception("CRM workbench contract export failed: format=%s", file_format)
            return JsonResponse({"error": "合同文件生成失败，请重试"}, status=500)
        response = FileResponse(
            BytesIO(content), as_attachment=True, filename=f"{filename}.{file_format}",
            content_type=CONTENT_TYPES[file_format],
        )
    response["Cache-Control"] = "private, no-store"
    return response
