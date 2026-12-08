"""Scheme-level manual fees, separate from classroom/product worksheet rows."""

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from .api_utils import ApiError


AUXILIARY_FEES_SHEET_NAME = "辅助费用"


def read_auxiliary_fee_sheet(workbook):
    from .views_sales import AUXILIARY_FEE_LABELS, _normalize_auxiliary_fees

    if AUXILIARY_FEES_SHEET_NAME not in workbook.sheetnames:
        return None
    sheet = workbook[AUXILIARY_FEES_SHEET_NAME]
    if [sheet.cell(2, column).value for column in (1, 2)] != ["费用名称", "金额（元）"]:
        raise ApiError("辅助费用工作表缺少“费用名称”或“金额（元）”表头", 422, "INVALID_EXCEL")
    keys = {label: key for key, label in AUXILIARY_FEE_LABELS.items()}
    items = []
    for row_number, (name, amount) in enumerate(sheet.iter_rows(min_row=3, max_col=2, values_only=True), 3):
        name = str(name or "").strip()
        if row_number == sheet.max_row and name in {"合计", "总计"}:
            break
        if not name and amount in (None, ""):
            continue
        items.append({"key": keys.get(name, "other"), "name": name, "amount": amount})
    return _normalize_auxiliary_fees({"mode": "manual", "items": items})


def write_auxiliary_fee_sheet(workbook, fees):
    """Return the editable sheet's total reference, or a literal zero."""
    if fees.get("mode") != "manual" or not fees.get("items"):
        return "0"
    sheet = workbook.create_sheet(AUXILIARY_FEES_SHEET_NAME)
    sheet.sheet_view.showGridLines = False
    sheet.merge_cells("A1:B1")
    title = sheet.cell(1, 1, AUXILIARY_FEES_SHEET_NAME)
    title.fill = PatternFill("solid", fgColor="4472C4")
    title.font = Font(name="Microsoft YaHei", size=15, bold=True, color="FFFFFF")
    title.alignment = Alignment(horizontal="center", vertical="center")
    sheet.append(["费用名称", "金额（元）"])
    for item in fees["items"]:
        sheet.append([item["name"], item.get("amount")])
        # Keep custom names as text, even if they begin with '='.
        sheet.cell(sheet.max_row, 1).data_type = "s"
    total_row = sheet.max_row + 1
    sheet.append(["合计", f"=SUM(B3:B{total_row - 1})"])
    side = Side(style="thin", color="D1D5DB")
    border = Border(left=side, right=side, top=side, bottom=side)
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            is_total = cell.row == total_row
            cell.border = border
            cell.font = Font(name="Microsoft YaHei", size=10, bold=cell.row == 2 or is_total,
                             color="1D4ED8" if is_total else "1F2937")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if cell.row == 2 or is_total:
                cell.fill = PatternFill("solid", fgColor="EFF6FF" if is_total else "E5E7EB")
            elif cell.column == 2:
                cell.number_format = '#,##0.00'
        sheet.row_dimensions[row[0].row].height = 28
    sheet.cell(total_row, 2).number_format = '#,##0.00'
    sheet.row_dimensions[1].height = 28
    sheet.column_dimensions["A"].width = 30
    sheet.column_dimensions["B"].width = 20
    sheet.freeze_panes = "A3"
    return f"'{AUXILIARY_FEES_SHEET_NAME}'!B{total_row}"
