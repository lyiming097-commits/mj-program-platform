from copy import deepcopy
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

from django.apps import apps
from django.db import connection, transaction

from .base import ProcurementTests
from ..audit.models import BusinessAction
from ..demands.models import DemandDocument
from ..purchases.models import PurchaseOrder
from ..settings.models import GlobalProcurementSettings
from ..settings.policy import option_value
from ..settings.resolver import resolve
from ..shared.errors import DomainError


class RetiredSettingsTests(ProcurementTests):
    def legacy(self):
        row = GlobalProcurementSettings.objects.get(key="global")
        row.data.update({
            "orders": {"defaultDetailMode": "table", "templates": [{"id": "old", "name": "旧模板", "enabled": True, "columns": ["productName"]}]},
            "finance": {"requireSupplierForInvoice": False, "allowInvoicePartialMatch": False},
            "warehouse": {"displayLabels": [{"id": "old", "label": "旧标签"}]},
        })
        row.data["options"]["paymentMethods"] = [{"id": "old", "label": "旧支付", "enabled": True}]
        row.save()
        return row

    def migration(self):
        module = import_module("procurement_management_api.migrations.0095_remove_retired_settings_sections")
        with transaction.atomic():
            module.retire_settings_sections(apps, SimpleNamespace(connection=connection))

    def test_reads_and_saves_ignore_legacy_storage_without_reactivating_sections(self):
        row = self.legacy()
        value = self.api("get", "settings/global")["item"]
        for key in ("orders", "finance", "warehouse"):
            self.assertNotIn(key, value["data"])
        self.assertNotIn("paymentMethods", value["data"]["options"])
        data = deepcopy(value["data"])
        data["workflow"]["nodeDays"]["warehouse"] = 6
        self.api("put", "settings/global", {"expectedVersion": value["rowVersion"], "data": data})
        row.refresh_from_db()
        self.assertEqual(row.data, data)
        audit = BusinessAction.objects.filter(object_type="globalprocurementsettings", action="update").latest("created_at")
        self.assertIn("orders", audit.detail["before"])
        self.assertNotIn("orders", audit.detail["after"])

    def test_migration_archives_values_and_preserves_business_snapshots_and_versioning(self):
        demand = self.demand()
        order = self.purchase()
        doc = DemandDocument.objects.get(pk=demand["id"])
        old_template = {"id": "old", "name": "历史定制模板", "columns": ["note"]}
        doc.detail_template_key, doc.detail_template_snapshot = "old", deepcopy(old_template)
        doc.save()
        purchase = PurchaseOrder.objects.get(pk=order["id"])
        purchase.header.update(templateKey="old", templateSnapshot=deepcopy(old_template))
        purchase.save()
        old_header = deepcopy(purchase.header)
        row = self.legacy()
        original = deepcopy(row.data)
        version = row.row_version
        actions = BusinessAction.objects.filter(action="settings_sections_removed")
        previous_actions = list(actions.order_by("id").values("id", "detail"))
        previous_ids = [item["id"] for item in previous_actions]
        self.migration()
        row.refresh_from_db()
        self.assertEqual(row.row_version, version + 1)
        self.assertEqual(row.data["workflow"], original["workflow"])
        self.assertEqual(row.data["productRules"], original["productRules"])
        expected = deepcopy(original)
        for key in ("orders", "finance", "warehouse"):
            expected.pop(key)
        expected["options"].pop("paymentMethods")
        self.assertEqual(row.data, expected)
        self.assertNotIn("orders", resolve()["data"])
        new_actions = actions.exclude(pk__in=previous_ids)
        self.assertEqual(new_actions.count(), 1)
        action = new_actions.get()
        self.assertEqual(action.object_type, "globalprocurementsettings")
        self.assertEqual(action.object_id, row.pk)
        self.assertEqual(action.detail["version"], version + 1)
        for key in ("orders", "finance", "warehouse"):
            self.assertEqual(action.detail["removed"][key], original[key])
        self.assertEqual(action.detail["removed"]["options"]["paymentMethods"], original["options"]["paymentMethods"])
        self.migration()
        row.refresh_from_db()
        self.assertEqual(row.row_version, version + 1)
        self.assertEqual(list(new_actions.values_list("pk", flat=True)), [action.pk])
        self.assertEqual(
            list(actions.filter(pk__in=previous_ids).order_by("id").values("id", "detail")),
            previous_actions,
        )
        doc.refresh_from_db()
        purchase.refresh_from_db()
        self.assertEqual(doc.detail_template_snapshot, old_template)
        self.assertEqual(purchase.header, old_header)
        self.api("put", "settings/global", {"expectedVersion": str(version), "data": row.data}, status=409)

    def test_migration_rolls_back_settings_when_audit_cannot_be_written(self):
        row = self.legacy()
        original, version = deepcopy(row.data), row.row_version
        action = Mock()
        action.objects.using.return_value.create.side_effect = RuntimeError("audit unavailable")
        registry = SimpleNamespace(get_model=lambda app, model: action if model == "BusinessAction" else apps.get_model(app, model))
        module = import_module("procurement_management_api.migrations.0095_remove_retired_settings_sections")
        with self.assertRaisesRegex(RuntimeError, "audit unavailable"), transaction.atomic():
            module.retire_settings_sections(registry, SimpleNamespace(connection=connection))
        row.refresh_from_db()
        self.assertEqual(row.data, original)
        self.assertEqual(row.row_version, version)

    def test_fixed_options_cannot_be_changed_through_legacy_storage_and_allow_historical_values(self):
        self.legacy()
        self.assertEqual(option_value(self.ledger.pk, "options.paymentMethods", "payment-1"), "银行转账")
        self.assertEqual(option_value(self.ledger.pk, "options.paymentMethods", "旧支付", previous="旧支付"), "旧支付")
        with self.assertRaises(DomainError):
            option_value(self.ledger.pk, "options.paymentMethods", "旧支付")

    def test_existing_custom_template_snapshot_can_still_be_edited(self):
        from ..purchases.templates import freeze_template
        order = PurchaseOrder.objects.get(pk=self.purchase()["id"])
        previous = {"templateKey": "old", "templateSnapshot": {"id": "old", "name": "历史模板", "columns": ["note"]}}
        order.header = {}
        freeze_template(order, previous)
        self.assertEqual(order.header["templateSnapshot"], previous["templateSnapshot"])
        new_demand = self.demand()
        self.assertEqual(DemandDocument.objects.get(pk=new_demand["id"]).detail_template_key, "standard")
