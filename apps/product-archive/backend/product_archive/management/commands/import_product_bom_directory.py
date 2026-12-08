from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from product_archive import views
from product_archive.models import ProductArchiveProduct, ProductArchiveStandardBom


class Command(BaseCommand):
    help = "按文件名金蝶代码批量导入目录中的产品BOM XLS或XLSX"

    def add_arguments(self, parser):
        parser.add_argument("directory", help="包含按金蝶代码命名的XLS或XLSX目录")
        parser.add_argument("--confirm", action="store_true", help="确认写入；不传时只校验")
        parser.add_argument("--operator-id", default="system-bom-import")
        parser.add_argument("--operator-name", default="BOM批量导入")
        parser.add_argument(
            "--material-name-override",
            action="append",
            default=[],
            metavar="CODE=NAME",
            help="统一指定物料代码的名称，可重复传入",
        )

    @staticmethod
    def parse_overrides(raw_values):
        result = {}
        for raw_value in raw_values:
            code, separator, name = str(raw_value or "").partition("=")
            code = code.strip().upper()
            name = name.strip()
            if not separator or not code or not name:
                raise CommandError("物料名称覆盖必须使用 CODE=NAME 格式")
            result[code] = name
        return result

    @staticmethod
    def parse_file(path, overrides):
        with path.open("rb") as handle:
            rows = views.standard_bom_import_rows_from_upload(File(handle, name=path.name))
        for row in rows:
            override = overrides.get(row["material_code"])
            if not override:
                continue
            row["material_name"] = override
            row["material_full_name"] = override
            row["source_fields"]["物料名称"] = override
            row["source_fields"]["物料全称"] = override
        return rows

    def handle(self, *args, **options):
        directory = Path(options["directory"]).expanduser().resolve()
        if not directory.is_dir():
            raise CommandError(f"BOM目录不存在：{directory}")
        files = sorted(
            (
                path
                for path in directory.iterdir()
                if path.is_file() and path.suffix.lower() in {".xls", ".xlsx"}
            ),
            key=lambda path: path.name.casefold(),
        )
        if not files:
            raise CommandError("BOM目录中没有XLS或XLSX文件")

        overrides = self.parse_overrides(options["material_name_override"])
        products_by_kingdee = {
            str(product.kingdee_code or "").strip().upper(): product
            for product in ProductArchiveProduct.objects.filter(
                deleted_at__isnull=True,
                kingdee_code__isnull=False,
            )
            if str(product.kingdee_code or "").strip()
        }
        parsed = []
        skipped = []
        total_nodes = 0
        material_values = defaultdict(lambda: defaultdict(set))
        material_labels = {
            "material_name": "物料名称",
            "material_spec": "物料规格",
            "material_category": "物料分类",
            "supply_type": "来源类型",
            "unit": "单位",
            "workshop_process": "车间工艺",
            **{
                field: label
                for field, label, _max_length, _uppercase
                in views.STANDARD_BOM_IMPORT_MATERIAL_TEXT_FIELDS
            },
            **dict(views.STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS),
        }
        for path in files:
            kingdee_code = path.stem.strip().upper()
            product = products_by_kingdee.get(kingdee_code)
            if product is None:
                skipped.append(kingdee_code)
                continue
            try:
                rows = self.parse_file(path, overrides)
                plan = views.build_standard_bom_import_plan(product, rows)
            except (OSError, ValueError) as exc:
                raise CommandError(f"{path.name}解析失败：{exc}") from exc
            if plan["has_errors"]:
                errors = []
                for row in rows:
                    if row["errors"]:
                        errors.append(f"第{row['row_number']}行：{'；'.join(row['errors'])}")
                    if len(errors) >= 10:
                        break
                raise CommandError(f"{path.name}校验失败：{' | '.join(errors)}")
            parsed.append((path, product, rows))
            total_nodes += len(rows)
            for row in rows:
                for field, label in material_labels.items():
                    value = row.get(field)
                    if views.standard_bom_material_field_present(field, value):
                        material_values[row["material_code"]][label].add(
                            views.standard_bom_material_field_text(field, value)
                        )

        cross_file_conflicts = []
        for material_code, fields in sorted(material_values.items()):
            for label, values in fields.items():
                if len(values) > 1:
                    cross_file_conflicts.append(
                        f"{material_code}的{label}不一致：{' / '.join(sorted(values))}"
                    )
        if cross_file_conflicts:
            raise CommandError("跨文件物料资料冲突：" + "；".join(cross_file_conflicts[:20]))

        if not parsed:
            raise CommandError("没有能匹配现有产品的BOM文件")
        self.stdout.write(
            f"校验完成：匹配 {len(parsed)} 份，节点 {total_nodes} 条，跳过 {len(skipped)} 份。"
        )
        if skipped:
            self.stdout.write("未匹配金蝶代码：" + "、".join(skipped))
        if not options["confirm"]:
            self.stdout.write(self.style.WARNING("当前为只读校验；传入 --confirm 后才会写入数据库。"))
            return

        request = SimpleNamespace(
            auth_user_id=str(options["operator_id"] or "").strip(),
            auth_user_name=str(options["operator_name"] or "").strip(),
        )
        imported_nodes = 0
        changed_materials = 0
        with transaction.atomic():
            for path, product, rows in parsed:
                locked_product = ProductArchiveProduct.objects.select_for_update().get(pk=product.pk)
                bom, _created = ProductArchiveStandardBom.objects.select_for_update().get_or_create(
                    product=locked_product,
                    defaults={
                        "created_by": request.auth_user_id,
                        "created_by_name": request.auth_user_name,
                    },
                )
                plan = views.build_standard_bom_import_plan(locked_product, rows, lock=True)
                if plan["has_errors"]:
                    raise CommandError(f"{path.name}写入前校验失败，整批已回滚")
                result = views.apply_standard_bom_import_plan(request, bom, plan)
                bom.updated_by = request.auth_user_id
                bom.updated_by_name = request.auth_user_name
                bom.save(update_fields=["updated_by", "updated_by_name", "updated_at"])
                imported_nodes += result["nodeCount"]
                changed_materials += result["changedMaterialCount"]

        self.stdout.write(self.style.SUCCESS(
            f"导入完成：产品BOM {len(parsed)} 份，节点 {imported_nodes} 条，"
            f"本次新增或更新物料 {changed_materials} 次，跳过未匹配文件 {len(skipped)} 份。"
        ))
