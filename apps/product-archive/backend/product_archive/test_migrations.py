from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.core.management.color import no_style
from django.test import TransactionTestCase
from django.utils import timezone
from decimal import Decimal


LATEST_PRODUCT_ARCHIVE_MIGRATION = (
    "product_archive",
    "0066_product_size_image",
)


def migrate_for_historical_test(target):
    """Move to an old schema without undoing the destructive identity rewrite.

    Migration 0046 intentionally cannot restore the discarded product identity
    aliases. Historical tests still need to start from the latest test schema
    and visit earlier schemas, so only that migration's data reverse is made a
    no-op in this test helper. Migration 0047 still restores the old columns
    while rolling back the schema.
    """
    executor = MigrationExecutor(connection)
    identity_migration = executor.loader.disk_migrations.get(
        ("product_archive", "0046_migrate_product_primary_key_relations"),
    )
    if identity_migration is not None:
        for operation in identity_migration.operations:
            if getattr(operation, "reverse_code", None) is not None:
                operation.reverse_code = lambda apps, schema_editor: None
    executor.migrate([target])
    return executor.loader.project_state([target]).apps


def restore_latest_product_archive_schema():
    """Discard synthetic historical rows before returning to today's schema."""
    with connection.constraint_checks_disabled():
        with connection.cursor() as cursor:
            table_names = [
                table_name
                for table_name in connection.introspection.table_names(cursor)
                if table_name.startswith("product_archive_")
            ]
            statements = connection.ops.sql_flush(
                no_style(),
                table_names,
                reset_sequences=True,
                allow_cascade=connection.vendor != "sqlite",
            )
            for statement in statements:
                cursor.execute(statement)
    return migrate_for_historical_test(LATEST_PRODUCT_ARCHIVE_MIGRATION)


class ProductIntegrityMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0009_sensitive_words")
    migrate_to = ("product_archive", "0010_product_integrity")
    migrate_latest = LATEST_PRODUCT_ARCHIVE_MIGRATION
    backup_key = "_migration0010CertificateBindingCleanup"

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_certificate_binding_case_normalization_round_trip(self):
        old_apps = self.migrate(self.migrate_from)
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        Certificate = old_apps.get_model("product_archive", "ProductArchiveCertificate")
        Product.objects.create(code="Product-Canonical", name="Canonical product", payload={})
        Certificate.objects.create(
            code="CERT-CASE",
            name="Case variant",
            product_ids=["product-canonical"],
            owner_product_id="PRODUCT-CANONICAL",
            payload={
                "id": "CERT-CASE",
                "productIds": ["product-canonical"],
                "ownerProductId": "PRODUCT-CANONICAL",
                "note": "preserve",
            },
        )
        Certificate.objects.create(
            code="CERT-PAYLOAD-ONLY",
            name="Payload normalization only",
            product_ids=["Product-Canonical"],
            owner_product_id="Product-Canonical",
            payload={"id": "CERT-PAYLOAD-ONLY", "note": "keys were absent"},
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedCertificate = new_apps.get_model("product_archive", "ProductArchiveCertificate")
        Binding = new_apps.get_model("product_archive", "ProductArchiveCertificateProduct")
        case_certificate = MigratedCertificate.objects.get(code="CERT-CASE")
        self.assertEqual(case_certificate.product_ids, ["Product-Canonical"])
        self.assertEqual(case_certificate.owner_product_id, "Product-Canonical")
        self.assertEqual(case_certificate.payload.get("productIds"), ["Product-Canonical"])
        self.assertEqual(case_certificate.payload.get("ownerProductId"), "Product-Canonical")
        self.assertIn(self.backup_key, case_certificate.payload)
        self.assertEqual(
            list(Binding.objects.filter(certificate_id="CERT-CASE").values_list("product_id", "is_owner", "sort_order")),
            [("Product-Canonical", True, 0)],
        )
        payload_only = MigratedCertificate.objects.get(code="CERT-PAYLOAD-ONLY")
        self.assertIn(self.backup_key, payload_only.payload)
        self.assertEqual(payload_only.payload.get("productIds"), ["Product-Canonical"])
        self.assertEqual(payload_only.payload.get("ownerProductId"), "Product-Canonical")

        restored_apps = self.migrate(self.migrate_from)
        RestoredCertificate = restored_apps.get_model("product_archive", "ProductArchiveCertificate")
        restored_case = RestoredCertificate.objects.get(code="CERT-CASE")
        self.assertEqual(restored_case.product_ids, ["product-canonical"])
        self.assertEqual(restored_case.owner_product_id, "PRODUCT-CANONICAL")
        self.assertEqual(restored_case.payload, {
            "id": "CERT-CASE",
            "productIds": ["product-canonical"],
            "ownerProductId": "PRODUCT-CANONICAL",
            "note": "preserve",
        })
        restored_payload_only = RestoredCertificate.objects.get(code="CERT-PAYLOAD-ONLY")
        self.assertEqual(restored_payload_only.product_ids, ["Product-Canonical"])
        self.assertEqual(restored_payload_only.owner_product_id, "Product-Canonical")
        self.assertEqual(
            restored_payload_only.payload,
            {"id": "CERT-PAYLOAD-ONLY", "note": "keys were absent"},
        )


class RelationalProductCategoryMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0035_product_price_info_fields")
    migrate_to = ("product_archive", "0036_relational_product_categories")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_category_tree_is_split_into_rows_and_products_bind_to_stable_ids(self):
        old_apps = self.migrate(self.migrate_from)
        CategoryTree = old_apps.get_model("product_archive", "ProductArchiveCategoryTree")
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        CategoryTree.objects.create(
            key="default",
            items=[{
                "id": "DOMAIN-A",
                "name": "Domain A",
                "children": [{
                    "id": "LEVEL-A",
                    "name": "Level A",
                    "children": [{"id": "CATEGORY-A", "name": "Category A"}],
                }],
            }],
        )
        root_product = Product.objects.create(
            code="P-CATEGORY-ROOT-MIGRATION",
            product_domain="Domain A",
        )
        leaf_product = Product.objects.create(
            code="P-CATEGORY-LEAF-MIGRATION",
            product_domain="Domain A",
            level_two="Level A",
            category="Category A",
        )
        unmatched_product = Product.objects.create(
            code="P-CATEGORY-UNMATCHED-MIGRATION",
            product_domain="Missing",
        )

        new_apps = self.migrate(self.migrate_to)
        Category = new_apps.get_model("product_archive", "ProductArchiveCategory")
        MigratedProduct = new_apps.get_model("product_archive", "ProductArchiveProduct")
        categories = {row.key: row for row in Category.objects.all()}

        self.assertEqual(set(categories), {"DOMAIN-A", "LEVEL-A", "CATEGORY-A"})
        self.assertEqual(categories["DOMAIN-A"].parent_id, None)
        self.assertEqual(categories["LEVEL-A"].parent_id, categories["DOMAIN-A"].pk)
        self.assertEqual(categories["CATEGORY-A"].parent_id, categories["LEVEL-A"].pk)
        self.assertEqual(
            MigratedProduct.objects.get(pk=root_product.pk).category_node_id,
            categories["DOMAIN-A"].pk,
        )
        self.assertEqual(
            MigratedProduct.objects.get(pk=leaf_product.pk).category_node_id,
            categories["CATEGORY-A"].pk,
        )
        self.assertIsNone(
            MigratedProduct.objects.get(pk=unmatched_product.pk).category_node_id
        )


class ProductIdentityCleanupMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0040_base_bom_gross_weight_defaults")
    migrate_to = ("product_archive", "0041_product_identity_cleanup")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_canonical_kingdee_code_is_promoted_and_identity_aliases_are_removed(self):
        old_apps = self.migrate(self.migrate_from)
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        Product.objects.create(
            code="LEGACY-IDENTITY-1",
            payload={
                "code": "KD-FROM-CODE",
                "sourceKingdee": "KD-FROM-SOURCE",
                "sourceProductId": 123,
                "name": "历史产品",
            },
        )
        Product.objects.create(
            code="CANONICAL-IDENTITY-2",
            kingdee_code="KD-CANONICAL",
            payload={"sourceKingdee": "KD-SHOULD-NOT-WIN"},
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedProduct = new_apps.get_model("product_archive", "ProductArchiveProduct")
        legacy = MigratedProduct.objects.get(code="LEGACY-IDENTITY-1")
        canonical = MigratedProduct.objects.get(code="CANONICAL-IDENTITY-2")

        self.assertEqual(legacy.kingdee_code, "KD-FROM-CODE")
        self.assertEqual(canonical.kingdee_code, "KD-CANONICAL")
        for product in (legacy, canonical):
            self.assertNotIn("id", product.payload)
            self.assertNotIn("code", product.payload)
            self.assertNotIn("sourceKingdee", product.payload)
            self.assertNotIn("sourceProductId", product.payload)


class StandardBomStructureMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0022_base_bom_maintenance_permission")
    migrate_to = ("product_archive", "0025_remove_standard_bom_stop_explosion")
    migrate_latest = LATEST_PRODUCT_ARCHIVE_MIGRATION

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_existing_flat_bindings_seed_single_standard_bom(self):
        old_apps = self.migrate(self.migrate_from)
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        Material = old_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        Binding = old_apps.get_model("product_archive", "ProductArchiveProductBomMaterial")
        product = Product.objects.create(
            code="P-MIGRATE-BOM",
            name="迁移产品",
            product_domain="自制设备",
        )
        material = Material.objects.create(
            material_code="MIGRATE-BOM-PART",
            material_name="迁移外购件",
            material_category="通用件",
            supply_type="外购",
        )
        Binding.objects.create(
            product_id=product.code,
            material_id=material.pk,
            quantity="2.5000",
            sort_order=1,
        )

        new_apps = self.migrate(self.migrate_to)
        Bom = new_apps.get_model("product_archive", "ProductArchiveStandardBom")
        Node = new_apps.get_model("product_archive", "ProductArchiveStandardBomNode")
        bom = Bom.objects.get(product_id=product.code)
        node = Node.objects.get(bom_id=bom.pk)

        self.assertEqual(node.material_id, material.pk)
        self.assertEqual(node.node_type, "purchased")
        self.assertEqual(str(node.quantity), "2.5000")
        self.assertNotIn("stop_explosion", [field.name for field in Node._meta.get_fields()])

    def test_multiple_legacy_records_keep_active_structure(self):
        legacy_apps = self.migrate(("product_archive", "0023_standard_bom_structure"))
        Product = legacy_apps.get_model("product_archive", "ProductArchiveProduct")
        Material = legacy_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        LegacyBom = legacy_apps.get_model("product_archive", "ProductArchiveStandardBomVersion")
        LegacyNode = legacy_apps.get_model("product_archive", "ProductArchiveStandardBomNode")
        product = Product.objects.create(
            code="P-MIGRATE-SELECT",
            name="迁移选择产品",
            product_domain="自制设备",
        )
        active_material = Material.objects.create(
            material_code="MIGRATE-ACTIVE-PART",
            material_name="应保留物料",
            supply_type="自制",
        )
        draft_material = Material.objects.create(
            material_code="MIGRATE-DRAFT-PART",
            material_name="应删除物料",
            supply_type="自制",
        )
        active_bom = LegacyBom.objects.create(
            product_id=product.code,
            version_code="ACTIVE",
            name="应保留",
            status="active",
        )
        draft_bom = LegacyBom.objects.create(
            product_id=product.code,
            version_code="DRAFT",
            name="应删除",
            status="draft",
        )
        LegacyNode.objects.create(
            version_id=active_bom.pk,
            material_id=active_material.pk,
            node_type="part",
            quantity="2.0000",
        )
        LegacyNode.objects.create(
            version_id=draft_bom.pk,
            material_id=draft_material.pk,
            node_type="part",
            quantity="9.0000",
        )

        new_apps = self.migrate(self.migrate_to)
        Bom = new_apps.get_model("product_archive", "ProductArchiveStandardBom")
        Node = new_apps.get_model("product_archive", "ProductArchiveStandardBomNode")
        bom = Bom.objects.get(product_id=product.code)
        node = Node.objects.get(bom_id=bom.pk)

        self.assertEqual(bom.pk, active_bom.pk)
        self.assertEqual(Bom.objects.filter(product_id=product.code).count(), 1)
        self.assertEqual(node.material_id, active_material.pk)
        self.assertEqual(str(node.quantity), "2.0000")


class BaseBomChoiceMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0026_standard_bom_import_fields")
    migrate_to = ("product_archive", "0027_update_base_bom_choices")
    migrate_latest = LATEST_PRODUCT_ARCHIVE_MIGRATION

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_old_material_choices_and_import_source_are_normalized(self):
        old_apps = self.migrate(self.migrate_from)
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        Material = old_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        Bom = old_apps.get_model("product_archive", "ProductArchiveStandardBom")
        Node = old_apps.get_model("product_archive", "ProductArchiveStandardBomNode")

        product = Product.objects.create(
            code="P-MIGRATE-CHOICES",
            name="选项迁移产品",
            product_domain="自制设备",
        )
        material_ids = []
        for index, category in enumerate(("标准件", "通用件", "专用件"), start=1):
            material = Material.objects.create(
                material_code=f"MIGRATE-CHOICE-{index}",
                material_name=f"迁移物料{index}",
                material_category=category,
                supply_type="委外加工" if index == 1 else "自制",
            )
            material_ids.append(material.pk)
        untouched = Material.objects.create(
            material_code="MIGRATE-CHOICE-BLANK",
            material_name="未分类物料",
            material_category="",
            supply_type="外购",
        )
        bom = Bom.objects.create(product_id=product.code)
        node = Node.objects.create(
            bom_id=bom.pk,
            material_id=material_ids[0],
            material_property="委外加工",
            source_payload={"物料属性": "委外加工", "备注": "保留内容"},
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedMaterial = new_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        MigratedNode = new_apps.get_model("product_archive", "ProductArchiveStandardBomNode")

        self.assertEqual(
            list(
                MigratedMaterial.objects.filter(pk__in=material_ids)
                .order_by("pk")
                .values_list("material_category", flat=True)
            ),
            ["零件", "零件", "零件"],
        )
        self.assertEqual(MigratedMaterial.objects.get(pk=material_ids[0]).supply_type, "委外")
        migrated_untouched = MigratedMaterial.objects.get(pk=untouched.pk)
        self.assertEqual(migrated_untouched.material_category, "")
        self.assertEqual(migrated_untouched.supply_type, "外购")
        migrated_node = MigratedNode.objects.get(pk=node.pk)
        self.assertEqual(migrated_node.material_property, "委外")
        self.assertEqual(migrated_node.source_payload["物料属性"], "委外")
        self.assertEqual(migrated_node.source_payload["备注"], "保留内容")


class BaseBomWorkshopProcessMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0028_remove_base_bom_weight_volume")
    migrate_to = ("product_archive", "0029_merge_base_bom_workshop_process")
    migrate_latest = LATEST_PRODUCT_ARCHIVE_MIGRATION

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_workshop_and_process_steps_are_merged_into_one_choice(self):
        old_apps = self.migrate(self.migrate_from)
        Material = old_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        laser = Material.objects.create(
            material_code="MIGRATE-WORKSHOP-LASER",
            material_name="激光件",
            workshop="钣金",
            process_steps=["激光", "折弯"],
        )
        whiteboard = Material.objects.create(
            material_code="MIGRATE-WORKSHOP-WHITEBOARD",
            material_name="白板件",
            workshop="白板",
            process_steps=[],
        )
        unknown = Material.objects.create(
            material_code="MIGRATE-WORKSHOP-UNKNOWN",
            material_name="未知工艺件",
            workshop="其他车间",
            process_steps=["其他工序"],
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedMaterial = new_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        field_names = {field.name for field in MigratedMaterial._meta.get_fields()}
        self.assertEqual(MigratedMaterial.objects.get(pk=laser.pk).workshop_process, "钣金激光")
        self.assertEqual(MigratedMaterial.objects.get(pk=whiteboard.pk).workshop_process, "白板")
        self.assertEqual(MigratedMaterial.objects.get(pk=unknown.pk).workshop_process, "")
        self.assertNotIn("workshop", field_names)
        self.assertNotIn("process_steps", field_names)

        restored_apps = self.migrate(self.migrate_from)
        RestoredMaterial = restored_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        restored_laser = RestoredMaterial.objects.get(pk=laser.pk)
        self.assertEqual(restored_laser.workshop, "钣金")
        self.assertEqual(restored_laser.process_steps, ["激光"])


class BaseBomRecycleStatusMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0029_merge_base_bom_workshop_process")
    migrate_to = ("product_archive", "0030_bind_base_bom_status_to_recycle_bin")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_material_status_is_normalized_to_recycle_state(self):
        old_apps = self.migrate(self.migrate_from)
        Material = old_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        discarded = Material.objects.create(
            material_code="MIGRATE-RECYCLE-DISCARDED",
            material_name="原废弃物料",
            material_status="废弃",
        )
        recycled = Material.objects.create(
            material_code="MIGRATE-RECYCLE-ACTIVE",
            material_name="回收站内启用物料",
            material_status="启用",
            deleted_at=timezone.now(),
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedMaterial = new_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        migrated_discarded = MigratedMaterial.objects.get(pk=discarded.pk)
        migrated_recycled = MigratedMaterial.objects.get(pk=recycled.pk)

        self.assertIsNotNone(migrated_discarded.deleted_at)
        self.assertEqual(migrated_discarded.material_status, "废弃")
        self.assertIsNotNone(migrated_recycled.deleted_at)
        self.assertEqual(migrated_recycled.material_status, "废弃")


class BaseBomWorkshopProcessSequenceMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0031_base_bom_material_extended_fields")
    migrate_to = ("product_archive", "0032_base_bom_workshop_process_sequence")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_single_process_values_are_migrated_to_ordered_lists(self):
        old_apps = self.migrate(self.migrate_from)
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        Material = old_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        Bom = old_apps.get_model("product_archive", "ProductArchiveStandardBom")
        Node = old_apps.get_model("product_archive", "ProductArchiveStandardBomNode")
        product = Product.objects.create(code="P-MIGRATE-PROCESS-SEQUENCE", name="工艺迁移产品")
        values = ("钣金激光", "喷塑", "电子", "装配")
        materials = [
            Material.objects.create(
                material_code=f"MIGRATE-PROCESS-{index}",
                material_name=f"工艺迁移物料{index}",
                workshop_process=value,
            )
            for index, value in enumerate(values, start=1)
        ]
        bom = Bom.objects.create(product_id=product.code)
        node = Node.objects.create(
            bom_id=bom.pk,
            material_id=materials[0].pk,
            node_type="part",
            quantity="1",
            source_payload={"车间工艺": "钣金激光", "备注": "保留"},
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedMaterial = new_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        MigratedNode = new_apps.get_model("product_archive", "ProductArchiveStandardBomNode")
        self.assertEqual(
            list(MigratedMaterial.objects.order_by("pk").values_list("workshop_process", flat=True)),
            [["钣金下料"], ["钣金喷塑"], [], ["装配"]],
        )
        self.assertEqual(
            MigratedMaterial._meta.get_field("workshop_process").get_internal_type(),
            "JSONField",
        )
        self.assertEqual(MigratedNode.objects.get(pk=node.pk).source_payload["车间工艺"], "钣金下料")

        restored_apps = self.migrate(self.migrate_from)
        RestoredMaterial = restored_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        RestoredNode = restored_apps.get_model("product_archive", "ProductArchiveStandardBomNode")
        self.assertEqual(RestoredMaterial.objects.get(pk=materials[0].pk).workshop_process, "钣金激光")
        self.assertEqual(RestoredNode.objects.get(pk=node.pk).source_payload["车间工艺"], "钣金激光")


class BaseBomGrossWeightMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0039_product_package_measurement_fields")
    migrate_to = ("product_archive", "0040_base_bom_gross_weight_defaults")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_missing_and_obvious_outlier_gross_weights_are_repaired(self):
        old_apps = self.migrate(self.migrate_from)
        Material = old_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        missing = Material.objects.create(
            material_code="MIGRATE-WEIGHT-MISSING",
            material_name="缺失毛重",
            net_weight="1.234567",
        )
        outlier = Material.objects.create(
            material_code="MIGRATE-WEIGHT-OUTLIER",
            material_name="异常毛重",
            net_weight="0.001083",
            gross_weight="0.014079",
        )
        manual = Material.objects.create(
            material_code="MIGRATE-WEIGHT-MANUAL",
            material_name="保留人工毛重",
            net_weight="4.68",
            gross_weight="6.90781",
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedMaterial = new_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        missing = MigratedMaterial.objects.get(pk=missing.pk)
        outlier = MigratedMaterial.objects.get(pk=outlier.pk)
        manual = MigratedMaterial.objects.get(pk=manual.pk)

        self.assertEqual(missing.gross_weight, Decimal("1.604937"))
        self.assertEqual(outlier.gross_weight, Decimal("0.001408"))
        self.assertEqual(manual.gross_weight, Decimal("6.907810"))
        self.assertEqual(missing.updated_by_name, "系统自动修复")


class UnifiedProductBomSourceMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0047_remove_product_internal_code")
    migrate_to = ("product_archive", "0048_unify_product_bom_source")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_legacy_binding_and_combination_move_to_standard_bom_material(self):
        old_apps = self.migrate(self.migrate_from)
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        Material = old_apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
        Binding = old_apps.get_model("product_archive", "ProductArchiveProductBomMaterial")
        Combination = old_apps.get_model("product_archive", "ProductArchiveProductBomCombination")
        CombinationItem = old_apps.get_model(
            "product_archive",
            "ProductArchiveProductBomCombinationItem",
        )

        product = Product.objects.create(
            kingdee_code="MIGRATE-UNIFIED-BOM",
            name="统一产品BOM迁移",
            product_domain="自制设备",
        )
        material = Material.objects.create(
            material_code="MIGRATE-UNIFIED-MATERIAL",
            material_name="统一迁移物料",
            material_category="零件",
            supply_type="外购",
        )
        binding = Binding.objects.create(
            product_id=product.pk,
            material_id=material.pk,
            quantity="2.5000",
            sort_order=1,
        )
        combination = Combination.objects.create(
            product_id=product.pk,
            name="历史组合",
        )
        combination_item = CombinationItem.objects.create(
            combination_id=combination.pk,
            binding_id=binding.pk,
            quantity="1.5000",
        )

        new_apps = self.migrate(self.migrate_to)
        Bom = new_apps.get_model("product_archive", "ProductArchiveStandardBom")
        Node = new_apps.get_model("product_archive", "ProductArchiveStandardBomNode")
        MigratedCombinationItem = new_apps.get_model(
            "product_archive",
            "ProductArchiveProductBomCombinationItem",
        )
        bom = Bom.objects.get(product_id=product.pk)
        node = Node.objects.get(bom_id=bom.pk, material_id=material.pk)
        migrated_item = MigratedCombinationItem.objects.get(pk=combination_item.pk)

        self.assertEqual(node.node_type, "purchased")
        self.assertEqual(node.quantity, Decimal("2.500000"))
        self.assertEqual(migrated_item.material_id, material.pk)
        self.assertEqual(migrated_item.quantity, Decimal("1.5000"))
        with self.assertRaises(LookupError):
            new_apps.get_model("product_archive", "ProductArchiveProductBomMaterial")


class UnifiedBomPermissionMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0050_product_optional_groups")
    migrate_to = ("product_archive", "0051_unify_bom_permissions")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_maintenance_scopes_become_administrator_scopes(self):
        old_apps = self.migrate(self.migrate_from)
        LegacyPermission = old_apps.get_model(
            "product_archive",
            "ProductArchiveBaseBomMaintenancePermission",
        )
        LegacyPermission.objects.create(
            key="default",
            scopes={
                "departments": [{"id": "D-BOM", "includeSubDepartments": True}],
                "employees": [{"id": "U-BOM"}],
            },
            updated_by="U-ADMIN",
        )

        new_apps = self.migrate(self.migrate_to)
        Permission = new_apps.get_model("product_archive", "ProductArchiveBomPermission")
        permission = Permission.objects.get(key="default")

        self.assertEqual(permission.administrator_scopes["employees"][0]["id"], "U-BOM")
        self.assertTrue(permission.administrator_scopes["departments"][0]["includeSubDepartments"])
        self.assertEqual(permission.viewer_scopes, {})
        self.assertEqual(permission.updated_by, "U-ADMIN")


class ProductOtherInformationFieldMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0051_unify_bom_permissions")
    migrate_to = ("product_archive", "0052_product_other_information_fields")
    other_info_fields = {
        "hasDebuggingFee",
        "debuggingFee",
        "hasInstallationFee",
        "installationFee",
    }

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_existing_domain_and_permission_settings_inherit_price_access(self):
        old_apps = self.migrate(self.migrate_from)
        DomainConfig = old_apps.get_model(
            "product_archive",
            "ProductArchiveDomainFieldConfig",
        )
        PermissionGroup = old_apps.get_model(
            "product_archive",
            "ProductArchiveFieldPermissionGroup",
        )
        DomainConfig.objects.create(
            key="default",
            items={
                "Price Domain": ["name", "priceInfo.a1Approved"],
                "Hidden Domain": ["name"],
            },
        )
        PermissionGroup.objects.create(
            name="Existing price group",
            scopes={},
            field_permissions={
                "priceInfo.a1Approved": "readonly",
                "priceInfo.dealerApproved": "edit",
            },
            payload={
                "domainFieldPermissions": {
                    "Price Domain": {"priceInfo.a1Approved": "readonly"},
                    "Hidden Domain": {"name": "readonly"},
                },
            },
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedDomainConfig = new_apps.get_model(
            "product_archive",
            "ProductArchiveDomainFieldConfig",
        )
        MigratedPermissionGroup = new_apps.get_model(
            "product_archive",
            "ProductArchiveFieldPermissionGroup",
        )
        config = MigratedDomainConfig.objects.get(key="default").items
        group = MigratedPermissionGroup.objects.get(name="Existing price group")

        self.assertTrue(self.other_info_fields.issubset(config["Price Domain"]))
        self.assertTrue(self.other_info_fields.isdisjoint(config["Hidden Domain"]))
        self.assertEqual(
            {group.field_permissions[key] for key in self.other_info_fields},
            {"edit"},
        )
        self.assertEqual(
            {
                group.payload["domainFieldPermissions"]["Price Domain"][key]
                for key in self.other_info_fields
            },
            {"readonly"},
        )
        self.assertEqual(
            {
                group.payload["domainFieldPermissions"]["Hidden Domain"][key]
                for key in self.other_info_fields
            },
            {"hidden"},
        )


class CommodityRepresentativeProductMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0055_rename_product_attribute_star")
    migrate_to = ("product_archive", "0056_commodity_representative_product")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_existing_commodities_use_first_active_product_as_representative(self):
        old_apps = self.migrate(self.migrate_from)
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        Commodity = old_apps.get_model("product_archive", "ProductArchiveCommodity")
        Binding = old_apps.get_model("product_archive", "ProductArchiveCommodityProduct")
        first = Product.objects.create(kingdee_code="MIGRATE-REPRESENTATIVE-A")
        second = Product.objects.create(kingdee_code="MIGRATE-REPRESENTATIVE-B")
        ignored = Product.objects.create(kingdee_code="MIGRATE-REPRESENTATIVE-INACTIVE")
        commodity = Commodity.objects.create(short_name="迁移商品", name="迁移商品名称")
        Binding.objects.create(
            commodity_id=commodity.pk,
            product_id=ignored.pk,
            sort_order=0,
            is_active=False,
        )
        Binding.objects.create(
            commodity_id=commodity.pk,
            product_id=second.pk,
            sort_order=2,
            is_active=True,
        )
        Binding.objects.create(
            commodity_id=commodity.pk,
            product_id=first.pk,
            sort_order=1,
            is_active=True,
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedCommodity = new_apps.get_model(
            "product_archive",
            "ProductArchiveCommodity",
        )
        migrated = MigratedCommodity.objects.get(pk=commodity.pk)

        self.assertEqual(migrated.representative_product_id, first.pk)


class SalespersonPriceTierMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0056_commodity_representative_product")
    migrate_to = ("product_archive", "0057_salesperson_price_tier")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_existing_prices_and_permissions_gain_a_neutral_salesperson_tier(self):
        old_apps = self.migrate(self.migrate_from)
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        DomainConfig = old_apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
        PermissionGroup = old_apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

        product = Product.objects.create(
            kingdee_code="PRICE-MIGRATION-1",
            payload={
                "priceInfo": {
                    "a1Approved": 800,
                    "dealerFactor": 0.7,
                    "dealerApproved": 1200,
                    "salespersonAuto": 999,
                }
            },
        )
        preserved = Product.objects.create(
            kingdee_code="PRICE-MIGRATION-2",
            payload={
                "priceInfo": {
                    "a1Approved": 500,
                    "salespersonFactor": 0.8,
                    "salespersonApproved": 700,
                }
            },
        )
        DomainConfig.objects.update_or_create(
            key="default",
            defaults={
                "items": {
                    "Price Domain": [
                        "priceInfo.a1Approved",
                        "priceInfo.dealerFactor",
                        "priceInfo.dealerAuto",
                        "priceInfo.dealerApproved",
                    ],
                    "No Price Domain": ["name"],
                },
            },
        )
        PermissionGroup.objects.create(
            name="价格组",
            field_permissions={
                "priceInfo.dealerFactor": "readonly",
                "priceInfo.dealerAuto": "readonly",
                "priceInfo.dealerApproved": "edit",
            },
            payload={
                "domainFieldPermissions": {
                    "Price Domain": {
                        "priceInfo.dealerFactor": "edit",
                        "priceInfo.dealerAuto": "readonly",
                        "priceInfo.dealerApproved": "readonly",
                    },
                    "No Price Domain": {"name": "readonly"},
                }
            },
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedProduct = new_apps.get_model("product_archive", "ProductArchiveProduct")
        MigratedDomainConfig = new_apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
        MigratedPermissionGroup = new_apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

        migrated_price = MigratedProduct.objects.get(pk=product.pk).payload["priceInfo"]
        self.assertEqual(migrated_price["salespersonFactor"], 1)
        self.assertEqual(migrated_price["salespersonApproved"], 800)
        self.assertNotIn("salespersonAuto", migrated_price)
        preserved_price = MigratedProduct.objects.get(pk=preserved.pk).payload["priceInfo"]
        self.assertEqual(preserved_price["salespersonFactor"], 0.8)
        self.assertEqual(preserved_price["salespersonApproved"], 700)

        config = MigratedDomainConfig.objects.get(key="default").items
        self.assertLess(
            config["Price Domain"].index("priceInfo.salespersonApproved"),
            config["Price Domain"].index("priceInfo.dealerApproved"),
        )
        self.assertNotIn("priceInfo.salespersonApproved", config["No Price Domain"])

        group = MigratedPermissionGroup.objects.get(name="价格组")
        self.assertEqual(group.field_permissions["priceInfo.salespersonFactor"], "readonly")
        self.assertEqual(group.field_permissions["priceInfo.salespersonAuto"], "readonly")
        self.assertEqual(group.field_permissions["priceInfo.salespersonApproved"], "edit")
        domain_permissions = group.payload["domainFieldPermissions"]
        self.assertEqual(domain_permissions["Price Domain"]["priceInfo.salespersonFactor"], "edit")
        self.assertEqual(domain_permissions["Price Domain"]["priceInfo.salespersonApproved"], "readonly")
        self.assertEqual(domain_permissions["No Price Domain"]["priceInfo.salespersonApproved"], "hidden")


class SingleApprovedPriceAndBudgetTierMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0058_price_review_preferences")
    migrate_to = ("product_archive", "0059_single_approved_price_and_budget_tier")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_price_data_and_permission_configuration_are_migrated(self):
        old_apps = self.migrate(self.migrate_from)
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        DomainConfig = old_apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
        PermissionGroup = old_apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")
        Preference = old_apps.get_model("product_archive", "ProductArchivePriceReviewPreference")

        product = Product.objects.create(
            kingdee_code="PRICE-CHAIN-MIGRATION",
            payload={
                "priceInfo": {
                    "bomPrice": 100,
                    "a0Factor": 0.6,
                    "a0Approved": 999,
                    "a1Factor": 0.8,
                    "a1Approved": "",
                    "salespersonApproved": 300,
                    "dealerApproved": 400,
                    "marketApproved": 500,
                    "a1Auto": 12345,
                }
            },
        )
        preserved = Product.objects.create(
            kingdee_code="PRICE-CHAIN-PRESERVED",
            payload={"priceInfo": {"a1Approved": 888, "budgetFactor": 0.7}},
        )
        DomainConfig.objects.update_or_create(
            key="default",
            defaults={
                "items": {
                    "Price Domain": [
                        "name",
                        "priceInfo.dealerAuto",
                        "priceInfo.dealerApproved",
                        "priceInfo.marketFactor",
                        "priceInfo.marketAuto",
                        "priceInfo.marketApproved",
                    ],
                }
            },
        )
        PermissionGroup.objects.create(
            name="价格迁移组",
            field_permissions={
                "priceInfo.dealerApproved": "edit",
                "priceInfo.marketFactor": "edit",
                "priceInfo.marketAuto": "edit",
            },
            payload={
                "domainFieldPermissions": {
                    "Price Domain": {
                        "priceInfo.marketFactor": "readonly",
                        "priceInfo.marketAuto": "readonly",
                        "priceInfo.marketApproved": "readonly",
                    }
                }
            },
        )
        Preference.objects.create(
            user_id="PRICE-USER",
            hidden_fields=["priceInfo.a0Approved", "priceInfo.marketAuto"],
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedProduct = new_apps.get_model("product_archive", "ProductArchiveProduct")
        MigratedDomainConfig = new_apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
        MigratedPermissionGroup = new_apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")
        MigratedPreference = new_apps.get_model("product_archive", "ProductArchivePriceReviewPreference")

        price_info = MigratedProduct.objects.get(pk=product.pk).payload["priceInfo"]
        self.assertEqual(price_info["a1Approved"], 220)
        self.assertEqual(price_info["budgetFactor"], 1)
        self.assertTrue({"a0Approved", "salespersonApproved", "dealerApproved", "marketApproved"}.isdisjoint(price_info))
        self.assertNotIn("a1Auto", price_info)
        preserved_price = MigratedProduct.objects.get(pk=preserved.pk).payload["priceInfo"]
        self.assertEqual(preserved_price["a1Approved"], 888)
        self.assertEqual(preserved_price["budgetFactor"], 0.7)

        fields = MigratedDomainConfig.objects.get(key="default").items["Price Domain"]
        self.assertIn("priceInfo.budgetFactor", fields)
        self.assertIn("priceInfo.budgetAuto", fields)
        self.assertTrue({"priceInfo.dealerApproved", "priceInfo.marketApproved"}.isdisjoint(fields))

        group = MigratedPermissionGroup.objects.get(name="价格迁移组")
        self.assertEqual(group.field_permissions["priceInfo.budgetFactor"], "edit")
        self.assertEqual(group.field_permissions["priceInfo.budgetAuto"], "readonly")
        domain_permissions = group.payload["domainFieldPermissions"]["Price Domain"]
        self.assertEqual(domain_permissions["priceInfo.budgetFactor"], "readonly")
        self.assertEqual(domain_permissions["priceInfo.budgetAuto"], "readonly")
        self.assertTrue({"priceInfo.marketApproved"}.isdisjoint(domain_permissions))
        self.assertEqual(
            MigratedPreference.objects.get(user_id="PRICE-USER").hidden_fields,
            ["priceInfo.marketAuto"],
        )


class BomPriceChangeNotesMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0062_price_factor_defaults")
    migrate_to = ("product_archive", "0063_bom_price_change_notes")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_existing_single_notes_are_preserved_as_append_only_records(self):
        old_apps = self.migrate(self.migrate_from)
        Product = old_apps.get_model("product_archive", "ProductArchiveProduct")
        PriceChange = old_apps.get_model("product_archive", "ProductArchiveBomPriceChange")
        product = Product.objects.create(
            kingdee_code="BOM-NOTE-MIGRATION",
            name="BOM说明迁移产品",
        )
        change = PriceChange.objects.create(
            product_id=product.pk,
            previous_price=Decimal("100.00"),
            current_price=Decimal("125.00"),
            delta_amount=Decimal("25.00"),
            changed_by="U-PRICE-EDITOR",
            changed_by_name="价格操作人",
            change_note="已有变化说明",
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedChange = new_apps.get_model("product_archive", "ProductArchiveBomPriceChange")
        PriceChangeNote = new_apps.get_model("product_archive", "ProductArchiveBomPriceChangeNote")
        note = PriceChangeNote.objects.get(change_id=change.pk)

        self.assertEqual(note.content, "已有变化说明")
        self.assertEqual(note.created_by, "U-PRICE-EDITOR")
        self.assertEqual(note.created_by_name, "价格操作人")
        self.assertNotIn("change_note", {field.name for field in MigratedChange._meta.get_fields()})


class CommodityAttributeLabelsMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0063_bom_price_change_notes")
    migrate_to = ("product_archive", "0064_commodity_attribute_labels")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_traffic_commodities_are_renamed_and_new_choice_is_available(self):
        old_apps = self.migrate(self.migrate_from)
        Commodity = old_apps.get_model(
            "product_archive",
            "ProductArchiveCommodity",
        )
        commodity = Commodity.objects.create(
            key="commodity-attribute-migration",
            short_name="属性迁移商品",
            name="属性迁移商品",
            commodity_attribute="流量商品",
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedCommodity = new_apps.get_model(
            "product_archive",
            "ProductArchiveCommodity",
        )
        migrated = MigratedCommodity.objects.get(pk=commodity.pk)
        choices = MigratedCommodity._meta.get_field("commodity_attribute").choices

        self.assertEqual(migrated.commodity_attribute, "性价比王")
        self.assertEqual(
            [value for value, _label in choices],
            ["经济型商品", "普通商品", "推荐商品", "性价比王", "明星商品"],
        )


class ProductSizeAndNetWeightMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0064_commodity_attribute_labels")
    migrate_to = ("product_archive", "0065_product_size_and_net_weight")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_new_measurement_fields_inherit_domain_and_group_permissions(self):
        old_apps = self.migrate(self.migrate_from)
        DomainConfig = old_apps.get_model(
            "product_archive",
            "ProductArchiveDomainFieldConfig",
        )
        PermissionGroup = old_apps.get_model(
            "product_archive",
            "ProductArchiveFieldPermissionGroup",
        )
        DomainConfig.objects.update_or_create(
            key="default",
            defaults={
                "items": {
                    "Visible Domain": ["name", "packageSize", "grossWeight"],
                    "Hidden Domain": ["name"],
                },
            },
        )
        PermissionGroup.objects.create(
            name="尺寸包装迁移组",
            field_permissions={
                "packageSize": "edit",
                "grossWeight": "readonly",
            },
            payload={
                "domainFieldPermissions": {
                    "Visible Domain": {
                        "packageSize": "readonly",
                        "grossWeight": "edit",
                    },
                    "Fallback Domain": {
                        "packageInfo": "readonly",
                    },
                },
            },
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedDomainConfig = new_apps.get_model(
            "product_archive",
            "ProductArchiveDomainFieldConfig",
        )
        MigratedPermissionGroup = new_apps.get_model(
            "product_archive",
            "ProductArchiveFieldPermissionGroup",
        )

        config = MigratedDomainConfig.objects.get(key="default").items
        self.assertIn("productSize", config["Visible Domain"])
        self.assertIn("netWeight", config["Visible Domain"])
        self.assertNotIn("productSize", config["Hidden Domain"])
        self.assertNotIn("netWeight", config["Hidden Domain"])

        group = MigratedPermissionGroup.objects.get(name="尺寸包装迁移组")
        self.assertEqual(group.field_permissions["productSize"], "edit")
        self.assertEqual(group.field_permissions["netWeight"], "readonly")
        visible_permissions = group.payload["domainFieldPermissions"]["Visible Domain"]
        self.assertEqual(visible_permissions["productSize"], "readonly")
        self.assertEqual(visible_permissions["netWeight"], "edit")
        fallback_permissions = group.payload["domainFieldPermissions"]["Fallback Domain"]
        self.assertEqual(fallback_permissions["productSize"], "readonly")
        self.assertEqual(fallback_permissions["netWeight"], "readonly")


class ProductSizeImageMigrationTests(TransactionTestCase):
    migrate_from = ("product_archive", "0065_product_size_and_net_weight")
    migrate_to = ("product_archive", "0066_product_size_image")

    def migrate(self, target):
        return migrate_for_historical_test(target)

    def tearDown(self):
        restore_latest_product_archive_schema()
        super().tearDown()

    def test_size_image_inherits_size_field_visibility_and_permissions(self):
        old_apps = self.migrate(self.migrate_from)
        DomainConfig = old_apps.get_model(
            "product_archive",
            "ProductArchiveDomainFieldConfig",
        )
        PermissionGroup = old_apps.get_model(
            "product_archive",
            "ProductArchiveFieldPermissionGroup",
        )
        DomainConfig.objects.update_or_create(
            key="default",
            defaults={
                "items": {
                    "Visible Domain": ["name", "packageSize"],
                    "Hidden Domain": ["name"],
                },
            },
        )
        PermissionGroup.objects.create(
            name="尺寸图迁移组",
            field_permissions={"packageSize": "edit", "imageData": "readonly"},
            payload={
                "domainFieldPermissions": {
                    "Visible Domain": {"packageSize": "readonly"},
                    "Fallback Domain": {"imageData": "edit"},
                },
            },
        )

        new_apps = self.migrate(self.migrate_to)
        MigratedDomainConfig = new_apps.get_model(
            "product_archive",
            "ProductArchiveDomainFieldConfig",
        )
        MigratedPermissionGroup = new_apps.get_model(
            "product_archive",
            "ProductArchiveFieldPermissionGroup",
        )

        config = MigratedDomainConfig.objects.get(key="default").items
        self.assertIn("sizeImage", config["Visible Domain"])
        self.assertNotIn("sizeImage", config["Hidden Domain"])

        group = MigratedPermissionGroup.objects.get(name="尺寸图迁移组")
        self.assertEqual(group.field_permissions["sizeImage"], "edit")
        domain_permissions = group.payload["domainFieldPermissions"]
        self.assertEqual(domain_permissions["Visible Domain"]["sizeImage"], "readonly")
        self.assertEqual(domain_permissions["Fallback Domain"]["sizeImage"], "edit")
