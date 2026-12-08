import copy
import uuid
from django.utils import timezone
from ..shared.imports import import_snapshots, source_key
from ..shared.errors import DomainError
from ..shared.snapshot_models import ImportedSnapshot
from ..inventory.models import InventorySnapshot
from .base import ProcurementTests


class ImportTests(ProcurementTests):
    def stock_envelope(self, revision=1, quantity="12"):
        payload = {
            "ledgerId": str(self.ledger.pk),
            "itemId": str(self.item.pk),
            "sourceApp": "warehouse-management",
            "warehouseExternalId": "W",
            "warehouseName": "主仓",
            "qualifiedOnHand": quantity,
            "reservedQuantity": "2",
            "pendingInspectionQuantity": "3",
            "asOf": timezone.now().isoformat(),
        }
        return {
            "kind": "inventory",
            "key": source_key("inventory", payload),
            "revision": revision,
            "payload": payload,
        }

    def test_preview_rolls_back_then_replay_and_older_versions_do_not_double_count(
        self,
    ):
        row = self.stock_envelope()
        report = import_snapshots(self.ctx(), [row])
        self.assertEqual(report[0]["result"], "wouldApply")
        self.assertFalse(InventorySnapshot.objects.exists())
        import_snapshots(self.ctx(), [row], apply=True)
        self.assertEqual(
            import_snapshots(self.ctx(), [row], apply=True)[0]["result"], "replayed"
        )
        newer = copy.deepcopy(row)
        newer["revision"] = 3
        newer["payload"]["qualifiedOnHand"] = "20"
        import_snapshots(self.ctx(), [newer], apply=True)
        older = copy.deepcopy(row)
        older["revision"] = 2
        self.assertEqual(
            import_snapshots(self.ctx(), [older], apply=True)[0]["result"],
            "ignoredOlder",
        )
        self.assertEqual(
            InventorySnapshot.objects.filter(is_current=True).get().qualified_on_hand,
            20,
        )
        self.assertEqual(InventorySnapshot.objects.count(), 2)

    def test_same_version_different_content_conflict(self):
        row = self.stock_envelope()
        import_snapshots(self.ctx(), [row], apply=True)
        row["payload"]["qualifiedOnHand"] = "99"
        with self.assertRaises(DomainError) as raised:
            import_snapshots(self.ctx(), [row], apply=True)
        self.assertEqual(raised.exception.code, "SNAPSHOT_CONFLICT")

    def test_invalid_later_record_rolls_back_whole_batch(self):
        first = self.stock_envelope()
        second = {
            "kind": "item",
            "key": str(uuid.uuid4()),
            "revision": 1,
            "payload": {"id": str(uuid.uuid4()), "code": "INVALID"},
        }
        with self.assertRaises(Exception):
            import_snapshots(self.ctx(), [first, second], apply=True)
        self.assertEqual(InventorySnapshot.objects.count(), 0)
        self.assertEqual(ImportedSnapshot.objects.count(), 0)

    def test_catalog_subject_uses_auth_name_and_no_employee_seed(self):
        id = str(uuid.uuid4())
        payload = {"id": id, "code": "AUTH-SUBJECT", "subjectId": "17"}
        import_snapshots(
            self.ctx(),
            [{"kind": "ledger", "key": id, "revision": 1, "payload": payload}],
            apply=True,
        )
        from ..catalogs.models import Ledger

        self.assertEqual(Ledger.objects.get(pk=id).name, "测试主体")

    def test_local_bom_snapshot_is_rejected_after_product_archive_cutover(self):
        row = {
            "kind": "bom",
            "key": str(uuid.uuid4()),
            "revision": 1,
            "payload": {},
        }
        with self.assertRaises(Exception):
            import_snapshots(self.ctx(), [row], apply=True)

    def test_management_command_previews_by_default_and_applies_only_explicitly(self):
        import json
        import io
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        from django.core.management import call_command
        from .base import organization

        with TemporaryDirectory() as directory:
            file = Path(directory) / "snapshot.json"
            file.write_text(json.dumps([self.stock_envelope()]))
            with patch(
                "procurement_management_api.management.commands.import_procurement_snapshots.get_auth_organization_snapshot",
                return_value=organization(),
            ):
                output = io.StringIO()
                call_command(
                    "import_procurement_snapshots",
                    str(file),
                    actor_user_id="manager",
                    stdout=output,
                )
                self.assertIn("wouldApply", output.getvalue())
                self.assertFalse(InventorySnapshot.objects.exists())
                call_command(
                    "import_procurement_snapshots",
                    str(file),
                    actor_user_id="manager",
                    apply=True,
                    stdout=io.StringIO(),
                )
                self.assertEqual(InventorySnapshot.objects.count(), 1)
