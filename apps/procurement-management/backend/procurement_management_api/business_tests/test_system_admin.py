"""Auth's effective system capability grants business access without stored roles."""

from unittest.mock import patch
from django.urls import resolve
from ..access.models import BusinessRoleRule
from ..audit.models import BusinessAction
from .base import PREFIX, ProcurementTests, organization


class SystemAdminAccessTests(ProcurementTests):
    def test_whitelist_without_business_rules_can_read_and_create(self):
        self.demand()
        before = list(BusinessRoleRule.objects.values())
        access = self.api("get", "access/me", user="admin", system_admin=True)
        self.assertTrue(access["isSystemAdmin"])
        self.assertEqual(access["roles"], ["admin"])
        self.assertTrue(all(access["capabilities"].values()))
        self.assertEqual(self.api("get", "tasks", user="admin", system_admin=True)["total"], 1)
        self.api("post", "demands", self.demand_payload(), user="admin", system_admin=True, status=201)
        self.assertEqual(list(BusinessRoleRule.objects.values()), before)

    def test_current_whitelist_roles_are_consistent_for_people_and_buyer_validation(self):
        people = self.api("get", "access/people", user="admin", system_admin=True)["employees"]
        own = next(row for row in people if row["userId"] == "admin")
        self.assertEqual(own["roles"], ["admin"])
        self.api(
            "post", "purchases", self.purchase_payload(buyerUserId="admin"),
            user="admin", system_admin=True, status=201,
        )
        # A system administrator still cannot assign an unqualified ordinary employee.
        self.api(
            "post", "purchases", self.purchase_payload(buyerUserId="outsider"),
            user="admin", system_admin=True, status=400,
        )

    def test_whitelist_capability_is_independent_of_business_rules(self):
        BusinessRoleRule.objects.create(role="purchaser", scope_type="employee", target_id="admin", created_by_user_id="manager")
        BusinessRoleRule.objects.create(role="purchaser", scope_type="excludedEmployee", target_id="admin", created_by_user_id="manager")
        self.assertEqual(self.api("get", "access/me", user="admin", system_admin=True)["roles"], ["admin"])
        self.assertEqual(self.api("get", "access/me", user="admin")["roles"], [])

    def test_proxy_to_ordinary_user_does_not_inherit_actor_whitelist(self):
        for user, roles in [("buyer", ["purchaser"]), ("outsider", [])]:
            with self.subTest(user=user):
                access = self.api("get", "access/me", user=user, actor="admin")
                self.assertEqual(access["roles"], roles)
                self.api("get", "settings/global", user=user, actor="admin", status=403)

    def test_proxy_to_whitelist_retains_targets_capability_and_actor_audit(self):
        access = self.api("get", "access/me", user="admin", actor="manager", system_admin=True)
        self.assertEqual(access["roles"], ["admin"])
        doc = self.api(
            "post", "demands", self.demand_payload(), user="admin", actor="manager",
            system_admin=True, status=201,
        )["item"]
        action = BusinessAction.objects.get(object_id=doc["id"])
        self.assertEqual((action.effective_user_id, action.actor_user_id, action.is_proxy), ("admin", "manager", True))

    def test_auth_whitelist_is_not_denied_again_by_organization_status(self):
        departments, people, revision = organization()
        for row in people:
            if row["userId"] == "admin":
                row["accountStatus"] = "disabled"
        for employees in [people, [row for row in people if row["userId"] != "admin"]]:
            with self.subTest(employees=len(employees)), patch(
                "procurement_management_api.access.queries.get_auth_organization_snapshot",
                return_value=(departments, employees, revision),
            ):
                self.assertEqual(
                    self.api("get", "access/me", user="admin", system_admin=True)["roles"],
                    ["admin"],
                )
                self.api("get", "access/me", user="admin", status=403)

    def test_client_flags_and_platform_management_do_not_grant_business_access(self):
        departments, people, revision = organization()
        next(row for row in people if row["userId"] == "admin")["isSystemAdmin"] = True
        with patch(
            "procurement_management_api.access.queries.get_auth_organization_snapshot",
            return_value=(departments, people, revision),
        ):
            for flag in [False, "true", 1]:
                with self.subTest(flag=flag):
                    request = self.factory.get(
                        PREFIX + "access/me?canUseSystemAdmin=true&isSystemAdmin=true",
                        HTTP_X_CAN_USE_SYSTEM_ADMIN="true",
                    )
                    request.auth_user_id = "admin"
                    request.auth_can_use_system_admin = flag
                    request.auth_can_manage_platform_settings = True
                    response = resolve(request.path).func(request)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.data["roles"], [])
