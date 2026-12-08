from django.db import migrations


PERMISSIONS = [
    ("mall.menu", "商城浏览", "menu"), ("cart.menu", "购物车", "menu"),
    ("opportunity.menu", "项目与商机", "menu"), ("opportunity.edit", "编辑商机", "action"),
    ("opportunity.delete", "删除商机", "action"), ("solution.edit", "编辑方案", "action"),
    ("solution.export", "导出方案", "action"), ("task.menu", "我的任务", "menu"),
    ("temp_product.edit", "临时产品录入", "action"), ("product.edit", "编辑商品", "action"),
    ("product.admin", "商品管理", "menu"), ("product.cost.view", "查看成本价", "field"),
    ("product.supplier.view", "查看供应商", "field"), ("product.remark.view", "查看内部备注", "field"),
    ("product.purchase.view", "查看采购周期", "field"), ("system.menu", "系统设置", "menu"),
    ("audit.menu", "审计日志", "menu"),
]


def seed(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Role = apps.get_model("maijie_mall_api", "Role")
    Category = apps.get_model("maijie_mall_api", "Category")
    ProductCatalog = apps.get_model("maijie_mall_api", "ProductCatalog")
    permissions = {}
    for order, (code, name, kind) in enumerate(PERMISSIONS):
        item, _ = Permission.objects.update_or_create(
            code=code,
            defaults={"name": name, "type": kind, "sort_order": order},
        )
        permissions[code] = item

    role_specs = {
        "admin": ("商城管理员", [code for code, _, _ in PERMISSIONS]),
        "manager": ("业务经理", [code for code, _, _ in PERMISSIONS if code not in {"system.menu"}]),
        "product_manager": ("商品管理员", [code for code, _, _ in PERMISSIONS if code.startswith("product.") or code in {"mall.menu", "temp_product.edit", "audit.menu"}]),
        "salesperson": ("业务员", ["mall.menu", "cart.menu", "opportunity.menu", "opportunity.edit", "solution.edit", "solution.export", "task.menu", "temp_product.edit", "product.edit"]),
        "viewer": ("只读用户", ["mall.menu"]),
    }
    for code, (name, codes) in role_specs.items():
        role, _ = Role.objects.update_or_create(code=code, defaults={"name": name, "status": "active"})
        role.permissions.set([permissions[item] for item in codes])

    Category.objects.get_or_create(name="未分类", defaults={"sort_order": 999})
    mall, _ = ProductCatalog.objects.get_or_create(
        code="mall",
        defaults={"name": "迈杰商城", "catalog_kind": "system", "route_path": "/mall", "sort_order": 0},
    )
    roots = [("own", "迈杰自有产品", "own"), ("partner", "合作品牌产品", "partner"), ("temp", "临时产品", "temp")]
    types = [("multimedia", "多媒体产品"), ("furniture", "家具产品"), ("software", "软件产品"), ("other", "其他产品")]
    for root_order, (code, name, scope) in enumerate(roots):
        root, _ = ProductCatalog.objects.get_or_create(
            code=code,
            defaults={"name": name, "parent": mall, "catalog_kind": "system", "product_scope": scope, "route_path": "/temp-products" if scope == "temp" else "/mall", "sort_order": root_order},
        )
        for child_order, (kind, child_name) in enumerate(types):
            ProductCatalog.objects.get_or_create(
                code=f"{scope}_{kind}",
                defaults={"name": child_name, "parent": root, "catalog_kind": "system", "product_scope": scope, "product_type": kind, "route_path": "/temp-products" if scope == "temp" else "/mall", "sort_order": child_order},
            )


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
