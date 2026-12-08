"""Excel projection of the same visible, filtered Mall statistics rows."""
from datetime import datetime
from itertools import islice
from tempfile import TemporaryFile

from django.http import FileResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..shared.exceptions import DomainError
from .statistics import BEIJING, statistics_items


HEADERS = (
    "序号", "提交人", "提交时间", "提交内容", "审核结果", "当前需求阶段",
    "处理人", "处理时间", "处理后的需求内容",
)
EXPORT_BATCH_SIZE = 500
EXCEL_MAX_ROWS = 1_048_576
EXCEL_MAX_TEXT_LENGTH = 32_767
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _content(value):
    if value is None:
        return "历史未记录"
    return "\n".join(value[key] for key in ("title", "description", "expectedOutcome") if value.get(key)) or "未填写内容"


def _time(value, fallback="历史未记录"):
    return datetime.fromisoformat(value).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S") if value else fallback


def _values(item, index):
    pending = item["reviewResult"] == "待审核"
    missing = "—" if pending else "历史未记录"
    return (
        index, item["submitterName"], _time(item["submittedAt"]), _content(item["submittedContent"]),
        item["reviewResult"], item["currentStage"] + ("（已删除）" if item["isDeleted"] else ""), item["handlerName"] or missing,
        _time(item["handledAt"], missing), "—" if pending else _content(item["processedContent"]),
    )


def _cell(sheet, value, *, header=False):
    if isinstance(value, str):
        if len(value) > EXCEL_MAX_TEXT_LENGTH:
            raise DomainError("内容超过 Excel 单元格的 32767 字符限制，请缩小导出范围或调整内容后重试", code="STATISTICS_EXPORT_TEXT_TOO_LONG")
        if ILLEGAL_CHARACTERS_RE.search(value) or any(0xD800 <= ord(char) <= 0xDFFF or ord(char) in (0xFFFE, 0xFFFF) for char in value):
            raise DomainError("内容包含 Excel 不支持的字符，请调整内容后重试", code="STATISTICS_EXPORT_INVALID_TEXT")
    cell = WriteOnlyCell(sheet, value=value)
    # Even a title starting with '=' must remain literal text, never a formula.
    if isinstance(value, str):
        cell.data_type = "s"
    cell.alignment = Alignment(vertical="top", wrap_text=True)
    if header:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(fill_type="solid", fgColor="2563EB")
    return cell


def _write_workbook(queryset, output):
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("商城提议明细")
    sheet.freeze_panes = "A2"
    for index, width in enumerate((8, 18, 23, 60, 14, 18, 18, 23, 60), start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    count = 0
    try:
        sheet.append([_cell(sheet, value, header=True) for value in HEADERS])
        records = queryset.iterator(chunk_size=EXPORT_BATCH_SIZE)
        try:
            while batch := list(islice(records, EXPORT_BATCH_SIZE)):
                for item in statistics_items(batch):
                    count += 1
                    if count >= EXCEL_MAX_ROWS:
                        raise DomainError("结果超过 Excel 工作表行数限制，请缩小筛选范围后重试", code="STATISTICS_EXPORT_TOO_MANY_ROWS")
                    sheet.append([_cell(sheet, value) for value in _values(item, count)])
        finally:
            records.close()
        sheet.auto_filter.ref = f"A1:I{count + 1}"
    finally:
        # Finalize write-only XML even when validation fails. The caller closes
        # and discards the partial file; openpyxl's temporary XML is also freed.
        try:
            workbook.save(output)
        finally:
            workbook.close()


def statistics_export_response(queryset):
    output = TemporaryFile(mode="w+b")
    try:
        _write_workbook(queryset, output)
        output.seek(0)
        filename = f"商城提议明细_{timezone.now().astimezone(BEIJING):%Y%m%d_%H%M%S}.xlsx"
        response = FileResponse(output, as_attachment=True, filename=filename, content_type=XLSX_CONTENT_TYPE)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
    except Exception:
        output.close()
        raise
