from copy import deepcopy
from unittest.mock import patch
from ..models import AppConfigurationRevision, AppPermissionRule
from .base import ProcurementTests, organization


class FrontendContractsTests(ProcurementTests):
    def test_people_directory_is_active_and_business_scoped(self):
        deps, people, revision = organization()
        people[0]["accountStatus"] = "disabled"
        people[1]["bankAccount"] = "must-not-leak"
        with patch("procurement_management_api.access.queries.get_auth_organization_snapshot", return_value=(deps, people, revision)):
            data = self.api("get", "access/people", user="buyer")
        self.assertNotIn("manager", [p["userId"] for p in data["employees"]])
        self.assertNotIn("bankAccount", str(data))
        self.assertEqual(next(p for p in data["employees"] if p["userId"] == "buyer")["roles"], ["purchaser"])
        self.api("get", "access/people", user="outsider", status=403)
        AppPermissionRule.objects.create(
            permission="admin", scope_type="employee", target_id="admin"
        )
        self.api("get", "access/people", user="admin")

    def test_table_preferences_are_versioned_and_survive_reload(self):
        AppConfigurationRevision.objects.filter(key="workspace-preferences").delete()
        payload = {"workspace": "purchase-tasks", "expectedVersion": 0,
                   "configuration": {"ledgerId": str(self.ledger.pk), "table": {"active": "mine", "views": [{"id": "mine"}]}}}
        saved = self.api("put", "workbench/preferences", payload)["item"]
        self.assertEqual(saved["configuration"]["table"], payload["configuration"]["table"])
        self.api("put", "workbench/preferences", payload, status=409)
        loaded = self.api("get", "workbench/preferences")["items"][0]
        self.assertEqual(loaded, saved)
        self.assertEqual(self.api("get", "workbench/preferences", user="buyer")["items"], [])
        payload["expectedVersion"] = saved["version"]
        payload["configuration"]["table"] = {"large": "x" * 100001}
        self.api("put", "workbench/preferences", payload, status=400)

    def test_contract_template_fields_persist_without_overwriting_other_lines(self):
        payload = self.purchase_payload()
        payload["header"].update(signedDate=self.due, priceTerms="含税含运费", confidentialityTerms="保密约定")
        payload["lines"].append({**deepcopy(payload["lines"][0]), "quantity": "2.5000"})
        order = self.api("post", "purchases", payload, user="buyer", status=201)["item"]
        self.assertEqual(order["header"]["signedDate"], self.due)
        update = deepcopy(payload)
        update["expectedVersion"] = order["version"]
        for target, line in zip(update["lines"], order["lines"]):
            target["id"] = line["id"]
        update["lines"][0]["quantity"] = "12.0001"
        saved = self.api("put", f"purchases/{order['id']}", update, user="buyer")["item"]
        self.assertEqual(saved["lines"][1]["id"], order["lines"][1]["id"])
        self.assertEqual(saved["lines"][1]["quantity"], "2.500000")
        self.assertEqual(saved["header"]["priceTerms"], "含税含运费")
        self.api("put", f"purchases/{order['id']}", update, user="buyer", status=409)
