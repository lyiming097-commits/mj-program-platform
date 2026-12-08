"""Export authorized CRM opportunities using their local display stage.

CRM retains a failed opportunity's last active stage. Its general export
filters the raw stage, whereas this directory first overlays local workflow
stages and then groups failures by status without modifying CRM stages.
Always read the current user's authorized list from CRM before filtering.
"""
from __future__ import annotations

import io
import json
import math
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from django.http import HttpResponse

from ..crm_client import CrmProjectClientError, proxy_crm_parity_request
from ..services.opportunity_bindings import annotate_contract_bindings, display_stage


HEADERS = ["序号", "商机名称", "合同编号", "终端用户", "阶段", "部门", "业务员", "主被动", "订单类型", "项目销售内容", "省份", "项目时间", "项目总金额", "我方金额", "成功率", "权重金额", "采购需求"]
SHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
INTEGRATION_TYPES = ("工程", "布线", "设备", "家具")


def _number(value):
    if value is None or value == "":
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _text(value):
    return str(value or "").strip()


def _departments(item):
    names = item.get("departmentNames") or [row.get("name") or row.get("deptName") or row.get("department") for row in (item.get("departments") or []) if isinstance(row, dict)]
    return list(dict.fromkeys(filter(None, names or [item.get("department") or item.get("dept")])))


def _stage(item):
    return display_stage(item)


def _integration(item):
    return ",".join(value for value in INTEGRATION_TYPES if value in (item.get("integrationWorkTypes") or [])) if item.get("orderType") == "项目销售" else ""


def _matches(item, params):
    selected_stages = set(filter(None, _text(params.get("stages") or params.get("stage")).split(",")))
    months = set(filter(None, _text(params.get("months")).split(",")))
    project_date = _text(item.get("projectTime") or item.get("expectedCloseDate"))
    if selected_stages and _stage(item) not in selected_stages:
        return False
    year = _text(params.get("year"))
    if year and (project_date[:4] != year or (months and project_date[5:7] not in months)):
        return False
    for key, field in (("province", "customerProvince"), ("owner", "owner"), ("orderType", "orderType"), ("projectSituations", "projectSituation")):
        if params.get(key) and params[key] != item.get(field):
            return False
    if params.get("department") and params["department"] not in _departments(item):
        return False
    if params.get("integrationWorkPreset") and params["integrationWorkPreset"] != _integration(item):
        return False
    if params.get("starred") == "1" and not item.get("starred"):
        return False
    for key, field in (("name", "name"), ("customerName", "customerName")):
        if _text(params.get(key)).lower() not in _text(item.get(field)).lower():
            return False
    term = _text(params.get("q")).lower()
    return not term or any(term in _text(item.get(field)).lower() for field in ("name", "customerName"))


def _rows(items):
    for index, item in enumerate(items, 1):
        amount, probability = _number(item.get("ourAmount")), _number(item.get("probability"))
        weighted = None if amount is None or probability is None else amount * probability / 100
        yield [index, item.get("name"), item.get("contractNo"), item.get("customerName"), _stage(item), "、".join(_departments(item)), item.get("owner"), item.get("projectSituation"), item.get("orderType"), _integration(item).replace(",", "+"), item.get("customerProvince"), item.get("projectTime"), _number(item.get("totalAmount")), amount, None if probability is None else probability / 100, weighted, item.get("purchaseNeed")]


def _xlsx(items):
    """A standard OOXML workbook; inline strings never become Excel formulas."""
    ET.register_namespace("", SHEET_NS)
    sheet = ET.Element(f"{{{SHEET_NS}}}worksheet")
    views = ET.SubElement(sheet, "sheetViews")
    view = ET.SubElement(views, "sheetView", workbookViewId="0")
    ET.SubElement(view, "pane", ySplit="1", topLeftCell="A2", activePane="bottomLeft", state="frozen")
    columns = ET.SubElement(sheet, "cols")
    for index in range(1, len(HEADERS) + 1):
        ET.SubElement(columns, "col", min=str(index), max=str(index), width="34" if index in (2, 4, 17) else "18", customWidth="1")
    data = ET.SubElement(sheet, "sheetData")
    for row_number, values in enumerate([HEADERS, *_rows(items)], 1):
        row = ET.SubElement(data, "row", r=str(row_number))
        for column, value in enumerate(values, 1):
            cell = ET.SubElement(row, "c", r=f"{chr(64 + column)}{row_number}")
            if row_number > 1 and isinstance(value, (int, float)):
                cell.set("s", "2" if column == 15 else "1" if column in (13, 14, 16) else "0")
                ET.SubElement(cell, "v").text = str(value)
            else:
                cell.set("t", "inlineStr")
                if row_number == 1:
                    cell.set("s", "3")
                text = str(value) if value is not None and value != "" else "—"
                # XML 1.0 forbids control characters in imported business text.
                text = "".join(char for char in text if char in "\t\n\r" or 0x20 <= ord(char) <= 0xD7FF or 0xE000 <= ord(char) <= 0xFFFD or 0x10000 <= ord(char) <= 0x10FFFF)
                ET.SubElement(ET.SubElement(cell, "is"), "t", {"xml:space": "preserve"}).text = text[:32767]
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
        archive.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{SHEET_NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="商机列表" sheetId="1" r:id="rId1"/></sheets></workbook>')
        archive.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        archive.writestr("xl/styles.xml", f'<styleSheet xmlns="{SHEET_NS}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="3" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="9" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
        archive.writestr("xl/worksheets/sheet1.xml", ET.tostring(sheet, encoding="utf-8", xml_declaration=True))
    return output.getvalue()


def export_opportunity_directory(params, token, request_id=""):
    upstream = proxy_crm_parity_request("opportunities", token, method="GET", query_string="view=list", request_id=request_id, timeout_seconds=60.0)
    status = int(upstream.get("statusCode") or 200)
    if status != 200:
        return HttpResponse(upstream.get("body") or b"", status=status, content_type=upstream.get("contentType") or "application/json")
    try:
        payload = json.loads(upstream.get("body") or b"{}")
        items = payload["items"]
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise ValueError("Invalid CRM list")
    except (ValueError, KeyError, TypeError) as exc:
        raise CrmProjectClientError("CRM 商机列表响应异常，无法导出", 502, "CRM_EXPORT_INVALID_RESPONSE") from exc
    annotate_contract_bindings(items)
    content = _xlsx([item for item in items if _matches(item, params)])
    response = HttpResponse(content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = 'attachment; filename="opportunities.xlsx"'
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
