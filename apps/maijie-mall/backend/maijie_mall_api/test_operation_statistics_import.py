import io
import json
import tempfile
from decimal import Decimal
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from openpyxl import Workbook

from .management.commands.import_operation_statistics import DEFAULT_SHEET, IMPORT_MARKER, parse_workbook
from .models import AppUser, Category, Opportunity, Product, Solution, SolutionItem, TempProduct


class OperationStatisticsImportTests(TestCase):
    headers = [
        "账套", "日期", "序号", "产品名称", "参数", "型号", "品牌", "物料属性",
        "定制属性", "选购详情", "数量", "单位", "A1单价", "辅助费用", "推荐出厂价",
        "备注", "订单类型", "制单", "业务员", "单据编号", "购货单位", "产品长代码",
        "未出库数量", "含税单价", "价税合计", "财务备注", "开票数量", "收款关联金额",
        "待发货数量", "交货日期（必选）", "币别", "美金", "CRM", "商机名称",
    ]

    def setUp(self):
        self.owner = AppUser.objects.create(auth_user_id="sales-1", name="测试销售")
        self.category = Category.objects.create(name="测试分类")
        self.product = Product.objects.create(
            sku="ARCHIVE-TEST-1",
            kingdee_code="P-001",
            name="档案设备",
            model="ARCHIVE-MODEL",
            category=self.category,
            status="active",
        )

    def row(
        self,
        *,
        order_type,
        document,
        code,
        name,
        quantity,
        unit_price,
        total,
        material_attribute="自制产品",
        currency="人民币",
        foreign_total=None,
        a1=None,
        recommended=None,
        crm_name=None,
    ):
        return [
            "MJ", "2026/01/02", 1, name, "测试参数", "MODEL-1", "迈杰", material_attribute,
            None, None, quantity, "套", a1, None, recommended, "行备注", order_type, "制单人",
            "测试销售", document, "测试客户", code, 0, unit_price, total, "财务备注", 0, 0, 0,
            "2026-01-20", currency, foreign_total, "CRM手工合同导入", crm_name or document,
        ]

    def workbook(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = DEFAULT_SHEET
        sheet.append(self.headers)
        sheet.append(self.row(
            order_type="销售-产品订单", document="DOC-001", code="P-001",
            name="订单设备", quantity=2, unit_price=100, total=200,
        ))
        sheet.append(self.row(
            order_type="销售-产品订单", document="DOC-001", code="P-404",
            name="未匹配设备", quantity=1, unit_price=50, total=50,
            material_attribute="外购产品",
        ))
        sheet.append(self.row(
            order_type="销售-集成订单", document="DOC-002", code="P-001",
            name="集成设备", quantity=1, unit_price=300, total=300,
        ))
        sheet.append(self.row(
            order_type="外加工订单", document="DOC-003", code="P-001",
            name="加工设备", quantity=2, unit_price=10, total=140,
            currency="美元", foreign_total=20,
        ))
        return workbook

    def test_optional_admin_prices_are_imported_from_excel_or_product(self):
        self.product.a0_price = Decimal("75.00")
        self.product.bom_price = Decimal("30.00")
        self.product.save(update_fields=["a0_price", "bom_price"])
        for document in ("DOC-PRICE-1", "DOC-PRICE-2", "DOC-PRICE-3"):
            Opportunity.objects.create(
                name=document, customer_name="测试客户", order_type="产品销售",
                source_opportunity_id=f"crm-{document}", owner=self.owner,
            )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = DEFAULT_SHEET
        sheet.append([*self.headers, "A0单价", "BOM价"])
        for document, code, a0, bom in (
            ("DOC-PRICE-1", "P-001", 0, 40),
            ("DOC-PRICE-2", "P-404", 233.12, 139.87),
            ("DOC-PRICE-3", "P-001", None, None),
        ):
            sheet.append([*self.row(
                order_type="销售-产品订单", document=document, code=code,
                name="订单设备", quantity=1, unit_price=100, total=100,
            ), a0, bom])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "经营价格.xlsx"
            workbook.save(path)
            projects = parse_workbook(path)
            self.assertNotIn("a0_unit_price", projects[2].first.fingerprint_value())
            self.assertNotIn("bom_unit_price", projects[2].first.fingerprint_value())
            call_command("import_operation_statistics", str(path), commit=True, stdout=io.StringIO())

        explicit = Solution.objects.get(name="DOC-PRICE-1").items.get()
        self.assertEqual(explicit.a0_unit_price, Decimal("0"))
        self.assertEqual(explicit.bom_unit_price, Decimal("40"))
        self.assertEqual(explicit.snapshot_json["a0_price"], 0)
        temporary = Solution.objects.get(name="DOC-PRICE-2").items.get()
        self.assertIsNone(temporary.product_id)
        self.assertEqual(temporary.a0_unit_price, Decimal("233.12"))
        self.assertEqual(temporary.bom_unit_price, Decimal("139.87"))
        inherited = Solution.objects.get(name="DOC-PRICE-3").items.get()
        self.assertEqual(inherited.a0_unit_price, Decimal("75.00"))
        self.assertEqual(inherited.bom_unit_price, Decimal("30.00"))

    def test_import_groups_documents_maps_types_and_is_idempotent(self):
        product_crm = Opportunity.objects.create(
            name="DOC-001",
            customer_name="测试客户",
            order_type="产品销售",
            source_opportunity_id="crm-doc-1",
            owner=self.owner,
        )
        existing = Opportunity.objects.create(
            name="DOC-002",
            customer_name="测试客户",
            order_type="产品销售",
            source_opportunity_id="crm-doc-2",
            owner=self.owner,
        )
        external_crm = Opportunity.objects.create(
            name="DOC-003",
            customer_name="测试客户",
            order_type="产品销售",
            source_opportunity_id="crm-doc-3",
            owner=self.owner,
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "经营统计表（2026）.xlsx"
            self.workbook().save(path)
            output = io.StringIO()
            call_command("import_operation_statistics", str(path), stdout=output)
            dry_run = json.loads(output.getvalue())
            self.assertEqual(dry_run["projects_to_import"], 3)
            self.assertEqual(dry_run["lines_to_import"], 4)
            self.assertEqual(dry_run["project_groups_to_import"], 3)
            self.assertEqual(dry_run["existing_projects_to_reuse"], 3)
            self.assertEqual(dry_run["projects_linked_to_crm"], 3)
            self.assertEqual(dry_run["temporary_products_to_create_at_most"], 1)
            self.assertEqual(dry_run["salesperson_quote_total"], 570)
            self.assertEqual(dry_run["source_tax_total"], 690)
            self.assertEqual(Opportunity.objects.count(), 3)

            output = io.StringIO()
            call_command("import_operation_statistics", str(path), commit=True, stdout=output)
            self.assertEqual(Opportunity.objects.count(), 3)
            self.assertEqual(Solution.objects.count(), 3)
            self.assertEqual(SolutionItem.objects.count(), 4)
            self.assertEqual(TempProduct.objects.count(), 1)

            existing.refresh_from_db()
            self.assertEqual(existing.order_type, "产品销售")
            product_opportunity = Opportunity.objects.get(pk=product_crm.pk)
            project_opportunity = Opportunity.objects.get(name="DOC-002", source_opportunity_id="crm-doc-2")
            external_processing = Opportunity.objects.get(pk=external_crm.pk)
            self.assertEqual(product_opportunity.order_type, "产品销售")
            self.assertEqual(project_opportunity.order_type, "产品销售")
            self.assertEqual(project_opportunity.solutions.get().opportunity_snapshot["order_type"], "产品销售")
            self.assertEqual(project_opportunity.linked_crm_opportunity_id, "")
            self.assertEqual(project_opportunity.solutions.count(), 1)
            self.assertEqual(external_processing.order_type, "产品销售")
            self.assertEqual(product_opportunity.solution_amount, Decimal("250.00"))
            self.assertEqual(external_processing.solution_amount, Decimal("20.00"))

            product_solution = product_opportunity.solutions.get()
            self.assertEqual(product_solution.review_status, "approved")
            self.assertTrue(product_solution.is_current)
            self.assertEqual(product_solution.items.filter(product=self.product).count(), 1)
            unmatched = product_solution.items.get(product=None)
            temp_product = TempProduct.objects.get()
            self.assertEqual(temp_product.guide_price, Decimal("50.00"))
            self.assertEqual(unmatched.snapshot_json["import_match_status"], "temporary")
            self.assertEqual(unmatched.snapshot_json["temp_product_id"], temp_product.id)
            self.assertEqual(unmatched.snapshot_json["product_attribute"], "外购")
            self.assertEqual(unmatched.actual_factory_unit_price, Decimal("50.00"))
            self.assertIsNone(unmatched.a1_unit_price)
            self.assertIsNone(unmatched.dealer_unit_price)
            matched = product_solution.items.get(product=self.product)
            self.assertEqual(matched.snapshot_json["product_attribute"], "自有")
            self.assertEqual(
                product_solution.opportunity_snapshot[IMPORT_MARKER]["document_number"],
                "DOC-001",
            )
            foreign_item = external_processing.solutions.get().items.get()
            self.assertEqual(foreign_item.actual_factory_unit_price, Decimal("10.00"))
            self.assertEqual(
                foreign_item.snapshot_json[IMPORT_MARKER]["tax_unit_price"],
                10,
            )

            temp_product.guide_price = None
            temp_product.save(update_fields=["guide_price"])
            backfill_preview = io.StringIO()
            call_command(
                "backfill_operation_statistics_temp_prices",
                path.name,
                stdout=backfill_preview,
            )
            temp_product.refresh_from_db()
            self.assertIsNone(temp_product.guide_price)
            self.assertIn('"prices_to_update": 1', backfill_preview.getvalue())

            call_command(
                "backfill_operation_statistics_temp_prices",
                path.name,
                commit=True,
                stdout=io.StringIO(),
            )
            temp_product.refresh_from_db()
            self.assertEqual(temp_product.guide_price, Decimal("50.00"))

            second_output = io.StringIO()
            call_command("import_operation_statistics", str(path), commit=True, stdout=second_output)
            second = json.loads(second_output.getvalue().split("\n经营统计表导入完成", 1)[0])
            self.assertEqual(second["already_imported"], 3)
            self.assertEqual(second["created_solutions"], 0)
            self.assertEqual(Opportunity.objects.count(), 3)
            self.assertEqual(Solution.objects.count(), 3)
            self.assertEqual(SolutionItem.objects.count(), 4)
            self.assertEqual(TempProduct.objects.count(), 1)

    def test_replace_source_removes_only_old_batch_and_preserves_crm_link(self):
        Opportunity.objects.create(
            name="DOC-001",
            customer_name="测试客户",
            source_opportunity_id="crm-doc-1",
            owner=self.owner,
        )
        crm_opportunity = Opportunity.objects.create(
            name="DOC-002",
            customer_name="测试客户",
            source_opportunity_id="crm-doc-2",
            owner=self.owner,
        )
        Opportunity.objects.create(
            name="DOC-003",
            customer_name="测试客户",
            source_opportunity_id="crm-doc-3",
            owner=self.owner,
        )
        with tempfile.TemporaryDirectory() as directory:
            old_path = Path(directory) / "经营统计表（2026）(1).xlsx"
            new_path = Path(directory) / "经营统计表（2026）(5).xlsx"
            self.workbook().save(old_path)
            self.workbook().save(new_path)
            call_command("import_operation_statistics", str(old_path), commit=True, stdout=io.StringIO())
            old_created_ids = set(
                Opportunity.objects.filter(
                    source_opportunity_id__isnull=True,
                ).values_list("id", flat=True)
            )

            output = io.StringIO()
            call_command(
                "import_operation_statistics",
                str(new_path),
                replace_source=old_path.name,
                commit=True,
                stdout=output,
            )
            result = json.loads(output.getvalue().split("\n经营统计表导入完成", 1)[0])

            self.assertEqual(result["removed_projects"], 0)
            self.assertEqual(result["removed_solutions"], 3)
            self.assertFalse(Opportunity.objects.filter(id__in=old_created_ids).exists())
            self.assertTrue(Opportunity.objects.filter(id=crm_opportunity.id).exists())
            self.assertEqual(crm_opportunity.solutions.count(), 1)
            self.assertEqual(Opportunity.objects.count(), 3)
            self.assertEqual(Solution.objects.count(), 3)
            self.assertEqual(SolutionItem.objects.count(), 4)
            for solution in Solution.objects.all():
                marker = solution.opportunity_snapshot[IMPORT_MARKER]
                self.assertEqual(marker["source_file"], new_path.name)

    def test_import_keeps_documents_as_solutions_under_the_matching_crm_project(self):
        crm_opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-existing-project",
            name="现有 CRM 商机",
            customer_name="CRM 客户",
            owner=self.owner,
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = DEFAULT_SHEET
        sheet.append(self.headers)
        sheet.append(self.row(
            order_type="销售-产品订单",
            document="DOC-CRM-001",
            code="P-001",
            name="CRM 项目设备",
            quantity=1,
            unit_price=880,
            total=880,
            crm_name=crm_opportunity.name,
        ))
        sheet.append(self.row(
            order_type="销售-产品订单",
            document="DOC-CRM-001-增加",
            code="P-001",
            name="CRM 项目增加设备",
            quantity=2,
            unit_price=100,
            total=200,
            crm_name=crm_opportunity.name,
        ))

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "crm-project.xlsx"
            workbook.save(path)
            call_command(
                "import_operation_statistics",
                str(path),
                commit=True,
                stdout=io.StringIO(),
            )
        crm_opportunity.refresh_from_db()
        self.assertEqual(crm_opportunity.solutions.count(), 2)
        self.assertEqual(crm_opportunity.solution_amount, Decimal("1080.00"))
        self.assertEqual(Opportunity.objects.filter(source_opportunity_id=None).count(), 0)
        self.assertEqual(
            list(crm_opportunity.solutions.order_by("name").values_list("name", flat=True)),
            ["DOC-CRM-001", "DOC-CRM-001-增加"],
        )
        self.assertEqual(
            [row.items.count() for row in crm_opportunity.solutions.order_by("name")],
            [1, 1],
        )

    def test_import_matches_document_number_to_crm_contract_number(self):
        crm_opportunity = Opportunity.objects.create(
            source_opportunity_id="crm-contract-project",
            name="CRM 中的项目名称",
            customer_name="CRM 客户",
            owner=self.owner,
            crm_raw_snapshot={"contractNo": "DOC-CONTRACT-001"},
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = DEFAULT_SHEET
        sheet.append(self.headers)
        sheet.append(self.row(
            order_type="销售-产品订单",
            document="DOC-CONTRACT-001",
            code="P-001",
            name="合同号匹配设备",
            quantity=1,
            unit_price=500,
            total=500,
            crm_name="Excel 中的不同名称",
        ))

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "contract-match.xlsx"
            workbook.save(path)
            preview = io.StringIO()
            call_command("import_operation_statistics", str(path), stdout=preview)
            report = json.loads(preview.getvalue())
            self.assertEqual(report["match_status_counts"], {"contract_only": 1})
            call_command(
                "import_operation_statistics",
                str(path),
                commit=True,
                stdout=io.StringIO(),
            )

        self.assertEqual(crm_opportunity.solutions.count(), 1)
        self.assertEqual(Opportunity.objects.count(), 1)

    def test_import_refuses_to_create_local_projects_when_crm_does_not_match(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = DEFAULT_SHEET
        sheet.append(self.headers)
        for document, amount in (("LOCAL-001", 120), ("LOCAL-002", 80)):
            sheet.append(self.row(
                order_type="销售-产品订单",
                document=document,
                code="P-001",
                name="本地项目设备",
                quantity=1,
                unit_price=amount,
                total=amount,
                crm_name="尚未同步的商机名称",
            ))

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "local-project.xlsx"
            workbook.save(path)
            preview = io.StringIO()
            call_command("import_operation_statistics", str(path), stdout=preview)
            report = json.loads(preview.getvalue())
            self.assertEqual(report["match_issues"], 2)
            self.assertEqual(report["new_projects"], 0)
            with self.assertRaisesMessage(CommandError, "未唯一匹配 CRM 项目"):
                call_command(
                    "import_operation_statistics",
                    str(path),
                    commit=True,
                    stdout=io.StringIO(),
                )

        self.assertEqual(Opportunity.objects.count(), 0)
        self.assertEqual(Solution.objects.count(), 0)

    def test_temp_price_backfill_uses_the_earliest_source_row(self):
        source_file = "经营统计表（2026）(5).xlsx"
        marker = {IMPORT_MARKER: {"source_file": source_file}}
        temp_product = TempProduct.objects.create(
            name="多价格临时商品",
            guide_price=None,
            created_by=self.owner,
            internal_remark=json.dumps(marker, ensure_ascii=False),
        )
        opportunity = Opportunity.objects.create(
            name="多价格项目",
            customer_name="测试客户",
            owner=self.owner,
        )
        solution = Solution.objects.create(opportunity=opportunity, name="多价格方案")
        for source_row, price in ((18, 180), (7, 70), (25, 250)):
            SolutionItem.objects.create(
                solution=solution,
                snapshot_json={
                    "name": "多价格临时商品",
                    "temp_product_id": temp_product.id,
                    "source_row": source_row,
                    IMPORT_MARKER: {
                        "source_file": source_file,
                        "tax_unit_price": price,
                    },
                },
            )

        output = io.StringIO()
        call_command(
            "backfill_operation_statistics_temp_prices",
            source_file,
            commit=True,
            stdout=output,
        )

        temp_product.refresh_from_db()
        self.assertEqual(temp_product.guide_price, Decimal("70.00"))
        self.assertIn('"multiple_price_products": 1', output.getvalue())

    def test_temp_price_backfill_is_idempotent_for_sub_cent_price(self):
        source_file = "经营统计表（2026）(5).xlsx"
        marker = {IMPORT_MARKER: {"source_file": source_file}}
        temp_product = TempProduct.objects.create(
            name="低单价临时商品",
            guide_price=Decimal("0.00"),
            created_by=self.owner,
            internal_remark=json.dumps(marker, ensure_ascii=False),
        )
        opportunity = Opportunity.objects.create(
            name="低单价项目",
            customer_name="测试客户",
            owner=self.owner,
        )
        solution = Solution.objects.create(opportunity=opportunity, name="低单价方案")
        SolutionItem.objects.create(
            solution=solution,
            snapshot_json={
                "name": "低单价临时商品",
                "temp_product_id": temp_product.id,
                "source_row": 7,
                IMPORT_MARKER: {
                    "source_file": source_file,
                    "tax_unit_price": "0.0025",
                },
            },
        )

        output = io.StringIO()
        call_command(
            "backfill_operation_statistics_temp_prices",
            source_file,
            stdout=output,
        )

        self.assertIn('"prices_to_update": 0', output.getvalue())
        temp_product.refresh_from_db()
        self.assertEqual(temp_product.guide_price, Decimal("0.00"))
