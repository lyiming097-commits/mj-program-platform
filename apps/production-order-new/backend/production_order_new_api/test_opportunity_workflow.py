import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.utils import timezone

from .api.opportunity_workflow import opportunity_workflow
from .api.opportunity_contracts import contract_opportunity_binding
from .api.contract_register import contract_register_detail
from .crm_client import CrmProjectClientError
from .models import ContractRegister, OpportunityWorkflow, OpportunityWorkflowEvent, SalesOrderRecord
from .services.opportunity_bindings import annotate_contract_bindings, display_stage


class OpportunityWorkflowTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.enterContext(patch("production_order_new_api.api.contract_register.get_request_app_permission", return_value="user"))
        self.crm = self.enterContext(patch("production_order_new_api.api.opportunity_contracts.get_crm_opportunity", return_value={"item": {"id": "OPP-1", "name": "商机"}}))
        self.enterContext(patch("production_order_new_api.api.opportunity_contracts.extract_request_auth_token", return_value="effective-token"))
        # Contract adoption operates on an order whose historical review is complete.
        self.order = SalesOrderRecord.objects.create(
            crm_opportunity_id="OPP-1", owner_user_id="sales", locked_at=timezone.now(),
        )
        self.contract = ContractRegister.objects.create(contract_no="WF-1", name="合同", amount=1, owner_user_id="sales", crm_opportunity_id="OPP-1")

    def request(self, view=opportunity_workflow, method="GET", data=None, user="sales", roles=("sales",), actor=None, **kwargs):
        req = getattr(self.factory, method.lower())("/opportunity-workflows/OPP-1", json.dumps(data or {}), content_type="application/json") if method != "GET" else self.factory.get("/opportunity-workflows/OPP-1")
        req.auth_user_id = user; req.auth_user_name = user
        req.auth_actor_user_id = actor or user; req.auth_actor_name = actor or user
        req.auth_token_claims = {"businessRoles": list(roles)}
        req.auth_is_proxy = bool(actor and actor != user)
        response = view(req, **(kwargs or {"opportunity_id": "OPP-1"}))
        return response.status_code, json.loads(response.content)

    def transition(self, stage, revision=None, **kwargs):
        if revision is None:
            record = OpportunityWorkflow.objects.first()
            revision = record.updated_at.isoformat() if record else ""
        return self.request(method="PUT", data={"stage": stage, "updatedAt": revision}, **kwargs)

    def test_confirmation_and_preorder_do_not_require_contract_but_formal_order_does(self):
        self.contract.delete()
        self.assertEqual(self.request()[1]["item"]["stage"], "")
        self.assertEqual(self.transition("unconfirmed")[0], 400)
        self.assertFalse(OpportunityWorkflow.objects.exists())
        self.assertEqual(self.transition("formal_order")[0], 400)
        self.assertEqual(self.transition("opportunity_confirmed")[0], 200)
        self.assertEqual(OpportunityWorkflowEvent.objects.first().from_stage, "unconfirmed")
        self.assertEqual(self.transition("preorder")[1]["item"]["stage"], "preorder")
        self.assertEqual(self.transition("design_preparation")[0], 400)
        status, result = self.transition("formal_order")
        self.assertEqual(status, 400)
        self.assertEqual(result["code"], "WORKFLOW_SIGNED_CONTRACT_REQUIRED")
        self.contract = ContractRegister.objects.create(
            contract_no="WF-SIGNED", name="已签合同", amount=1, owner_user_id="sales",
            crm_opportunity_id="OPP-1", status="signed",
        )
        status, result = self.transition("formal_order")
        self.assertEqual(status, 200)
        self.assertEqual(result["item"]["stage"], "formal_order")
        self.assertEqual(result["item"]["signedContractCount"], 1)

    def test_formal_order_rejects_manual_serial_delivery_phases(self):
        self.contract.status = "executing"; self.contract.save()
        self.assertEqual(self.transition("opportunity_confirmed")[0], 200)
        self.assertEqual(self.transition("formal_order")[1]["item"]["stage"], "formal_order")
        for stage in ("design_preparation", "production", "shipment", "collection", "archived"):
            status, result = self.transition(stage)
            self.assertEqual(status, 400, stage)
            self.assertEqual(result["code"], "ORDER_EXECUTION_REQUIRED")
        self.assertEqual(self.request()[1]["item"]["stage"], "formal_order")
        self.assertEqual(
            [event.to_stage for event in OpportunityWorkflowEvent.objects.order_by("id")],
            ["preorder", "formal_order"],
        )

    def test_permissions_crm_visibility_and_stale_revision_are_enforced(self):
        self.assertEqual(self.transition("opportunity_confirmed", user="finance", roles=("finance",))[0], 403)
        self.assertEqual(self.transition("opportunity_confirmed", user="target", roles=(), actor="admin")[0], 403)
        self.assertEqual(self.transition("opportunity_confirmed", actor="operator")[0], 200)
        record = OpportunityWorkflow.objects.get()
        self.assertEqual(self.transition("preorder", revision="stale")[0], 409)
        self.assertEqual(self.transition("preorder", user="other")[0], 403)
        self.assertEqual(record.events.first().actor_id, "operator")
        self.assertEqual(record.events.first().effective_user_id, "sales")
        self.crm.side_effect = CrmProjectClientError("denied", 403, "DENIED")
        self.assertEqual(self.request()[0], 403)
        self.assertEqual(self.transition("preorder")[0], 403)

    def test_contract_unbind_and_delete_preserve_local_progress(self):
        self.transition("opportunity_confirmed")
        self.transition("preorder")
        self.contract.refresh_from_db()
        status, response = self.request(
            contract_opportunity_binding, "PUT",
            {"opportunityId": "", "updatedAt": self.contract.updated_at.isoformat()},
            record_id=self.contract.pk,
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.request()[1]["item"]["stage"], "preorder")
        self.contract.crm_opportunity_id = "OPP-1"; self.contract.save()
        self.contract.refresh_from_db()
        self.assertEqual(self.request(contract_register_detail, "DELETE", {"updatedAt": self.contract.updated_at.isoformat()}, record_id=self.contract.pk)[0], 200)
        self.assertEqual(self.request()[1]["item"]["stage"], "preorder")

    def test_workflow_overlays_any_authorized_opportunity_without_changing_crm_stage(self):
        items = [{"id": "OPP-1", "stage": "在跟线索"}, {"id": "OPP-2", "stage": "失败/放弃"}]
        annotate_contract_bindings(items)
        self.assertEqual([display_stage(row) for row in items], ["在跟线索", "失败/放弃"])
        self.transition("opportunity_confirmed")
        annotate_contract_bindings(items)
        self.assertEqual(items[0]["localWorkflowStage"], "preorder")
        self.assertTrue(items[0]["localOrderLinked"])
        self.assertEqual(display_stage(items[0]), "预订单")
        self.assertEqual(items[0]["stage"], "在跟线索")
        self.assertEqual(display_stage(items[1]), "失败/放弃")
