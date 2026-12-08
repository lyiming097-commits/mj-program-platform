from decimal import Decimal
from io import BytesIO

from django.test import SimpleTestCase
from openpyxl import load_workbook

from ..documents.production_excel import render


class ProductionExcelNumberFormatTests(SimpleTestCase):
    def test_quantity_formats_preserve_numeric_values_and_long_exact_text(self):
        cases = [
            ('0.000000', '0', 'n'),
            ('1', '0', 'n'),
            ('10.000000', '0', 'n'),
            ('1000000', '0', 'n'),
            ('1.250000', '0.00', 'n'),
            ('10.000001', '0.000000', 'n'),
            ('0.000001', '0.000000', 'n'),
            ('999999999.999999', '0.000000', 'n'),
            ('1234567890123456.123456', '0.000000', 's'),
        ]
        for workshop in ('sheet', 'wood', 'assembly'):
            document = {
                'number': 'FORMAT-TEST', 'workshop': workshop, 'documentDate': '2026-11-23',
                'contractName': '', 'orderNumber': 'ORDER-TEST', 'leaderName': '',
                'compilerName': '', 'taskType': 'standard', 'purposes': [], 'notes': '',
                'lines': [
                    {'itemCode': f'ITEM-{index}', 'itemName': '测试物料', 'model': '',
                     'unit': '件', 'quantity': value, 'dueDate': None, 'remark': ''}
                    for index, (value, _, _) in enumerate(cases)
                ],
            }
            sheet = load_workbook(BytesIO(render(document))).active
            for index, (value, number_format, data_type) in enumerate(cases):
                with self.subTest(workshop=workshop, quantity=value):
                    cell = sheet.cell(index + 8, 7)
                    self.assertEqual(cell.number_format, number_format)
                    self.assertEqual(cell.data_type, data_type)
                    if data_type == 's':
                        self.assertEqual(cell.value, value)
                    else:
                        self.assertEqual(Decimal(str(cell.value)), Decimal(value))
