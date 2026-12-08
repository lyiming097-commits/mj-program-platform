import json

from django.test import RequestFactory, TestCase

from .models import AppUser, Category, TempProduct
from .views_workflow import temp_products


class TempProductPaginationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = AppUser.objects.create(auth_user_id="temp-page-owner", name="临时商品负责人")
        self.other = AppUser.objects.create(auth_user_id="temp-page-other", name="其他负责人")
        self.root = Category.objects.create(name="自制设备", display_order=1)
        self.middle = Category.objects.create(name="教学设备", parent=self.root, display_order=2)
        self.screen = Category.objects.create(name="组合屏", parent=self.middle, display_order=1)
        self.desk = Category.objects.create(name="讲台", parent=self.middle, display_order=2)

    def list(self, params=None, *, user=None, admin=False):
        actor = user or self.owner
        request = self.factory.get("/api/maijie-mall/temp-products", data=params or {})
        request.auth_user_id = actor.auth_user_id
        request.auth_user_name = actor.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        response = temp_products(request)
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)["data"]

    def test_pagination_is_opt_in_and_keeps_legacy_array_response(self):
        rows = [
            TempProduct.objects.create(
                name=f"临时商品 {index:02d}",
                created_by=self.owner,
                target_category=self.screen if index % 2 else self.desk,
            )
            for index in range(25)
        ]

        legacy = self.list()
        page = self.list({"page": "2", "page_size": "10"})

        self.assertIsInstance(legacy, list)
        self.assertEqual(len(legacy), 25)
        self.assertEqual(page["total"], 25)
        self.assertEqual(page["page"], 2)
        self.assertEqual(page["page_size"], 10)
        self.assertEqual(
            [row["id"] for row in page["items"]],
            [row["id"] for row in legacy[10:20]],
        )
        self.assertEqual(page["category_paths"], [
            ["自制设备", "教学设备", "组合屏"],
            ["自制设备", "教学设备", "讲台"],
        ])
        self.assertEqual({row.id for row in rows}, {row["id"] for row in legacy})

    def test_search_status_and_category_filters_run_before_pagination(self):
        for index in range(7):
            TempProduct.objects.create(
                name=f"目标组合屏 {index}",
                model=f"SCREEN-{index}",
                created_by=self.owner,
                target_category=self.screen,
                conversion_status="pending",
            )
        TempProduct.objects.create(
            name="目标讲台",
            created_by=self.owner,
            target_category=self.desk,
            conversion_status="pending",
        )
        TempProduct.objects.create(
            name="目标组合屏待提交",
            created_by=self.owner,
            target_category=self.screen,
            conversion_status="temp",
        )

        page = self.list({
            "page": "2",
            "page_size": "3",
            "keyword": "目标",
            "conversion_status": "pending",
            "category1": "自制设备",
            "category2": "教学设备",
            "category3": "组合屏",
        })

        self.assertEqual(page["total"], 7)
        self.assertEqual(len(page["items"]), 3)
        self.assertTrue(all(row["conversion_status"] == "pending" for row in page["items"]))
        self.assertTrue(all(row["category_path"][-1] == "组合屏" for row in page["items"]))

    def test_pagination_does_not_bypass_visibility_scope(self):
        own = TempProduct.objects.create(name="自己的临时商品", created_by=self.owner)
        TempProduct.objects.create(name="他人的临时商品", created_by=self.other)

        page = self.list({"scope": "all", "page": "1", "page_size": "20"})

        self.assertEqual(page["total"], 1)
        self.assertEqual([row["id"] for row in page["items"]], [own.id])
