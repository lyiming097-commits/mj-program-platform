"""PostgreSQL safeguards and staged v2 dataset regression tests."""

import io
import json
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test import TestCase, override_settings

from . import test_full_cycle_data as fixtures
from ..catalogs.models import Item, Ledger, Supplier, ProductSeries
from ..development_data.full_cycle.sources import (
    prepare_contexts,
    read_sources,
    sync_materials,
)
from ..development_data.full_cycle.common import DEFAULT_PEOPLE, DEFAULT_PRODUCT
from ..development_data.rebuild import catalog, cases, reset
from ..development_data.rebuild.common import DATASET, state
from ..purchases.models import PurchaseOrder
from ..tasks.models import ProcurementTask
from ..warehouse.models import WarehouseFeedback


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL transactions")
@override_settings(DEBUG=True)
class DevelopmentResetTests(TestCase):
    def setUp(self):
        self.ledger = Ledger.objects.create(
            code="MJ-001", name="保留账套", subject_id="1", created_by_user_id="human"
        )
        self.item = Item.objects.create(
            code="OLD", name="旧模拟物料", unit="件", created_by_user_id="old"
        )

    def test_preview_is_read_only_and_reset_preserves_configuration(self):
        before = reset.records()
        preview = reset.preview()
        self.assertEqual(before, reset.records())
        self.assertTrue(Item.objects.filter(pk=self.item.pk).exists())
        reset.reset(preview["planHash"])
        self.assertFalse(Item.objects.exists())
        self.assertTrue(Ledger.objects.filter(pk=self.ledger.pk).exists())
        self.assertEqual(preview["preserved"], reset.retained())

    def test_stale_preview_rejected_and_transaction_failure_rolls_back(self):
        preview = reset.preview()
        Supplier.objects.create(code="new", name="人工变更", created_by_user_id="human")
        with self.assertRaisesMessage(CommandError, "预览已变化"):
            reset.reset(preview["planHash"])
        with self.assertRaisesMessage(ValueError, "fail after reset"):
            with transaction.atomic():
                reset.reset(reset.preview()["planHash"])
                raise ValueError("fail after reset")
        self.assertTrue(Item.objects.filter(pk=self.item.pk).exists())
        self.assertTrue(Supplier.objects.exists())

    def test_cleanup_only_owned_records_and_rejects_preserved_tables(self):
        other = Item.objects.create(
            code="KEEP", name="人工数据", unit="件", created_by_user_id="human"
        )
        reset.cleanup({"items": [str(self.item.pk)]})
        reset.cleanup({"items": [str(self.item.pk)]})
        self.assertFalse(Item.objects.filter(pk=self.item.pk).exists())
        self.assertTrue(Item.objects.filter(pk=other.pk).exists())
        with self.assertRaisesMessage(CommandError, "未授权"):
            reset.cleanup({"ledgers": [str(self.ledger.pk)]})

    def test_pending_migrations_and_unknown_models_fail_closed(self):
        with patch.object(reset, "KEEP", set()), self.assertRaisesMessage(
            CommandError, "未声明"
        ):
            reset.preview()
        with override_settings(DEBUG=False), self.assertRaises(CommandError):
            reset.reset("anything")

    def test_sync_verification_uses_completed_runs_and_rejects_completed_failure(self):
        from django.utils import timezone
        from ..warehouse_sync.models import WarehouseSyncRun
        from ..development_data.rebuild.verification import verify_sync_runs

        for _ in range(2):
            WarehouseSyncRun.objects.create(
                ledger=self.ledger,
                status="succeeded",
                finished_at=timezone.now(),
                created_by_user_id="fixture",
            )
        pending = WarehouseSyncRun.objects.create(
            ledger=self.ledger,
            status="running",
            created_by_user_id="fixture",
        )
        self.assertEqual(len(verify_sync_runs(self.ledger)), 2)
        pending.status = "partial"
        pending.finished_at = timezone.now()
        pending.failure_count = 1
        pending.save()
        with self.assertRaisesMessage(CommandError, "最近两轮仓储同步尚未全部成功"):
            verify_sync_runs(self.ledger)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL transactions")
@override_settings(DEBUG=True)
class DevelopmentCaseTests(TestCase):
    get_materials = fixtures.FullCycleDataTests.get_materials

    def setUp(self):
        fixtures.FullCycleDataTests.setUp(self)
        self.ledger = Ledger.objects.create(
            code="MJ-001", name="保留账套", subject_id="1", created_by_user_id="human"
        )
        src = read_sources(DEFAULT_PRODUCT, DEFAULT_PEOPLE, "1")
        prepare_contexts(src)  # Isolated test identity fixture; v2 never grants roles.
        sync_materials(src)
        series = ProductSeries.objects.create(
            code="TEST",
            name="测试已有系列",
            default_purchaser_user_id=DEFAULT_PEOPLE["purchaser"],
            created_by_user_id="fixture",
        )
        from .base import configure_category_purchaser
        configure_category_purchaser(series, DEFAULT_PEOPLE["purchaser"])
        catalog.prepare()

    def test_four_cases_are_idempotent_and_do_not_forge_warehouse_facts(self):
        cases.prepare("cases")
        self.assertEqual(ProcurementTask.objects.count(), 4)
        self.assertEqual(PurchaseOrder.objects.filter(status="ordered").count(), 4)
        self.assertFalse(WarehouseFeedback.objects.exists())
        obj = cases.task("execution")
        obj.note = "人工调试结果"
        obj.save()
        cases.prepare("cases")
        obj.refresh_from_db()
        self.assertEqual(obj.note, "人工调试结果")
        self.assertEqual(ProcurementTask.objects.count(), 4)
        self.assertEqual(cases.task("intake").status, "pending_review")
        self.assertTrue(state("cases"))

    def test_case_failure_rolls_back_and_can_resume(self):
        with patch.object(
            cases.execution, "order_purchases", side_effect=ValueError("stage failed")
        ):
            with self.assertRaisesMessage(ValueError, "stage failed"):
                cases.prepare("cases")
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(state("cases"))
        cases.prepare("cases")
        self.assertEqual(ProcurementTask.objects.count(), 4)

    def test_quantity_verification_rejects_missing_or_inconsistent_current_facts(self):
        from decimal import Decimal
        from django.utils import timezone
        from ..development_data.rebuild.quantities import verify

        cases.prepare("cases")
        orders = []
        for case in ("execution", "closeout"):
            line = cases.task(case).purchase_allocations.first().order_line
            orders.append(
                {"case": case, "lineId": str(line.pk), "quantity": str(line.quantity)}
            )
        data = {"orders": orders, "production": [], "finished": []}
        with self.assertRaisesMessage(CommandError, "采购接收事实数量不一致"):
            verify(data)
        for row in orders:
            amount = Decimal(row["quantity"]) / (2 if row["case"] == "execution" else 1)
            values = dict(
                ledger=self.ledger,
                order_line_id=row["lineId"],
                source_app="warehouse-management",
                external_id=row["lineId"],
                status="posted",
                as_of=timezone.now(),
                created_by_user_id="fixture",
            )
            # Older cumulative snapshots must not be added to the current fact.
            WarehouseFeedback.objects.create(
                **values, source_revision=1, is_current=False
            )
            WarehouseFeedback.objects.create(
                **values,
                source_revision=2,
                received_quantity=amount,
                inspected_quantity=amount,
                qualified_quantity=amount,
            )
        self.assertEqual(len(verify(data)), 2)
        WarehouseFeedback.objects.filter(
            order_line_id=orders[1]["lineId"], is_current=True
        ).update(is_current=False)
        WarehouseFeedback.objects.create(
            **values,
            source_revision=3,
            received_quantity=amount,
            inspected_quantity=amount,
            qualified_quantity=0,
        )
        with self.assertRaisesMessage(CommandError, "采购接收事实数量不一致"):
            verify(data)

    def test_attachment_cleanup_and_constraints_restored(self):
        cases.prepare("cases")
        before = reset.records()
        # Empty immutable tables still exercise restoration inside the cleanup transaction.
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT tgname,tgenabled FROM pg_trigger WHERE tgname='pm_ws_immutable' ORDER BY tgrelid"
            )
            triggers = cursor.fetchall()
        reset.cleanup(
            {
                "production_reports": [],
                "production_handoffs": [],
                "workshop_commands": [],
            }
        )
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT tgname,tgenabled FROM pg_trigger WHERE tgname='pm_ws_immutable' ORDER BY tgrelid"
            )
            self.assertEqual(triggers, cursor.fetchall())
        with patch.object(cases.finance, "settle") as settle:

            def fail(task, cat, ctxs, paths):
                path = Path(self.media.name) / "failed.pdf"
                path.write_bytes(b"%PDF-test")
                paths.append(path)
                raise ValueError("finance failed")

            settle.side_effect = fail
            with self.assertRaisesMessage(ValueError, "finance failed"):
                cases.prepare("finance")
        self.assertFalse(list(Path(self.media.name).rglob("*.pdf")))
        self.assertFalse(state("finance"))
        self.assertEqual(before, reset.records())

    def test_cleanup_removes_actual_immutable_workshop_records(self):
        baseline = reset.records()
        cases.prepare("cases")
        cases.prepare("production")
        from ..workshops.models import ProductionReport

        self.assertTrue(ProductionReport.objects.exists())
        owned = {
            table: sorted(set(ids) - set(baseline.get(table, [])))
            for table, ids in reset.records().items()
        }
        reset.cleanup({table: ids for table, ids in owned.items() if ids})
        self.assertFalse(ProductionReport.objects.exists())
        self.assertFalse(ProcurementTask.objects.exists())
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT tgenabled FROM pg_trigger WHERE tgname='pm_ws_immutable'"
            )
            self.assertTrue(all(row[0] == "O" for row in cursor.fetchall()))

    def test_local_file_cleanup_retries_and_rejects_path_escape(self):
        path = Path(self.media.name) / "old.pdf"
        path.write_bytes(b"%PDF-test")
        payload = {"dataset": DATASET, "keys": ["old.pdf"]}
        with patch("sys.stdin", io.StringIO(json.dumps(payload))):
            call_command(
                "rebuild_procurement_development",
                "remove-files",
                "--apply",
                stdout=io.StringIO(),
            )
        self.assertFalse(path.exists())
        with patch(
            "sys.stdin",
            io.StringIO(json.dumps({"dataset": DATASET, "keys": ["../outside"]})),
        ):
            with self.assertRaisesMessage(CommandError, "路径越界"):
                call_command(
                    "rebuild_procurement_development",
                    "remove-files",
                    "--apply",
                    stdout=io.StringIO(),
                )
