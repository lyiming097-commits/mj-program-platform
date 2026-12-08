from unittest import TestCase

from django.test import TestCase as DjangoTestCase

from .services import DomainError
from .services.finance import advance_finance_task, create_finance_task
from .services.orders import as_decimal
from .serializers import serialize_shipment
from .services.shipping import confirm_arrival, create_shipment


class NumericInputValidationTests(TestCase):
    """Special Decimal values must never escape as server errors."""

    def test_non_finite_decimal_is_a_bad_request_domain_error(self):
        for value in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(value=value):
                with self.assertRaises(DomainError) as caught:
                    as_decimal(value, "金额", minimum=0)
                self.assertEqual(caught.exception.status, 400)
                self.assertEqual(caught.exception.code, "INVALID_NUMBER")


class FinanceShippingItemValidationTests(DjangoTestCase):
    actor = {"actor_id": "validation-user", "actor_name": "校验测试员"}

    def test_finance_task_rejects_non_object_item(self):
        with self.assertRaises(DomainError) as caught:
            create_finance_task("invoice", {"items": [None]}, **self.actor)
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(caught.exception.code, "INVALID_FINANCE_ITEM")

    def test_non_order_finance_rejects_non_finite_quantity_and_amount(self):
        base = {
            "nonOrder": True,
            "customer": "输入校验客户",
            "items": [{"name": "服务", "unit": "项", "quantity": 1, "unitPrice": 10, "amount": 10}],
        }
        for field, value in (("quantity", "NaN"), ("amount", "Infinity")):
            payload = {**base, "items": [{**base["items"][0], field: value}]}
            with self.subTest(field=field):
                with self.assertRaises(DomainError) as caught:
                    create_finance_task("payment", payload, **self.actor)
                self.assertEqual(caught.exception.status, 400)
                self.assertEqual(caught.exception.code, "INVALID_NUMBER")

    def test_shipment_rejects_non_object_item_and_non_finite_quantity(self):
        base = {
            "kind": "non_order",
            "customer": "输入校验客户",
            "shippingAddress": "测试地址",
            "items": [{"productName": "样品", "quantity": 1}],
        }
        with self.assertRaises(DomainError) as caught:
            create_shipment({**base, "items": ["bad-row"]}, **self.actor)
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(caught.exception.code, "INVALID_SHIPMENT_ITEM")

        with self.assertRaises(DomainError) as caught:
            create_shipment({**base, "items": [{"productName": "样品", "quantity": "NaN"}]}, **self.actor)
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(caught.exception.code, "INVALID_NUMBER")

    def test_finance_execution_and_arrival_reject_non_object_rows(self):
        task = create_finance_task(
            "payment",
            {
                "nonOrder": True,
                "customer": "输入校验客户",
                "items": [{"name": "服务", "unit": "项", "quantity": 1, "unitPrice": 10, "amount": 10}],
            },
            **self.actor,
        )
        # Non-order tasks are intentionally auto-completed at creation.  Move
        # this fixture into execution to exercise the malformed execution
        # payload without building a full order workflow.
        task.phase = "execution"
        task.status = "processing"
        task.save(update_fields=["phase", "status"])
        with self.assertRaises(DomainError) as caught:
            advance_finance_task(
                task.task_no,
                "execute",
                {"attachments": ["proof.pdf"], "items": [None]},
                **self.actor,
            )
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(caught.exception.code, "INVALID_FINANCE_EXECUTION_ITEM")

        shipment = create_shipment(
            {
                "kind": "non_order",
                "customer": "输入校验客户",
                "shippingAddress": "测试地址",
                "items": [{"productName": "样品", "quantity": 1}],
            },
            **self.actor,
        )
        with self.assertRaises(DomainError) as caught:
            confirm_arrival(
                shipment.shipment_no,
                {"items": [None]},
                **self.actor,
            )
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(caught.exception.code, "INVALID_ARRIVAL_ITEM")

    def test_non_order_shipment_extended_fields_round_trip(self):
        shipment = create_shipment(
            {
                "kind": "non_order",
                "customer": "扩展字段客户",
                "shippingAddress": "扩展字段收货地址",
                "registerDate": "2026-08-20",
                "signedAt": "2026-08-21",
                "signer": "收货人甲",
                "signRecord": "外包装完整，数量核对无误",
                "contentMode": "样品寄送",
                "items": [{
                    "productName": "样品箱",
                    "productNo": "SAMPLE-01",
                    "specification": "标准规格",
                    "source": "公司库存",
                    "quantity": 2,
                    "unit": "箱",
                }],
            },
            **self.actor,
        )
        shipment.refresh_from_db()
        item = shipment.items.get()
        self.assertEqual(shipment.register_date.isoformat(), "2026-08-20")
        self.assertEqual(shipment.signed_at.isoformat(), "2026-08-21")
        self.assertEqual(shipment.signer, "收货人甲")
        self.assertEqual(shipment.sign_record, "外包装完整，数量核对无误")
        self.assertEqual(item.content_source, "公司库存")
        self.assertEqual(item.content_code, "SAMPLE-01")
        self.assertEqual(item.specification, "标准规格")
        serialized = serialize_shipment(shipment)
        self.assertEqual(serialized["registerDate"], "2026-08-20")
        self.assertEqual(serialized["signedAt"], "2026-08-21")
        self.assertEqual(serialized["signer"], "收货人甲")
        self.assertEqual(serialized["items"][0]["contentSource"], "公司库存")
        self.assertEqual(serialized["items"][0]["contentCode"], "SAMPLE-01")
        self.assertEqual(serialized["items"][0]["specification"], "标准规格")
