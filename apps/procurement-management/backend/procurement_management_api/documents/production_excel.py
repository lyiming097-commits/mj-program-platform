"""Render saved document snapshots into the supplied, sanitized Excel layouts."""
from copy import copy
from datetime import date
from decimal import Decimal
from io import BytesIO
from math import ceil
from pathlib import Path
from urllib.parse import quote
from django.http import HttpResponse
from openpyxl import load_workbook
from openpyxl.cell.rich_text import TextBlock
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter
from ..shared.serializers import record

TEMPLATES = Path(__file__).parent / 'templates'
LAYOUTS = {'sheet': (14, 15), 'wood': (9, 12), 'assembly': (11, 12)}
NAMES = {'sheet': '钣金车间', 'wood': '木工车间', 'assembly': '装配车间'}


def production_document(sheet):
    from ..workshops.contract_coverage import issued_arrivals
    lines = list(sheet.lines.all())
    arrivals = issued_arrivals(production_ids=[line.production_line_id for line in lines])
    from ..workshops.arrival_refresh import read_many
    arrivals.update(read_many([line.production_line_id for line in lines]))
    return {**record(sheet), 'workshop': sheet.workshop.code,
            'lines': [{**record(line), **arrivals.get(str(line.production_line_id), {})} for line in lines]}


def assembly_document(sheet):
    from ..workshops.contract_coverage import issued_arrivals
    lines = list(sheet.lines.all())
    arrivals = issued_arrivals(assembly_ids=[line.pk for line in lines])
    return {**record(sheet), 'workshop': 'assembly', 'lines': [
        {**record(line), **arrivals.get(str(line.pk), {}), 'itemCode': line.specification_snapshot.get('code', ''),
         'itemName': line.specification_snapshot.get('name', ''),
         'model': line.specification_snapshot.get('model', ''),
         'unit': line.specification_snapshot.get('unit', '')} for line in lines]}


def write(cell, value):
    cell.value = value
    if isinstance(value, str):
        # Business text beginning with '=' is still text, never a spreadsheet formula.
        cell.data_type = 's'


def excel_date(value):
    return date.fromisoformat(value) if value else None


def fill_title(cell, number):
    title = cell.value
    for index, part in enumerate(title):
        if isinstance(part, TextBlock):
            part.text = part.text.replace('{{number}}', number)
        else:
            title[index] = part.replace('{{number}}', number)
    cell.value = title


def row_height(sheet, row, values, minimum=24):
    height = minimum
    for index, value in enumerate(values, 1):
        width = sheet.column_dimensions[get_column_letter(index)].width or 10
        text = str(value or '')
        lines = sum(max(1, ceil(sum(2 if ord(c) > 255 else 1 for c in part) / max(1, width - 1))) for part in text.split('\n'))
        height = max(height, lines * 15 + 6)
    return min(409, height)


def fit_header(sheet, row, columns):
    height = sheet.row_dimensions[row].height or sheet.sheet_format.defaultRowHeight
    for start, end in columns:
        text = str(sheet.cell(row, start).value or '')
        width = sum(sheet.column_dimensions[get_column_letter(column)].width or 10 for column in range(start, end + 1))
        length = sum(2 if ord(char) > 255 else 1 for char in text)
        lines = max(1, ceil(length / max(1, width - 2)))
        if lines > 1:
            height = max(height, lines * 15 + 6)
    sheet.row_dimensions[row].height = min(409, height)


def render(document):
    code = document['workshop']
    book = load_workbook(TEMPLATES / f'{code}.xlsx', keep_links=False, rich_text=True)
    sheet = book.active
    write(sheet['H7'], '到料日期')
    end, footer = LAYOUTS[code]
    count = max(end - 7, len(document['lines']))
    body_height = sheet.row_dimensions[8].height or 24
    extra = count - (end - 7)
    # Rebuild the body and footer merges explicitly; insert_rows does not move them.
    for area in list(sheet.merged_cells.ranges):
        if area.min_row >= 8:
            sheet.unmerge_cells(str(area))
    footer_styles = [copy(sheet.cell(footer, column)._style) for column in range(1, 12)]
    if extra:
        sheet.insert_rows(end + 1, extra)
    footer += extra
    fill_title(sheet['A1'], document['number'])
    write(sheet['C3'], excel_date(document['documentDate']))
    sheet['C3'].number_format = 'yyyy/m/d'
    for address, text in [('F3', f"{NAMES[code]}组长：{document['leaderName']}"),
                          ('J3', f"任务单编制：{document['compilerName']}"),
                          ('A4', f"合同名称：{document['contractName']}"),
                          ('F4', f"订单编号：{document['orderNumber']}")]:
        write(sheet[address], text)
        sheet[address].alignment = Alignment(vertical='center', wrap_text=True)
    fit_header(sheet, 3, [(1, 2), (3, 5), (6, 9), (10, 11)])
    fit_header(sheet, 4, [(1, 5), (6, 11)])
    for address, value, label in [('F2', 'standard', '标准'), ('H2', 'custom', '定制'), ('K2', 'sample', '样品')]:
        write(sheet[address], ('☑ ' if document['taskType'] == value else '☐ ') + label)
    for address, label in [('A5', '发货生产'), ('F5', '常规备库'), ('J5', '销售预订单')]:
        checked = label in document['purposes'] or (label == '发货生产' and '订单生产' in document['purposes'])
        write(sheet[address], ('☑ ' if checked else '☐ ') + label)
    for index in range(count):
        row = 8 + index
        for column in range(1, 12):
            cell = sheet.cell(row, column)
            cell._style = copy(sheet.cell(8, column)._style)
            alignment = copy(cell.alignment)
            alignment.wrap_text = True
            cell.alignment = alignment
        if index >= len(document['lines']):
            if code == 'assembly':
                write(sheet.cell(row, 1), index + 1)
            continue
        line = document['lines'][index]
        quantity = Decimal(line['quantity'])
        # Excel numeric cells have 15 significant digits; retain larger exact quantities as text.
        quantity = format(quantity, 'f') if len(quantity.normalize().as_tuple().digits) > 15 else quantity
        values = [index + 1, line.get('levelPath', ''), line['itemCode'], line['itemName'], line['model'],
                  line['unit'], quantity, '已齐备' if line.get('arrivalState') == 'ready' else (excel_date(line.get('arrivalDate')) or ('；'.join(line.get('arrivalReasons', [])) or '待定' if line.get('automaticArrival') else None)),
                  line.get('productionNumber', ''), excel_date(line.get('dueDate')),
                  '' if code == 'wood' else line.get('remark', '')]
        for column, value in enumerate(values, 1):
            write(sheet.cell(row, column), value)
        for column in (8, 10):
            cell = sheet.cell(row, column)
            cell.number_format = 'yyyy/m/d'
            # Numeric dates cannot wrap; fit inherited fonts to the standard column widths.
            alignment = copy(cell.alignment)
            alignment.wrap_text = False
            alignment.shrink_to_fit = True
            cell.alignment = alignment
        sheet.cell(row, 7).number_format = '0.######'
        sheet.row_dimensions[row].height = row_height(sheet, row, values, body_height)
    if code == 'wood':
        sheet.merge_cells(start_row=8, start_column=11, end_row=7 + count, end_column=11)
        remarks = '\n'.join(f"{i}：{line['remark']}" for i, line in enumerate(document['lines'], 1) if line.get('remark'))
        write(sheet['K8'], remarks)
        if remarks:
            sheet.row_dimensions[8].height = max(sheet.row_dimensions[8].height, min(409, row_height(sheet, 8, [''] * 10 + [remarks]) / count))
    for column, style in enumerate(footer_styles, 1):
        sheet.cell(footer, column)._style = style
    sheet.merge_cells(start_row=footer, start_column=1, end_row=footer + 2, end_column=3)
    sheet.merge_cells(start_row=footer, start_column=4, end_row=footer + 2, end_column=11)
    write(sheet.cell(footer, 1), '其他说明' if code == 'assembly' else '其他说明：')
    write(sheet.cell(footer, 4), document.get('notes', ''))
    sheet.cell(footer, 4).alignment = Alignment(vertical='top', wrap_text=True)
    note_lines = sum(max(1, ceil(len(part) / 60)) for part in document.get('notes', '').split('\n'))
    sheet.row_dimensions[footer].height = max(20, ceil(note_lines * 15 / 3))
    sheet.print_area = f'A1:K{footer + 2}'
    result = BytesIO()
    book.save(result)
    return result.getvalue()


def export_response(document):
    filename = f"生产任务单-{NAMES[document['workshop']]}-{document['number']}.xlsx"
    response = HttpResponse(render(document), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f"attachment; filename=production-task.xlsx; filename*=UTF-8''{quote(filename)}"
    response['Cache-Control'] = 'private, no-store'
    return response
