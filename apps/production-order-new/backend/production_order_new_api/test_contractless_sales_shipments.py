import importlib
import json
import tempfile
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings

from .api.crm_parity import crm_parity
from .models import (
    AppConfigurationRevision,
    SalesOrderRecord,
    SalesShipmentRecord,
)


@override_settings(LOCAL_SALES_RECORDS_ENABLED=True)
class ContractlessSalesShipmentTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        AppConfigurationRevision.objects.get_or_create(key="sales-record-cutover-ready")
        self.upstream_patcher = patch(
            "production_order_new_api.api.crm_parity.proxy_crm_parity_request",
        )
        self.upstream = self.upstream_patcher.start()

    def tearDown(self):
        self.upstream_patcher.stop()

    @staticmethod
    def authenticate(
        request,
        *,
        user_id="shipper-1",
        user_name="发货登记员",
        actor_user_id=None,
        actor_name=None,
        is_proxy=False,
        can_use_system_admin=False,
    ):
        request.auth_user_id = user_id
        request.auth_user_name = user_name
        request.auth_actor_user_id = user_id if actor_user_id is None else actor_user_id
        request.auth_actor_name = user_name if actor_name is None else actor_name
        request.auth_is_proxy = is_proxy
        request.auth_can_use_system_admin = can_use_system_admin

    def request(self, method, resource, payload=None, **identity):
        path = f"/api/production-order-new/crm-parity/{resource}"
        if method == "GET":
            request = self.factory.get(path, data=payload or {})
        elif method == "POST":
            request = self.factory.post(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        elif method == "PUT":
            request = self.factory.put(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        elif method == "DELETE":
            request = self.factory.delete(path)
        else:
            raise AssertionError(f"unsupported method: {method}")
        self.authenticate(request, **identity)
        response = crm_parity(request, resource)
        self.upstream.assert_not_called()
        return response

    def upload(self, resource, uploaded, **identity):
        path = f"/api/production-order-new/crm-parity/{resource}"
        request = self.factory.post(path, data={"files": [uploaded]})
        self.authenticate(request, **identity)
        response = crm_parity(request, resource)
        self.upstream.assert_not_called()
        return response

    @staticmethod
    def body(response):
        return json.loads(response.content.decode("utf-8"))

    @staticmethod
    def payload(**overrides):
        payload = {
            "contractId": "",
            "customerId": "CRM-CUSTOMER-NO-CONTRACT",
            "customerName": "无合同客户",
            "customerBusinessInfo": {
                "fullName": "无合同客户有限公司",
                "taxNumber": "91330100NOORDER",
                "bankName": "客户开户行",
                "bankAccount": "62220001",
            },
            "companyEntityId": "ENTITY-NO-CONTRACT",
            "companyName": "迈杰教育",
            "companyBusinessInfo": {
                "fullName": "杭州迈杰教育科技有限公司",
                "taxNumber": "91330100MAIJIE",
            },
            "shipmentDate": "2026-09-10",
            "logisticsCompany": "顺丰速运",
            "trackingNo": "SF-NO-CONTRACT-001",
            "actualFreight": 25.5,
            "registrar": "仓储登记员",
            "deliveryAddress": "杭州市测试路1号",
            "note": "样品直接发货",
            "items": [
                {
                    "productId": "PRODUCT-SAMPLE-1",
                    "kingdeeCode": "",
                    "productName": "无合同样品",
                    "specModel": "SAMPLE-01",
                    "brandModel": "迈杰",
                    "unit": "台",
                    "quantity": 1.125,
                },
                {
                    "productId": "PRODUCT-SAMPLE-2",
                    "kingdeeCode": "KD-SPARE-2",
                    "productName": "无合同备件",
                    "specModel": "PART-02",
                    "brandModel": "迈杰",
                    "unit": "件",
                    "quantity": 2.345,
                },
            ],
        }
        payload.update(overrides)
        return payload

    def test_contractless_shipment_create_list_update_and_void_round_trip(self):
        response = self.request("POST", "shipments", self.payload())
        self.assertEqual(response.status_code, 201, self.body(response))
        created = self.body(response)["item"]

        self.assertFalse(created["isContractShipment"])
        self.assertFalse(created["hasContract"])
        self.assertEqual(created["contractId"], "")
        self.assertEqual(created["contractNo"], "")
        self.assertEqual(created["projectName"], "")
        self.assertEqual(created["customerId"], "CRM-CUSTOMER-NO-CONTRACT")
        self.assertEqual(created["customerName"], "无合同客户")
        self.assertEqual(created["customerBusinessInfo"]["taxNumber"], "91330100NOORDER")
        self.assertEqual(created["companyEntityId"], "ENTITY-NO-CONTRACT")
        self.assertEqual(created["companyBusinessInfo"]["taxNumber"], "91330100MAIJIE")
        self.assertEqual(created["items"][0]["productName"], "无合同样品")
        self.assertEqual(created["items"][0]["kingdeeCode"], "")
        self.assertEqual(created["items"][0]["quantity"], 1.125)
        self.assertEqual(created["items"][0]["shippedQuantity"], 1.125)
        self.assertEqual(created["items"][0]["sourceGroup"], "other")
        self.assertEqual(created["items"][0]["splitQuantity"], 0.0)
        self.assertEqual(len(created["items"]), 2)
        created_line_ids = [row["productLineId"] for row in created["items"]]
        self.assertTrue(all(created_line_ids))
        self.assertEqual(len(set(created_line_ids)), 2)

        stored = SalesShipmentRecord.objects.get(pk=created["id"])
        self.assertIsNone(stored.order)
        self.assertEqual(stored.customer_name, "无合同客户")
        self.assertEqual(stored.company_name, "迈杰教育")
        self.assertEqual(stored.lines.order_by("sort_order").first().order_quantity_snapshot, Decimal("0"))

        searched = self.body(self.request("GET", "shipments", {"q": "无合同样品"}))
        self.assertEqual(searched["total"], 1)
        scoped = self.body(self.request(
            "GET",
            "shipments",
            {"customerId": "CRM-CUSTOMER-NO-CONTRACT"},
        ))
        self.assertEqual(scoped["total"], 1)
        self.assertEqual(
            self.body(self.request("GET", "shipments", {"orderNo": "ANY"}))["total"],
            0,
        )

        updated_payload = {
            "contractId": "",
            "shipmentDate": "2026-09-11",
            "trackingNo": "SF-NO-CONTRACT-002",
            "updatedAt": created["updatedAt"],
            "items": [
                {
                    **created["items"][0],
                    "productName": "无合同样品（更新）",
                    "quantity": 1.5,
                },
                {
                    **created["items"][1],
                    "quantity": 2.5,
                },
            ],
        }
        updated = self.request("PUT", f"shipments/{created['id']}", updated_payload)
        self.assertEqual(updated.status_code, 200, self.body(updated))
        updated_item = self.body(updated)["item"]
        self.assertEqual(updated_item["trackingNo"], "SF-NO-CONTRACT-002")
        self.assertEqual(updated_item["items"][0]["productName"], "无合同样品（更新）")
        self.assertEqual(updated_item["totalQuantity"], 4.0)
        self.assertEqual(
            [row["productLineId"] for row in updated_item["items"]],
            created_line_ids,
        )
        self.assertEqual(updated_item["customerBusinessInfo"]["taxNumber"], "91330100NOORDER")
        self.assertEqual(updated_item["companyBusinessInfo"]["taxNumber"], "91330100MAIJIE")

        forbidden = self.request(
            "PUT",
            f"shipments/{created['id']}",
            {**updated_payload, "updatedAt": updated_item["updatedAt"]},
            user_id="another-user",
        )
        self.assertEqual(forbidden.status_code, 403, self.body(forbidden))

        switched = self.request(
            "PUT",
            f"shipments/{created['id']}",
            {**updated_payload, "contractId": "a03db5f3-cd2a-48c7-9192-a09b444c8168", "updatedAt": updated_item["updatedAt"]},
        )
        self.assertEqual(switched.status_code, 400, self.body(switched))

        voided = self.request("DELETE", f"shipments/{created['id']}")
        self.assertEqual(voided.status_code, 200, self.body(voided))
        self.assertTrue(self.body(voided)["voided"])
        self.assertEqual(
            SalesShipmentRecord.objects.get(pk=created["id"]).status,
            SalesShipmentRecord.STATUS_VOID,
        )

    def test_contractless_shipment_requires_parties_product_name_and_valid_quantity(self):
        cases = (
            ({"customerId": ""}, "SHIPMENT_CUSTOMER_REQUIRED"),
            ({"customerName": ""}, "SHIPMENT_CUSTOMER_NAME_REQUIRED"),
            ({"companyEntityId": ""}, "SHIPMENT_COMPANY_REQUIRED"),
            ({"companyName": ""}, "SHIPMENT_COMPANY_NAME_REQUIRED"),
            ({"items": [{"quantity": 1}]}, "SHIPMENT_PRODUCT_NAME_REQUIRED"),
        )
        for changes, code in cases:
            with self.subTest(code=code):
                response = self.request("POST", "shipments", self.payload(**changes))
                self.assertEqual(response.status_code, 400, self.body(response))
                self.assertEqual(self.body(response)["code"], code)

        precision = self.request(
            "POST",
            "shipments",
            self.payload(items=[{"productName": "高精度数量", "quantity": 0.0001}]),
        )
        self.assertEqual(precision.status_code, 400, self.body(precision))
        self.assertIn("三位小数", self.body(precision)["error"])

    def test_contract_shipment_derives_parties_and_keeps_quantity_rollback(self):
        order = SalesOrderRecord.objects.create(
            order_no="SO-CONTRACT-SHIP",
            project_name="合同发货项目",
            crm_customer_id="CRM-CUSTOMER-CONTRACT",
            customer_name="合同客户",
            crm_customer_snapshot={
                "businessInfo": {"fullName": "合同客户有限公司", "taxNumber": "CUSTOMER-TAX"},
            },
            crm_company_entity_id="ENTITY-CONTRACT",
            crm_company_entity_snapshot={
                "id": "ENTITY-CONTRACT",
                "companyName": "合同主体",
                "taxNumber": "COMPANY-TAX",
            },
            seller_name="合同主体",
            owner_user_id="shipper-1",
            split_product_lines=[{
                "id": "SPLIT-CONTRACT-1",
                "sourceContractLineId": "SOURCE-1",
                "productId": "PRODUCT-CONTRACT-1",
                "productName": "合同产品",
                "unit": "台",
                "quantity": 2,
            }],
        )
        payload = {
            "contractId": str(order.id),
            "shipmentDate": "2026-09-10",
            "items": [{"splitProductLineId": "SPLIT-CONTRACT-1", "quantity": 2}],
        }
        first = self.request("POST", "shipments", payload)
        self.assertEqual(first.status_code, 201, self.body(first))
        item = self.body(first)["item"]
        self.assertTrue(item["isContractShipment"])
        self.assertEqual(item["customerId"], "CRM-CUSTOMER-CONTRACT")
        self.assertEqual(item["customerBusinessInfo"]["taxNumber"], "CUSTOMER-TAX")
        self.assertEqual(item["companyEntityId"], "ENTITY-CONTRACT")
        self.assertEqual(item["companyBusinessInfo"]["taxNumber"], "COMPANY-TAX")

        exhausted = self.request("POST", "shipments", payload)
        self.assertEqual(exhausted.status_code, 409, self.body(exhausted))
        self.assertEqual(self.body(exhausted)["code"], "SHIPMENT_QUANTITY_EXCEEDED")

        voided = self.request("DELETE", f"shipments/{item['id']}")
        self.assertEqual(voided.status_code, 200, self.body(voided))
        replacement = self.request("POST", "shipments", payload)
        self.assertEqual(replacement.status_code, 201, self.body(replacement))

    def test_contractless_shipment_never_contributes_to_an_order_progress(self):
        order = SalesOrderRecord.objects.create(
            order_no="SO-NO-CONTRACT-ISOLATION",
            project_name="订单进度隔离",
            crm_customer_id="CRM-CUSTOMER-NO-CONTRACT",
            customer_name="无合同客户",
            owner_user_id="shipper-1",
            split_product_lines=[{
                "id": "SPLIT-ISOLATION-1",
                "productName": "订单产品",
                "unit": "台",
                "quantity": 8,
            }],
        )
        created = self.request("POST", "shipments", self.payload())
        self.assertEqual(created.status_code, 201, self.body(created))

        shipment_scope = self.body(self.request(
            "GET",
            "shipments",
            {"contractId": str(order.id)},
        ))
        self.assertEqual(shipment_scope["total"], 0)
        summary = self.body(self.request(
            "GET",
            "shipment-contracts",
            {"contractId": str(order.id)},
        ))["items"][0]
        self.assertEqual(summary["shipmentCount"], 0)
        self.assertEqual(summary["shippedProductQuantity"], 0.0)
        self.assertEqual(summary["shipmentProgressPercent"], 0.0)

    def test_proxy_contractless_shipment_uses_effective_owner_and_real_actor_audit(self):
        identity = {
            "user_id": "proxy-target-user",
            "user_name": "被代理登记员",
            "actor_user_id": "platform-admin",
            "actor_name": "平台管理员",
            "is_proxy": True,
            "can_use_system_admin": True,
        }
        with tempfile.TemporaryDirectory() as attachment_root, self.settings(
            FINANCE_ATTACHMENT_ROOT=attachment_root,
        ):
            response = self.request("POST", "shipments", self.payload(), **identity)
            self.assertEqual(response.status_code, 201, self.body(response))
            created = self.body(response)["item"]
            self.assertTrue(created["canEdit"])
            self.assertEqual(created["ownerUserId"], "proxy-target-user")
            self.assertEqual(created["ownerName"], "被代理登记员")
            self.assertEqual(created["createdBy"], "platform-admin")
            self.assertEqual(created["createdByName"], "平台管理员")

            stored = SalesShipmentRecord.objects.get(pk=created["id"])
            self.assertEqual(stored.owner_user_id, "proxy-target-user")
            self.assertEqual(stored.created_by_id, "platform-admin")

            updated = self.request(
                "PUT",
                f"shipments/{created['id']}",
                {
                    "contractId": "",
                    "shipmentDate": "2026-09-11",
                    "trackingNo": "PROXY-EDITED",
                    "items": created["items"],
                    "updatedAt": created["updatedAt"],
                },
                **identity,
            )
            self.assertEqual(updated.status_code, 200, self.body(updated))
            self.assertEqual(self.body(updated)["item"]["trackingNo"], "PROXY-EDITED")

            attachment = self.upload(
                f"shipments/{created['id']}/attachments",
                SimpleUploadedFile("proxy-shipment.pdf", b"proxy shipment attachment", content_type="application/pdf"),
                **identity,
            )
            self.assertEqual(attachment.status_code, 201, self.body(attachment))
            self.assertEqual(len(self.body(attachment)["items"]), 1)

            voided = self.request("DELETE", f"shipments/{created['id']}", **identity)
            self.assertEqual(voided.status_code, 200, self.body(voided))
            self.assertTrue(self.body(voided)["voided"])

    def test_backfill_migration_copies_parties_from_existing_order_shipments(self):
        order = SalesOrderRecord.objects.create(
            project_name="迁移订单",
            crm_customer_id="CRM-MIGRATE",
            customer_name="迁移客户",
            crm_customer_snapshot={"businessInfo": {"taxNumber": "MIGRATE-CUSTOMER-TAX"}},
            crm_company_entity_id="ENTITY-MIGRATE",
            crm_company_entity_snapshot={"taxNumber": "MIGRATE-COMPANY-TAX"},
            seller_name="迁移主体",
            owner_user_id="migration-owner",
            owner_name="迁移负责人",
        )
        shipment = SalesShipmentRecord.objects.create(
            order=order,
            shipment_date=date(2026, 9, 9),
        )
        migration = importlib.import_module(
            "production_order_new_api.migrations.0041_sales_shipment_parties_and_optional_order",
        )
        migration.backfill_shipment_parties(apps, None)
        shipment.refresh_from_db()
        self.assertEqual(shipment.owner_user_id, "migration-owner")
        self.assertEqual(shipment.owner_name, "迁移负责人")
        self.assertEqual(shipment.crm_customer_id, "CRM-MIGRATE")
        self.assertEqual(shipment.customer_name, "迁移客户")
        self.assertEqual(shipment.crm_customer_snapshot["taxNumber"], "MIGRATE-CUSTOMER-TAX")
        self.assertEqual(shipment.crm_company_entity_id, "ENTITY-MIGRATE")
        self.assertEqual(shipment.company_name, "迁移主体")
        self.assertEqual(shipment.crm_company_entity_snapshot["taxNumber"], "MIGRATE-COMPANY-TAX")
