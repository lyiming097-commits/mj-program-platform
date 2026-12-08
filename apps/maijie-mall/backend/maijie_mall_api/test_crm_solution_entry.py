import json
from unittest.mock import patch

from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings

from .crm_solution_entry import crm_open_solution
from .crm_source import CrmPermissionDenied, CrmSourceError, _crm_sync_cache_key, _crm_sync_fresh_key
from .models import AppUser, AuditLog, Opportunity, Solution


@override_settings(MALL_PUBLIC_BASE_URL="https://example.test/maijie-mall")
class CrmSolutionEntryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.factory = RequestFactory()
        self.user = AppUser.objects.create(auth_user_id="sales-1", name="销售一")
        self.row = {"id": "crm-new", "name": "新商机", "customerName": "学校",
                    "ownerUserId": self.user.auth_user_id, "owner": self.user.name,
                    "stage": "在跟线索", "status": "active", "orderType": "产品销售"}
        self.source = patch("maijie_mall_api.crm_solution_entry._request_payload", return_value={"item": self.row}).start()
        self.codes = patch("maijie_mall_api.api_utils.permission_codes", return_value=["solution.edit"]).start()
        self.addCleanup(patch.stopall)

    def request(self, user_id="sales-1", method="post"):
        request = getattr(self.factory, method)("/api/maijie-mall/integrations/crm/opportunities/crm-new/open-solution")
        request.auth_user_id = user_id
        request.auth_user_name = user_id
        return request

    def call(self, request=None):
        with self.captureOnCommitCallbacks(execute=True):
            response = crm_open_solution(request or self.request(), "crm-new")
        return response, json.loads(response.content)

    def project(self, **kwargs):
        return Opportunity.objects.create(source_opportunity_id="crm-new", name="项目", customer_name="学校", **kwargs)

    def test_click_creates_project_and_private_unsaved_solution(self):
        response, payload = self.call()
        self.assertEqual(response.status_code, 201)
        data = payload["data"]
        solution = Solution.objects.get()
        project = Opportunity.objects.get()
        self.assertEqual(project.source_opportunity_id, self.row["id"])
        self.assertEqual(project.name, self.row["name"])
        self.assertEqual(solution.created_by_id, self.user.id)
        self.assertEqual((solution.version_no, solution.review_status), (0, "draft"))
        self.assertEqual(data["projectDetailUrl"], f"https://example.test/maijie-mall/#/opportunity/{project.id}/solution/{solution.id}")
        self.assertTrue(data["created"])
        self.source.assert_called_once_with(self.source.call_args.args[0], "opportunities/crm-new")
        self.assertEqual(AuditLog.objects.filter(object_type="solution", action="create").count(), 1)

    def test_retry_reuses_same_project_and_own_workspace(self):
        _, first = self.call()
        response, second = self.call()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(first["data"]["solutionId"], second["data"]["solutionId"])
        self.assertFalse(second["data"]["created"])
        self.assertEqual((Opportunity.objects.count(), Solution.objects.count()), (1, 1))

    def test_existing_project_creates_workspace_without_duplicate_project(self):
        project = self.project()
        _, payload = self.call()
        self.assertEqual(payload["data"]["opportunityId"], project.id)
        self.assertEqual(Opportunity.objects.count(), 1)

    def test_approved_solution_is_opened_without_creating(self):
        project = self.project()
        solution = Solution.objects.create(opportunity=project, name="已有方案", version_no=1,
                                           review_status="approved", is_current=True)
        response, payload = self.call()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["data"]["solutionId"], solution.id)
        self.assertEqual(Solution.objects.count(), 1)

    def test_other_users_private_draft_is_never_returned(self):
        project = self.project()
        other = AppUser.objects.create(auth_user_id="sales-2", name="销售二")
        private = Solution.objects.create(opportunity=project, created_by=other, name="私有草稿")
        _, payload = self.call()
        self.assertNotEqual(payload["data"]["solutionId"], private.id)
        self.assertEqual(Solution.objects.get(pk=payload["data"]["solutionId"]).created_by_id, self.user.id)

    def test_linked_mall_project_is_reused(self):
        project = Opportunity.objects.create(linked_crm_opportunity_id="crm-new", name="商城项目", customer_name="学校")
        _, payload = self.call()
        self.assertEqual(payload["data"]["opportunityId"], project.id)
        self.assertEqual(Opportunity.objects.count(), 1)

    def test_no_permission_does_not_query_crm_or_create(self):
        self.codes.return_value = []
        response, _ = self.call()
        self.assertEqual(response.status_code, 403)
        self.source.assert_not_called()
        self.assertEqual((Opportunity.objects.count(), Solution.objects.count()), (0, 0))

    def test_crm_denial_does_not_create_even_for_known_project(self):
        self.project()
        self.source.side_effect = CrmPermissionDenied("无权查看")
        response, _ = self.call()
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Solution.objects.exists())

    def test_source_failure_can_be_retried_without_partial_writes(self):
        self.source.side_effect = CrmSourceError("CRM 暂不可用")
        response, _ = self.call()
        self.assertEqual(response.status_code, 502)
        self.assertFalse(Opportunity.objects.exists())
        self.source.side_effect = None
        response, _ = self.call()
        self.assertEqual(response.status_code, 201)

    def test_mismatched_source_id_is_rejected(self):
        self.source.return_value = {"item": {**self.row, "id": "other"}}
        response, _ = self.call()
        self.assertEqual(response.status_code, 502)
        self.assertFalse(Opportunity.objects.exists())

    def test_failed_opportunity_rolls_back_project_creation(self):
        self.row["status"] = Opportunity.CRM_STATUS_FAILED
        response, _ = self.call()
        self.assertEqual(response.status_code, 409)
        self.assertEqual((Opportunity.objects.count(), Solution.objects.count()), (0, 0))

    def test_get_never_creates(self):
        response, _ = self.call(self.request(method="get"))
        self.assertEqual(response.status_code, 405)
        self.source.assert_not_called()
        self.assertFalse(Opportunity.objects.exists())

    def test_effective_proxy_identity_is_preserved_for_crm(self):
        request = self.request()
        request.auth_actor_user_id = "admin-actor"
        request.META["HTTP_AUTHORIZATION"] = "Bearer test-effective-identity"
        self.call(request)
        self.assertIs(self.source.call_args.args[0], request)

    def test_verified_id_extends_visibility_without_marking_full_snapshot_fresh(self):
        request = self.request()
        cache.set(_crm_sync_cache_key(request), [900])
        _, payload = self.call(request)
        self.assertEqual(cache.get(_crm_sync_cache_key(request)), [900, payload["data"]["opportunityId"]])
        self.assertFalse(cache.get(_crm_sync_fresh_key(request)))
