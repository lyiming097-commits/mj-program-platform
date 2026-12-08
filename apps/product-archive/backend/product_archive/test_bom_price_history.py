import json
from unittest.mock import patch

from django.test import Client, TestCase

from . import views
from .bom_price_history import bom_price_change_summaries, record_bom_price_change
from .models import (
    ProductArchiveBomPriceChange,
    ProductArchiveBomPriceChangeNote,
    ProductArchiveBomPriceReadState,
    ProductArchiveCategoryTree,
    ProductArchiveProduct,
)
from .test_support import AdminRequestFactory, set_business_identity


ADMIN_IDENTITY = {
    "ok": True,
    "userId": "U-BOM-READER-A",
    "name": "BOM Reader A",
    "actorUserId": "U-BOM-READER-A",
    "actorName": "BOM Reader A",
    "isProxying": False,
    "isSystemAdmin": True,
    "canUseSystemAdmin": True,
}


class ProductArchiveBomPriceHistoryTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_SEC_FETCH_SITE="same-origin")
        self.client.cookies["mj_auth_token"] = "test-token"
        self.introspection = patch(
            "product_identity.middleware.introspect_auth_token",
            return_value=ADMIN_IDENTITY,
        )
        self.introspection_mock = self.introspection.start()
        self.addCleanup(self.introspection.stop)
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[{"id": "DOMAIN-A", "name": "Domain A", "children": []}],
        )
        self.product = ProductArchiveProduct.objects.create(
            kingdee_code="KD-BOM-HISTORY",
            name="BOM历史测试产品",
            short_name="历史测试",
            model="H-1",
            product_domain="Domain A",
            payload={
                "kingdeeCode": "KD-BOM-HISTORY",
                "name": "BOM历史测试产品",
                "shortName": "历史测试",
                "model": "H-1",
                "productDomain": "Domain A",
                "priceInfo": {"bomPrice": 100},
            },
        )

    def patch_bom_price(self, value, *, change_note=None):
        self.product.refresh_from_db()
        payload = {
            "revision": views.item_revision(self.product),
            "priceInfo": {"bomPrice": value},
        }
        if change_note is not None:
            payload["bomPriceChangeNote"] = change_note
        response = self.client.patch(
            f"/api/product-archive/products/{self.product.pk}/",
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.product.refresh_from_db()
        return response

    def test_product_updates_record_real_changes_but_not_same_price(self):
        self.assertFalse(ProductArchiveBomPriceChange.objects.exists())

        self.patch_bom_price(300)
        increase = ProductArchiveBomPriceChange.objects.get()
        self.assertEqual(str(increase.previous_price), "100.00")
        self.assertEqual(str(increase.current_price), "300.00")
        self.assertEqual(str(increase.delta_amount), "200.00")
        self.assertEqual(increase.changed_by, "U-BOM-READER-A")

        self.patch_bom_price(300)
        self.assertEqual(ProductArchiveBomPriceChange.objects.count(), 1)

        self.patch_bom_price(250)
        decrease = ProductArchiveBomPriceChange.objects.order_by("-id").first()
        self.assertEqual(str(decrease.delta_amount), "-50.00")

        self.patch_bom_price("")
        cleared = ProductArchiveBomPriceChange.objects.order_by("-id").first()
        self.assertEqual(str(cleared.current_price), "0.00")
        self.assertEqual(str(cleared.delta_amount), "-250.00")

    def test_create_with_initial_bom_price_does_not_create_change(self):
        response = self.client.post(
            "/api/product-archive/products/",
            data=json.dumps({
                "kingdeeCode": "KD-BOM-INITIAL",
                "name": "初始价格产品",
                "shortName": "初始价格",
                "productDomain": "Domain A",
                "priceInfo": {"bomPrice": 88},
            }),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        created_id = response.json()["item"]["id"]
        self.assertFalse(ProductArchiveBomPriceChange.objects.filter(product_id=created_id).exists())

    def test_change_note_is_trimmed_returned_and_not_stored_in_product_payload(self):
        self.patch_bom_price(135, change_note="  原材料价格调整\n按最新报价更新  ")

        change = ProductArchiveBomPriceChange.objects.get()
        note = change.notes.get()
        self.assertEqual(note.content, "原材料价格调整\n按最新报价更新")
        self.assertEqual(note.created_by, "U-BOM-READER-A")
        self.assertEqual(note.created_by_name, "BOM Reader A")
        self.assertNotIn("bomPriceChangeNote", self.product.payload)

        response = self.client.get(
            f"/api/product-archive/products/{self.product.pk}/bom-price-history/"
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            response.json()["items"][0]["notes"][0]["content"],
            "原材料价格调整\n按最新报价更新",
        )

    def test_invalid_change_note_rejects_entire_product_update(self):
        for invalid_note in ({"unexpected": True}, "说" * 1001):
            with self.subTest(invalid_note_type=type(invalid_note).__name__):
                self.product.refresh_from_db()
                response = self.client.patch(
                    f"/api/product-archive/products/{self.product.pk}/",
                    data=json.dumps({
                        "revision": views.item_revision(self.product),
                        "priceInfo": {"bomPrice": 135},
                        "bomPriceChangeNote": invalid_note,
                    }),
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400, response.content)
                self.product.refresh_from_db()
                self.assertEqual(self.product.payload["priceInfo"]["bomPrice"], 100)
                self.assertFalse(ProductArchiveBomPriceChange.objects.exists())

    def test_any_history_viewer_appends_a_new_note_on_every_submission(self):
        change = record_bom_price_change(
            self.product,
            {"priceInfo": {"bomPrice": 100}},
            {"priceInfo": {"bomPrice": 125}},
            changed_by="U-ORIGINAL-EDITOR",
            changed_by_name="原价格操作人",
        )
        path = f"/api/product-archive/products/{self.product.pk}/bom-price-history/{change.pk}/notes/"

        def append_note(content):
            request = set_business_identity(
                AdminRequestFactory().post(
                    path,
                    data=json.dumps({"changeNote": content}),
                    content_type="application/json",
                ),
                "U-ORDINARY-HISTORY-VIEWER",
            )
            with (
                patch.object(views, "require_product_managed_domain_access", return_value=None),
                patch.object(
                    views,
                    "product_field_permissions_for_item",
                    return_value={"priceInfo.bomPrice": "readonly"},
                ),
            ):
                return views.product_bom_price_history_notes(request, self.product.pk, change.pk)

        first = append_note("  事后补充说明  ")
        second = append_note("第二次补充，不覆盖第一条")

        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(second.status_code, 201, second.content)
        notes = list(ProductArchiveBomPriceChangeNote.objects.filter(change=change))
        self.assertEqual(len(notes), 2)
        self.assertEqual(
            [note.content for note in notes],
            ["第二次补充，不覆盖第一条", "事后补充说明"],
        )
        self.assertTrue(all(note.created_by == "U-ORDINARY-HISTORY-VIEWER" for note in notes))
        self.assertEqual(change.changed_by, "U-ORIGINAL-EDITOR")
        self.assertEqual(change.changed_by_name, "原价格操作人")
        first_payload = json.loads(first.content)
        second_payload = json.loads(second.content)
        self.assertEqual(first_payload["item"]["content"], "事后补充说明")
        self.assertNotEqual(first_payload["item"]["id"], second_payload["item"]["id"])

    def test_change_note_append_rejects_blank_and_invalid_content(self):
        change = record_bom_price_change(
            self.product,
            {"priceInfo": {"bomPrice": 100}},
            {"priceInfo": {"bomPrice": 125}},
        )
        path = f"/api/product-archive/products/{self.product.pk}/bom-price-history/{change.pk}/notes/"

        for invalid_note in ("  ", {"unexpected": True}, "说" * 1001):
            with self.subTest(invalid_note=invalid_note):
                invalid = self.client.post(
                    path,
                    data=json.dumps({"changeNote": invalid_note}),
                    content_type="application/json",
                )
                self.assertEqual(invalid.status_code, 400, invalid.content)
        self.assertFalse(ProductArchiveBomPriceChangeNote.objects.exists())

    def test_editor_is_marked_read_while_other_users_remain_unread(self):
        self.patch_bom_price(300)
        history_path = f"/api/product-archive/products/{self.product.pk}/bom-price-history/"

        opened = self.client.get(history_path)
        self.assertEqual(opened.status_code, 200)
        self.assertFalse(opened.json()["summary"]["unread"])
        first_change = ProductArchiveBomPriceChange.objects.get()
        read_state = ProductArchiveBomPriceReadState.objects.get(
            product=self.product,
            user_id="U-BOM-READER-A",
        )
        self.assertEqual(read_state.last_read_change_id, first_change.pk)

        self.introspection_mock.return_value = {
            **ADMIN_IDENTITY,
            "userId": "U-BOM-READER-B",
            "name": "BOM Reader B",
            "actorUserId": "U-BOM-READER-B",
            "actorName": "BOM Reader B",
        }
        self.assertTrue(self.client.get(history_path).json()["summary"]["unread"])

        self.introspection_mock.return_value = ADMIN_IDENTITY
        self.patch_bom_price(350)
        latest_change = ProductArchiveBomPriceChange.objects.order_by("-id").first()
        read_state.refresh_from_db()
        self.assertEqual(read_state.last_read_change_id, latest_change.pk)
        self.assertFalse(self.client.get(history_path).json()["summary"]["unread"])

        self.introspection_mock.return_value = {
            **ADMIN_IDENTITY,
            "userId": "U-BOM-READER-B",
            "name": "BOM Reader B",
            "actorUserId": "U-BOM-READER-B",
            "actorName": "BOM Reader B",
        }
        self.assertTrue(self.client.get(history_path).json()["summary"]["unread"])

    def test_price_review_list_includes_summary_only_when_requested(self):
        self.patch_bom_price(125)
        ordinary = self.client.get("/api/product-archive/products/?page=1&pageSize=20")
        self.assertNotIn("bomPriceChange", ordinary.json()["items"][0])

        price_review = self.client.get(
            "/api/product-archive/products/?page=1&pageSize=20&includeBomPriceChanges=1"
        )
        summary = price_review.json()["items"][0]["bomPriceChange"]
        self.assertTrue(summary["hasHistory"])
        self.assertEqual(summary["direction"], "up")
        self.assertEqual(summary["deltaAmount"], "25.00")
        self.assertFalse(summary["unread"])

        untouched = ProductArchiveProduct.objects.create(
            kingdee_code="KD-BOM-NO-HISTORY",
            name="无历史产品",
            product_domain="Domain A",
            payload={"productDomain": "Domain A", "priceInfo": {"bomPrice": 50}},
        )
        summary_map = bom_price_change_summaries(
            [self.product.pk, untouched.pk],
            "U-BOM-READER-A",
        )
        self.assertFalse(summary_map[untouched.pk]["hasHistory"])

    def test_unread_filter_is_applied_before_pagination_and_is_per_user(self):
        second = ProductArchiveProduct.objects.create(
            kingdee_code="KD-BOM-UNREAD-2",
            name="第二个未阅产品",
            product_domain="Domain A",
            payload={"productDomain": "Domain A", "priceInfo": {"bomPrice": 50}},
        )
        no_history = ProductArchiveProduct.objects.create(
            kingdee_code="KD-BOM-UNREAD-NONE",
            name="没有变动的产品",
            product_domain="Domain A",
            payload={"productDomain": "Domain A", "priceInfo": {"bomPrice": 80}},
        )
        self.patch_bom_price(125)
        second_change = record_bom_price_change(
            second,
            {"priceInfo": {"bomPrice": 50}},
            {"priceInfo": {"bomPrice": 60}},
        )
        ProductArchiveBomPriceReadState.objects.create(
            product=second,
            user_id="U-BOM-READER-A",
            last_read_change=second_change,
        )

        path = (
            "/api/product-archive/products/?page=1&pageSize=1"
            "&includeBomPriceChanges=1&onlyUnreadBomPriceChanges=1"
        )
        reader_a = self.client.get(path)
        self.assertEqual(reader_a.status_code, 200, reader_a.content)
        self.assertEqual(reader_a.json()["total"], 0)
        self.assertEqual(reader_a.json()["items"], [])

        self.introspection_mock.return_value = {
            **ADMIN_IDENTITY,
            "userId": "U-BOM-READER-B",
            "name": "BOM Reader B",
            "actorUserId": "U-BOM-READER-B",
            "actorName": "BOM Reader B",
        }
        reader_b = self.client.get(path)
        self.assertEqual(reader_b.status_code, 200, reader_b.content)
        self.assertEqual(reader_b.json()["total"], 2)
        self.assertEqual(reader_b.json()["totalPages"], 2)
        self.assertNotEqual(reader_b.json()["items"][0]["id"], no_history.pk)

    def test_unread_filter_requires_change_summaries(self):
        response = self.client.get(
            "/api/product-archive/products/?page=1&pageSize=20&onlyUnreadBomPriceChanges=1"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("BOM价格变动信息", response.json()["error"])

    def test_unread_filter_excludes_domains_without_bom_price_visibility(self):
        hidden_product = ProductArchiveProduct.objects.create(
            kingdee_code="KD-BOM-HIDDEN-DOMAIN",
            name="无BOM权限域产品",
            product_domain="Domain B",
            payload={"productDomain": "Domain B", "priceInfo": {"bomPrice": 50}},
        )
        record_bom_price_change(
            self.product,
            {"priceInfo": {"bomPrice": 100}},
            {"priceInfo": {"bomPrice": 125}},
        )
        record_bom_price_change(
            hidden_product,
            {"priceInfo": {"bomPrice": 50}},
            {"priceInfo": {"bomPrice": 60}},
        )

        def permissions_for_domain(_request, product_domain=None):
            return {
                "priceInfo.bomPrice": "readonly"
                if product_domain in (None, "", "Domain A")
                else "hidden",
            }

        with patch.object(
            views,
            "effective_product_field_permissions",
            side_effect=permissions_for_domain,
        ):
            response = self.client.get(
                "/api/product-archive/products/?page=1&pageSize=20"
                "&includeBomPriceChanges=1&onlyUnreadBomPriceChanges=1"
            )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(
            [item["id"] for item in response.json()["items"]],
            [self.product.pk],
        )

    def test_summary_lookup_uses_fixed_query_count(self):
        second = ProductArchiveProduct.objects.create(
            kingdee_code="KD-BOM-HISTORY-2",
            name="第二个产品",
            product_domain="Domain A",
            payload={"productDomain": "Domain A", "priceInfo": {"bomPrice": 50}},
        )
        record_bom_price_change(
            self.product,
            {"priceInfo": {"bomPrice": 100}},
            {"priceInfo": {"bomPrice": 120}},
        )
        second_change = record_bom_price_change(
            second,
            {"priceInfo": {"bomPrice": 50}},
            {"priceInfo": {"bomPrice": 40}},
        )
        ProductArchiveBomPriceReadState.objects.create(
            product=second,
            user_id="U-BOM-READER-A",
            last_read_change=second_change,
        )

        with self.assertNumQueries(3):
            summaries = bom_price_change_summaries(
                [self.product.pk, second.pk],
                "U-BOM-READER-A",
            )
        self.assertTrue(summaries[self.product.pk]["unread"])
        self.assertFalse(summaries[second.pk]["unread"])

    def test_hidden_bom_price_cannot_read_history(self):
        request = set_business_identity(
            AdminRequestFactory().get(
                f"/api/product-archive/products/{self.product.pk}/bom-price-history/"
            ),
            "U-NO-BOM-PRICE",
        )
        with (
            patch.object(views, "require_product_managed_domain_access", return_value=None),
            patch.object(
                views,
                "product_field_permissions_for_item",
                return_value={"priceInfo.bomPrice": "hidden"},
            ),
        ):
            response = views.product_bom_price_history(request, self.product.pk)
        self.assertEqual(response.status_code, 403)
