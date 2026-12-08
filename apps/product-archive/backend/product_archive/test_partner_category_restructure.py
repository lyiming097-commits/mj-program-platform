import importlib
from copy import deepcopy
from types import SimpleNamespace

from django.apps import apps
from django.db import connection, transaction
from django.test import TestCase
from django.utils import timezone

from . import models, views


migration = importlib.import_module("product_archive.migrations.0088_partner_equipment_category_restructure")


class PartnerCategoryRestructureTests(TestCase):
    def setUp(self):
        self.original_tree = [{"id": "partner", "name": "合作设备", "children": [
            {"id": "display", "name": "显示类产品", "children": [
                {"id": "touch", "name": "触控一体机", "children": [{"id": "inch86", "name": "86寸"}]},
                {"id": "old-display", "name": "历史显示类型", "children": [{"id": "old-size", "name": "旧尺寸"}]},
            ]},
            {"id": "network", "name": "网络类产品", "children": [{"id": "old-network", "name": "旧网络"}]},
            {"id": "recording", "name": "录播类产品", "children": [{"id": "old-recording", "name": "旧录播"}]},
            {"id": "audio", "name": "音频类产品", "children": []},
            {"id": "ai", "name": "人工智能教室产品", "children": [{"id": "ai-third", "name": "人工智能设备"}]},
        ]}, {"id": "other", "name": "其他设备", "children": [{"id": "other-child", "name": "其他分类"}]}]
        with transaction.atomic():
            views.synchronize_category_records(self.original_tree)
        self.active = self.product("active", "old-size")
        self.recycled = self.product("recycled", "old-display", deleted_at=timezone.now())
        self.matched = self.product("matched", "inch86")
        self.ai = self.product("ai", "ai-third")
        self.network = self.product("network", "old-network", deleted_at=timezone.now())
        self.recording = self.product("recording", "old-recording")
        self.audio = self.product("audio", "audio")
        self.other = self.product("other", "other-child")
        importlib.import_module("product_archive.migrations.0087_default_categories").initialize_defaults(
            apps, SimpleNamespace(connection=connection),
        )
        models.ProductArchiveHistory.objects.all().delete()

    def product(self, name, category_key, **extra):
        node = models.ProductArchiveCategory.objects.get(key=category_key)
        path = views.category_record_path(node)
        values = (*path, "", "", "", "")[:4]
        payload = {
            "name": name, **dict(zip(migration.PAYLOAD_KEYS, values)),
            "priceInfo": {"bomPrice": "123.45", "a1Approved": "250"},
            "coverImage": "/files/product_archive/product_images/preserved.png",
            "documentUrls": {"manual": "https://example.com/manual.pdf"},
            views.PRODUCT_DELETE_LINK_SNAPSHOT_KEY: {"parameters": ["keep"], "certificates": ["keep-cert"]},
        }
        return models.ProductArchiveProduct.objects.create(
            name=name, category_node=node, payload=payload,
            **dict(zip(migration.PRODUCT_FIELDS, values)), **extra,
        )

    def run_migration(self, **kwargs):
        with transaction.atomic():
            migration.restructure_partner_equipment(apps, SimpleNamespace(connection=connection), **kwargs)

    def snapshot(self, model):
        return list(model.objects.order_by("pk").values())

    def category_path(self, product):
        product.refresh_from_db()
        return views.product_category_path(product)

    def assert_defaults(self, rows, level=1):
        self.assertEqual(rows[-1]["name"], "默认分类")
        self.assertTrue(rows[-1]["isDefault"])
        self.assertEqual(sum(row["name"] == "默认分类" for row in rows), 1)
        if level < 4:
            for row in rows:
                self.assert_defaults(row["children"], level + 1)

    def add_related_records(self):
        parameter = models.ProductArchiveParameter.objects.create(code="keep-parameter", bid="共有参数")
        models.ProductArchiveProductParameter.objects.create(
            code="keep-binding", product=self.active, source_parameter=parameter, bid="保留参数",
        )
        certificate = models.ProductArchiveCertificate.objects.create(
            code="keep-cert", name="保留证书", product_ids=[self.active.pk], owner_product_id=self.active.pk,
        )
        models.ProductArchiveCertificateProduct.objects.create(certificate=certificate, product=self.active, is_owner=True)
        commodity = models.ProductArchiveCommodity.objects.create(
            name="保留商品", short_name="保留", representative_product=self.active,
        )
        models.ProductArchiveCommodityProduct.objects.create(commodity=commodity, product=self.active)
        material = models.ProductArchiveBaseBomMaterial.objects.create(material_code="keep-material", material_name="保留物料")
        bom = models.ProductArchiveStandardBom.objects.create(product=self.active, remark="BOM 不变")
        models.ProductArchiveStandardBomNode.objects.create(bom=bom, material=material, quantity=2)
        group = models.ProductArchiveProductOptionalGroup.objects.create(product=self.active, name="保留选配")
        models.ProductArchiveProductOptionalItem.objects.create(group=group, option_product=self.ai)
        models.ProductArchivePriceModification.objects.create(product=self.active, remarks={"modification": {"text": "价格草稿保留"}})
        related = (models.ProductArchiveParameter, models.ProductArchiveProductParameter,
                   models.ProductArchiveCertificate, models.ProductArchiveCertificateProduct,
                   models.ProductArchiveCommodity, models.ProductArchiveCommodityProduct,
                   models.ProductArchiveBaseBomMaterial, models.ProductArchiveStandardBom,
                   models.ProductArchiveStandardBomNode, models.ProductArchiveProductOptionalGroup,
                   models.ProductArchiveProductOptionalItem, models.ProductArchivePriceModification)
        return {model: self.snapshot(model) for model in related}

    def test_exact_structure_stable_ids_and_product_materials_survive(self):
        related = self.add_related_records()
        before = {row["id"]: row for row in self.snapshot(models.ProductArchiveProduct)}
        old_nodes = {row.key: row.pk for row in models.ProductArchiveCategory.objects.all()}
        other_categories = list(models.ProductArchiveCategory.objects.filter(
            key__in=("other", "other-child"),
        ).order_by("pk").values())
        ai_categories = list(models.ProductArchiveCategory.objects.filter(
            key__in=("ai", "ai-third"),
        ).order_by("pk").values())
        self.run_migration()
        root = models.ProductArchiveCategory.objects.get(key="partner")
        self.assertEqual(root.pk, old_nodes["partner"])
        self.assertEqual(list(root.children.order_by("sort_order").values_list("name", flat=True)),
                         ["显示类", "音频类", "录播类", "网络类", "人工智能教室产品", "默认分类"])
        for name, old_key, third in (("显示类", "display", migration.TARGET_BRANCHES[0][2]),
                                      ("音频类", "audio", migration.TARGET_BRANCHES[1][2]),
                                      ("录播类", "recording", migration.TARGET_BRANCHES[2][2]),
                                      ("网络类", "network", migration.TARGET_BRANCHES[3][2])):
            branch = root.children.get(name=name)
            self.assertEqual(branch.pk, old_nodes[old_key])
            self.assertEqual(list(branch.children.order_by("sort_order").values_list("name", flat=True)),
                             [row[0] for row in third] + ["默认分类"])
            for third_name, fourth_names in third:
                self.assertEqual(list(branch.children.get(name=third_name).children.order_by("sort_order").values_list("name", flat=True)),
                                 list(fourth_names) + ["默认分类"])
        self.assertEqual(models.ProductArchiveCategory.objects.get(key="touch").pk, old_nodes["touch"])
        self.assertEqual(models.ProductArchiveCategory.objects.get(key="inch86").pk, old_nodes["inch86"])
        self.assertEqual(self.category_path(self.active), ("合作设备", "显示类", "默认分类"))
        self.assertEqual(self.category_path(self.recycled), ("合作设备", "显示类", "默认分类"))
        self.assertEqual(self.category_path(self.matched), ("合作设备", "显示类", "触控一体机", "86寸"))
        self.assertEqual(self.category_path(self.network), ("合作设备", "网络类", "默认分类"))
        self.assertEqual(self.category_path(self.recording), ("合作设备", "录播类", "默认分类"))
        self.assertEqual(self.category_path(self.audio), ("合作设备", "音频类"))
        self.assertEqual(self.category_path(self.ai), ("合作设备", "人工智能教室产品", "人工智能设备"))
        self.assertEqual(models.ProductArchiveProduct.objects.count(), len(before))
        changed_fields = {*migration.PRODUCT_FIELDS, "category_node_id", "payload", "updated_at"}
        for row in self.snapshot(models.ProductArchiveProduct):
            old = before[row["id"]]
            self.assertEqual({key: value for key, value in row.items() if key not in changed_fields},
                             {key: value for key, value in old.items() if key not in changed_fields})
            self.assertEqual({key: value for key, value in row["payload"].items() if key not in migration.PAYLOAD_KEYS},
                             {key: value for key, value in old["payload"].items() if key not in migration.PAYLOAD_KEYS})
        for product in (self.other, self.ai):
            self.assertEqual(models.ProductArchiveProduct.objects.values().get(pk=product.pk), before[product.pk])
        self.assertEqual(list(models.ProductArchiveCategory.objects.filter(key__in=("other", "other-child")).order_by("pk").values()),
                         other_categories)
        # AI stays after the four requested branches, retaining all contents and IDs.
        ai_now = list(models.ProductArchiveCategory.objects.filter(key__in=("ai", "ai-third")).order_by("pk").values())
        self.assertEqual(ai_now, ai_categories)
        for model, snapshot in related.items():
            self.assertEqual(self.snapshot(model), snapshot, model.__name__)
        tree = models.ProductArchiveCategoryTree.objects.get(key="default").items
        self.assert_defaults(tree)
        self.assertEqual(tree, views.category_tree_from_records())
        self.assertEqual(models.ProductArchiveHistory.objects.filter(action="合作设备分类调整").count(), 6)

    def test_rerun_does_not_change_rows_revisions_or_duplicate_history(self):
        self.run_migration()
        targets = (models.ProductArchiveProduct, models.ProductArchiveCategory, models.ProductArchiveCategoryTree,
                   models.ProductArchiveConfigurationRevision, models.ProductArchiveHistory)
        snapshots = {model: self.snapshot(model) for model in targets}
        self.run_migration()
        for model, snapshot in snapshots.items():
            self.assertEqual(self.snapshot(model), snapshot, model.__name__)

    def test_removed_media_stops_atomically_and_matching_media_is_kept(self):
        removed = models.ProductArchiveCategory.objects.get(key="old-display")
        removed.introduction_media = {"videos": [{"id": "a" * 32, "path": f"category_media/{removed.pk}/{'a' * 32}.mp4"}]}
        removed.save()
        targets = (models.ProductArchiveProduct, models.ProductArchiveCategory, models.ProductArchiveCategoryTree,
                   models.ProductArchiveConfigurationRevision, models.ProductArchiveHistory)
        snapshots = {model: self.snapshot(model) for model in targets}
        with self.assertRaisesMessage(RuntimeError, "仍有介绍资料"):
            self.run_migration()
        for model, snapshot in snapshots.items():
            self.assertEqual(self.snapshot(model), snapshot)
        removed.introduction_media = {"video": None, "videos": [], "files": []}
        removed.save()
        matching = models.ProductArchiveCategory.objects.get(key="touch")
        matching.introduction_media = {"videos": [{"id": "b" * 32, "title": "保留视频",
                                                  "path": f"category_media/{matching.pk}/{'b' * 32}.mp4"}]}
        matching.save()
        media = deepcopy(matching.introduction_media)
        self.run_migration()
        matching.refresh_from_db()
        self.assertEqual(matching.introduction_media, media)
        from .category_media import category_media_payload
        self.assertEqual(category_media_payload(matching)["videos"][0]["url"],
                         f"/api/product-archive/categories/{matching.pk}/media/videos/{'b' * 32}/")

    def test_explicit_ai_removal_moves_product_to_root_default_without_recycling(self):
        self.run_migration(preserve_artificial_intelligence=False)
        self.assertEqual(self.category_path(self.ai), ("合作设备", "默认分类"))
        self.assertIsNone(self.ai.deleted_at)
        self.assertFalse(models.ProductArchiveCategory.objects.filter(key__in=("ai", "ai-third")).exists())

    def test_unbound_recycled_historical_path_moves_to_nearest_default(self):
        models.ProductArchiveProduct.objects.filter(pk=self.recycled.pk).update(category_node=None, level_four="已删除尺寸")
        self.run_migration()
        self.assertEqual(self.category_path(self.recycled), ("合作设备", "显示类", "默认分类"))
        self.assertIsNotNone(self.recycled.deleted_at)

    def test_conflicting_old_and_new_second_names_stop_atomically(self):
        models.ProductArchiveCategory.objects.create(key="duplicate-display", name="显示类", level=2,
                                                   parent=models.ProductArchiveCategory.objects.get(key="partner"))
        before = self.snapshot(models.ProductArchiveCategory)
        with self.assertRaisesMessage(RuntimeError, "重名映射"):
            self.run_migration()
        self.assertEqual(self.snapshot(models.ProductArchiveCategory), before)

    def test_no_partner_catalog_is_a_noop(self):
        models.ProductArchiveProduct.objects.all().delete()
        models.ProductArchiveCategory.objects.all().delete()
        models.ProductArchiveCategoryTree.objects.all().delete()
        before = self.snapshot(models.ProductArchiveConfigurationRevision)
        self.run_migration()
        self.assertFalse(models.ProductArchiveCategory.objects.exists())
        self.assertFalse(models.ProductArchiveCategoryTree.objects.exists())
        self.assertEqual(self.snapshot(models.ProductArchiveConfigurationRevision), before)
