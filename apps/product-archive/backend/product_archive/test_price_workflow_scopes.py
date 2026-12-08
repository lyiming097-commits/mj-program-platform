import importlib
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.test import TestCase
from product_identity.org_client import AuthOrgClientError

from . import price_workflow as workflow, price_submissions, price_notifications, views
from .models import ProductArchivePriceWorkflowSettings as Settings, ProductArchivePriceNotification as Notice, ProductArchivePriceSubmission, ProductArchivePriceRelease
from .price_workflow_scopes import person_scopes, canonical_scopes, resolve_members
from .test_price_releases import PriceReleaseFixture
from .test_support import set_business_identity


class PriceScopeTests(PriceReleaseFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.departments = [
            {"deptId": "D", "name": "产品部"}, {"deptId": "CHILD", "parentDeptId": "D", "name": "研发组"},
            {"deptId": "DEEP", "parentDeptId": "CHILD", "name": "软件组"}, {"deptId": "EMPTY", "name": "空部门"},
        ]
        self.employees = [
            {"userId": "EDITOR", "name": "编辑人员", "departments": [{"deptId": "D", "name": "产品部"}]},
            {"userId": "OTHER", "name": "下级人员", "departmentIds": ["CHILD", "DEEP"]},
            {"userId": "DEEPUSER", "name": "深层人员", "departmentIds": ["DEEP"]},
        ]
        self.directory = patch.object(views, "get_auth_organization_snapshot", side_effect=lambda: (deepcopy(self.departments), deepcopy(self.employees), 7)).start()
        self.addCleanup(patch.stopall)

    def scope(self, include=True, exclude=(), direct=()):
        return {"departments": [{"id": "D", "includeSubDepartments": include}],
                "employees": [{"id": uid} for uid in direct], "excludedEmployees": [{"id": uid} for uid in exclude]}

    def configure(self, target_stage, scopes, **extra):
        record = Settings.objects.first()
        payload = {"revision": views.item_revision(record) if record else "", "orgRevision": 7, "stage": target_stage, "scopes": scopes, **extra}
        return workflow.price_workflow_settings(self.factory.put("/", json.dumps(payload), content_type="application/json"))

    def test_subdepartments_and_multiple_memberships_merge_and_exclusion_wins(self):
        for include, expected in [(False, {"EDITOR"}), (True, {"EDITOR", "OTHER", "DEEPUSER"})]:
            scopes = canonical_scopes(self.scope(include), self.departments, self.employees)
            self.assertEqual({row["id"] for row in resolve_members(self.request(), scopes)}, expected)
        scopes = self.scope(direct=["EDITOR", "OTHER"], exclude=["OTHER"])
        scopes["departments"].append({"id": "CHILD", "includeSubDepartments": True})
        scopes = canonical_scopes(scopes, self.departments, self.employees)
        self.assertEqual(len(scopes["departments"]), 1)
        members = resolve_members(self.request(), scopes)
        self.assertEqual([row["id"] for row in members], ["EDITOR", "DEEPUSER"])
        self.assertEqual(members[0]["sources"], ["指定人员", "产品部（含子部门）"])
        scopes["excludedEmployees"] = []
        self.assertEqual(len(resolve_members(self.request(), scopes)), 3)

    def test_empty_effective_members_never_restore_default_modification_authority(self):
        self.assertTrue(workflow.can_operate(self.request(user="EDITOR"), "modification"))
        for scopes in [self.scope(exclude=["EDITOR", "OTHER", "DEEPUSER"]),
                       {**person_scopes(), "departments": [{"id": "EMPTY"}]},
                       {**person_scopes(), "excludedEmployees": [{"id": "OTHER"}]}]:
            self.assertEqual(self.configure("modification", scopes).status_code, 200)
            self.assertFalse(workflow.can_operate(self.request(user="EDITOR"), "modification"))
            self.assertTrue(workflow.can_operate(self.request(), "modification"))
        self.assertEqual(self.configure("modification", person_scopes()).status_code, 200)
        self.assertTrue(workflow.can_operate(self.request(user="EDITOR"), "modification"))

    def test_live_departments_use_effective_identity_without_granting_field_or_domain_rights(self):
        self.assertEqual(self.configure("validation", self.scope()).status_code, 200)
        self.save_and_include(self.first, a1Approved=2600)
        self.submit(advance=False)
        proxy = self.request(user="EDITOR")
        proxy.auth_actor_user_id, proxy.auth_is_proxy = "OUTSIDER", True
        self.assertTrue(workflow.can_operate(proxy, "validation"))
        self.assertTrue(workflow.queue_items(proxy, "validation")[0]["canEdit"])
        self.editor.field_permissions["priceInfo.a1Approved"] = "readonly"
        self.editor.save()
        self.assertFalse(workflow.queue_items(self.request(user="EDITOR"), "validation")[0]["canEdit"])
        self.assertEqual(workflow.queue_items(self.request(user="OTHER"), "validation"), [])
        proxy = self.request(user="OUTSIDER")
        proxy.auth_actor_user_id, proxy.auth_is_proxy = "EDITOR", True
        self.assertFalse(workflow.can_operate(proxy, "validation"))
        self.employees[0]["departments"] = []
        self.assertFalse(workflow.can_operate(self.request(user="EDITOR"), "validation"))
        self.assertTrue(workflow.can_operate(self.request(user="DEEPUSER"), "validation"))

    def test_four_configurations_are_independent_and_legacy_cannot_flatten_scopes(self):
        self.configure("validation", self.scope())
        self.configure("release", self.scope(False))
        result = json.loads(workflow.price_workflow_settings(self.request(user="EDITOR")).content)
        self.assertEqual(result["owners"]["approval"], [])
        self.assertEqual(result["releaseRecipients"], [{"id": "EDITOR", "name": "编辑人员"}])
        self.assertFalse(result["canOperate"]["approval"])
        payload = {"revision": result["revision"], "orgRevision": 7, "owners": {key: [] for key in workflow.STAGES}}
        response = workflow.price_workflow_settings(self.factory.put("/", json.dumps(payload), content_type="application/json"))
        self.assertEqual(response.status_code, 409)
        self.assertTrue(Settings.objects.get().owner_scopes["validation"]["departments"])
        self.assertFalse(Notice.objects.exists())

    def test_validation_revision_admin_and_audit_failures_preserve_rules(self):
        self.assertEqual(self.configure("release", self.scope()).status_code, 200)
        original = Settings.objects.get().release_recipient_scopes
        for extra, status in [({"revision": "stale"}, 409), ({"orgRevision": 6}, 409), ({"orgRevision": True}, 400), ({"stage": "invalid"}, 400)]:
            self.assertEqual(self.configure("release", person_scopes(), **extra).status_code, status)
        for bad, status in [({"departments": []}, 400), (self.scope(direct=["MISSING"]), 409), (self.scope(direct=["EDITOR", "EDITOR"]), 400), (self.scope(include="true"), 400)]:
            self.assertEqual(self.configure("release", bad).status_code, status)
        req = set_business_identity(self.factory.put("/", "{}", content_type="application/json"), "EDITOR")
        self.assertEqual(workflow.price_workflow_settings(req).status_code, 403)
        with patch.object(views, "record_archive_history", side_effect=RuntimeError("audit failed")), self.assertRaises(RuntimeError):
            self.configure("release", person_scopes())
        self.assertEqual(Settings.objects.get().release_recipient_scopes, original)

    def test_notifications_capture_current_department_members_once_for_each_batch(self):
        for stage in ("validation", "approval", "release"):
            self.configure(stage, self.scope(direct=["EDITOR", "OTHER"], exclude=["OTHER"]))
        self.save_and_include(self.first, a1Approved=2600)
        self.save_and_include(self.second, a1Approved=2700)
        with patch.object(price_notifications, "RobotMessageClient") as client:
            self.submit(advance=False)
            self.assertEqual(set(Notice.objects.filter(stage="validation").values_list("user_id", flat=True)), {"EDITOR", "DEEPUSER"})
            self.employees[2]["departmentIds"] = []
            self.employees.append({"userId": "NEW", "name": "新成员", "departmentIds": ["CHILD"]})
            self.advance()
            self.assertEqual(set(Notice.objects.filter(stage="approval").values_list("user_id", flat=True)), {"EDITOR", "NEW"})
            self.assertEqual(self.publish().status_code, 200)
            self.assertEqual(set(Notice.objects.filter(stage="release").values_list("user_id", flat=True)), {"EDITOR", "NEW"})
            self.assertEqual(Notice.objects.count(), 6)
            self.assertEqual(Notice.objects.values("event_id").distinct().count(), 3)
            client.assert_not_called()

    def test_unavailable_directory_rolls_back_handoff_and_publication(self):
        self.configure("validation", self.scope())
        self.configure("release", self.scope())
        self.save_and_include(self.first, a1Approved=2600)
        payload = self.submission_payload()
        with patch.object(views, "get_auth_organization_snapshot", side_effect=AuthOrgClientError("unavailable")), self.assertRaises(AuthOrgClientError):
            price_submissions.price_submission_list(self.request("post", payload))
        self.assertFalse(ProductArchivePriceSubmission.objects.exists())
        self.assertFalse(Notice.objects.exists())
        self.submit()
        payload = self.confirmation()
        with patch.object(views, "get_auth_organization_snapshot", side_effect=AuthOrgClientError("unavailable")), self.assertRaises(AuthOrgClientError):
            self.publish(payload)
        self.assertFalse(ProductArchivePriceRelease.objects.exists())
        self.assertTrue(ProductArchivePriceSubmission.objects.exists())
        self.first.refresh_from_db()
        self.assertEqual(self.first.payload["priceInfo"]["a1Approved"], 2500)

    def test_migration_preserves_old_people_and_configuration_revision(self):
        record = Settings.objects.create(pk=1, owners={"validation": [{"id": "EDITOR", "name": "编辑"}]}, release_recipients=[{"id": "OTHER", "name": "其他"}])
        revision = views.item_revision(record)
        migration = importlib.import_module("product_archive.migrations.0079_price_workflow_scopes")
        migration.preserve_people(apps, SimpleNamespace(connection=SimpleNamespace(alias="default")))
        record.refresh_from_db()
        self.assertEqual(record.owner_scopes["validation"], person_scopes(record.owners["validation"]))
        self.assertEqual(record.release_recipient_scopes, person_scopes(record.release_recipients))
        self.assertEqual(views.item_revision(record), revision)
