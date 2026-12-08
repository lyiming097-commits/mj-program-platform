from copy import deepcopy
from io import BytesIO, StringIO
import json
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from .models import Department, DepartmentManager, DepartmentMembership, Employee, InitialDirectoryImport


DIRECTORY_URL = "/api/hr-administration/organization/directory"
SNAPSHOT = {
    "schema_version": 1,
    "source_revision": 31,
    "departments": [
        {"code": "branch", "name": "分部", "parent_id": "root", "enabled": True},
        {"code": "root", "name": "总公司", "parent_id": None, "enabled": True},
    ],
    "employees": [
        {"staff_id": "a", "name": "测试甲", "status": "在职"},
        {"staff_id": "b", "name": "测试乙", "status": "离职"},
    ],
    "memberships": [
        {"department_id": "root", "employee_id": "a"},
        {"department_id": "branch", "employee_id": "a"},
        {"department_id": "branch", "employee_id": "b"},
    ],
    "managers": [{"department_id": "branch", "employee_id": "a", "sort_order": 0}],
}


def import_snapshot(snapshot):
    stdin = SimpleNamespace(buffer=BytesIO(json.dumps(snapshot).encode()))
    with patch("sys.stdin", stdin):
        call_command("import_initial_directory", stdout=StringIO())


class InitialDirectoryTests(TestCase):
    def test_import_keeps_relationships_and_reimport_cannot_overwrite_local_data(self):
        import_snapshot(SNAPSHOT)
        self.assertEqual(Department.objects.get(pk="branch").parent_id, "root")
        self.assertEqual(DepartmentMembership.objects.filter(employee_id="a").count(), 2)
        self.assertEqual(DepartmentManager.objects.get().employee_id, "a")
        self.assertEqual(InitialDirectoryImport.objects.get().source_revision, 31)

        Department.objects.filter(pk="branch").update(name="人事自行调整")
        import_snapshot(SNAPSHOT)
        newer = {**SNAPSHOT, "source_revision": 32}
        with self.assertRaises(CommandError):
            import_snapshot(newer)
        self.assertEqual(Department.objects.get(pk="branch").name, "人事自行调整")

    def test_invalid_tree_and_dangling_member_leave_database_empty(self):
        broken_tree = deepcopy(SNAPSHOT)
        broken_tree["departments"][1]["parent_id"] = "branch"
        dangling_member = deepcopy(SNAPSHOT)
        dangling_member["memberships"][0]["employee_id"] = "missing"
        for snapshot in (broken_tree, dangling_member):
            with self.subTest(snapshot=snapshot), self.assertRaises(CommandError):
                import_snapshot(snapshot)
        self.assertFalse(Department.objects.exists())
        self.assertFalse(Employee.objects.exists())
        self.assertFalse(InitialDirectoryImport.objects.exists())


class DirectoryAccessTests(TestCase):
    def setUp(self):
        import_snapshot(SNAPSHOT)

    def test_authenticated_directory_reads_current_hr_database_only(self):
        self.client.cookies["mj_auth_token"] = "test-session"
        with patch("platform_auth.middleware.introspect_auth_token", return_value={"userId": "a", "canManagePlatformSettings": True}):
            Department.objects.filter(pk="branch").update(name="人事分部")
            response = self.client.get(DIRECTORY_URL)

        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        payload = response.json()
        self.assertEqual([staff["staff_id"] for staff in payload["employees"]], ["a"])
        self.assertEqual(payload["departments"][0]["name"], "人事分部")
        self.assertEqual(payload["memberships"], [["branch", "a"], ["root", "a"]])

    def test_unprivileged_session_does_not_get_directory(self):
        self.assertEqual(self.client.get(DIRECTORY_URL).status_code, 401)
        self.client.cookies["mj_auth_token"] = "test-session"
        with patch("platform_auth.middleware.introspect_auth_token", return_value={"userId": "a", "canManagePlatformSettings": False}):
            self.assertEqual(self.client.get(DIRECTORY_URL).status_code, 403)

    @override_settings(HR_DIRECTORY_PREVIEW=True)
    def test_preview_validates_same_session_and_checks_permission(self):
        self.assertEqual(self.client.get(DIRECTORY_URL).status_code, 401)
        self.client.cookies["mj_auth_token"] = "test-session"
        with patch("hr_administration_api.platform.HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"userId": "a", "canManagePlatformSettings": false}'
            self.assertEqual(self.client.get(DIRECTORY_URL).status_code, 403)
            response.read.return_value = b'{"userId": "a", "canManagePlatformSettings": true}'
            self.assertEqual(self.client.get(DIRECTORY_URL).status_code, 200)
            self.assertEqual(self.client.get(DIRECTORY_URL, REMOTE_ADDR="192.0.2.1").status_code, 403)
            connection.return_value.request.assert_called_with(
                "GET", "/api/auth/session/validate", headers={"Cookie": "mj_auth_token=test-session"},
            )
