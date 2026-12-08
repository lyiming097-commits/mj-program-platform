from copy import deepcopy

from ..audit.models import BusinessAction
from ..settings.models import GlobalProcurementSettings
from .base import ProcurementTests


class ProcurementSettingsTests(ProcurementTests):
    def common(self, **kwargs):
        return self.api("get", "settings/global", **kwargs)


    def save_common(self, data=None, **kwargs):
        current = self.common()
        return self.api("put", "settings/global", {
            "expectedVersion": current["item"]["rowVersion"],
            "data": data if data is not None else current["item"]["data"],
        }, **kwargs)


    def test_global_needs_no_ledger_and_business_reads_match_it(self):
        common = self.common()
        self.assertTrue(common["canEdit"])
        self.assertIsNone(common["item"]["ledgerId"])
        self.assertEqual(common["item"]["schemaVersion"], 2)
        self.assertEqual(common["item"]["rowVersion"], common["item"]["globalVersion"])
        for key in ("orders", "finance", "warehouse"):
            self.assertNotIn(key, common["item"]["data"])
            self.assertNotIn(key, common["metadata"]["fieldCatalog"])
        self.assertTrue(common["metadata"]["retiredSectionsRemoved"])
        for ledger in (self.ledger, self.other):
            business = self.api("get", f"settings/business?ledgerId={ledger.pk}")
            self.assertEqual(business["item"]["data"], common["item"]["data"])
        self.api("get", f"settings/ledgers/{self.ledger.pk}", status=410)


    def test_public_settings_are_identical_for_every_ledger_and_keep_false_and_zero(self):
        data = deepcopy(self.common()["item"]["data"])
        data["supplier"]["matching"]["matchByCode"] = False
        data["workflow"]["nodeDays"]["quote"] = 0
        saved = self.save_common(data)
        self.assertFalse(saved["item"]["data"]["supplier"]["matching"]["matchByCode"])
        self.assertEqual(saved["item"]["data"]["workflow"]["nodeDays"]["quote"], 0)
        for ledger in (self.ledger, self.other):
            value = self.api("get", f"settings/business?ledgerId={ledger.pk}")
            self.assertEqual(value["item"]["data"], saved["item"]["data"])


    def test_global_version_conflict_preserves_data_and_legacy_write_is_removed(self):
        common = self.common()["item"]
        data = deepcopy(common["data"])
        data["workflow"]["reminderRules"]["dueSoonDays"] = 4
        self.save_common(data)
        self.api("put", "settings/global", {"expectedVersion": common["rowVersion"], "data": common["data"]}, status=409)
        self.api("put", f"settings/ledgers/{self.ledger.pk}", {}, status=410)
        self.assertEqual(GlobalProcurementSettings.objects.count(), 1)


    def test_read_only_roles_and_whitelist_proxy_permissions(self):
        self.common(user="sales", status=403)
        common = self.api("get", "settings/global?projection=context", user="sales")
        self.assertFalse(common["canEdit"])
        self.save_common(common["item"]["data"], user="sales", status=403)
        self.save_common(common["item"]["data"], user="admin", system_admin=True, actor="manager")
        self.assertTrue(self.common(user="admin", system_admin=True)["canEdit"])
        action = BusinessAction.objects.filter(object_type="globalprocurementsettings", action="update").latest("created_at")
        self.assertTrue(action.is_proxy)
        self.assertEqual(action.actor_user_id, "manager")
        self.assertEqual(action.effective_user_id, "admin")


    def test_scope_validation_and_business_endpoint(self):
        self.api("get", "settings/business?ledgerId=all", status=400)
        self.api("put", f"settings/business?ledgerId={self.ledger.pk}", {}, status=405)
        data = self.common()["item"]["data"]
        data["supplier"]["statuses"][0]["label"] = "合作有效"
        saved = self.save_common(data)
        self.assertEqual(saved["item"]["data"]["supplier"]["statuses"][0]["label"], "合作有效")
        self.assertEqual(self.api("get", f"settings/business?ledgerId={self.ledger.pk}")["item"]["data"], saved["item"]["data"])


    def test_retired_settings_are_rejected_and_remaining_fields_are_validated(self):
        for key in ("orders", "finance", "warehouse"):
            data = self.common()["item"]["data"]
            data[key] = {}
            error = self.save_common(data, status=400)
            self.assertEqual(error["code"], "SETTINGS_SECTION_REMOVED")
        for key in ("paymentMethods", "paymentTerms", "invoiceTypes", "purchaseExpenseCategories"):
            data = self.common()["item"]["data"]
            data["options"][key] = []
            error = self.save_common(data, status=400)
            self.assertEqual(error["code"], "SETTINGS_SECTION_REMOVED")
        data = self.common()["item"]["data"]
        data["workflow"]["nodeDays"]["quote"] = True
        self.save_common(data, status=400)
        data = self.common()["item"]["data"]
        data["workflow"]["nodeDays"]["unexpected"] = 1
        self.save_common(data, status=400)


    def test_removed_option_retains_disabled_history_and_audit(self):
        data = self.common()["item"]["data"]
        removed = data["options"]["demandTypes"].pop()
        saved = self.save_common(data)
        historical = next(row for row in saved["item"]["data"]["options"]["demandTypes"] if row["id"] == removed["id"])
        self.assertFalse(historical["enabled"])
        self.assertTrue(BusinessAction.objects.filter(action="update", ledger_id__isnull=True).exists())


    def test_public_settings_update_keeps_business_records(self):
        order = self.purchase()
        before = BusinessAction.objects.count()
        data = self.common()["item"]["data"]
        data["supplier"]["matching"]["matchByCode"] = False
        self.save_common(data)
        self.api("get", f"purchases/{order['id']}")
        self.assertTrue(self.profile.__class__.objects.filter(pk=self.profile.pk).exists())
        self.assertGreater(BusinessAction.objects.count(), before)


    def synced(self):
        from .test_product_sync import product
        from ..product_sync.writer import apply_products
        from ..product_sync.models import ProductSyncBinding
        apply_products([product(101, code=self.item.code, name=self.item.name, unit=self.item.unit)])
        binding = ProductSyncBinding.objects.get(pk=101)
        stored = GlobalProcurementSettings.objects.get(key="global")
        stored.data["productRules"] = {"categoryPurchasers": [{"categoryId": 3, "level": 3, "userId": "buyer"}]}
        stored.save()
        return binding

    def test_only_category_policy_and_fields_are_exposed(self):
        result = self.common()
        self.assertEqual(result["catalog"]["assignmentPurchaserPolicy"], "category_only")
        self.assertNotIn("seriesPurchasers", result["item"]["data"]["productRules"])
        self.assertTrue(all("defaultPurchaserUserId" not in row for row in result["catalog"]["productSeries"]))
        self.assertFalse(any(field["key"] == "seriesPurchasers" for field in result["metadata"]["fieldCatalog"]["productRules"]))

    def engineering(self):
        from .test_product_sync import product
        from ..product_sync.writer import apply_products
        from ..product_sync.models import ProductSyncBinding
        apply_products([product(202, categoryPath=[
            {"id": 84, "name": "配套工程", "level": 1},
            {"id": 103, "name": "成品安装工程", "level": 2},
            {"id": 104, "name": "灯具", "level": 3},
        ])])
        return ProductSyncBinding.objects.get(pk=202)

    def test_engineering_branch_is_removed_only_from_assignment_configuration(self):
        self.synced()
        binding = self.engineering()
        result = self.common()
        nodes = result["catalog"]["assignmentCategoryNodes"]
        self.assertTrue(any(row["categoryId"] == 1 for row in nodes))
        self.assertFalse(any(row["categoryId"] in {84, 103, 104} for row in nodes))
        self.assertFalse(any(row["sourceCategoryId"] == 104 for row in result["catalog"]["assignmentCategories"]))
        self.assertTrue(any(row["id"] == str(binding.catalog_product.series_id) for row in result["catalog"]["productSeries"]))
        self.assertTrue(binding.item.__class__.objects.filter(pk=binding.item_id).exists())

    def test_engineering_rules_cannot_be_created_or_changed_via_api(self):
        self.synced()
        self.engineering()
        before = deepcopy(GlobalProcurementSettings.objects.get().data)
        audits = BusinessAction.objects.count()
        for level, category in [(1, 84), (2, 103), (3, 104)]:
            with self.subTest(level=level):
                data = deepcopy(self.common()["item"]["data"])
                data["productRules"]["categoryPurchasers"].append({"level": level, "categoryId": category, "userId": "buyer"})
                result = self.save_common(data, status=400)
                self.assertIn("配套工程无需配置采购负责人", str(result))
        self.assertEqual(GlobalProcurementSettings.objects.get().data, before)
        self.assertEqual(BusinessAction.objects.count(), audits)

    def test_legacy_engineering_rules_are_inactive_and_retire_on_audited_save(self):
        from ..settings.resolver import purchaser_for
        ordinary = self.synced()
        engineering = self.engineering()
        stored = GlobalProcurementSettings.objects.get()
        retired = [{"categoryId": category, "level": level, "userId": "buyer2"}
                   for level, category in [(1, 84), (2, 103), (3, 104)]]
        historical = {"categoryId": 999, "level": 3, "userId": "buyer"}
        stored.data["productRules"]["categoryPurchasers"].extend([*retired, historical])
        stored.save()
        before = deepcopy(stored.data)
        current = self.common()["item"]["data"]
        self.assertEqual(current["productRules"]["categoryPurchasers"], [
            {"categoryId": 3, "level": 3, "userId": "buyer"}, historical,
        ])
        stored.refresh_from_db()
        self.assertEqual(stored.data, before, "读取不应改写历史配置")
        self.assertEqual(purchaser_for(self.ledger.pk, engineering.catalog_product.series_id), "")
        self.assertEqual(purchaser_for(self.other.pk, ordinary.catalog_product.series_id), "buyer")
        # An old page may still submit the unchanged rules; normal saving must
        # remove them without losing unrelated historical categories or audit.
        saved = self.save_common(before)["item"]["data"]
        self.assertEqual(saved["productRules"]["categoryPurchasers"], current["productRules"]["categoryPurchasers"])
        stored.refresh_from_db()
        self.assertEqual(stored.data["productRules"], saved["productRules"])
        self.assertTrue(BusinessAction.objects.filter(object_type="globalprocurementsettings", action="update").exists())

    def test_retired_rules_are_hidden_rejected_and_cannot_override_category_defaults(self):
        from ..settings.resolver import purchaser_for
        binding = self.synced()
        stored = GlobalProcurementSettings.objects.get(key="global")
        stored.data["productRules"] = {"seriesPurchasers": [{"seriesId": str(binding.catalog_product.series_id), "userId": "buyer2"}],
                                      "categoryPurchasers": [{"categoryId": 1, "level": 1, "userId": "buyer"}]}
        stored.save()
        self.assertEqual(purchaser_for(self.ledger.pk, binding.catalog_product.series_id), "buyer")
        data = self.common()["item"]["data"]
        self.assertNotIn("seriesPurchasers", data["productRules"])
        invalid = deepcopy(data)
        invalid["productRules"]["seriesPurchasers"] = [{"seriesId": str(self.item.series_id), "userId": "buyer2"}]
        self.save_common(invalid, status=400)
        saved = self.save_common(data)
        stored.refresh_from_db()
        self.assertNotIn("seriesPurchasers", stored.data["productRules"])
        self.assertEqual(saved["item"]["data"]["productRules"], data["productRules"])

    def test_third_second_first_fallback_and_explicit_clear(self):
        from ..settings.resolver import purchaser_for
        binding = self.synced()
        rules = [{"categoryId": 1, "level": 1, "userId": "buyer"},
                 {"categoryId": 2, "level": 2, "userId": "buyer2"},
                 {"categoryId": 3, "level": 3, "userId": "manager"}]
        for expected in ["manager", "buyer2", "buyer", ""]:
            data = self.common()["item"]["data"]
            data["productRules"]["categoryPurchasers"] = deepcopy(rules)
            self.save_common(data)
            self.assertEqual(purchaser_for(self.other.pk, binding.catalog_product.series_id), expected)
            if rules:
                rules.pop()
        self.assertEqual(GlobalProcurementSettings.objects.get().data["productRules"]["categoryPurchasers"], [])

    def test_category_rules_validate_directory_qualification_duplicates_and_source(self):
        self.synced()
        invalid = [
            [{"categoryId": 3, "level": 3, "userId": user}] for user in ["missing", "outsider", ""]
        ] + [[{"categoryId": 3, "level": 3, "userId": "buyer"}] * 2,
             [{"categoryId": 999999, "level": 3, "userId": "buyer"}],
             [{"categoryId": 3, "level": 4, "userId": "buyer"}]]
        for rules in invalid:
            with self.subTest(rules=rules):
                data = self.common()["item"]["data"]
                data["productRules"]["categoryPurchasers"] = rules
                self.save_common(data, status=400)
        data = self.common()["item"]["data"]
        data["productRules"]["categoryPurchasers"] = [{"categoryId": 3, "level": 3, "userId": "buyer2"}]
        self.assertEqual(self.save_common(data)["item"]["data"]["productRules"]["categoryPurchasers"], data["productRules"]["categoryPurchasers"])

    def test_unrelated_save_preserves_category_rules_but_never_series_rules(self):
        before = self.common()["item"]["data"]["productRules"]["categoryPurchasers"]
        data = self.common()["item"]["data"]
        data.pop("productRules")
        data["supplier"]["matching"]["matchByCode"] = False
        saved = self.save_common(data)["item"]["data"]
        self.assertEqual(saved["productRules"], {"categoryPurchasers": before, "materialPurchasers": []})

    def test_renaming_moving_and_same_names_follow_category_ids(self):
        from .test_product_sync import product
        from ..product_sync.writer import apply_products
        self.synced()
        two = product(102, categoryPath=[{"id": 10, "name": "合作设备", "level": 1}, {"id": 20, "name": "讲台", "level": 2}, {"id": 23, "name": "电子讲台", "level": 3}])
        apply_products([two])
        data = self.common()["item"]["data"]
        rules = [{"categoryId": 3, "level": 3, "userId": "buyer"}, {"categoryId": 23, "level": 3, "userId": "buyer2"}]
        data["productRules"]["categoryPurchasers"] = rules
        self.save_common(data)
        moved = product(101, code=self.item.code, name=self.item.name, unit=self.item.unit,
                        categoryPath=[{"id": 30, "name": "自制家具", "level": 1}, {"id": 31, "name": "新上级", "level": 2}, {"id": 3, "name": "新分类名", "level": 3}])
        apply_products([moved, moved])
        current = self.common()
        self.assertEqual(current["item"]["data"]["productRules"]["categoryPurchasers"], rules)
        leaf = next(row for row in current["catalog"]["assignmentCategoryNodes"] if row["categoryId"] == 3)
        self.assertEqual((leaf["name"], leaf["categoryPath"][0]["name"]), ("新分类名", "自制家具"))

    def test_removal_allows_manual_approval_and_keeps_frozen_assignment_receivable(self):
        self.synced()
        first = self.approved_task()
        frozen = deepcopy(first["assignments"])
        stored = GlobalProcurementSettings.objects.get()
        stored.data["productRules"]["seriesPurchasers"] = [{"seriesId": str(self.item.series_id), "userId": "buyer"}]
        stored.save()
        data = self.common()["item"]["data"]
        data["productRules"]["categoryPurchasers"] = []
        self.save_common(data)
        for ledger in [self.ledger, self.other]:
            pending = self.task(self.demand(ledgerId=str(ledger.pk))["taskIds"][0])
            group = pending["intakeSeries"][0]
            self.assertEqual(group["issues"], [])
            self.assertEqual(group["defaultPurchaserUserId"], "")
            self.assertTrue(group["warnings"])
            payload = {"expectedVersion": pending["version"],
                "sourceSignature": pending["sourceSignature"], "decision": "approve", "assignments": [
                    {"productId": row["id"], "purchaserUserId": ""} for row in pending["products"]]}
            self.api("post", f"tasks/{pending['id']}/review", payload, status=400)
            for assignment in payload["assignments"]:
                assignment["purchaserUserId"] = "buyer2"
            approved = self.api("post", f"tasks/{pending['id']}/review", payload)["item"]
            self.assertTrue(all(row["purchaserUserId"] == "buyer2" for row in approved["assignments"]))
        refreshed = self.task(first["id"])
        self.assertEqual(refreshed["assignments"], frozen)
        received = self.api("post", f"tasks/{first['id']}/receive", {"expectedVersion": refreshed["version"],
            "sourceSignature": refreshed["sourceSignature"], "confirmedDeliveryDate": self.due}, user="buyer")["item"]
        assignment_values = lambda rows: [(row["id"], row["taskProductId"], row["purchaserUserId"]) for row in rows]
        self.assertEqual(assignment_values(received["assignments"]), assignment_values(frozen))
        self.assertEqual(received["reviews"], first["reviews"])
