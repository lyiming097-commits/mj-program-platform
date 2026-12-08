from unittest.mock import patch

from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings

from .api_utils import current_user
from .crm_source import (
    CrmPermissionDenied, CrmSourceError, _crm_sync_cache_key, _crm_sync_fresh_key,
    _request_headers, crm_sync_access_denied,
    fetch_crm_customers, fetch_crm_opportunity_detail, sync_crm_opportunities,
)
from .models import AppUser, Opportunity
from .serializers import opportunity_out, opportunity_summary_out


@override_settings(
    AUTH_COOKIE_NAME="mj_auth_token",
    CRM_PROJECT_SOURCE={"BASE_URL": "http://crm-backend:8000/api/crm/", "TIMEOUT_SECONDS": 8},
)
class CrmProjectSourceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.factory = RequestFactory()
        self.request = self.factory.get(
            "/api/maijie-mall/opportunities",
            HTTP_COOKIE="mj_auth_token=token-value; unrelated_secret=must-not-forward",
        )
        self.request.auth_user_id = "sales-1"
        self.request.auth_user_name = "销售一"
        self.request.auth_actor_user_id = ""
        self.request.auth_actor_name = ""
        self.request.auth_is_proxy = False
        self.request.auth_can_use_system_admin = False
        self.user = current_user(self.request)

    @patch("maijie_mall_api.crm_source._request_json")
    def test_crm_permission_denial_is_cached_per_user(self, request_json):
        request_json.side_effect = CrmPermissionDenied("当前账号无权读取 CRM 客户和商机")

        with self.assertRaises(CrmPermissionDenied):
            sync_crm_opportunities(self.request, self.user)
        with self.assertRaises(CrmPermissionDenied):
            sync_crm_opportunities(self.request, self.user)

        self.assertTrue(crm_sync_access_denied(self.request))
        self.assertEqual(request_json.call_count, 1)
        self.assertEqual(sync_crm_opportunities(self.request, self.user, background=True), (None, False))

        other_request = self.factory.get("/api/maijie-mall/opportunities")
        other_request.auth_user_id = "sales-2"
        other_request.auth_actor_user_id = ""
        other_request.auth_can_use_system_admin = False
        self.assertFalse(crm_sync_access_denied(other_request))

    @patch("maijie_mall_api.crm_source._request_json")
    def test_transient_crm_errors_are_not_cached_as_permission_denials(self, request_json):
        request_json.side_effect = CrmSourceError("CRM 服务暂时不可用")

        for _ in range(2):
            with self.assertRaises(CrmSourceError):
                sync_crm_opportunities(self.request, self.user)

        self.assertFalse(crm_sync_access_denied(self.request))
        self.assertEqual(request_json.call_count, 2)

    @override_settings(CRM_PROJECT_SOURCE={
        "BASE_URL": "http://crm-backend:8000/api/crm/",
        "TIMEOUT_SECONDS": 8,
        "SYNC_INTERVAL_SECONDS": 300,
    })
    @patch("maijie_mall_api.crm_source._request_json")
    @patch("maijie_mall_api.crm_source._start_background_crm_sync", return_value=True)
    def test_first_background_sync_never_waits_for_crm(self, start_refresh, request_json):
        result = sync_crm_opportunities(self.request, self.user, background=True)

        self.assertEqual(result, (None, True))
        start_refresh.assert_called_once_with(self.request, self.user)
        request_json.assert_not_called()

    @override_settings(CRM_PROJECT_SOURCE={
        "BASE_URL": "http://crm-backend:8000/api/crm/",
        "TIMEOUT_SECONDS": 8,
        "SYNC_INTERVAL_SECONDS": 300,
    })
    @patch("maijie_mall_api.crm_source._start_background_crm_sync", return_value=True)
    def test_background_sync_serves_last_snapshot_while_refreshing(self, start_refresh):
        opportunity = Opportunity.objects.create(
            source_opportunity_id="stale-visible",
            name="最近可见项目",
            customer_name="客户",
            owner=self.user,
        )
        cache.set(_crm_sync_cache_key(self.request), [opportunity.id], timeout=600)

        result = sync_crm_opportunities(self.request, self.user, background=True)

        self.assertEqual(result, ([opportunity.id], True))
        start_refresh.assert_called_once_with(self.request, self.user)

    @override_settings(CRM_PROJECT_SOURCE={
        "BASE_URL": "http://crm-backend:8000/api/crm/",
        "TIMEOUT_SECONDS": 8,
        "SYNC_INTERVAL_SECONDS": 300,
    })
    @patch("maijie_mall_api.crm_source._start_background_crm_sync")
    def test_background_sync_reuses_fresh_snapshot_without_refreshing(self, start_refresh):
        opportunity = Opportunity.objects.create(
            source_opportunity_id="fresh-visible",
            name="当前可见项目",
            customer_name="客户",
            owner=self.user,
        )
        cache.set(_crm_sync_cache_key(self.request), [opportunity.id], timeout=600)
        cache.set(_crm_sync_fresh_key(self.request), "1", timeout=300)

        result = sync_crm_opportunities(self.request, self.user, background=True)

        self.assertEqual(result, ([opportunity.id], False))
        start_refresh.assert_not_called()

    @override_settings(CRM_PROJECT_SOURCE={
        "BASE_URL": "http://crm-backend:8000/api/crm/",
        "TIMEOUT_SECONDS": 8,
        "SYNC_INTERVAL_SECONDS": 300,
    })
    @patch("maijie_mall_api.crm_source._request_json", return_value=[])
    def test_forced_refresh_bypasses_retained_snapshot(self, request_json):
        cache.set(_crm_sync_cache_key(self.request), [999], timeout=600)

        result = sync_crm_opportunities(self.request, self.user, force=True)

        self.assertEqual(result, [])
        request_json.assert_called_once_with(self.request, "opportunities")

    def test_only_platform_auth_cookie_is_forwarded_to_crm(self):
        headers = _request_headers(self.request)
        self.assertEqual(headers["Cookie"], "mj_auth_token=token-value")
        self.assertNotIn("unrelated_secret", headers["Cookie"])

    @patch("maijie_mall_api.crm_source._request_json")
    def test_crm_rows_create_local_business_snapshot(self, request_json):
        request_json.return_value = [{
            "id": "opp-100",
            "name": "智慧教室建设",
            "customerId": "cust-100",
            "customerName": "第一中学",
            "stage": "solution_design",
            "status": "失败/放弃",
            "owner": "销售一",
            "ownerUserId": "sales-1",
            "participantUserIds": ["presales-1"],
            "participants": ["售前一"],
            "departmentId": "dept-1",
            "department": "教育行业部",
            "departments": [{"id": "dept-1", "name": "教育行业部"}],
            "amount": 120000,
            "totalAmount": 150000,
            "probability": 60,
            "projectTime": "第三季度",
            "expectedCompletionStartDate": "2026-07-01",
            "expectedCompletionEndDate": "2026-08-31",
            "expectedCloseDate": "2026-09-01",
            "canParticipate": "智慧终端、扩声设备",
            "bidTime": "2026-08-15 09:00",
            "bidRemark": "现场投标",
            "contractAttachment": [{"name": "合同.pdf", "url": "/media/contract.pdf"}],
            "integrationWorkTypes": ["布线", "安装"],
            "cableIncluded": "yes",
            "overview": "建设 12 间智慧教室",
            "purchaseNeed": "显示与扩声设备",
            "classroomCount": 12,
        }]

        ids = sync_crm_opportunities(self.request, self.user)
        item = Opportunity.objects.get(id=ids[0])

        self.assertEqual(item.source_opportunity_id, "opp-100")
        self.assertEqual(item.source_customer_id, "cust-100")
        self.assertEqual(item.crm_status, Opportunity.CRM_STATUS_FAILED)
        self.assertTrue(item.is_history)
        serialized = opportunity_out(item)
        self.assertEqual(serialized["crm_status"], Opportunity.CRM_STATUS_FAILED)
        self.assertTrue(serialized["is_history"])
        self.assertEqual(item.customer_name, "第一中学")
        self.assertEqual(item.participants, ["presales-1"])
        self.assertEqual(item.participant_names, ["售前一"])
        self.assertEqual(item.source_department["departmentId"], "dept-1")
        self.assertEqual(item.expected_amount, 120000)
        self.assertEqual(item.crm_total_amount, 150000)
        self.assertEqual(item.project_time, "第三季度")
        self.assertEqual(item.project_start_date.isoformat(), "2026-07-01")
        self.assertEqual(item.project_end_date.isoformat(), "2026-08-31")
        self.assertEqual(item.our_products, "智慧终端、扩声设备")
        self.assertEqual(item.bid_remark, "现场投标")
        self.assertEqual(item.contract_attachments[0]["name"], "合同.pdf")
        self.assertEqual(item.integration_work_types, ["布线", "安装"])
        self.assertEqual(item.cable_included, "yes")
        self.assertEqual(item.crm_raw_snapshot["id"], "opp-100")
        self.assertIsNotNone(item.crm_synced_at)
        self.assertEqual(item.classroom_count, 12)

    @patch("maijie_mall_api.crm_source._request_json")
    def test_linked_mall_project_is_reused_instead_of_projected_twice(self, request_json):
        local = Opportunity.objects.create(
            linked_crm_opportunity_id="mall-crm-linked",
            name="商城创建项目",
            customer_name="测试客户",
            owner=self.user,
            created_by=self.user,
        )
        duplicate = Opportunity.objects.create(
            source_opportunity_id="mall-crm-linked",
            name="商城创建项目",
            customer_name="测试客户",
            owner=self.user,
        )
        request_json.return_value = [{
            "id": "mall-crm-linked",
            "name": "商城创建项目",
            "customerName": "测试客户",
            "owner": self.user.name,
            "ownerUserId": self.user.auth_user_id,
        }]

        synced_ids = sync_crm_opportunities(self.request, self.user)

        duplicate.refresh_from_db()
        self.assertEqual(synced_ids, [local.id])
        self.assertTrue(duplicate.is_deleted)
        self.assertEqual(
            Opportunity.objects.filter(is_deleted=False, name="商城创建项目").count(),
            1,
        )

    @patch("maijie_mall_api.crm_source._request_json")
    def test_crm_sync_hides_known_excel_duplicate_when_original_is_unambiguous(self, request_json):
        duplicate = Opportunity.objects.create(
            source_opportunity_id="opp-import-final-duplicate",
            name="同名 CRM 项目",
            customer_name="同一客户",
            owner=self.user,
        )
        request_json.return_value = [
            {
                "id": "opp-original",
                "name": "同名 CRM 项目",
                "customerName": "同一客户",
                "owner": self.user.name,
                "ownerUserId": self.user.auth_user_id,
            },
            {
                "id": "opp-import-final-duplicate",
                "name": "同名 CRM 项目",
                "customerName": "同一客户",
                "owner": self.user.name,
                "ownerUserId": self.user.auth_user_id,
            },
        ]

        synced_ids = sync_crm_opportunities(self.request, self.user)

        original = Opportunity.objects.get(source_opportunity_id="opp-original")
        duplicate.refresh_from_db()
        self.assertEqual(synced_ids, [original.id])
        self.assertTrue(duplicate.is_deleted)

    @patch("maijie_mall_api.crm_source._request_json")
    def test_crm_sync_restores_prefixed_project_when_it_is_the_current_crm_row(self, request_json):
        Opportunity.objects.create(
            source_opportunity_id="opp-original",
            name="同名 CRM 项目",
            customer_name="同一客户",
            owner=self.user,
        )
        duplicate = Opportunity.objects.create(
            source_opportunity_id="opp-import-final-duplicate",
            name="同名 CRM 项目",
            customer_name="同一客户",
            owner=self.user,
            is_deleted=True,
        )
        request_json.return_value = [
            {
                "id": "opp-import-final-duplicate",
                "name": "同名 CRM 项目",
                "customerName": "同一客户",
                "owner": self.user.name,
                "ownerUserId": self.user.auth_user_id,
            },
        ]

        synced_ids = sync_crm_opportunities(self.request, self.user)

        duplicate.refresh_from_db()
        self.assertEqual(synced_ids, [duplicate.id])
        self.assertFalse(duplicate.is_deleted)


    @patch("maijie_mall_api.crm_source._request_json")
    def test_missing_owner_id_does_not_assign_syncing_user(self, request_json):
        request_json.return_value = [{
            "id": "crm-owner-missing", "name": "历史 CRM 项目",
            "customerName": "第一中学", "owner": "原负责人", "ownerUserId": "",
        }]

        item = Opportunity.objects.get(id=sync_crm_opportunities(self.request, self.user)[0])
        self.assertIsNone(item.owner_id)
        self.assertEqual(opportunity_out(item)["owner_name"], "原负责人")
        self.assertEqual(opportunity_summary_out(item)["owner_name"], "原负责人")

        other_request = self.factory.get("/api/maijie-mall/opportunities")
        other_request.auth_user_id = "another-sync-user"
        other_request.auth_actor_user_id = ""
        other_request.auth_can_use_system_admin = False
        sync_crm_opportunities(other_request, current_user(other_request))
        item.refresh_from_db()
        self.assertIsNone(item.owner_id)

    @patch("maijie_mall_api.crm_source._request_json")
    def test_verified_crm_owner_survives_sync_until_source_changes(self, request_json):
        row = {
            "id": "crm-verified-owner", "name": "历史 CRM 项目",
            "customerName": "第一中学", "owner": "已核实负责人", "ownerUserId": "",
        }
        request_json.return_value = [row]
        item = Opportunity.objects.get(id=sync_crm_opportunities(self.request, self.user)[0])
        verified = AppUser.objects.create(auth_user_id="verified-owner", name="已核实负责人")
        item.owner = verified
        item.crm_owner_override = verified
        item.save(update_fields=["owner", "crm_owner_override"])

        sync_crm_opportunities(self.request, self.user)
        item.refresh_from_db()
        self.assertEqual(item.owner_id, verified.id)
        self.assertEqual(item.crm_owner_override_id, verified.id)

        request_json.return_value = [{**row, "owner": "另一负责人"}]
        sync_crm_opportunities(self.request, self.user)
        item.refresh_from_db()
        self.assertIsNone(item.owner_id)
        self.assertIsNone(item.crm_owner_override_id)
        self.assertEqual(opportunity_summary_out(item)["owner_name"], "另一负责人")

        request_json.return_value = [{**row, "owner": "来源负责人", "ownerUserId": "source-owner"}]
        sync_crm_opportunities(self.request, self.user)
        item.refresh_from_db()
        self.assertEqual(item.owner.auth_user_id, "source-owner")
        self.assertIsNone(item.crm_owner_override_id)

    @patch("maijie_mall_api.crm_source._request_json")
    def test_legacy_failed_stage_maps_to_failed_crm_status(self, request_json):
        request_json.return_value = [{
            "id": "opp-legacy-failed",
            "name": "旧版失败商机",
            "customerName": "第一中学",
            "stage": "失败/放弃",
            "ownerUserId": "sales-1",
        }]

        ids = sync_crm_opportunities(self.request, self.user)
        item = Opportunity.objects.get(id=ids[0])

        self.assertEqual(item.crm_status, Opportunity.CRM_STATUS_FAILED)
        self.assertTrue(item.is_history)

    @patch("maijie_mall_api.crm_source._request_json")
    def test_display_placeholders_in_optional_crm_fields_do_not_abort_sync(self, request_json):
        request_json.return_value = [{
            "id": "opp-placeholder-values",
            "name": "占位值商机",
            "customerName": "第一中学",
            "ownerUserId": "sales-1",
            "probability": "无",
            "classroomCount": "暂无",
            "amount": "--",
            "expectedCompletionStartDate": "无",
        }]

        ids = sync_crm_opportunities(self.request, self.user)
        item = Opportunity.objects.get(id=ids[0])

        self.assertIsNone(item.success_rate)
        self.assertIsNone(item.classroom_count)
        self.assertIsNone(item.expected_amount)
        self.assertIsNone(item.project_start_date)

    @patch("maijie_mall_api.crm_source._request_json")
    def test_customer_list_is_returned_from_crm(self, request_json):
        request_json.return_value = [{
            "id": "cust-100",
            "name": "第一中学",
            "owner": "销售一",
            "updatedAt": "2026-07-29T08:00:00+00:00",
        }]

        self.assertEqual(fetch_crm_customers(self.request), [{
            "id": "cust-100",
            "name": "第一中学",
            "owner_name": "销售一",
            "latest": "2026-07-29T08:00:00+00:00",
        }])

    @patch("maijie_mall_api.crm_source._request_payload")
    def test_opportunity_detail_includes_crm_children_and_customer_contacts(self, request_payload):
        request_payload.side_effect = [
            {
                "item": {"id": "opp-100", "customerId": "cust/100", "name": "智慧教室建设"},
                "integrators": [{"id": "dealer-1", "name": "经销商一"}],
                "competitors": [{"id": "competitor-1", "vendor": "竞品一"}],
                "products": [],
            },
            {"items": [{"id": "contact-1", "name": "联系人一", "phone": "13800000000"}]},
        ]

        detail = fetch_crm_opportunity_detail(self.request, "opp/100")

        self.assertEqual(detail["item"]["name"], "智慧教室建设")
        self.assertEqual(detail["integrators"][0]["name"], "经销商一")
        self.assertEqual(detail["competitors"][0]["vendor"], "竞品一")
        self.assertEqual(detail["contacts"][0]["name"], "联系人一")
        self.assertEqual(detail["source"], "crm")
        self.assertEqual(request_payload.call_args_list[0].args[1], "opportunities/opp%2F100")
        self.assertEqual(request_payload.call_args_list[1].args[1], "customers/cust%2F100/contacts")

    @patch("maijie_mall_api.crm_source._request_payload")
    def test_opportunity_detail_remains_available_when_contacts_are_forbidden(self, request_payload):
        request_payload.side_effect = [
            {
                "item": {"id": "opp-100", "customerId": "cust-100"},
                "integrators": [],
                "competitors": [],
            },
            CrmSourceError("当前账号无权读取 CRM 客户和商机"),
        ]

        detail = fetch_crm_opportunity_detail(self.request, "opp-100")

        self.assertEqual(detail["item"]["id"], "opp-100")
        self.assertEqual(detail["contacts"], [])
