"""Removed writes stay closed while historical originals and approvals survive."""
from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest.mock import Mock, patch
from uuid import uuid4

from django.db import connection, transaction, IntegrityError
from django.test import TestCase, TransactionTestCase, Client, override_settings
from django.urls import resolve, Resolver404
from rest_framework.test import APIRequestFactory

from .base import ProcurementMixin
from .historical_contracts import historical_original
from ..attachments.models import Attachment
from ..purchases.models import PurchaseOrder, PurchaseContractVersion, SupplierContractCommand
from ..shared.errors import DomainError
from ..shared.services import signature
from ..tasks.flow_services import _execute
from ..tasks.models import TaskFlowCommand, TaskPreparationRegistration


class SupplierContractRetirementTests(ProcurementMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        setting = override_settings(MEDIA_ROOT=self.media.name)
        setting.enable()
        self.addCleanup(setting.disable)

    def historical(self):
        order = PurchaseOrder.objects.get(pk=self.purchase()["id"])
        first, first_bytes = historical_original(self.ctx("buyer"), order)
        first_version = order.generated_contract_id
        second, second_bytes = historical_original(self.ctx("buyer"), order, color="gray", number="SUP-HISTORY-2")
        return order, [(first, first_bytes), (second, second_bytes)], first_version

    @override_settings(MIDDLEWARE=[])
    def test_retired_routes_return_404_without_writing(self):
        for path in ["purchases/recognize-supplier-contract", f"purchases/{uuid4()}/supplier-contract",
                     f"tasks/{uuid4()}/flow/preparation/from-supplier-contract"]:
            url = "/api/procurement-management/" + path
            with self.subTest(path=path):
                with self.assertRaises(Resolver404):
                    resolve(url)
                self.assertEqual(Client().post(url, {"payload": "{}", "file": "old-client"}).status_code, 404)
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(Attachment.objects.exists())

    def test_common_purchase_api_rejects_original_and_source_fields(self):
        for field in ["supplierContract", "contractSource", "supplierContractOriginalId", "supplierContractSnapshot"]:
            with self.subTest(field=field):
                result = self.api("post", "purchases", {**self.purchase_payload(), field: {}}, user="buyer", status=400)
                self.assertIn(field, result["detail"])
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(Attachment.objects.exists())

    def test_retired_preparation_payload_cannot_fall_through_but_completed_result_replays(self):
        task = self.received_task()
        data = {"operationId": uuid4(), "expectedVersion": int(task["version"]), "supplierContract": {}}
        self.api("post", f"tasks/{task['id']}/flow/preparation", data, user="buyer", status=400)
        with self.assertRaises(DomainError) as caught:
            _execute(self.ctx("buyer"), task["id"], "preparation", data, None)
        self.assertEqual(caught.exception.code, "SUPPLIER_CONTRACT_UPLOAD_REMOVED")
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        old_result = {"purchaseOrderId": str(uuid4())}
        TaskFlowCommand.objects.create(task_id=task["id"], ledger=self.ledger, operation_id=data["operationId"],
            signature=signature({"action": "preparation", "user": "buyer", "data": data}),
            result=old_result, created_by_user_id="buyer")
        self.assertEqual(_execute(self.ctx("buyer"), task["id"], "preparation", data, None), old_result)

    def test_historical_current_and_previous_originals_download_with_permissions(self):
        order, originals, first_version = self.historical()
        before = (order.row_version, order.generated_contract_id, order.contract_versions.count())
        detail = self.api("get", f"purchases/{order.pk}", user="buyer")["item"]
        self.assertEqual(detail["contractSource"], "supplier_upload")
        self.assertEqual({v["originalAttachmentId"] for v in detail["contracts"]}, {str(a.pk) for a, _ in originals})
        for attachment, content in originals:
            for user, status in [("buyer", 200), ("manager", 200), ("outsider", 404)]:
                request = APIRequestFactory().get(f"/api/procurement-management/attachments/{attachment.pk}?inline=1")
                request.auth_user_id = request.auth_actor_user_id = user
                request.auth_can_use_system_admin = False
                match = resolve(request.path)
                response = match.func(request, **match.kwargs)
                self.assertEqual(response.status_code, status)
                if status == 200:
                    self.assertEqual(b"".join(response.streaming_content), content)
                    self.assertEqual(response["Content-Type"], "image/png")
                    response.file_to_stream.close()
        order.refresh_from_db()
        self.assertEqual((order.row_version, order.generated_contract_id, order.contract_versions.count()), before)
        self.assertTrue(PurchaseContractVersion.objects.filter(pk=first_version).exists())

    def test_historical_original_protection_and_approval_still_work(self):
        order, originals, _ = self.historical()
        line = order.lines.get()
        self.api("put", f"purchases/{order.pk}/document", {"expectedVersion": order.row_version,
            "supplierProfileId": str(self.profile.pk), "buyerUserId": "buyer", "note": "",
            "lines": [{"id": str(line.pk), "unitPrice": "2", "requestedDueDate": self.due, "note": ""}]},
            user="buyer", status=409)
        generated = self.api("post", f"purchases/{order.pk}/generate-contract", {"expectedVersion": order.row_version}, user="buyer")["item"]
        self.assertEqual(len(generated["contracts"]), 2)
        pending = self.api("post", f"purchases/{order.pk}/submit", {"expectedVersion": generated["version"],
            "contractId": generated["generatedContractId"]}, user="buyer")["item"]
        approved = self.api("post", f"purchases/{order.pk}/review", {"expectedVersion": pending["version"],
            "contractId": pending["generatedContractId"], "decision": "approve"})["item"]
        ordered = self.api("post", f"purchases/{order.pk}/order", {"expectedVersion": approved["version"],
            "contractId": approved["generatedContractId"]}, user="buyer")["item"]
        self.assertEqual(ordered["status"], "ordered")
        self.assertEqual(len(ordered["contracts"]), 2)
        self.assertEqual(ordered["supplierContractOriginalId"], str(originals[-1][0].pk))

    @skipUnless(connection.vendor == "postgresql", "Requires historical PostgreSQL constraints")
    def test_historical_versions_and_command_audit_remain_immutable_and_in_ledger(self):
        order, originals, first_version = self.historical()
        command = SupplierContractCommand.objects.create(ledger=self.ledger, order=order, operation_id=uuid4(),
            content_signature="historical", result={"contractId": str(first_version)}, created_by_user_id="buyer")
        for model, pk, changes in [
            (PurchaseContractVersion, first_version, {"source": "generated", "original_attachment": None}),
            (PurchaseOrder, order.pk, {"ledger": self.other}),
            (Attachment, originals[0][0].pk, {"ledger": self.other}),
            (SupplierContractCommand, command.pk, {"ledger": self.other}),
        ]:
            with self.subTest(model=model.__name__), self.assertRaises(IntegrityError), transaction.atomic():
                model.objects.filter(pk=pk).update(**changes)
                connection.check_constraints()


class SupplierUploadReservationRecoveryTests(ProcurementMixin, TransactionTestCase):
    def test_old_upload_reservations_recover_without_replaying_purchase_writes(self):
        from ..tasks.models import ProcurementTask
        from ..warehouse_sync.reservations import state
        from ..warehouse_sync.reservations.coordinator import recover
        task = ProcurementTask.objects.get(pk=self.received_task()["id"])
        for initial, expected, actions in [
            ("prepared", "cancelled", ["prepare", "cancel-prepared"]),
            ("staged", "confirmed", ["confirm"]),
        ]:
            with self.subTest(initial=initial):
                key = str(uuid4())
                row = state.begin(self.ctx("buyer"), task,
                    {"key": key, "ledgerId": str(self.ledger.pk), "companyId": "17", "owners": []},
                    "task-preparation", {"request": {"supplierContract": {"file": {"sha256": "historical"}}}})
                row.status = initial
                row.save(update_fields=["status"])
                client = Mock()
                client.command.side_effect = lambda action, *_: {"status": {
                    "prepare": "prepared", "cancel-prepared": "cancelled", "confirm": "confirmed"}[action]}
                with patch("procurement_management_api.tasks.flow_services._execute", side_effect=AssertionError("must not replay")):
                    result = recover(row.pk, client=client)
                self.assertEqual(result["reservationStatus"], expected)
                self.assertEqual([call.args[0] for call in client.command.call_args_list], actions)
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(TaskPreparationRegistration.objects.exists())
