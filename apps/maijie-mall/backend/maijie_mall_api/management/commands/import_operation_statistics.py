import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from openpyxl import load_workbook

from ...models import AppUser, AuditLog, Opportunity, Product, Solution, SolutionItem, TempProduct
from ...opportunity_matching import match_crm_opportunity
from ...org_client import AuthOrgError, organization_snapshot
from ...views_sales import _recalculate, _refresh_opportunity_solution_totals


DEFAULT_SHEET = "MJ&BN&YX订单明细至9-10-调整后邹改+截止9-(2)"
IMPORT_MARKER = "operation_statistics_import"
MONEY = Decimal("0.01")
HEADER_ALIASES = {
    "account": ("账套",),
    "order_date": ("日期",),
    "raw_order_type": ("订单类型",),
    "salesperson": ("业务员",),
    "document_number": ("单据编号",),
    "customer_name": ("购货单位",),
    "product_code": ("产品长代码",),
    "product_name": ("产品名称",),
    "model": ("型号", "规格型号"),
    "brand": ("品牌",),
    "parameter": ("参数",),
    "material_attribute": ("物料属性",),
    "unit": ("单位",),
    "quantity": ("数量",),
    "a1_unit_price": ("A1单价",),
    "a0_unit_price": ("A0单价", "A0价格"),
    "bom_unit_price": ("BOM价", "BOM价格"),
    "recommended_factory_unit_price": ("推荐出厂价",),
    "tax_unit_price": ("含税单价",),
    "tax_total": ("价税合计",),
    "remark": ("备注",),
    "delivery_date": ("交货日期（必选）",),
    "currency": ("币别",),
    "foreign_total": ("美金",),
    "crm_classification": ("CRM",),
    "crm_opportunity_name": ("商机名称",),
}
OPTIONAL_HEADER_KEYS = {
    "brand", "parameter", "a1_unit_price", "a0_unit_price", "bom_unit_price",
    "recommended_factory_unit_price",
}
PRODUCT_ATTRIBUTE_MAP = {
    "自制产品": "自有",
    "外购产品": "外购",
}


def _text(value):
    return str(value or "").strip()


def _decimal(value, *, field, row_number, positive=False):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise CommandError(f"第 {row_number} 行“{field}”不是有效数字") from exc
    if not result.is_finite() or (positive and result <= 0) or (not positive and result < 0):
        requirement = "大于 0" if positive else "不能小于 0"
        raise CommandError(f"第 {row_number} 行“{field}”必须{requirement}")
    return result


def _optional_decimal(value, *, field, row_number):
    if value in (None, ""):
        return None
    return _decimal(value, field=field, row_number=row_number)


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    normalized = _text(value)
    for pattern in ("%Y/%m/%d", "%Y.%m.%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(normalized, pattern).date()
        except ValueError:
            continue
    return None


def _json_number(value):
    return int(value) if value == value.to_integral_value() else float(value)


@dataclass(frozen=True)
class StatisticsLine:
    row_number: int
    account: str
    order_date_text: str
    order_date: date | None
    raw_order_type: str
    salesperson: str
    document_number: str
    customer_name: str
    product_code: str
    product_name: str
    model: str
    brand: str
    parameter: str
    material_attribute: str
    product_attribute: str
    unit: str
    quantity: Decimal
    a1_unit_price: Decimal | None
    a0_unit_price: Decimal | None
    bom_unit_price: Decimal | None
    recommended_factory_unit_price: Decimal | None
    tax_unit_price: Decimal
    tax_total: Decimal
    remark: str
    delivery_date_text: str
    delivery_date: date | None
    currency: str
    foreign_total: Decimal
    crm_classification: str
    crm_opportunity_name: str

    @property
    def order_type(self):
        return "项目销售" if "集成订单" in self.raw_order_type else "产品销售"

    @property
    def quote_total(self):
        return self.tax_unit_price * self.quantity

    def fingerprint_value(self):
        value = {
            "account": self.account,
            "order_date": self.order_date_text,
            "raw_order_type": self.raw_order_type,
            "salesperson": self.salesperson,
            "document_number": self.document_number,
            "customer_name": self.customer_name,
            "product_code": self.product_code,
            "product_name": self.product_name,
            "model": self.model,
            "brand": self.brand,
            "parameter": self.parameter,
            "material_attribute": self.material_attribute,
            "product_attribute": self.product_attribute,
            "unit": self.unit,
            "quantity": str(self.quantity),
            "a1_unit_price": str(self.a1_unit_price) if self.a1_unit_price is not None else None,
            "recommended_factory_unit_price": (
                str(self.recommended_factory_unit_price)
                if self.recommended_factory_unit_price is not None else None
            ),
            "tax_unit_price": str(self.tax_unit_price),
            "tax_total": str(self.tax_total),
            "remark": self.remark,
            "delivery_date": self.delivery_date_text,
            "currency": self.currency,
            "foreign_total": str(self.foreign_total),
            "crm_classification": self.crm_classification,
            "crm_opportunity_name": self.crm_opportunity_name,
        }
        if self.a0_unit_price is not None:
            value["a0_unit_price"] = str(self.a0_unit_price)
        if self.bom_unit_price is not None:
            value["bom_unit_price"] = str(self.bom_unit_price)
        return value


@dataclass(frozen=True)
class StatisticsProject:
    document_number: str
    lines: tuple[StatisticsLine, ...]
    fingerprint: str

    @property
    def first(self):
        return self.lines[0]

    @property
    def total(self):
        return sum((line.quote_total for line in self.lines), Decimal("0")).quantize(
            MONEY,
            rounding=ROUND_HALF_UP,
        )

    @property
    def source_tax_total(self):
        return sum((line.tax_total for line in self.lines), Decimal("0")).quantize(MONEY)

    @property
    def project_start_date(self):
        values = [line.order_date for line in self.lines if line.order_date]
        return min(values) if values else None

    @property
    def expected_close_date(self):
        values = [line.delivery_date for line in self.lines if line.delivery_date]
        return max(values) if values else None


def parse_workbook(path, sheet_name=DEFAULT_SHEET):
    workbook_path = Path(path)
    if not workbook_path.is_file():
        raise CommandError(f"Excel 文件不存在：{workbook_path}")
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    if sheet_name not in workbook.sheetnames:
        raise CommandError(f"Excel 中不存在工作表“{sheet_name}”")
    rows = workbook[sheet_name].iter_rows(values_only=True)
    try:
        headers = next(rows)
    except StopIteration as exc:
        raise CommandError("Excel 工作表为空") from exc
    raw_indices = {}
    for index, value in enumerate(headers):
        header = _text(value)
        if header:
            raw_indices.setdefault(header, index)
    indices = {
        key: next((raw_indices[alias] for alias in aliases if alias in raw_indices), None)
        for key, aliases in HEADER_ALIASES.items()
    }
    missing = [
        HEADER_ALIASES[key][0]
        for key, index in indices.items()
        if index is None and key not in OPTIONAL_HEADER_KEYS
    ]
    if missing:
        raise CommandError(f"Excel 缺少表头：{'、'.join(missing)}")

    def cell(row, key):
        index = indices[key]
        return row[index] if index is not None and index < len(row) else None

    grouped = defaultdict(list)
    for row_number, row in enumerate(rows, 2):
        document_number = _text(cell(row, "document_number"))
        if not document_number:
            if any(_text(value) for value in row):
                raise CommandError(f"第 {row_number} 行缺少单据编号")
            continue
        quantity = _decimal(cell(row, "quantity"), field="数量", row_number=row_number, positive=True)
        tax_unit_price = _decimal(cell(row, "tax_unit_price"), field="含税单价", row_number=row_number)
        tax_total = _decimal(cell(row, "tax_total"), field="价税合计", row_number=row_number)
        material_attribute = _text(cell(row, "material_attribute"))
        if material_attribute not in PRODUCT_ATTRIBUTE_MAP:
            raise CommandError(
                f"第 {row_number} 行“物料属性”必须是“自制产品”或“外购产品”"
            )
        foreign_raw = cell(row, "foreign_total")
        foreign_total = (
            Decimal("0") if foreign_raw in (None, "")
            else _decimal(foreign_raw, field="美金", row_number=row_number)
        )
        line = StatisticsLine(
            row_number=row_number,
            account=_text(cell(row, "account")),
            order_date_text=_text(cell(row, "order_date")),
            order_date=_date(cell(row, "order_date")),
            raw_order_type=_text(cell(row, "raw_order_type")),
            salesperson=_text(cell(row, "salesperson")),
            document_number=document_number,
            customer_name=_text(cell(row, "customer_name")),
            product_code=_text(cell(row, "product_code")),
            product_name=_text(cell(row, "product_name")),
            model=_text(cell(row, "model")),
            brand=_text(cell(row, "brand")),
            parameter=_text(cell(row, "parameter")),
            material_attribute=material_attribute,
            product_attribute=PRODUCT_ATTRIBUTE_MAP[material_attribute],
            unit=_text(cell(row, "unit")),
            quantity=quantity,
            a1_unit_price=_optional_decimal(
                cell(row, "a1_unit_price"), field="A1单价", row_number=row_number,
            ),
            a0_unit_price=_optional_decimal(
                cell(row, "a0_unit_price"), field="A0单价", row_number=row_number,
            ),
            bom_unit_price=_optional_decimal(
                cell(row, "bom_unit_price"), field="BOM价", row_number=row_number,
            ),
            recommended_factory_unit_price=_optional_decimal(
                cell(row, "recommended_factory_unit_price"),
                field="推荐出厂价",
                row_number=row_number,
            ),
            tax_unit_price=tax_unit_price,
            tax_total=tax_total,
            remark=_text(cell(row, "remark")),
            delivery_date_text=_text(cell(row, "delivery_date")),
            delivery_date=_date(cell(row, "delivery_date")),
            currency=_text(cell(row, "currency")),
            foreign_total=foreign_total,
            crm_classification=_text(cell(row, "crm_classification")),
            crm_opportunity_name=_text(cell(row, "crm_opportunity_name")),
        )
        if not line.raw_order_type or not line.customer_name or not line.product_code or not line.product_name:
            raise CommandError(f"第 {row_number} 行缺少订单类型、购货单位、产品长代码或产品名称")
        grouped[document_number].append(line)

    projects = []
    for document_number, lines in grouped.items():
        for label, values in (
            ("订单类型", {line.raw_order_type for line in lines}),
            ("购货单位", {line.customer_name for line in lines}),
            ("业务员", {line.salesperson for line in lines}),
            ("商机名称", {line.crm_opportunity_name for line in lines}),
        ):
            if len(values) > 1:
                raise CommandError(f"单据“{document_number}”存在多个{label}：{'、'.join(sorted(values))}")
        payload = [line.fingerprint_value() for line in lines]
        fingerprint = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        projects.append(StatisticsProject(document_number, tuple(lines), fingerprint))
    return projects


def _existing_imports(*, excluded_source=""):
    result = {}
    for solution in Solution.objects.filter(is_deleted=False).only(
        "id", "opportunity_id", "opportunity_snapshot",
    ):
        snapshot = solution.opportunity_snapshot if isinstance(solution.opportunity_snapshot, dict) else {}
        marker = snapshot.get(IMPORT_MARKER)
        if isinstance(marker, dict) and marker.get("document_number"):
            if excluded_source and marker.get("source_file") == excluded_source:
                continue
            result[str(marker["document_number"])] = (solution, marker)
    return result


def _replacement_batch(source_file):
    solutions = []
    created_opportunity_ids = set()
    for solution in Solution.objects.filter(is_deleted=False).select_related("opportunity"):
        snapshot = solution.opportunity_snapshot if isinstance(solution.opportunity_snapshot, dict) else {}
        marker = snapshot.get(IMPORT_MARKER)
        if not isinstance(marker, dict) or marker.get("source_file") != source_file:
            continue
        solutions.append(solution)
        opportunity_snapshot = (
            solution.opportunity.crm_raw_snapshot
            if isinstance(solution.opportunity.crm_raw_snapshot, dict) else {}
        )
        opportunity_marker = opportunity_snapshot.get(IMPORT_MARKER)
        if isinstance(opportunity_marker, dict) and opportunity_marker.get("source_file") == source_file:
            created_opportunity_ids.add(solution.opportunity_id)
    return solutions, created_opportunity_ids


def _unique_map(rows, key):
    grouped = defaultdict(list)
    for row in rows:
        grouped[_text(key(row))].append(row)
    return {value: matches[0] for value, matches in grouped.items() if value and len(matches) == 1}


class Command(BaseCommand):
    help = "按商机名称/项目名称、单据编号/合同编号匹配 CRM 项目并导入已生效方案"

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--sheet", default=DEFAULT_SHEET)
        parser.add_argument("--commit", action="store_true", help="实际写入；默认仅预检")
        parser.add_argument(
            "--replace-source",
            default="",
            help="在同一事务中删除指定来源文件的旧导入批次，再导入当前文件",
        )
        parser.add_argument(
            "--sync-auth-users",
            action="store_true",
            help="从 Auth 在职人员目录补齐尚未进入商城的业务员",
        )

    def handle(self, *args, **options):
        workbook_path = Path(options["file"])
        sheet_name = options["sheet"]
        replace_source = _text(options["replace_source"])
        projects = parse_workbook(workbook_path, sheet_name)
        codes = {line.product_code for project in projects for line in project.lines if line.product_code}
        salespeople = {project.first.salesperson for project in projects if project.first.salesperson}

        replacement_solutions, replacement_created_opportunity_ids = (
            _replacement_batch(replace_source) if replace_source else ([], set())
        )
        if replace_source and not replacement_solutions:
            raise CommandError(f"没有找到来源文件“{replace_source}”的有效导入批次")
        replacement_solution_ids = {solution.id for solution in replacement_solutions}
        replacement_opportunity_ids = {solution.opportunity_id for solution in replacement_solutions}

        crm_opportunities = list(Opportunity.objects.filter(
            source_opportunity_id__isnull=False,
            is_deleted=False,
        ).select_related("owner"))
        crm_matches = {
            project.document_number: match_crm_opportunity(
                crm_opportunities,
                project_name=project.first.crm_opportunity_name,
                document_number=project.document_number,
            )
            for project in projects
        }

        products_by_code = defaultdict(list)
        for product in Product.objects.filter(kingdee_code__in=codes, is_deleted=False):
            products_by_code[_text(product.kingdee_code)].append(product)
        ambiguous_codes = sorted(code for code, matches in products_by_code.items() if len(matches) > 1)
        if ambiguous_codes:
            raise CommandError(f"以下金蝶编码匹配到多个商品：{'、'.join(ambiguous_codes[:20])}")
        product_map = {code: matches[0] for code, matches in products_by_code.items()}

        app_users = list(AppUser.objects.filter(name__in=salespeople, status="active"))
        user_map = _unique_map(app_users, lambda user: user.name)
        directory_matches = {}
        if options["sync_auth_users"]:
            try:
                _departments, employees, org_revision = organization_snapshot()
            except AuthOrgError as exc:
                raise CommandError(str(exc)) from exc
            directory_matches = _unique_map(
                [employee for employee in employees if _text(employee.get("name") or employee.get("rawName")) in salespeople],
                lambda employee: employee.get("name") or employee.get("rawName"),
            )
        else:
            org_revision = None

        existing_imports = _existing_imports(excluded_source=replace_source)
        changed_imports = [
            project.document_number
            for project in projects
            if project.document_number in existing_imports
            and existing_imports[project.document_number][1].get("fingerprint") != project.fingerprint
        ]
        if changed_imports:
            raise CommandError(
                "以下单据已导入但 Excel 内容发生变化，请先人工核对："
                + "、".join(changed_imports[:20])
            )

        pending = [project for project in projects if project.document_number not in existing_imports]
        pending_match_results = {
            project.document_number: crm_matches[project.document_number]
            for project in pending
        }
        match_status_counts = defaultdict(int)
        match_issues = []
        for project in pending:
            match = pending_match_results[project.document_number]
            match_status_counts[match.status] += 1
            if match.matched:
                continue
            match_issues.append({
                "document_number": project.document_number,
                "crm_opportunity_name": project.first.crm_opportunity_name,
                "status": match.status,
                "name_candidate_ids": [
                    row.source_opportunity_id for row in match.name_candidates
                ],
                "contract_candidate_ids": [
                    row.source_opportunity_id for row in match.contract_candidates
                ],
            })
        line_count = sum(len(project.lines) for project in projects)
        pending_line_count = sum(len(project.lines) for project in pending)
        matched_lines = sum(
            1 for project in pending for line in project.lines if line.product_code in product_map
        )
        temporary_product_keys = {
            (project.first.salesperson, line.product_code)
            for project in pending
            for line in project.lines
            if line.product_code not in product_map
        }
        type_counts = defaultdict(int)
        for project in pending:
            type_counts[project.first.order_type] += 1
        target_keys = {
            ("crm", pending_match_results[project.document_number].opportunity.id)
            for project in pending
            if pending_match_results[project.document_number].matched
        }
        prospective_owner_names = set(user_map) | set(directory_matches)
        summary = {
            "mode": "commit" if options["commit"] else "dry-run",
            "file": workbook_path.name,
            "sheet": sheet_name,
            "replace_source": replace_source or None,
            "replacement_solutions_to_remove": len(replacement_solution_ids),
            "replacement_projects_to_remove": len(replacement_created_opportunity_ids),
            "replacement_existing_projects_to_keep": len(
                replacement_opportunity_ids - replacement_created_opportunity_ids
            ),
            "projects_in_file": len(projects),
            "lines_in_file": line_count,
            "salesperson_quote_total": _json_number(
                sum((project.total for project in projects), Decimal("0"))
            ),
            "source_tax_total": _json_number(
                sum((project.source_tax_total for project in projects), Decimal("0"))
            ),
            "already_imported": len(projects) - len(pending),
            "projects_to_import": len(pending),
            "lines_to_import": pending_line_count,
            "project_groups_to_import": len(target_keys),
            "existing_projects_to_reuse": len(target_keys),
            "projects_linked_to_crm": sum(
                1 for match in pending_match_results.values() if match.matched
            ),
            "new_projects": 0,
            "match_status_counts": dict(sorted(match_status_counts.items())),
            "match_issues": len(match_issues),
            "match_issue_sample": match_issues[:20],
            "project_sales": type_counts["项目销售"],
            "product_sales": type_counts["产品销售"],
            "matched_product_lines": matched_lines,
            "unmatched_product_lines": pending_line_count - matched_lines,
            "temporary_products_to_create_at_most": len(temporary_product_keys),
            "matched_salespeople": len(salespeople & prospective_owner_names),
            "unmatched_salespeople": sorted(salespeople - prospective_owner_names),
            "org_revision": org_revision,
        }
        if not options["commit"]:
            self.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2))
            return
        if match_issues:
            sample = "、".join(
                f"{row['document_number']}（{row['status']}）"
                for row in match_issues[:20]
            )
            raise CommandError(
                f"有 {len(match_issues)} 个单据未唯一匹配 CRM 项目，未写入任何数据：{sample}"
            )

        with transaction.atomic():
            for name, employee in directory_matches.items():
                if name in user_map:
                    continue
                user, _ = AppUser.objects.update_or_create(
                    auth_user_id=_text(employee.get("userId")),
                    defaults={
                        "name": name,
                        "avatar_url": _text(employee.get("avatarUrl")),
                        "status": "active",
                    },
                )
                user_map[name] = user

            if replacement_solution_ids:
                list(
                    Solution.objects.select_for_update().filter(id__in=replacement_solution_ids)
                    .values_list("id", flat=True)
                )
                list(
                    Opportunity.objects.select_for_update().filter(id__in=replacement_opportunity_ids)
                    .values_list("id", flat=True)
                )
                Opportunity.objects.filter(id__in=replacement_created_opportunity_ids).delete()
                Solution.objects.filter(
                    id__in=replacement_solution_ids,
                ).exclude(
                    opportunity_id__in=replacement_created_opportunity_ids,
                ).delete()

            temp_products_by_key = defaultdict(list)
            for temp_product in TempProduct.objects.filter(
                kingdee_code__in=codes,
                converted=False,
            ):
                temp_products_by_key[(temp_product.created_by_id, _text(temp_product.kingdee_code))].append(
                    temp_product
                )
            temp_product_map = {
                key: matches[0]
                for key, matches in temp_products_by_key.items()
                if len(matches) == 1
            }

            reused_opportunity_ids = set()
            created_items = 0
            created_temp_products = 0
            affected_opportunity_ids = set(replacement_opportunity_ids)
            for project in pending:
                line = project.first
                linked_crm = pending_match_results[project.document_number].opportunity
                owner = user_map.get(line.salesperson)
                marker = {
                    "document_number": project.document_number,
                    "source_file": workbook_path.name,
                    "sheet": sheet_name,
                    "fingerprint": project.fingerprint,
                    "raw_order_type": line.raw_order_type,
                    "salesperson": line.salesperson,
                    "crm_classification": line.crm_classification,
                    "crm_opportunity_name": line.crm_opportunity_name,
                    "salesperson_quote_total": _json_number(project.total),
                    "source_tax_total": _json_number(project.source_tax_total),
                }
                reused_opportunity_ids.add(linked_crm.id)
                opportunity = linked_crm
                affected_opportunity_ids.add(opportunity.id)
                effective_order_type = opportunity.order_type or line.order_type

                snapshot = {
                    "id": opportunity.id,
                    "name": opportunity.name,
                    "customer_name": opportunity.customer_name,
                    "order_type": effective_order_type,
                    IMPORT_MARKER: marker,
                }
                solution = Solution.objects.create(
                    opportunity=opportunity,
                    name=project.document_number[:200],
                    bid_price=project.total if effective_order_type == "项目销售" else None,
                    classroom_configs=(
                        {"默认教室": {"count": 1, "numbers": []}}
                        if effective_order_type == "项目销售" else {}
                    ),
                    remark=f"由{workbook_path.name}导入，单据编号：{project.document_number}",
                    change_description="经营统计表导入",
                    is_current=True,
                    version_no=1,
                    review_status="approved",
                    reviewed_at=timezone.now(),
                    review_comment="经营统计表导入后自动生效",
                    created_by=owner,
                    opportunity_snapshot=snapshot,
                )
                item_rows = []
                for sort_order, item_line in enumerate(project.lines):
                    product = product_map.get(item_line.product_code)
                    temp_product = None
                    if product is None:
                        temp_key = (owner.id if owner else None, item_line.product_code)
                        temp_product = temp_product_map.get(temp_key)
                        if temp_product is None:
                            temp_marker = {
                                IMPORT_MARKER: {
                                    "source_file": workbook_path.name,
                                    "sheet": sheet_name,
                                    "product_code": item_line.product_code,
                                    "salesperson": item_line.salesperson,
                                },
                            }
                            temp_product = TempProduct.objects.create(
                                name=item_line.product_name,
                                full_name=item_line.product_name,
                                kingdee_code=item_line.product_code,
                                model=item_line.model,
                                brand=item_line.brand,
                                unit=item_line.unit or "台",
                                guide_price=item_line.tax_unit_price,
                                cost_price=item_line.a1_unit_price,
                                specs=item_line.parameter,
                                archive_parameters=(
                                    [{
                                        "scheme": item_line.parameter,
                                        "tender": item_line.parameter,
                                        "bid": item_line.parameter,
                                    }]
                                    if item_line.parameter else []
                                ),
                                internal_remark=json.dumps(temp_marker, ensure_ascii=False),
                                remark=f"由{workbook_path.name}自动创建",
                                created_by=owner,
                            )
                            temp_product_map[temp_key] = temp_product
                            created_temp_products += 1
                    match_status = "matched" if product else "temporary"
                    effective_brand = item_line.brand or (product.brand if product else "")
                    raw_snapshot = {
                        "name": item_line.product_name,
                        "model": item_line.model,
                        "brand": effective_brand,
                        "unit": item_line.unit,
                        "kingdee_code": item_line.product_code,
                        "product_attribute": item_line.product_attribute,
                        "material_attribute": item_line.material_attribute,
                        "archive_parameters": (
                            [{
                                "scheme": item_line.parameter,
                                "tender": item_line.parameter,
                                "bid": item_line.parameter,
                            }]
                            if item_line.parameter else []
                        ),
                        "a1_price": (
                            _json_number(item_line.a1_unit_price)
                            if item_line.a1_unit_price is not None else None
                        ),
                        "a0_price": (
                            _json_number(item_line.a0_unit_price)
                            if item_line.a0_unit_price is not None else None
                        ),
                        "bom_price": (
                            _json_number(item_line.bom_unit_price)
                            if item_line.bom_unit_price is not None else None
                        ),
                        "dealer_price": (
                            _json_number(item_line.recommended_factory_unit_price)
                            if item_line.recommended_factory_unit_price is not None else None
                        ),
                        "salesperson_price": _json_number(item_line.tax_unit_price),
                        "import_source": "excel",
                        "import_match_status": match_status,
                        "import_unmatched": False,
                        "source_row": item_line.row_number,
                        "source_sheet": sheet_name,
                        "_excel_import": {
                            "matched": bool(product),
                            "source_sheet": sheet_name,
                            "source_row": item_line.row_number,
                            "catalogue_price_source": "product_archive" if product else "temp_product",
                        },
                        IMPORT_MARKER: {
                            "document_number": project.document_number,
                            "source_file": workbook_path.name,
                            "account": item_line.account,
                            "order_date": item_line.order_date_text,
                            "raw_order_type": item_line.raw_order_type,
                            "salesperson": item_line.salesperson,
                            "customer_name": item_line.customer_name,
                            "tax_unit_price": _json_number(item_line.tax_unit_price),
                            "tax_total": _json_number(item_line.tax_total),
                            "salesperson_quote_total": _json_number(item_line.quote_total),
                            "material_attribute": item_line.material_attribute,
                            "product_attribute": item_line.product_attribute,
                            "currency": item_line.currency,
                            "foreign_total": _json_number(item_line.foreign_total),
                            "delivery_date": item_line.delivery_date_text,
                            "crm_classification": item_line.crm_classification,
                            "crm_opportunity_name": item_line.crm_opportunity_name,
                        },
                    }
                    if temp_product:
                        raw_snapshot["temp_product_id"] = temp_product.id
                    item_rows.append(SolutionItem(
                        solution=solution,
                        product=product,
                        snapshot_json=raw_snapshot,
                        quantity=item_line.quantity,
                        unit_price=item_line.recommended_factory_unit_price,
                        cost_price=item_line.a1_unit_price,
                        a1_unit_price=item_line.a1_unit_price,
                        a0_unit_price=(
                            item_line.a0_unit_price if item_line.a0_unit_price is not None
                            else product.a0_price if product else None
                        ),
                        bom_unit_price=(
                            item_line.bom_unit_price if item_line.bom_unit_price is not None
                            else product.bom_price if product else None
                        ),
                        dealer_unit_price=item_line.recommended_factory_unit_price,
                        actual_factory_unit_price=item_line.tax_unit_price,
                        bid_unit_price=item_line.tax_unit_price,
                        subtotal=item_line.quote_total.quantize(MONEY, rounding=ROUND_HALF_UP),
                        remark=item_line.remark,
                        sort_order=sort_order,
                        classroom_type="默认教室",
                    ))
                SolutionItem.objects.bulk_create(item_rows)
                created_items += len(item_rows)
                _recalculate(solution)
                solution.total_amount = project.total
                solution.bid_adjusted_total = project.total
                solution.save(update_fields=["bid_adjusted_total", "total_amount", "updated_at"])
                AuditLog.objects.create(
                    object_type="opportunity",
                    object_id=opportunity.id,
                    action="import_operation_statistics",
                    operator_name="系统导入",
                    after_json={
                        "solution_id": solution.id,
                        "document_number": project.document_number,
                        "item_count": len(item_rows),
                        "amount": float(project.total),
                        "source_tax_total": float(project.source_tax_total),
                    },
                    change_summary=f"从经营统计表导入单据 {project.document_number}，共 {len(item_rows)} 行产品",
                )

            for opportunity in Opportunity.objects.filter(id__in=affected_opportunity_ids):
                _refresh_opportunity_solution_totals(opportunity)

        summary.update({
            "created_projects": 0,
            "reused_projects": len(reused_opportunity_ids),
            "created_solutions": len(pending),
            "created_items": created_items,
            "created_temp_products": created_temp_products,
            "removed_solutions": len(replacement_solution_ids),
            "removed_projects": len(replacement_created_opportunity_ids),
        })
        self.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2))
        self.stdout.write(self.style.SUCCESS("经营统计表导入完成"))
