"""Rebuild the three sanitized print templates from the supplied standard workbook."""
import argparse
from copy import deepcopy
from pathlib import Path
import re
from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.styles import Alignment, Font

DESTINATION = Path(__file__).resolve().parents[1] / 'backend/procurement_management_api/documents/templates'
SHEETS = {'sheet': ('任务单钣金', 15), 'wood': ('任务单木工', 12), 'assembly': ('任务单装配组', 12)}


def build(source, destination=DESTINATION):
    destination.mkdir(parents=True, exist_ok=True)
    for code, (name, footer) in SHEETS.items():
        book = load_workbook(source, keep_links=False, rich_text=True)
        sheet = book[name]
        title = deepcopy(sheet['A1'].value)
        if not isinstance(title, CellRichText):
            raise ValueError(f'{name} 标题缺少标准模板的混合字号')
        for index, part in enumerate(title):
            if isinstance(part, TextBlock):
                part.text = re.sub(r'X\d+', '{{number}}', part.text)
            else:
                title[index] = re.sub(r'X\d+', '{{number}}', part)
        if '{{number}}' not in str(title):
            raise ValueError(f'{name} 标题缺少任务单编号')
        for other in list(book):
            if other != sheet:
                book.remove(other)
        book.defined_names.clear()
        sheet.defined_names.clear()
        # The supplied workbook contains several copies of the same logo.
        sheet._images = sheet._images[:1]
        for row in sheet:
            for cell in row:
                if not isinstance(cell, MergedCell):
                    cell.value = None
                    cell.hyperlink = None
                    cell.comment = None
        sheet.unmerge_cells('A2:K2')
        for area in ['F2:G2', 'H2:J2', 'A3:B3', 'C3:E3', 'F3:I3', 'J3:K3',
                     'A4:E4', 'F4:K4', 'A5:E5', 'F5:I5', 'J5:K5']:
            if area not in sheet.merged_cells:
                sheet.merge_cells(area)
        for address in ['F2', 'H2', 'K2', 'A5', 'F5', 'J5']:
            sheet[address].font = Font(name='宋体', size=10)
            sheet[address].alignment = Alignment(horizontal='left', vertical='center')
        sheet['A1'] = title
        sheet['A3'] = '制单日期：'
        sheet['A4'] = '合同名称：'
        sheet['F4'] = '订单编号：'
        sheet['A6'] = '生 产 内 容'
        headers = ['序', '层次', '货品编码', '品名', '型号', '单位', '订单数量', '到料日期', '生产任务单号', '纳期', '备注']
        for index, header in enumerate(headers, 1):
            sheet.cell(7, index, header)
        sheet.cell(footer, 1, '其他说明：')
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.orientation = 'landscape'
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.scale = None
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.print_area = f'A1:K{sheet.max_row}'
        sheet.print_title_rows = '1:7'
        sheet.title = '生产任务单'
        book.save(destination / f'{code}.xlsx')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    build(parser.parse_args().source)
