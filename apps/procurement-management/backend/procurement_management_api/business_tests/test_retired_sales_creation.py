"""Only the authenticated Commerce V1 intake may introduce new sales sources."""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command, CommandError
from django.test import Client, TransactionTestCase, override_settings
from django.urls import resolve, Resolver404

from .base import ProcurementMixin, ProcurementTests, PREFIX, organization
from .commerce_fixtures import CommerceSalesFixtures
from .commerce_fixtures import bind_fixture_product
from . import test_imports as import_cases
from ..attachments.models import Attachment
from ..attachments.storage import store_file
from ..audit.models import BusinessAction
from ..commerce_bridge.models import CommerceSource
from ..demands.models import DemandDocument
from ..demands.services import save_demand
from ..development_data.commerce import release_fixture, seed_commerce_order, development_document
from ..inventory.models import InventorySnapshot
from ..shared.errors import DomainError
from ..shared.imports import import_snapshots
from ..shared.snapshot_models import ImportedSnapshot
from ..tasks.models import ProcurementTask


class RetiredSalesCreationTests(CommerceSalesFixtures, ProcurementTests):
    @override_settings(MIDDLEWARE=[], DEBUG=False)
    def test_removed_routes_return_404_for_every_role_and_system_admin(self):
        for endpoint in ("recognize-sales", "from-sales", "from-sales-upload"):
            path = PREFIX + "demands/" + endpoint
            with self.assertRaises(Resolver404):
                resolve(path)
            for user in ("manager", "supervisor", "buyer", "sales", "outsider", "system-admin"):
                with self.subTest(endpoint=endpoint, user=user):
                    self.assertEqual(Client().post(path, {}, HTTP_X_TEST_USER=user).status_code, 404)
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(DemandDocument.objects.exists())
        self.assertFalse(Attachment.objects.exists())

    def test_generic_api_and_service_reject_sales_even_for_system_admin(self):
        payload = self.demand_payload(kind="sales")
        for user, system_admin in (("manager", False), ("buyer", False), ("admin", True)):
            self.api("post", "demands", payload, user=user, system_admin=system_admin, status=400)
        with self.assertRaises(DomainError) as caught:
            save_demand(self.ctx(), payload)
        self.assertEqual(caught.exception.code, "COMMERCE_RELEASE_REQUIRED")
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(DemandDocument.objects.exists())

    def test_sales_snapshot_rejected_before_any_batch_effect_including_replay(self):
        sales = {"kind": "sales", "key": str(uuid4()), "revision": 1, "payload": {}}
        # A formerly imported version cannot use the replay fast path to re-open sales imports.
        ImportedSnapshot.objects.create(kind="sales", source_key=sales["key"], source_revision=1,
            content_signature="historical", payload={"historical": True}, created_by_user_id="manager")
        baseline = BusinessAction.objects.count()
        for apply in (False, True):
            for batch in ([sales], [import_cases.ImportTests.stock_envelope(self), sales]):
                with self.assertRaises(DomainError) as caught:
                    import_snapshots(self.ctx(), batch, apply=apply)
                self.assertEqual(caught.exception.code, "COMMERCE_RELEASE_REQUIRED")
                self.assertFalse(InventorySnapshot.objects.exists())
                self.assertEqual(BusinessAction.objects.count(), baseline)
        self.assertEqual(ImportedSnapshot.objects.get().payload, {"historical": True})

    def test_import_command_rejects_sales_in_preview_and_apply(self):
        rows = [import_cases.ImportTests.stock_envelope(self),
                {"kind": "sales", "key": str(uuid4()), "revision": 1, "payload": {}}]
        with TemporaryDirectory() as directory, patch(
            "procurement_management_api.management.commands.import_procurement_snapshots.get_auth_organization_snapshot",
            return_value=organization(),
        ):
            path = Path(directory) / "sales.json"
            path.write_text(json.dumps(rows))
            for apply in (False, True):
                with self.assertRaisesMessage(CommandError, "商务 App"):
                    call_command("import_procurement_snapshots", str(path), actor_user_id="manager",
                                 apply=apply, stdout=io.StringIO())
        self.assertFalse(InventorySnapshot.objects.exists())
        self.assertFalse(ImportedSnapshot.objects.exists())

    def test_commerce_still_creates_pending_review_and_replays_without_duplicates(self):
        operation = uuid4()
        first = self.create_source(submission_id=operation)
        again = self.create_source(submission_id=operation)
        self.assertEqual(first["item"]["taskId"], again["item"]["taskId"])
        self.assertEqual(CommerceSource.objects.count(), 1)
        task = ProcurementTask.objects.get()
        self.assertEqual(task.status, "pending_review")
        self.assertEqual(task.reviews.count(), 1)
        self.assertEqual(task.products.get().quantity.as_tuple().exponent, -6)

    def test_development_fixture_requires_a_real_product_mapping(self):
        with self.assertRaises(DomainError) as caught:
            release_fixture(self.ctx(), self.payload())
        self.assertEqual(caught.exception.code, "PRODUCT_MAPPING_REQUIRED")
        self.assertFalse(DemandDocument.objects.exists())

    @override_settings(DEBUG=False)
    def test_development_seed_remains_unavailable_in_production(self):
        bind_fixture_product(self.item)
        with self.assertRaisesMessage(CommandError, "DEBUG"):
            seed_commerce_order(self.ctx(), self.payload())
        self.assertFalse(CommerceSource.objects.exists())

    @override_settings(DEBUG=True)
    def test_development_seed_uses_commerce_identity_and_can_replay(self):
        bind_fixture_product(self.item)
        payload = self.payload(id=str(uuid4()))
        first = seed_commerce_order(self.ctx(), payload)
        again = seed_commerce_order(self.ctx(), payload)
        self.assertEqual(first.pk, again.pk)
        self.assertEqual(development_document(payload["id"]).pk, first.pk)
        self.assertEqual(first.source_app, "production-order-new")
        self.assertEqual(CommerceSource.objects.count(), 1)


class HistoricalSalesReadTests(ProcurementMixin, TransactionTestCase):
    # FileResponse.close emits request_finished and closes idle connections.
    # Run outside TestCase's enclosing transaction, as a real download does.
    def test_historical_manual_sales_original_evidence_and_audit_remain_readable(self):
        existing = self.demand()
        document = DemandDocument.objects.get(pk=existing["id"])
        snapshot = {"recognition": {"pageCount": 2, "parsedRows": 1, "issues": []},
                    "supplements": [{"page": 2, "kind": "drawing", "text": "历史图纸资料"}]}
        document.kind = "sales"
        document.source_app = "manual-upload"
        document.source_snapshot = snapshot
        document.save()
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            original = b"%PDF-historical-original"
            attachment = store_file(self.ctx(), document, "demand",
                SimpleUploadedFile("historical.pdf", original, content_type="application/pdf"), [],
                content_type="application/pdf")
            baseline = BusinessAction.objects.count()
            detail = self.api("get", f"demands/{document.pk}")["item"]
            self.assertEqual(detail["sourceSnapshot"], snapshot)
            self.assertEqual(str(detail["attachments"][0]["id"]), str(attachment.pk))
            self.assertEqual((Path(directory) / attachment.storage_key).read_bytes(), original)
            request = self.factory.get(PREFIX + f"attachments/{attachment.pk}", {"inline": "1"})
            request.auth_user_id = request.auth_actor_user_id = "manager"
            match = resolve(request.path)
            response = match.func(request, **match.kwargs)
            try:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(b"".join(response.streaming_content), original)
            finally:
                response.close()
            self.assertEqual(len(self.api("get", f"tasks/{existing['taskIds'][0]}")["item"]["products"]), 1)
            self.assertEqual(BusinessAction.objects.count(), baseline)
        document.refresh_from_db()
        self.assertEqual(document.source_app, "manual-upload")
