import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from . import org_client, views
from .org_client import AuthOrgClientError


class EmployeeSearchTests(TestCase):
    def test_queries_use_authoritative_employee_search_and_fixed_account_filters(self):
        person = {"userId": "staff-23", "name": "江颂扬", "pinyin": "jiangsongyang", "pinyinInitials": "jsy"}
        for keyword in ["", "staff-23", "江颂扬", "Jiang Song Yang", "jiang-song-yang", "jsy", "江sy"]:
            with self.subTest(keyword=keyword), patch.object(org_client, "_post", return_value={
                "ok": True, "items": [person], "total": 1, "orgRevision": 21,
            }) as post, patch.object(views, "get_auth_organization_snapshot") as snapshot:
                request = RequestFactory().get("/directory/employees", {
                    "keyword": keyword, "status": "all", "accountStatus": "all", "departmentIds": "forged",
                })
                response = views.employee_directory(request)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(json.loads(response.content), {
                    "items": [person], "count": 1, "orgRevision": 21, "directorySource": "auth",
                })
                post.assert_called_once_with("users/search", {
                    "keyword": keyword, "status": "active", "accountStatus": "enabled",
                    "includeDepartments": True, "limit": 100, "offset": 0,
                })
                snapshot.assert_not_called()

    def test_all_matching_pages_are_loaded_without_losing_revision(self):
        page = [{"userId": str(i)} for i in range(100)]
        with patch.object(org_client, "_post", side_effect=[
            {"items": page, "total": 101, "orgRevision": 21},
            {"items": [{"userId": "last"}], "total": 101, "orgRevision": 21},
        ]) as post:
            response = views.employee_directory(RequestFactory().get("/directory/employees", {"q": "j"}))
        self.assertEqual(json.loads(response.content)["count"], 101)
        self.assertEqual(post.call_args_list[1].args[1]["offset"], 100)
        self.assertEqual(post.call_args_list[1].args[1]["keyword"], "j")

    def test_revision_change_does_not_return_partial_or_mixed_results(self):
        with patch.object(org_client, "_post", side_effect=[
            {"items": [{"userId": str(i)} for i in range(100)], "total": 101, "orgRevision": 21},
            {"items": [{"userId": "last"}], "total": 101, "orgRevision": 22},
        ]):
            response = views.employee_directory(RequestFactory().get("/directory/employees"))
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("items", json.loads(response.content))

    def test_unavailable_auth_does_not_fall_back_to_local_people(self):
        with patch.object(org_client, "_post", side_effect=AuthOrgClientError("组织服务不可用", 503)):
            response = views.employee_directory(RequestFactory().get("/directory/employees"))
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("items", json.loads(response.content))
