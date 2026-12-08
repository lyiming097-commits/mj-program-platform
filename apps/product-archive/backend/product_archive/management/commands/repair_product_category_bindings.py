import re

import psycopg

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from product_archive import views
from product_archive.models import ProductArchiveCategory, ProductArchiveProduct


LEGACY_PATH_OVERRIDES = {
    ("自制设备", "1讲台阵营", "1智能讲台系列"): ("自制设备", "智能讲台系列"),
    ("自制设备", "1讲台阵营", "4讲台配件系列"): ("自制设备", "智能讲台系列", "讲台附件产品"),
}
LEGACY_CATEGORY_NAME_ALIASES = {
    "1单板产品": "单书写板产品",
    "2推拉产品": "推拉书写板产品",
    "3大屏组合产品": "大屏组合板产品",
}


def text(value):
    return str(value or "").strip()


def product_path(product_domain, level_two, category):
    return tuple(value for value in (text(product_domain), text(level_two), text(category)) if value)


def expected_current_category_name(source_name):
    value = text(source_name)
    if value in LEGACY_CATEGORY_NAME_ALIASES:
        return LEGACY_CATEGORY_NAME_ALIASES[value]
    return re.sub(r"^\d+\s*", "", value).strip()


def map_source_category_paths(source_items, current_items):
    result = {}
    used_target_paths = set()

    def map_rows(source_rows, current_rows, source_parent=(), target_parent=()):
        for source_row in source_rows if isinstance(source_rows, list) else []:
            if not isinstance(source_row, dict):
                continue
            source_name = text(source_row.get("name"))
            expected_name = expected_current_category_name(source_name)
            matches = [
                row
                for row in current_rows if isinstance(row, dict) and text(row.get("name")) == expected_name
            ]
            if len(matches) != 1:
                source_path = (*source_parent, source_name)
                raise CommandError(
                    f"分类 {' / '.join(source_path)} 无法唯一匹配当前名称 {expected_name}"
                )
            target_row = matches[0]
            source_path = (*source_parent, source_name)
            target_path = (*target_parent, expected_name)
            if target_path in used_target_paths:
                raise CommandError(f"多个事故前分类同时匹配到 {' / '.join(target_path)}")
            used_target_paths.add(target_path)
            result[source_path] = target_path
            source_children = source_row.get("children") if isinstance(source_row.get("children"), list) else []
            target_children = target_row.get("children") if isinstance(target_row.get("children"), list) else []
            map_rows(source_children, target_children, source_path, target_path)

    map_rows(source_items, current_items)
    return result


class Command(BaseCommand):
    help = "从事故前临时数据库恢复产品分类外键；默认只读预览"

    def add_arguments(self, parser):
        parser.add_argument("--source-database", required=True, help="已恢复事故前备份的临时数据库名")
        parser.add_argument(
            "--apply",
            action="store_true",
            help="确认写入当前数据库；不传时只输出恢复预览",
        )

    @staticmethod
    def source_connection(database_name):
        config = settings.DATABASES["default"]
        if "postgresql" not in text(config.get("ENGINE")):
            raise CommandError("分类恢复命令只支持 PostgreSQL")
        return psycopg.connect(
            dbname=database_name,
            user=config.get("USER"),
            password=config.get("PASSWORD"),
            host=config.get("HOST"),
            port=config.get("PORT"),
        )

    def read_source(self, database_name):
        try:
            with self.source_connection(database_name) as source:
                with source.cursor() as cursor:
                    cursor.execute(
                        "SELECT items FROM product_archive_category_tree WHERE key = 'default'"
                    )
                    row = cursor.fetchone()
                    if row is None or not isinstance(row[0], list):
                        raise CommandError("事故前数据库没有有效分类树")
                    source_categories = row[0]
                    cursor.execute(
                        """
                        SELECT code, kingdee_code, product_domain, level_two, category
                        FROM product_archive_product
                        ORDER BY kingdee_code NULLS LAST, id
                        """
                    )
                    source_products = []
                    for legacy_code, kingdee_code, product_domain, level_two, category in cursor.fetchall():
                        canonical_code = text(kingdee_code)
                        legacy_code = text(legacy_code)
                        if not canonical_code and not re.match(r"^(?:SRC|PROD)-", legacy_code, re.IGNORECASE):
                            canonical_code = legacy_code
                        source_products.append((canonical_code, product_domain, level_two, category))
        except psycopg.Error as exc:
            raise CommandError(f"无法读取事故前数据库：{exc}") from exc
        return source_categories, source_products

    def build_plan(self, source_categories, source_products):
        current_categories = views.current_category_tree_items()
        target_path_by_source_path = map_source_category_paths(source_categories, current_categories)
        target_path_by_source_path.update(LEGACY_PATH_OVERRIDES)

        category_by_path = {
            views.category_record_path(row): row
            for row in ProductArchiveCategory.objects.select_related("parent", "parent__parent")
        }
        # Match snapshots by the sole business code. Historical SRC/PROD
        # identifiers are never interpreted as Kingdee codes.
        products_by_code = {
            product.kingdee_code: product
            for product in ProductArchiveProduct.objects.select_related("category_node").order_by("kingdee_code", "pk")
            if text(product.kingdee_code)
        }
        source_codes = {text(row[0]) for row in source_products}
        current_only_codes = sorted(set(products_by_code) - source_codes)
        missing_products = []
        unresolved = []
        changes = []

        for code, product_domain, level_two, category in source_products:
            code = text(code)
            product = products_by_code.get(code)
            if product is None:
                missing_products.append(code)
                continue
            source_path = product_path(product_domain, level_two, category)
            target_path = target_path_by_source_path.get(source_path)
            if target_path is None and source_path in category_by_path:
                target_path = source_path
            target_category = category_by_path.get(target_path)
            if target_category is None:
                unresolved.append((code, source_path, target_path or ()))
                continue
            current_path = views.product_category_path(product)
            if product.category_node_id != target_category.pk or current_path != target_path:
                changes.append((product, target_category, target_path))

        if missing_products:
            raise CommandError(
                f"当前数据库缺少事故前产品 {len(missing_products)} 条：{'、'.join(missing_products[:10])}"
            )
        if current_only_codes:
            raise CommandError(
                f"当前数据库存在事故前备份没有的产品 {len(current_only_codes)} 条：{'、'.join(current_only_codes[:10])}"
            )
        if unresolved:
            examples = [
                f"{code}：{' / '.join(source_path) or '-'}"
                for code, source_path, _ in unresolved[:10]
            ]
            raise CommandError(
                f"仍有 {len(unresolved)} 条产品无法确定分类：{'；'.join(examples)}"
            )
        return changes

    def handle(self, *args, **options):
        source_categories, source_products = self.read_source(options["source_database"])
        changes = self.build_plan(source_categories, source_products)
        self.stdout.write(
            f"事故前产品 {len(source_products)} 条，待恢复分类关联 {len(changes)} 条，无法匹配 0 条"
        )
        if not options["apply"]:
            self.stdout.write(self.style.WARNING("当前为只读预览；确认后增加 --apply 执行"))
            return

        with transaction.atomic():
            locked_products = {
                product.kingdee_code: product
                for product in ProductArchiveProduct.objects.select_for_update().filter(
                    kingdee_code__in=[product.kingdee_code for product, _, _ in changes]
                )
            }
            updated = 0
            for original, category, target_path in changes:
                product = locked_products.get(original.kingdee_code)
                if product is None:
                    raise CommandError(f"产品 {original.kingdee_code} 在恢复过程中被删除，已回滚")
                if views.apply_category_path_to_product(product, target_path, category):
                    updated += 1
        self.stdout.write(self.style.SUCCESS(f"已恢复 {updated} 条产品分类关联"))
