from datetime import date, datetime, timezone as datetime_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings

from .models import (
    AppConfigurationRevision,
    SalesOrderRecord,
    SalesShipmentLine,
    SalesShipmentRecord,
    Shipment,
    ShipmentItem,
)


@override_settings(LOCAL_SALES_RECORDS_ENABLED=True)
class CustomerRelationsSalesShipmentTests(TestCase):
    def setUp(self):
        AppConfigurationRevision.objects.get_or_create(key="sales-record-cutover-ready")
        self.introspection = patch(
            "platform_auth.middleware.introspect_auth_token",
        )
        self.mock_introspection = self.introspection.start()
        self.addCleanup(self.introspection.stop)
        self.identities = {
            "admin": {
                "userId": "platform-admin",
                "name": "系统管理员",
                "actorUserId": "platform-admin",
                "actorName": "系统管理员",
                "canUseSystemAdmin": True,
                "claims": {"sub": "platform-admin"},
            },
            "owner": {
                "userId": "sales-owner",
                "name": "销售负责人",
                "actorUserId": "sales-owner",
                "actorName": "销售负责人",
                "canUseSystemAdmin": False,
                "claims": {"sub": "sales-owner", "businessRoles": ["handler"]},
            },
            "other": {
                "userId": "other-handler",
                "name": "其他经办人",
                "actorUserId": "other-handler",
                "actorName": "其他经办人",
                "canUseSystemAdmin": False,
                "claims": {"sub": "other-handler", "businessRoles": ["handler"]},
            },
        }
        self.mock_introspection.side_effect = lambda token, **_kwargs: self.identities[token]

    def get_relations(self, token="admin", **params):
        return self.client.get(
            "/api/production-order-new/customer-relations",
            data=params,
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )

    @staticmethod
    def create_sales_shipment(
        *,
        order=None,
        customer_id="CRM-SALES-SHIP",
        customer="发货客户",
        **overrides,
    ):
        values = {
            "order": order,
            "owner_user_id": "sales-owner",
            "owner_name": "销售负责人",
            "crm_customer_id": customer_id,
            "crm_customer_snapshot": {
                "id": customer_id,
                "customerId": customer_id,
                "name": customer,
                "fullName": f"{customer}有限公司",
            },
            "customer_name": customer,
            "crm_company_entity_id": "ENTITY-SALES-SHIP",
            "company_name": "迈杰主体",
            "shipment_date": date(2026, 9, 10),
            "logistics_company": "顺丰速运",
            "tracking_no": "SF-SALES-SHIP-001",
            "actual_freight": Decimal("18.50"),
            "registrar": "仓储登记员",
            "delivery_address": "杭州市测试路1号",
            "created_by_id": "sales-owner",
            "created_by_name": "销售负责人",
        }
        values.update(overrides)
        shipment = SalesShipmentRecord.objects.create(**values)
        SalesShipmentLine.objects.create(
            shipment=shipment,
            crm_product_line_id=f"SALES-SHIP-LINE-{shipment.id}",
            crm_product_id="SALES-SHIP-PRODUCT-1",
            product_name="智慧黑板",
            specification="86英寸",
            unit="台",
            shipped_quantity=Decimal("2.000"),
        )
        return shipment

    def test_contract_and_contractless_sales_shipments_flow_into_relations(self):
        order = SalesOrderRecord.objects.create(
            order_no="HT-SALES-SHIP-001",
            project_name="智慧教室发货项目",
            customer_name="发货客户",
            crm_customer_id="CRM-SALES-SHIP",
            crm_customer_snapshot={"id": "CRM-SALES-SHIP", "name": "发货客户"},
            owner_user_id="sales-owner",
            owner_name="销售负责人",
            business_user_id="business-owner",
            created_by_id="sales-owner",
        )
        contract_shipment = self.create_sales_shipment(
            order=order,
            crm_customer_id="",
            crm_customer_snapshot={},
            customer_name="",
        )
        contractless_shipment = self.create_sales_shipment(
            customer_id="CRM-NO-CONTRACT-SHIP",
            customer="无合同发货客户",
            tracking_no="SF-NO-CONTRACT-SHIP",
            shipment_date=date(2026, 9, 11),
        )

        response = self.get_relations(
            crmCustomerId="CRM-SALES-SHIP",
            dateFrom="2026-09-01",
            dateTo="2026-09-30",
            q="智慧黑板",
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        payload = response.json()
        self.assertEqual(payload["summary"]["shipmentCount"], 1)
        row = payload["subjects"]["shipments"][0]
        self.assertEqual(row["shipmentNo"], str(contract_shipment.id))
        self.assertEqual(row["recordSource"], "sales")
        self.assertEqual(row["salesContractId"], str(order.id))
        self.assertEqual(row["contractNo"], "HT-SALES-SHIP-001")
        self.assertEqual(row["projectName"], "智慧教室发货项目")
        self.assertEqual(row["crmCustomerId"], "CRM-SALES-SHIP")
        self.assertEqual(row["customer"], "发货客户")
        self.assertEqual(row["orderNo"], "")
        self.assertTrue(row["hasContract"])
        self.assertEqual(row["items"][0]["shippedQuantity"], 2.0)
        self.assertIsNone(row["items"][0]["deliveredQuantity"])

        no_contract = self.get_relations(
            customer="无合同发货客户",
            sales="销售负责人",
        )
        self.assertEqual(no_contract.status_code, 200, no_contract.content.decode("utf-8"))
        no_contract_payload = no_contract.json()
        self.assertEqual(no_contract_payload["summary"]["shipmentCount"], 1)
        row = no_contract_payload["subjects"]["shipments"][0]
        self.assertEqual(row["shipmentNo"], str(contractless_shipment.id))
        self.assertFalse(row["hasContract"])
        self.assertEqual(row["salesContractId"], "")
        self.assertEqual(row["kindLabel"], "无合同发货")
        self.assertIn("无合同发货客户", no_contract_payload["filters"]["customers"])
        self.assertIn("销售负责人", no_contract_payload["filters"]["sales"])

    def test_sales_shipment_relations_respect_owner_scope(self):
        owned_order = SalesOrderRecord.objects.create(
            order_no="HT-OWNED-SHIP",
            owner_user_id="sales-owner",
            owner_name="销售负责人",
            created_by_id="sales-owner",
        )
        self.create_sales_shipment(order=owned_order, tracking_no="SF-OWNED-CONTRACT")
        self.create_sales_shipment(tracking_no="SF-OWNED-NO-CONTRACT")

        owner_response = self.get_relations("owner")
        self.assertEqual(owner_response.status_code, 200, owner_response.content.decode("utf-8"))
        self.assertEqual(owner_response.json()["summary"]["shipmentCount"], 2)

        other_response = self.get_relations("other")
        self.assertEqual(other_response.status_code, 200, other_response.content.decode("utf-8"))
        self.assertEqual(other_response.json()["summary"]["shipmentCount"], 0)
        self.assertEqual(other_response.json()["subjects"]["shipments"], [])

        admin_response = self.get_relations(
            "admin",
            crmCustomerId="CRM-SALES-SHIP",
        )
        self.assertEqual(admin_response.status_code, 200, admin_response.content.decode("utf-8"))
        self.assertEqual(admin_response.json()["summary"]["shipmentCount"], 2)

    def test_legacy_and_sales_shipments_keep_distinct_source_identifiers(self):
        sales = self.create_sales_shipment()
        legacy = Shipment.objects.create(
            shipment_no="LEGACY-SALES-SHIPMENT",
            kind="non_order",
            customer="发货客户",
            crm_customer_id="CRM-SALES-SHIP",
            crm_customer_snapshot={"id": "CRM-SALES-SHIP", "name": "发货客户"},
            owner_id="sales-owner",
            owner="销售负责人",
            shipping_address="杭州市测试路1号",
            carrier="顺丰速运",
            tracking_no="SF-LEGACY-SHIP-001",
            status="in_transit",
            shipped_at=datetime(2026, 9, 9, 9, tzinfo=datetime_timezone.utc),
            created_by_id="sales-owner",
            created_by="销售负责人",
        )
        ShipmentItem.objects.create(
            shipment=legacy,
            product_name="智慧黑板",
            specification="86英寸",
            quantity=Decimal("2.000"),
            unit="台",
        )

        response = self.get_relations(crmCustomerId="CRM-SALES-SHIP")
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        payload = response.json()
        self.assertEqual(payload["summary"]["shipmentCount"], 2)
        keyed = {
            (row["recordSource"], row["shipmentNo"])
            for row in payload["subjects"]["shipments"]
        }
        self.assertEqual(keyed, {
            ("sales", str(sales.id)),
            ("legacy", legacy.shipment_no),
        })

    def test_contractless_shipment_does_not_change_order_shipping_stage_count(self):
        self.create_sales_shipment()
        response = self.client.get(
            "/api/production-order-new/crm-parity/contracts",
            data={"includeWorkflowOverview": "true"},
            HTTP_AUTHORIZATION="Bearer admin",
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        self.assertEqual(response.json()["workflowInProgressCounts"]["shipping"], 0)

    def test_relation_list_is_bounded_but_summary_keeps_full_count(self):
        SalesShipmentRecord.objects.bulk_create([
            SalesShipmentRecord(
                owner_user_id="sales-owner",
                owner_name="销售负责人",
                crm_customer_id="CRM-MANY-SHIPMENTS",
                customer_name="批量发货客户",
                shipment_date=date(2026, 9, 10),
                tracking_no=f"BULK-SHIP-{index:03d}",
                created_by_id="sales-owner",
            )
            for index in range(205)
        ])

        response = self.get_relations(crmCustomerId="CRM-MANY-SHIPMENTS")
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        payload = response.json()
        self.assertEqual(payload["summary"]["shipmentCount"], 205)
        self.assertEqual(len(payload["subjects"]["shipments"]), 200)
