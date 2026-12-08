import json
import uuid
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from django.test.utils import override_settings
from django.utils import timezone

from .api.shipping import (
    shipment_attachment_detail,
    shipment_attachments,
    shipment_detail,
    shipment_orders_collection,
    shipments_collection,
)
from .models import OrderProduct, ProductionOrder, Shipment, ShipmentAttachment, ShipmentItem
from .services import DomainError
from .services.orders import delete_order


class ShipmentCrmWorkflowTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.order = self._order("SHIP-ORDER-001", "发货测试项目", "测试客户", "shipping-handler")
        self.product = self._product(
            self.order,
            "SHIP-PRODUCT-001",
            "智慧黑板",
            Decimal("10"),
            "KD-001",
        )
        self.other_order = self._order("SHIP-ORDER-002", "另一个发货项目", "其他客户", "other-handler")
        self._product(
            self.other_order,
            "SHIP-PRODUCT-002",
            "配套讲台",
            Decimal("4"),
            "KD-002",
        )

    @staticmethod
    def _order(order_no, title, customer, owner_id):
        return ProductionOrder.objects.create(
            order_no=order_no,
            title=title,
            customer=customer,
            order_type=ProductionOrder.TYPE_INTERNAL,
            stage=ProductionOrder.STAGE_RUNNING,
            current_step=ProductionOrder.STEP_SHIPPING,
            owner_id=owner_id,
            owner=f"经办人-{owner_id}",
            sales_id="shipping-sales",
            sales="发货销售",
        )

    @staticmethod
    def _product(order, product_no, name, quantity, product_code):
        return OrderProduct.objects.create(
            order=order,
            product_no=product_no,
            name=name,
            specification="86英寸",
            quantity=quantity,
            unit="台",
            current_step="warehouse",
            step_index=4,
            custom_requirements={"productCode": product_code, "brandModel": "迈杰"},
        )

    def request(self, method, path, data=None, *, actor_id="shipping-manager"):
        method = method.lower()
        if method == "get":
            request = self.factory.get(path, data=data or {})
        elif method == "post" and any(
            hasattr(value, "chunks")
            for values in (data or {}).values()
            for value in (values if isinstance(values, list) else [values])
        ):
            request = self.factory.post(path, data=data or {})
        else:
            request = self.factory.generic(
                method.upper(),
                path,
                data=json.dumps(data or {}),
                content_type="application/json",
            )
        request.auth_user_id = actor_id
        request.auth_user_name = f"用户-{actor_id}"
        request.auth_actor_user_id = actor_id
        request.auth_actor_name = f"用户-{actor_id}"
        return request

    @staticmethod
    def payload(response):
        return json.loads(response.content.decode("utf-8"))

    @contextmanager
    def roles(self, *roles):
        value = set(roles or {"manager"})
        with patch("production_order_new_api.api.common.resolved_business_roles", return_value=value), patch(
            "production_order_new_api.api.shipping.resolved_business_roles",
            return_value=value,
        ):
            yield

    def create_payload(self, *, quantity=3, rows=None):
        return {
            "contractId": self.order.order_no,
            "shipmentDate": "2026-08-30",
            "logisticsCompany": "测试物流",
            "trackingNo": "WL-001",
            "deliveryAddress": "杭州市测试收货地址",
            "note": "测试发货",
            "items": rows or [{"productLineId": self.product.product_no, "quantity": quantity}],
        }

    def create_via_api(self, *, quantity=3):
        with self.roles("manager"):
            response = shipments_collection(self.request(
                "post",
                "/api/production-order-new/shipments",
                self.create_payload(quantity=quantity),
            ))
        self.assertEqual(response.status_code, 201, response.content.decode("utf-8"))
        return self.payload(response)["item"]

    def create_non_order_shipment(self, suffix, *, status="in_transit", delivered_quantity=0):
        shipment = Shipment.objects.create(
            shipment_no=f"NON-ORDER-{suffix}",
            kind="non_order",
            customer="非订单客户",
            owner_id="shipping-manager",
            owner="发货管理员",
            shipping_address="原收货地址",
            carrier="原物流公司",
            tracking_no="NON-ORDER-TRACKING",
            status=status,
            shipped_at=timezone.now(),
            created_by_id="shipping-manager",
            created_by="发货管理员",
        )
        ShipmentItem.objects.create(
            shipment=shipment,
            product_name="非订单发货内容",
            content_source="手工输入",
            content_code=f"CONTENT-{suffix}",
            quantity=Decimal("2"),
            delivered_quantity=Decimal(str(delivered_quantity)),
            unit="件",
        )
        return shipment

    def test_three_view_order_summary_and_shipment_ledger_are_paginated(self):
        with self.roles("manager"):
            first_page = shipment_orders_collection(self.request(
                "get",
                "/api/production-order-new/shipment-orders",
                {"page": 1, "pageSize": 1},
            ))
        page_payload = self.payload(first_page)
        self.assertEqual(first_page.status_code, 200)
        self.assertGreaterEqual(page_payload["total"], 2)
        self.assertEqual(page_payload["pageSize"], 1)
        self.assertEqual(page_payload["totalPages"], page_payload["total"])
        self.assertEqual(len(page_payload["items"]), 1)

        created = self.create_via_api(quantity=3)
        self.assertEqual(created["id"], created["shipmentNo"])
        self.assertEqual(created["orderNo"], self.order.order_no)
        self.assertEqual(created["projectName"], self.order.title)
        self.assertEqual(created["customerName"], self.order.customer)
        self.assertEqual(created["shipmentDate"], "2026-08-30")
        self.assertEqual(created["logisticsCompany"], "测试物流")
        self.assertEqual(created["createdByName"], "用户-shipping-manager")
        self.assertEqual(created["recordStatus"], "有效")
        self.assertEqual(created["items"][0]["productLineId"], self.product.product_no)
        self.assertEqual(created["items"][0]["kingdeeCode"], "KD-001")
        self.assertEqual(created["totalQuantity"], 3)
        self.assertTrue(created["canEdit"])
        self.assertTrue(created["updatedAt"])

        with self.roles("manager"):
            summary_response = shipment_orders_collection(self.request(
                "get",
                "/api/production-order-new/shipment-orders",
                {"q": self.order.order_no, "pageSize": 20},
            ))
            ledger_response = shipments_collection(self.request(
                "get",
                "/api/production-order-new/shipments",
                {"q": "智慧黑板", "page": 1, "pageSize": 20},
            ))
        summary = self.payload(summary_response)["items"][0]
        self.assertEqual(summary["shipmentStatus"], "待发货")
        self.assertEqual(summary["lastShipmentDate"], "2026-08-30")
        self.assertEqual(summary["shippedProductQuantity"], 3.0)
        self.assertEqual(summary["remainingProductQuantity"], 7.0)
        self.assertEqual(summary["shipmentCount"], 1)
        ledger = self.payload(ledger_response)
        self.assertEqual(ledger["total"], 1)
        self.assertEqual(ledger["page"], 1)
        self.assertEqual(ledger["pageSize"], 20)
        self.assertEqual(ledger["totalPages"], 1)

    def test_order_shipment_update_uses_optimistic_lock_and_void_restores_quantity(self):
        created = self.create_via_api(quantity=3)
        shipment_no = created["shipmentNo"]
        update_payload = {
            **self.create_payload(quantity=5),
            "updatedAt": created["updatedAt"],
            "trackingNo": "WL-UPDATED",
        }
        with self.roles("manager"):
            updated_response = shipment_detail(
                self.request(
                    "put",
                    f"/api/production-order-new/shipments/{shipment_no}",
                    update_payload,
                ),
                shipment_no,
            )
        self.assertEqual(updated_response.status_code, 200, updated_response.content.decode("utf-8"))
        updated = self.payload(updated_response)["item"]
        self.assertEqual(updated["items"][0]["shippedQuantity"], 5)
        self.assertEqual(updated["trackingNo"], "WL-UPDATED")
        self.product.refresh_from_db()
        self.assertEqual(self.product.shipped_quantity, Decimal("5"))

        with self.roles("manager"):
            stale = shipment_detail(
                self.request(
                    "put",
                    f"/api/production-order-new/shipments/{shipment_no}",
                    update_payload,
                ),
                shipment_no,
            )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.payload(stale)["code"], "SHIPMENT_VERSION_CONFLICT")

        with self.roles("manager"):
            voided_response = shipment_detail(
                self.request("delete", f"/api/production-order-new/shipments/{shipment_no}"),
                shipment_no,
            )
        self.assertEqual(voided_response.status_code, 200, voided_response.content.decode("utf-8"))
        voided = self.payload(voided_response)
        self.assertTrue(voided["voided"])
        self.assertEqual(voided["item"]["status"], "void")
        self.assertFalse(voided["item"]["canEdit"])
        self.product.refresh_from_db()
        self.assertEqual(self.product.shipped_quantity, Decimal("0"))
        self.assertEqual(self.product.current_step, "warehouse")
        with self.assertRaises(DomainError) as caught:
            delete_order(self.order.order_no, actor_id="shipping-manager", actor_name="发货管理员")
        self.assertEqual(caught.exception.code, "ORDER_HAS_SHIPMENTS")

    def test_non_order_patch_normalizes_aliases_and_uses_optimistic_lock(self):
        shipment = self.create_non_order_shipment("ALIASES")
        original_updated_at = shipment.updated_at.isoformat()
        update_payload = {
            "updatedAt": original_updated_at,
            "customerName": "更正后的非订单客户",
            "deliveryAddress": "别名收货地址",
            "logisticsCompany": "别名物流公司",
            "shipmentDate": "2026-09-02",
            "trackingNo": "PATCH-TRACKING",
        }
        with self.roles("manager"), patch(
            "production_order_new_api.services.shipping.validate_active_employee",
            return_value=("shipping-manager", "发货管理员"),
        ):
            updated_response = shipment_detail(
                self.request(
                    "patch",
                    f"/api/production-order-new/shipments/{shipment.shipment_no}",
                    update_payload,
                ),
                shipment.shipment_no,
            )
        self.assertEqual(updated_response.status_code, 200, updated_response.content.decode("utf-8"))
        updated = self.payload(updated_response)["item"]
        self.assertEqual(updated["customerName"], "更正后的非订单客户")
        self.assertEqual(updated["deliveryAddress"], "别名收货地址")
        self.assertEqual(updated["logisticsCompany"], "别名物流公司")
        self.assertEqual(updated["shipmentDate"], "2026-09-02")
        self.assertEqual(updated["trackingNo"], "PATCH-TRACKING")

        with self.roles("manager"), patch(
            "production_order_new_api.services.shipping.validate_active_employee",
            return_value=("shipping-manager", "发货管理员"),
        ):
            stale_response = shipment_detail(
                self.request(
                    "patch",
                    f"/api/production-order-new/shipments/{shipment.shipment_no}",
                    update_payload,
                ),
                shipment.shipment_no,
            )
        self.assertEqual(stale_response.status_code, 409)
        self.assertEqual(self.payload(stale_response)["code"], "SHIPMENT_VERSION_CONFLICT")

    def test_shipment_ledger_kind_filter_separates_order_and_non_order_rows(self):
        order_shipment = self.create_via_api(quantity=1)
        non_order_shipment = self.create_non_order_shipment("FILTER")

        with self.roles("manager"):
            order_response = shipments_collection(self.request(
                "get",
                "/api/production-order-new/shipments",
                {"kind": "order", "pageSize": 100},
            ))
            non_order_response = shipments_collection(self.request(
                "get",
                "/api/production-order-new/shipments",
                {"kind": "non_order", "pageSize": 100},
            ))

        self.assertEqual(order_response.status_code, 200, order_response.content.decode("utf-8"))
        self.assertEqual(non_order_response.status_code, 200, non_order_response.content.decode("utf-8"))
        order_payload = self.payload(order_response)
        non_order_payload = self.payload(non_order_response)
        order_numbers = {item["shipmentNo"] for item in order_payload["items"]}
        non_order_numbers = {item["shipmentNo"] for item in non_order_payload["items"]}
        self.assertTrue(order_payload["items"])
        self.assertTrue(non_order_payload["items"])
        self.assertTrue(all(item["kind"] == "order" for item in order_payload["items"]))
        self.assertTrue(all(item["kind"] == "non_order" for item in non_order_payload["items"]))
        self.assertIn(order_shipment["shipmentNo"], order_numbers)
        self.assertNotIn(non_order_shipment.shipment_no, order_numbers)
        self.assertIn(non_order_shipment.shipment_no, non_order_numbers)
        self.assertNotIn(order_shipment["shipmentNo"], non_order_numbers)

    def test_non_order_patch_and_put_reject_non_editable_lifecycle_states(self):
        cases = (
            ("VOID", "void", 0, "patch", "SHIPMENT_VOID"),
            ("SIGNED", "signed", 2, "patch", "SHIPMENT_NOT_EDITABLE"),
            ("CLOSED", "closed", 2, "put", "SHIPMENT_NOT_EDITABLE"),
            ("RECEIVED", "in_transit", 1, "put", "SHIPMENT_NOT_EDITABLE"),
        )
        for suffix, status, delivered_quantity, method, expected_code in cases:
            with self.subTest(status=status, delivered_quantity=delivered_quantity, method=method):
                shipment = self.create_non_order_shipment(
                    suffix,
                    status=status,
                    delivered_quantity=delivered_quantity,
                )
                with self.roles("manager"):
                    response = shipment_detail(
                        self.request(
                            method,
                            f"/api/production-order-new/shipments/{shipment.shipment_no}",
                            {
                                "updatedAt": shipment.updated_at.isoformat(),
                                "note": "不应写入",
                            },
                        ),
                        shipment.shipment_no,
                    )
                self.assertEqual(response.status_code, 409, response.content.decode("utf-8"))
                self.assertEqual(self.payload(response)["code"], expected_code)
                shipment.refresh_from_db()
                self.assertEqual(shipment.note, "")

    def test_duplicate_and_over_shipment_are_rejected_without_partial_counters(self):
        duplicate_payload = self.create_payload(rows=[
            {"productLineId": self.product.product_no, "quantity": 1},
            {"productLineId": self.product.product_no, "quantity": 1},
        ])
        with self.roles("manager"):
            duplicate = shipments_collection(self.request(
                "post",
                "/api/production-order-new/shipments",
                duplicate_payload,
            ))
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(self.payload(duplicate)["code"], "DUPLICATE_SHIPMENT_PRODUCT")
        self.product.refresh_from_db()
        self.assertEqual(self.product.shipped_quantity, Decimal("0"))
        self.assertFalse(Shipment.objects.filter(order=self.order).exists())

        with self.roles("manager"):
            over = shipments_collection(self.request(
                "post",
                "/api/production-order-new/shipments",
                self.create_payload(quantity=11),
            ))
        self.assertEqual(over.status_code, 400)
        self.assertEqual(self.payload(over)["code"], "SHIPMENT_QUANTITY_EXCEEDED")
        self.product.refresh_from_db()
        self.assertEqual(self.product.shipped_quantity, Decimal("0"))

    def test_real_attachments_upload_download_delete_and_follow_scope(self):
        created = self.create_via_api(quantity=1)
        shipment_no = created["shipmentNo"]
        with TemporaryDirectory() as temporary_dir, override_settings(
            SHIPMENT_ATTACHMENT_ROOT=Path(temporary_dir),
        ), self.roles("manager"):
            uploaded = shipment_attachments(
                self.request(
                    "post",
                    f"/api/production-order-new/shipments/{shipment_no}/attachments",
                    {
                        "files": [
                            SimpleUploadedFile("发货照片.png", b"png-data", content_type="image/png"),
                            SimpleUploadedFile("物流单.pdf", b"%PDF-1.4", content_type="application/pdf"),
                        ],
                    },
                ),
                shipment_no,
            )
            self.assertEqual(uploaded.status_code, 201, uploaded.content.decode("utf-8"))
            attachments = self.payload(uploaded)["attachments"]
            self.assertEqual(len(attachments), 2)
            self.assertEqual(ShipmentAttachment.objects.filter(deleted_at__isnull=True).count(), 2)

            first_id = uuid.UUID(attachments[0]["id"])
            downloaded = shipment_attachment_detail(
                self.request(
                    "get",
                    f"/api/production-order-new/shipments/{shipment_no}/attachments/{first_id}",
                ),
                shipment_no,
                first_id,
            )
            self.assertEqual(downloaded.status_code, 200)
            self.assertEqual(b"".join(downloaded.streaming_content), b"png-data")

            deleted = shipment_attachment_detail(
                self.request(
                    "delete",
                    f"/api/production-order-new/shipments/{shipment_no}/attachments/{first_id}",
                ),
                shipment_no,
                first_id,
            )
            self.assertEqual(deleted.status_code, 200, deleted.content.decode("utf-8"))
            detail = shipment_detail(
                self.request("get", f"/api/production-order-new/shipments/{shipment_no}"),
                shipment_no,
            )
            visible = self.payload(detail)["item"]["attachments"]
            self.assertEqual(len(visible), 1)
            self.assertEqual(visible[0]["name"], "物流单.pdf")

    def test_handler_scope_limits_shipment_order_summary(self):
        with self.roles("handler"):
            response = shipment_orders_collection(self.request(
                "get",
                "/api/production-order-new/shipment-orders",
                {"pageSize": 20},
                actor_id="shipping-handler",
            ))
        payload = self.payload(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["orderNo"] for item in payload["items"]], [self.order.order_no])
