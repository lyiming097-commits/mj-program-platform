import importlib
from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.db import connection
from django.test import TestCase

from . import models


migration = importlib.import_module("product_archive.migrations.0092_cooperative_a0_to_bom")


class CooperativeA0ToBomMigrationTests(TestCase):
    def product(self, *, base="18250.00", bom="", domain="合作设备", **overrides):
        prices = {
            "a0Base": base, "bomPrice": bom, "a0Factor": 0.6,
            "a1Factor": 0.93, "a1Approved": "20000.00",
            "salespersonFactor": 0.9, "dealerFactor": 0.7,
            "budgetFactor": 0.9, "marketFactor": 0.7,
            "bomLink": "https://example.com/bom", "costDescription": "成本说明保留",
            **overrides,
        }
        return models.ProductArchiveProduct.objects.create(
            name="原导入产品", product_domain=domain,
            payload={"priceInfo": prices, "importSource": {"row": 12}, "remarks": "保留"},
        )

    def run_migration(self):
        migration.move_a0_to_bom(apps, SimpleNamespace(connection=connection))

    def snapshot(self, model):
        return list(model.objects.order_by("pk").values())

    def affected_snapshot(self):
        return {model: self.snapshot(model) for model in (
            models.ProductArchiveProduct, models.ProductArchiveHistory,
            models.ProductArchiveBomPriceChange, models.ProductArchiveBomPriceChangeNote,
        )}

    def assert_snapshot(self, before):
        for model, rows in before.items():
            self.assertEqual(self.snapshot(model), rows, model.__name__)

    def test_exact_source_moves_to_bom_and_audit_retains_before_and_after(self):
        for amount in ("18250.00", "1234.56", "0.00"):
            with self.subTest(amount=amount):
                product = self.product(base=amount)
                old_payload = deepcopy(product.payload)
                old_fields = models.ProductArchiveProduct.objects.values().get(pk=product.pk)
                self.run_migration()
                product.refresh_from_db()
                expected = deepcopy(old_payload)
                expected["priceInfo"].pop("a0Base")
                expected["priceInfo"].update(bomPrice=amount, a0Factor=1)
                self.assertEqual(product.payload, expected)
                current = models.ProductArchiveProduct.objects.values().get(pk=product.pk)
                for key, value in old_fields.items():
                    if key not in {"payload", "updated_at"}:
                        self.assertEqual(current[key], value, key)
                self.assertEqual(
                    migration.automatic_prices(old_payload["priceInfo"], legacy=True),
                    migration.automatic_prices(product.payload["priceInfo"], legacy=False),
                )
                self.assertEqual(migration.automatic_prices(product.payload["priceInfo"], legacy=False)["a0Auto"], Decimal(amount))
                history = models.ProductArchiveHistory.objects.get(code=f"{migration.MIGRATION_CODE}:{product.pk}")
                self.assertEqual(history.payload["before"], old_payload["priceInfo"])
                self.assertEqual(history.payload["after"], expected["priceInfo"])
                self.assertEqual(history.operator, migration.OPERATOR)
                if Decimal(amount):
                    change = models.ProductArchiveBomPriceChange.objects.get(product=product)
                    self.assertEqual(change.previous_price, Decimal("0.00"))
                    self.assertEqual(change.current_price, Decimal(amount))
                    self.assertEqual(change.delta_amount, Decimal(amount))
                    self.assertEqual(history.payload["bom_price_change_id"], change.pk)
                    self.assertIn("导入A0迁入BOM", change.notes.get().content)
                else:
                    self.assertFalse(models.ProductArchiveBomPriceChange.objects.filter(product=product).exists())

    def test_rerun_does_not_change_products_or_duplicate_audit(self):
        self.product()
        self.run_migration()
        before = self.affected_snapshot()
        self.run_migration()
        self.assert_snapshot(before)

    def test_equal_existing_bom_is_retained_without_false_bom_history(self):
        product = self.product(base="1234.56", bom=1234.56)
        self.run_migration()
        product.refresh_from_db()
        self.assertEqual(product.payload["priceInfo"]["bomPrice"], "1234.56")
        self.assertEqual(product.payload["priceInfo"]["a0Factor"], 1)
        self.assertFalse(models.ProductArchiveBomPriceChange.objects.filter(product=product).exists())

    def test_invalid_legacy_sources_and_conflicting_bom_abort_entire_batch(self):
        cases = (
            {"base": "1234.56", "bom": "1234.57"},
            {"base": "1234.56", "bom": "broken"},
            {"base": "1234.56", "domain": "自制设备"},
            {"base": "NaN"}, {"base": "Infinity"}, {"base": "broken"},
            {"base": True}, {"base": "-0.01"}, {"base": "1234.567"},
            {"base": "1000000000000000000.00"},
        )
        for values in cases:
            with self.subTest(values=values):
                good = self.product()
                invalid = self.product(**values)
                before = self.affected_snapshot()
                with self.assertRaises(RuntimeError):
                    self.run_migration()
                self.assert_snapshot(before)
                invalid.delete()
                good.delete()

    def test_unfinished_modification_aborts_entire_batch(self):
        for status in ("draft", "submitted"):
            with self.subTest(status=status):
                product = self.product()
                models.ProductArchivePriceModification.objects.create(product=product, status=status)
                before = self.affected_snapshot()
                with self.assertRaisesMessage(RuntimeError, "unfinished price modification"):
                    self.run_migration()
                self.assert_snapshot(before)
                product.delete()

    def test_unfinished_stage_submission_aborts_entire_batch(self):
        product = self.product()
        models.ProductArchivePriceSubmission.objects.create(product=product)
        before = self.affected_snapshot()
        with self.assertRaisesMessage(RuntimeError, "unfinished price submission"):
            self.run_migration()
        self.assert_snapshot(before)

    def test_unfinished_new_flow_aborts_entire_batch(self):
        product = self.product()
        for status in ("draft", "first", "second", "rejected", "withdrawn"):
            with self.subTest(status=status):
                flow = models.ProductArchivePriceChangeFlow.objects.create(
                    title="未完成", initiator_id="owner", status=status,
                    products=[{"productId": product.pk}],
                )
                before = self.affected_snapshot()
                with self.assertRaisesMessage(RuntimeError, "unfinished price change flow"):
                    self.run_migration()
                self.assert_snapshot(before)
                flow.delete()

    def test_mid_batch_audit_failure_rolls_back_products_changes_and_notes(self):
        self.product()
        self.product(base="1234.56")
        before = self.affected_snapshot()
        original = migration.record_change
        calls = []

        def record_then_fail(*args, **kwargs):
            original(*args, **kwargs)
            calls.append(True)
            if len(calls) == 2:
                raise RuntimeError("injected audit persistence failure")

        with patch.object(migration, "record_change", side_effect=record_then_fail):
            with self.assertRaisesMessage(RuntimeError, "injected audit persistence failure"):
                self.run_migration()
        self.assertEqual(len(calls), 2)
        self.assert_snapshot(before)

    def test_other_products_and_immutable_history_snapshots_remain_byte_for_byte(self):
        affected = self.product()
        other = models.ProductArchiveProduct.objects.create(
            name="自制", product_domain="自制设备", payload={"priceInfo": {"bomPrice": "1234.56", "a0Factor": 0.6}},
        )
        old_history = models.ProductArchiveHistory.objects.create(
            code="old-import", target_type="product", target_id=str(affected.pk),
            payload={"before": {}, "after": deepcopy(affected.payload)},
        )
        models.ProductArchivePriceChangeFlow.objects.create(
            title="历史流程", initiator_id="owner", status="published",
            products=[{"productId": affected.pk, "before": deepcopy(affected.payload), "after": deepcopy(affected.payload)}],
        )
        models.ProductArchivePriceRelease.objects.create(
            product_domain="合作设备", published_by="owner",
            products=[{"productId": affected.pk, "before": deepcopy(affected.payload), "after": deepcopy(affected.payload)}],
        )
        models.ProductArchivePriceModification.objects.create(
            product=affected, status="published", price_info=deepcopy(affected.payload["priceInfo"]),
        )
        models.ProductArchivePriceModification.objects.create(product=other, status="draft", price_info={"bomPrice": "40"})
        models.ProductArchivePriceSubmission.objects.create(product=other, price_info={"bomPrice": "50"})
        other_before = models.ProductArchiveProduct.objects.values().get(pk=other.pk)
        old_history_before = models.ProductArchiveHistory.objects.values().get(pk=old_history.pk)
        snapshots = {model: self.snapshot(model) for model in (
            models.ProductArchivePriceChangeFlow, models.ProductArchivePriceRelease,
            models.ProductArchivePriceModification, models.ProductArchivePriceSubmission,
        )}
        self.run_migration()
        self.assertEqual(models.ProductArchiveProduct.objects.values().get(pk=other.pk), other_before)
        self.assertEqual(models.ProductArchiveHistory.objects.values().get(pk=old_history.pk), old_history_before)
        self.assert_snapshot(snapshots)
