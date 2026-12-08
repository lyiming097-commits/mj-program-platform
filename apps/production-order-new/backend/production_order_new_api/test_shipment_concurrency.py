import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Event, Lock
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection, connections
from django.db.models import Sum
from django.test import RequestFactory, TransactionTestCase
from django.utils import timezone

from .api import sales_records as sales_records_api
from .api.crm_parity import crm_parity
from .models import (
    AppConfigurationRevision,
    SalesOrderRecord,
    SalesShipmentLine,
    SalesShipmentRecord,
)


@skipUnless(connection.vendor == "postgresql", "shipment row-lock regression requires PostgreSQL")
class ShipmentConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        AppConfigurationRevision.objects.get_or_create(key="sales-record-cutover-ready")
        split_row = {
            "id": "SPLIT-CONCURRENT",
            "sourceContractLineId": "",
            "sourceGroup": "other",
            "productId": "PRODUCT-CONCURRENT",
            "productName": "并发发货产品",
            "unit": "台",
            "perUnitQuantity": 1,
            "quantity": 1,
        }
        self.order = SalesOrderRecord.objects.create(
            order_no="SO-SHIP-CONCURRENT",
            project_name="发货并发验收",
            owner_user_id="shipment-user",
            owner_name="发货用户",
            locked_at=timezone.now(),
            locked_by_id="shipment-user",
            split_product_lines=[split_row],
            details={"productLines": [], "splitProductLines": [split_row]},
        )

    def request(self):
        request = RequestFactory().post(
            "/api/production-order-new/crm-parity/shipments",
            data=json.dumps({
                "contractId": str(self.order.id),
                "shipmentDate": "2026-09-04",
                "items": [{"splitProductLineId": "SPLIT-CONCURRENT", "quantity": "0.750"}],
            }),
            content_type="application/json",
        )
        request.auth_user_id = "shipment-user"
        request.auth_user_name = "发货用户"
        request.auth_actor_user_id = "shipment-user"
        request.auth_actor_name = "发货用户"
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        return request

    def test_concurrent_creates_cannot_exceed_the_last_remaining_quantity(self):
        start = Event()
        first_inside_transaction = Event()
        second_lock_attempted = Event()
        release_first = Event()
        state_lock = Lock()
        state = {"waited": False, "lock_attempts": 0}
        original_values = sales_records_api._shipment_values
        original_find_order = sales_records_api._find_order

        def observed_find_order(value, *, for_update=False):
            if for_update:
                with state_lock:
                    state["lock_attempts"] += 1
                    if state["lock_attempts"] >= 2:
                        second_lock_attempted.set()
            return original_find_order(value, for_update=for_update)

        def delayed_first_values(*args, **kwargs):
            with state_lock:
                should_wait = not state["waited"]
                if should_wait:
                    state["waited"] = True
            if should_wait:
                first_inside_transaction.set()
                if not release_first.wait(10):
                    raise TimeoutError("first shipment transaction was not released")
            return original_values(*args, **kwargs)

        def create_shipment():
            close_old_connections()
            try:
                if not start.wait(5):
                    raise TimeoutError("concurrent shipment requests did not start")
                response = crm_parity(self.request(), "shipments")
                return response.status_code, json.loads(response.content.decode("utf-8"))
            finally:
                connections.close_all()

        try:
            with patch.object(sales_records_api, "_find_order", side_effect=observed_find_order), patch.object(
                sales_records_api,
                "_shipment_values",
                side_effect=delayed_first_values,
            ), ThreadPoolExecutor(max_workers=2) as executor:
                futures = [executor.submit(create_shipment) for _ in range(2)]
                start.set()
                self.assertTrue(first_inside_transaction.wait(5))
                self.assertTrue(second_lock_attempted.wait(5))
                self.assertTrue(all(not future.done() for future in futures))
                release_first.set()
                results = [future.result(timeout=10) for future in futures]
        finally:
            release_first.set()

        self.assertEqual(sorted(status for status, _ in results), [201, 409])
        conflict = next(payload for status, payload in results if status == 409)
        self.assertEqual(conflict["code"], "SHIPMENT_QUANTITY_EXCEEDED")
        self.assertEqual(SalesShipmentRecord.objects.filter(status="有效").count(), 1)
        shipped = SalesShipmentLine.objects.aggregate(total=Sum("shipped_quantity"))["total"]
        self.assertEqual(shipped, Decimal("0.750"))
