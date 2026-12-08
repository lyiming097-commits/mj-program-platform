from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import SimpleNamespace

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from product_archive import views
from product_archive.models import ProductArchiveProduct


PRICE_NUMERIC_FIELDS = (
    "a0Factor",
    "a1Factor",
    "salespersonFactor",
    "dealerFactor",
    "budgetFactor",
    "marketFactor",
    "bomPrice",
    "a1Approved",
)
PRICE_TEXT_FIELDS = (
    "bomLink",
    "costDescription",
)
PRICE_FIELDS = (*PRICE_NUMERIC_FIELDS, *PRICE_TEXT_FIELDS)
FIELD_LABELS = {
    "a0Factor": "A0系数",
    "a1Factor": "A1系数",
    "salespersonFactor": "业务员系数",
    "dealerFactor": "经销商系数",
    "budgetFactor": "预算系数",
    "marketFactor": "市场参考系数",
    "bomPrice": "BOM价格",
    "a1Approved": "A1手工价",
    "bomLink": "BOM链接",
    "costDescription": "成本说明",
}
HEADER_ALIASES = {
    "code": {"金蝶代码d", "金蝶代码", "金蝶编码"},
    "a0Factor": {"a0系数"},
    "a1Factor": {"a1系数"},
    "salespersonFactor": {"业务员系数", "销售员系数"},
    "dealerFactor": {"经销商系数"},
    "budgetFactor": {"预算系数"},
    "marketFactor": {"市场参考系数"},
    "bomPrice": {"bom价格", "bom价"},
    "a1Approved": {"a1手工价", "a1价格（核准）", "a1价（核准）", "a1价格"},
    "bomLink": {"bom链接", "bom地址"},
    "costDescription": {"成本说明", "成本描述"},
}
REQUIRED_FIELDS = ("code", *PRICE_FIELDS)
PLACEHOLDER_CODES = {"暂无", "无", "-", "--"}
TEXT_PLACEHOLDERS = {"0", "0.0", "暂无", "无", "-", "--"}
MAX_COST_DESCRIPTION_LENGTH = 10000


def normalized_header(value):
    return "".join(str(value or "").replace("\n", "").replace("\r", "").split()).strip().casefold()


def cell_is_blank(value):
    if value is None:
        return True
    return isinstance(value, str) and not value.strip()


def cell_text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def text_cell_is_placeholder(value):
    return cell_text(value).casefold() in TEXT_PLACEHOLDERS


def value_is_present(value):
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def json_number(value):
    number = float(value)
    if not number == number or number in {float("inf"), float("-inf")}:
        raise ValueError("数值必须是有限数字")
    return int(number) if number.is_integer() else number


def parse_number(value, row_number, label):
    if isinstance(value, bool):
        raise CommandError(f"第{row_number}行{label}不是有效数字")
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise CommandError(f"第{row_number}行{label}不是有效数字") from None
    if not number.is_finite() or abs(number) > Decimal("1000000000000"):
        raise CommandError(f"第{row_number}行{label}超出可接受范围")
    return json_number(number)


def merge_duplicate_rows(rows):
    merged = {}
    for row in rows:
        code = row["code"]
        current = merged.setdefault(code, {"code": code, "rowNumbers": [], "values": {}})
        current["rowNumbers"].append(row["rowNumber"])
        for field, value in row["values"].items():
            if field not in current["values"]:
                current["values"][field] = value
                continue
            if current["values"][field] != value:
                rows_text = ", ".join(str(item) for item in current["rowNumbers"])
                raise CommandError(
                    f"金蝶代码 {code} 在第{rows_text}行的{FIELD_LABELS[field]}值不一致，已停止导入"
                )
    return list(merged.values())


class Command(BaseCommand):
    help = "按金蝶代码补充产品档案价格信息和BOM链接；默认只读预览"

    def add_arguments(self, parser):
        parser.add_argument("xlsx", help="产品清单.xlsx 文件路径")
        parser.add_argument(
            "--confirm",
            "--apply",
            dest="confirm",
            action="store_true",
            help="确认写入数据库；不传时只输出预览",
        )
        parser.add_argument("--operator-id", default="system-product-price-import")
        parser.add_argument("--operator-name", default="产品价格清单导入")

    def read_rows(self, path):
        try:
            from openpyxl import load_workbook

            workbook = load_workbook(path, data_only=True, read_only=True)
        except Exception as exc:
            raise CommandError(f"Excel 文件无法读取：{exc}") from exc

        if "数据" in workbook.sheetnames:
            worksheet = workbook["数据"]
        else:
            worksheet = workbook.active

        header_row_number = None
        header_values = None
        for row_number, row in enumerate(worksheet.iter_rows(min_row=1, max_row=10, values_only=True), start=1):
            normalized = {normalized_header(value) for value in row if not cell_is_blank(value)}
            if normalized.intersection(HEADER_ALIASES["code"]):
                header_row_number = row_number
                header_values = row
                break
        if header_row_number is None:
            raise CommandError("Excel 中找不到金蝶代码表头")

        columns = {}
        for index, value in enumerate(header_values):
            header = normalized_header(value)
            for field, aliases in HEADER_ALIASES.items():
                if header in aliases:
                    if field in columns:
                        raise CommandError(f"Excel 中重复出现{FIELD_LABELS.get(field, '金蝶代码')}表头")
                    columns[field] = index
                    break
        missing = [field for field in REQUIRED_FIELDS if field not in columns]
        if missing:
            labels = ["金蝶代码" if field == "code" else FIELD_LABELS[field] for field in missing]
            raise CommandError("Excel 缺少必要列：" + "、".join(labels))

        rows = []
        for row_number, row in enumerate(
            worksheet.iter_rows(min_row=header_row_number + 1, values_only=True),
            start=header_row_number + 1,
        ):
            raw_code = row[columns["code"]] if columns["code"] < len(row) else None
            code = cell_text(raw_code)
            if not code or code.casefold() in {item.casefold() for item in PLACEHOLDER_CODES}:
                continue
            values = {}
            for field in PRICE_FIELDS:
                column = columns[field]
                value = row[column] if column < len(row) else None
                if cell_is_blank(value) or (
                    field in PRICE_TEXT_FIELDS and text_cell_is_placeholder(value)
                ):
                    continue
                label = FIELD_LABELS[field]
                if field in PRICE_NUMERIC_FIELDS:
                    values[field] = parse_number(value, row_number, label)
                elif field == "bomLink":
                    try:
                        values[field] = views.normalize_optional_resource_url(value)
                    except ValueError as exc:
                        raise CommandError(f"第{row_number}行{label}无效：{exc}") from exc
                else:
                    value_text = cell_text(value)
                    if len(value_text) > MAX_COST_DESCRIPTION_LENGTH:
                        raise CommandError(f"第{row_number}行{label}不能超过{MAX_COST_DESCRIPTION_LENGTH}个字符")
                    values[field] = value_text
            rows.append({"rowNumber": row_number, "code": code, "values": values})
        return rows

    @staticmethod
    def products_by_kingdee_code():
        result = defaultdict(list)
        products = ProductArchiveProduct.objects.filter(deleted_at__isnull=True).order_by("pk")
        for product in products:
            payload = product.payload if isinstance(product.payload, dict) else {}
            code = views.product_kingdee_code(product, payload)
            if code:
                result[code.casefold()].append(product)
        return result

    def build_plan(self, rows):
        grouped_rows = merge_duplicate_rows(rows)
        products_by_code = self.products_by_kingdee_code()
        stats = Counter()
        plan = []
        unmatched = []
        ambiguous = []
        matched_codes = []

        for row in grouped_rows:
            matches = products_by_code.get(row["code"].casefold(), [])
            if not matches:
                unmatched.append(row["code"])
                continue
            if len(matches) != 1:
                ambiguous.append((row["code"], [str(item.pk) for item in matches]))
                continue
            product = matches[0]
            matched_codes.append(row["code"])
            payload = product.payload if isinstance(product.payload, dict) else {}
            price_info = payload.get("priceInfo") if isinstance(payload.get("priceInfo"), dict) else {}
            changes = {}
            for field in PRICE_FIELDS:
                excel_value = row["values"].get(field)
                if not value_is_present(excel_value):
                    stats[f"{field}.blank"] += 1
                elif value_is_present(price_info.get(field)):
                    stats[f"{field}.keep"] += 1
                else:
                    stats[f"{field}.fill"] += 1
                    changes[field] = excel_value
            plan.append({"productId": product.pk, "kingdeeCode": row["code"], "changes": changes})

        return {
            "rows": rows,
            "groupedRows": grouped_rows,
            "plan": plan,
            "stats": stats,
            "matchedCodes": matched_codes,
            "unmatched": unmatched,
            "ambiguous": ambiguous,
        }

    def write_plan(self, plan, options):
        request = SimpleNamespace(
            auth_user_id=str(options["operator_id"] or "").strip(),
            auth_user_name=str(options["operator_name"] or "").strip(),
        )
        applied = Counter()
        changed_products = 0
        with transaction.atomic():
            locked_products = {
                product.pk: product
                for product in ProductArchiveProduct.objects.select_for_update().filter(
                    pk__in=[item["productId"] for item in plan["plan"]],
                    deleted_at__isnull=True,
                ).order_by("pk")
            }
            if len(locked_products) != len(plan["plan"]):
                raise CommandError("写入期间有匹配产品被删除或移入回收站，整批已回滚；请重新预览")
            for entry in plan["plan"]:
                product = locked_products[entry["productId"]]
                payload = dict(product.payload or {})
                price_info = payload.get("priceInfo") if isinstance(payload.get("priceInfo"), dict) else {}
                price_info = dict(price_info)
                before = views.unfiltered_product_payload(product)
                actual_changes = {}
                for field, value in entry["changes"].items():
                    if value_is_present(price_info.get(field)):
                        continue
                    price_info[field] = value
                    actual_changes[field] = value
                    applied[field] += 1
                if not actual_changes:
                    continue
                payload["priceInfo"] = price_info
                product.payload = payload
                product.save(update_fields=["payload", "updated_at"])
                views.record_product_bom_price_change(
                    request,
                    product,
                    before,
                    views.unfiltered_product_payload(product),
                )
                views.record_archive_mutation(
                    request,
                    "product",
                    product,
                    "Excel补充价格信息",
                    before=before,
                    after=views.unfiltered_product_payload(product),
                )
                changed_products += 1
        return changed_products, applied

    def handle(self, *args, **options):
        path = Path(options["xlsx"]).expanduser().resolve()
        if not path.is_file():
            raise CommandError(f"Excel 文件不存在：{path}")
        rows = self.read_rows(path)
        if not rows:
            raise CommandError("Excel 中没有可处理的金蝶代码")
        plan = self.build_plan(rows)
        if plan["ambiguous"]:
            details = "；".join(f"{code}（{','.join(ids)}）" for code, ids in plan["ambiguous"][:10])
            raise CommandError("以下金蝶代码对应多个在用产品，已停止导入：" + details)

        self.stdout.write(
            f"预览：读取 {len(rows)} 行，去重后 {len(plan['groupedRows'])} 个代码，"
            f"匹配在用产品 {len(plan['matchedCodes'])} 个，未匹配 {len(plan['unmatched'])} 个。"
        )
        if plan["unmatched"]:
            self.stdout.write("未匹配代码（已跳过）：" + "、".join(plan["unmatched"]))
        self.stdout.write("参考价列由系统自动计算：忽略，不读取、不写入。")
        for field in PRICE_FIELDS:
            label = FIELD_LABELS[field]
            self.stdout.write(
                f"{label}：补写 {plan['stats'][f'{field}.fill']}，"
                f"保留已有 {plan['stats'][f'{field}.keep']}，Excel空白 {plan['stats'][f'{field}.blank']}。"
            )

        if not options["confirm"]:
            self.stdout.write(self.style.WARNING("当前为只读预览；确认无误后传入 --confirm 才会写入数据库。"))
            return

        changed_products, applied = self.write_plan(plan, options)
        self.stdout.write(self.style.SUCCESS(
            f"导入完成：更新 {changed_products} 个产品；实际补写 "
            + "、".join(f"{FIELD_LABELS[field]} {applied[field]}" for field in PRICE_FIELDS)
            + "。已有值和系统参考价均未覆盖。"
        ))
