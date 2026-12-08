import json

from django.test import RequestFactory, TestCase, override_settings

from .api.crm_parity import crm_parity
from .models import AppConfigurationRevision, SalesOrderRecord


@override_settings(LOCAL_SALES_RECORDS_ENABLED=True)
class SalesOrderArchivingApiTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        AppConfigurationRevision.objects.get_or_create(key="sales-record-cutover-ready")
        self.order = SalesOrderRecord.objects.create(
            order_no="SO-ARCHIVE-001",
            project_name="归档专项订单",
            customer_name="归档测试客户",
            owner_user_id="owner-1",
            owner_name="订单负责人",
            business_user_id="business-1",
            business_user_name="订单商务",
            created_by_id="creator-1",
            created_by_name="订单创建人",
        )

    def request(self, method, payload=None, *, user_id="owner-1", user_name="订单负责人"):
        resource = f"contracts/{self.order.pk}"
        path = f"/api/production-order-new/crm-parity/{resource}"
        if method == "GET":
            request = self.factory.get(path)
        else:
            request = self.factory.put(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        request.auth_user_id = user_id
        request.auth_user_name = user_name
        request.auth_actor_user_id = user_id
        request.auth_actor_name = user_name
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        return crm_parity(request, resource)

    @staticmethod
    def payload(response):
        return json.loads(response.content.decode("utf-8"))

    def current_item(self):
        response = self.request("GET")
        self.assertEqual(response.status_code, 200, self.payload(response))
        return self.payload(response)["item"]

    def test_archive_and_unarchive_are_persisted_without_workflow_prerequisites(self):
        initial = self.current_item()
        self.assertFalse(initial["archived"])
        self.assertEqual(initial["archivedAt"], "")
        self.assertEqual(initial["contractStage"], "合同")
        self.assertTrue(initial["canArchive"])
        self.assertFalse(initial["canUnarchive"])

        archive_response = self.request("PUT", {
            "action": "archive_contract",
            "updatedAt": initial["updatedAt"],
        })
        self.assertEqual(archive_response.status_code, 200, self.payload(archive_response))
        archived = self.payload(archive_response)["item"]
        self.assertTrue(archived["archived"])
        self.assertTrue(archived["archivedAt"])
        self.assertEqual(archived["archivedBy"], "owner-1")
        self.assertEqual(archived["archivedByName"], "订单负责人")
        self.assertEqual(archived["contractStage"], "归档")
        self.assertFalse(archived["canArchive"])
        self.assertTrue(archived["canUnarchive"])

        self.order.refresh_from_db()
        self.assertIsNotNone(self.order.archived_at)
        self.assertEqual(self.order.archived_by_id, "owner-1")
        self.assertEqual(self.order.archived_by_name, "订单负责人")
        self.assertTrue(self.current_item()["archived"])

        unarchive_response = self.request("PUT", {
            "action": "unarchive_contract",
            "updatedAt": archived["updatedAt"],
        })
        self.assertEqual(unarchive_response.status_code, 200, self.payload(unarchive_response))
        restored = self.payload(unarchive_response)["item"]
        self.assertFalse(restored["archived"])
        self.assertEqual(restored["archivedAt"], "")
        self.assertEqual(restored["archivedBy"], "")
        self.assertEqual(restored["archivedByName"], "")
        self.assertEqual(restored["contractStage"], "合同")
        self.assertTrue(restored["canArchive"])
        self.assertFalse(restored["canUnarchive"])

        self.order.refresh_from_db()
        self.assertIsNone(self.order.archived_at)
        self.assertEqual(self.order.archived_by_id, "")
        self.assertEqual(self.order.archived_by_name, "")

    def test_archive_uses_order_edit_permission_and_revision(self):
        initial = self.current_item()
        forbidden = self.request(
            "PUT",
            {"action": "archive_contract", "updatedAt": initial["updatedAt"]},
            user_id="unrelated-user",
            user_name="无关用户",
        )
        self.assertEqual(forbidden.status_code, 403, self.payload(forbidden))
        self.assertEqual(self.payload(forbidden)["code"], "ORDER_FORBIDDEN")

        missing_revision = self.request("PUT", {
            "action": "archive_contract",
        })
        self.assertEqual(missing_revision.status_code, 400, self.payload(missing_revision))
        self.assertEqual(
            self.payload(missing_revision)["code"],
            "SALES_RECORD_REVISION_REQUIRED",
        )

        archived_response = self.request("PUT", {
            "action": "archive_contract",
            "updatedAt": initial["updatedAt"],
        })
        self.assertEqual(archived_response.status_code, 200, self.payload(archived_response))

        stale_unarchive = self.request("PUT", {
            "action": "unarchive_contract",
            "updatedAt": initial["updatedAt"],
        })
        self.assertEqual(stale_unarchive.status_code, 409, self.payload(stale_unarchive))
        self.assertEqual(
            self.payload(stale_unarchive)["code"],
            "SALES_RECORD_REVISION_CONFLICT",
        )
        self.order.refresh_from_db()
        self.assertIsNotNone(self.order.archived_at)

    def test_invalid_archive_transitions_do_not_rewrite_state(self):
        initial = self.current_item()
        unarchive_response = self.request("PUT", {
            "action": "unarchive_contract",
            "updatedAt": initial["updatedAt"],
        })
        self.assertEqual(unarchive_response.status_code, 409, self.payload(unarchive_response))
        self.assertEqual(self.payload(unarchive_response)["code"], "ORDER_NOT_ARCHIVED")

        archive_response = self.request("PUT", {
            "action": "archive_contract",
            "updatedAt": initial["updatedAt"],
        })
        self.assertEqual(archive_response.status_code, 200, self.payload(archive_response))
        archived = self.payload(archive_response)["item"]
        archived_at = archived["archivedAt"]

        repeated = self.request("PUT", {
            "action": "archive_contract",
            "updatedAt": archived["updatedAt"],
        })
        self.assertEqual(repeated.status_code, 409, self.payload(repeated))
        self.assertEqual(self.payload(repeated)["code"], "ORDER_ALREADY_ARCHIVED")
        self.order.refresh_from_db()
        self.assertEqual(self.order.archived_at.isoformat(), archived_at)
