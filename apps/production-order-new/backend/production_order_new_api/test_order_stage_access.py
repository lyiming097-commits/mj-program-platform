import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase, override_settings
from tempfile import TemporaryDirectory
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from .api.order_applications import order_application_detail, order_applications
from .api.sales_records import handle_local_sales_resource
from .models import AppBusinessRoleAssignment, AppPermissionRule, SalesOrderRecord
from .org_client import AuthOrgClientError


class OrderStageAccessTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        for user, role in [("sales", "sales"), ("commercial", "handler"), ("other", "handler"), ("finance", "finance"), ("manager", "manager")]:
            AppBusinessRoleAssignment.objects.create(employee_id=user, role=role)
        self.enterContext(patch("production_order_new_api.services.order_stage_access.get_request_app_permission", return_value=""))
        self.enterContext(patch("production_order_new_api.api.sales_records.get_request_app_permission", return_value=""))
        self.enterContext(patch("production_order_new_api.api.sales_records._crm_reference_json", side_effect=self.reference))
        self.people_snapshot = ([], [
            {"userId": user, "name": name, "status": "active", "accountStatus": "enabled"}
            for user, name in (("sales", "业务员"), ("commercial", "负责商务"), ("other", "其他商务"))
        ], 12)
        self.people_directory = self.enterContext(patch(
            "production_order_new_api.services.order_role_candidates.get_auth_organization_snapshot",
            return_value=self.people_snapshot,
        ))
        self.order = SalesOrderRecord.objects.create(project_name="设备订单", crm_customer_id="C1", owner_user_id="sales", business_user_id="commercial", details={"delivery": {"address": "学校"}, "productLines": []})

    def reference(self, request, resource):
        if resource == "directory/employees":
            return {"items": [{"userId": "commercial", "name": "负责商务"}, {"userId": "sales", "name": "业务员"}]}
        if resource == "customers/C1":
            return {"item": {"id": "C1", "name": "学校"}}
        if resource == "company-entities":
            return {"items": []}
        self.fail(f"Unexpected reference: {resource}")

    def call(self, user, method="PUT", data=None, *, application=False, application_id=None, resource=None, actor=None):
        request = self.factory.get("/") if method == "GET" else getattr(self.factory, method.lower())("/", json.dumps(data or {}), content_type="application/json")
        request.auth_user_id = user
        request.auth_user_name = user
        request.auth_actor_user_id = actor or user
        request.auth_actor_name = actor or user
        request.auth_is_proxy = bool(actor)
        response = order_application_detail(request, application_id) if application_id else order_applications(request) if application else handle_local_sales_resource(request, resource or f"contracts/{self.order.pk}")
        return response.status_code, json.loads(response.content)

    def test_application_product_customization_survives_review_and_lock(self):
        row = {"id": "reviewed-line", "productName": "设备", "customizationType": "custom"}
        status, created = self.call("sales", "POST", {"productLines": [row]}, application=True)
        self.assertEqual(status, 201, created)
        item = created["item"]
        draft = item["application"]["formData"]
        self.assertEqual(draft["productLines"][0]["customizationType"], "custom")
        # Updating an optional application from an older client preserves type.
        status, updated = self.call("sales", data={
            "productLines": [{"id": "reviewed-line", "productName": "修改名称"}],
            "updatedAt": item["updatedAt"],
        }, application_id=item["id"])
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated["item"]["application"]["formData"]["productLines"][0]["customizationType"], "custom")
        payload = self.review_payload(updated["item"])
        payload["productLines"][0]["customizationType"] = "custom"
        payload["action"] = "verify_order_review"
        resource = f"contracts/{item['id']}"
        status, verified = self.call("commercial", data=payload, resource=resource)
        self.assertEqual(status, 200, verified)
        self.assertTrue(verified["item"]["orderReviewVerified"])
        saved = SalesOrderRecord.objects.get(pk=item["id"])
        self.assertEqual(saved.lines.get().customization_type, "custom")
        status, loaded = self.call("commercial", "GET", resource=resource)
        self.assertEqual(status, 200, loaded)
        self.assertEqual(loaded["item"]["contractDetails"]["productLines"][0]["customizationType"], "custom")

    def test_application_product_customization_rejects_invalid_options(self):
        for value in ("", "定制", None, True, [], {}):
            with self.subTest(value=value):
                status, failed = self.call("sales", "POST", {"productLines": [{"customizationType": value}]}, application=True)
                self.assertEqual(status, 400, failed)
                self.assertEqual(failed["code"], "PRODUCT_CUSTOMIZATION_INVALID")
        self.assertEqual(SalesOrderRecord.objects.count(), 1)

    def test_sales_application_records_effective_applicant_and_actor_without_contract(self):
        status, result = self.call("sales", "POST", {"name": "新项目", "customerId": "C1", "businessUserId": "commercial", "requirements": "先录入产品", "ownerUserId": "", "applicantUserId": "forged", "contractNo": "HT-DRAFT"}, application=True, actor="manager")
        self.assertEqual(status, 201, result)
        item = result["item"]
        self.assertFalse(item["canEnterOrder"])
        self.assertEqual(item["contractNo"], "")
        self.assertEqual(item["ownerUserId"], "")
        self.assertTrue(item["canEditApplication"])
        self.assertEqual(item["application"]["applicantUserId"], "sales")
        self.assertEqual(item["application"]["requirements"], "先录入产品")
        self.assertTrue(item["application"]["submittedAt"])
        order = SalesOrderRecord.objects.get(pk=item["id"])
        self.assertEqual(order.business_user_id, "commercial")
        self.assertEqual(order.order_no, "", "Application contract data is not official contract registration")
        self.assertEqual(order.created_by_id, "manager")
        self.assertEqual(order.execution_history[-1]["effectiveUserId"], "sales")

    def test_application_access_and_reference_validation(self):
        payload = {"name": "项目", "customerId": "C1", "businessUserId": "commercial"}
        for user in ("finance", "no-role"):
            self.assertEqual(self.call(user, "POST", payload, application=True)[0], 403)
        for bad in ({"businessUserId": "sales"}, {"customerId": []}, {"name": []}, {"requirements": "x" * 5001}):
            self.assertEqual(self.call("sales", "POST", {**payload, **bad}, application=True)[0], 400)
        self.assertEqual(SalesOrderRecord.objects.count(), 1)
        status, result = self.call("sales", "GET", application=True)
        self.assertEqual(status, 200)
        self.assertEqual(result["handlers"], [{"userId": "commercial", "name": "负责商务"}])
        self.assertTrue(result["applicationFullDraft"])
        self.assertTrue(result["capabilities"]["applicationFullDraft"])

    def test_application_people_reject_outside_roles_and_use_authoritative_names(self):
        for payload, code in (({"ownerUserId": "commercial"}, "ORDER_SALESPERSON_INVALID"),
                              ({"businessUserId": "sales"}, "ORDER_HANDLER_INVALID"),
                              ({"ownerUserId": "unknown"}, "ORDER_SALESPERSON_INVALID")):
            status, failure = self.call("commercial", "POST", payload, application=True)
            self.assertEqual(status, 400, failure)
            self.assertEqual(failure["code"], code)
        status, created = self.call("commercial", "POST", {
            "ownerUserId": "sales", "owner": "伪造业务员", "businessUserId": "commercial", "businessUserName": "伪造商务",
        }, application=True)
        self.assertEqual(status, 201, created)
        self.assertEqual(created["item"]["owner"], "业务员")
        self.assertEqual(created["item"]["businessUserName"], "负责商务")

    def test_unchanged_historical_application_people_are_preserved_without_directory_lookup(self):
        status, created = self.call("commercial", "POST", {"ownerUserId": "sales", "businessUserId": "commercial"}, application=True)
        self.assertEqual(status, 201, created)
        item = created["item"]
        AppPermissionRule.objects.create(permission="sales", scope_type="excludedEmployee", target_id="sales")
        self.people_directory.reset_mock()
        self.people_directory.side_effect = AuthOrgClientError("offline")
        status, updated = self.call("commercial", data={
            "ownerUserId": "sales", "owner": "伪造旧姓名", "businessUserName": "伪造旧商务",
            "projectName": "仅改项目", "updatedAt": item["updatedAt"],
        }, application_id=item["id"])
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated["item"]["owner"], "业务员")
        self.assertEqual(updated["item"]["businessUserName"], "负责商务")
        self.people_directory.assert_not_called()

    def test_unchanged_empty_person_ids_preserve_historical_application_names(self):
        status, created = self.call("commercial", "POST", {}, application=True)
        self.assertEqual(status, 201, created)
        order = SalesOrderRecord.objects.get(pk=created["item"]["id"])
        historical_people = {"ownerUserId": "", "owner": "历史业务员", "businessUserId": "", "businessUserName": "历史商务"}
        order.execution_history[-1]["after"]["formData"].update(historical_people)
        order.owner_user_id = ""
        order.owner_name = historical_people["owner"]
        order.business_user_id = ""
        order.business_user_name = historical_people["businessUserName"]
        order.save()
        status, loaded = self.call("commercial", "GET", application_id=order.pk)
        self.assertEqual(status, 200, loaded)
        self.people_directory.reset_mock()
        self.people_directory.side_effect = AuthOrgClientError("offline")
        status, updated = self.call("commercial", data={
            "ownerUserId": "", "owner": "", "businessUserId": "", "businessUserName": "",
            "projectName": "仅修改项目", "updatedAt": loaded["item"]["updatedAt"],
        }, application_id=order.pk)
        self.assertEqual(status, 200, updated)
        for key, value in historical_people.items():
            self.assertEqual(updated["item"][key], value)
        order.refresh_from_db()
        self.assertEqual(order.execution_history[-1]["after"]["formData"]["owner"], "历史业务员")
        self.assertEqual(order.business_user_name, "历史商务")
        self.people_directory.assert_not_called()

    def test_clearing_selected_application_people_clears_their_names(self):
        status, created = self.call("commercial", "POST", {"ownerUserId": "sales", "businessUserId": "commercial"}, application=True)
        self.assertEqual(status, 201, created)
        item = created["item"]
        self.people_directory.reset_mock()
        self.people_directory.side_effect = AuthOrgClientError("offline")
        status, updated = self.call("commercial", data={
            "ownerUserId": "", "owner": "业务员", "businessUserId": "", "businessUserName": "负责商务",
            "updatedAt": item["updatedAt"],
        }, application_id=item["id"])
        self.assertEqual(status, 200, updated)
        for field in ("ownerUserId", "owner", "businessUserId", "businessUserName"):
            self.assertEqual(updated["item"][field], "")
        self.people_directory.assert_not_called()

    def test_confirmation_people_change_enforces_role_and_preserves_unchanged_snapshots(self):
        self.order.owner_name = "原业务员"
        self.order.business_user_name = "原商务"
        self.order.save()
        for payload, code in (({"ownerUserId": "commercial"}, "ORDER_SALESPERSON_INVALID"),
                              ({"businessUserId": "sales"}, "ORDER_HANDLER_INVALID")):
            status, result = self.call("commercial", data=payload)
            self.assertEqual(status, 400, result)
            self.assertEqual(result["code"], code)
        self.people_directory.reset_mock()
        self.people_directory.side_effect = AuthOrgClientError("offline")
        status, updated = self.call("commercial", data={
            "ownerUserId": "sales", "owner": "伪造姓名", "businessUserName": "伪造商务",
        })
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated["item"]["owner"], "原业务员")
        self.assertEqual(updated["item"]["businessUserName"], "原商务")
        self.people_directory.assert_not_called()

    def test_changed_people_fail_closed_on_directory_outage_and_exclusion(self):
        self.people_directory.side_effect = AuthOrgClientError("offline")
        status, failed = self.call("sales", "POST", {"businessUserId": "commercial"}, application=True)
        self.assertEqual(status, 503, failed)
        self.assertEqual(SalesOrderRecord.objects.count(), 1)
        self.people_directory.side_effect = None
        AppPermissionRule.objects.create(permission="handler", scope_type="excludedEmployee", target_id="other")
        status, failed = self.call("commercial", data={"businessUserId": "other"})
        self.assertEqual(status, 400, failed)
        self.assertEqual(failed["code"], "ORDER_HANDLER_INVALID")
        self.order.refresh_from_db()
        self.assertEqual(self.order.business_user_id, "commercial")

    def test_sales_handler_and_combined_roles_share_incomplete_application_creation(self):
        for role in ("sales", "handler"):
            AppBusinessRoleAssignment.objects.create(employee_id="combined", role=role)
        for user in ("sales", "commercial", "combined"):
            with self.subTest(user=user):
                status, available = self.call(user, "GET", application=True)
                self.assertEqual(status, 200, available)
                self.assertTrue(available["canApply"])
                self.assertEqual(available["canEnter"], user != "sales")
                status, result = self.call(user, "POST", {}, application=True)
                self.assertEqual(status, 201, result)
                item = result["item"]
                self.assertEqual(item["application"]["applicantUserId"], user)
                self.assertTrue(item["canEditApplication"])
                self.assertEqual(item["canEnterOrder"], user != "sales")
                self.assertEqual(item["ownerUserId"], "")
                self.assertEqual(item["businessUserId"], "")
                self.assertFalse(item["orderReviewVerified"])
                order = SalesOrderRecord.objects.get(pk=item["id"])
                self.assertEqual(order.lines.count(), 0)
                self.assertEqual(order.contract_amount, 0)
                status, listing = self.call(user, "GET", resource="contracts")
                self.assertEqual(status, 200, listing)
                self.assertIn(item["id"], [row["id"] for row in listing["items"]])

    def test_handler_edits_only_own_application_with_current_revision(self):
        status, result = self.call("commercial", "POST", {}, application=True, actor="manager")
        self.assertEqual(status, 201, result)
        item = result["item"]
        for payload, expected, code in (
            ({}, 400, "SALES_RECORD_REVISION_REQUIRED"),
            ({"updatedAt": "stale"}, 409, "SALES_RECORD_REVISION_CONFLICT"),
        ):
            status, failure = self.call("commercial", data=payload, application_id=item["id"])
            self.assertEqual(status, expected, failure)
            self.assertEqual(failure["code"], code)
        for user in ("other", "manager"):
            status, failure = self.call(user, data={"updatedAt": item["updatedAt"]}, application_id=item["id"])
            self.assertEqual(status, 403, failure)
            self.assertEqual(failure["code"], "ORDER_APPLICATION_READ_ONLY")
        status, result = self.call("commercial", data={
            "projectName": "商务自建草稿", "ownerUserId": "", "businessUserId": "",
            "productLines": [{"productName": "待完善", "quantity": "", "salePrice": "", "taxRate": ""}],
            "applicantUserId": "other", "updatedAt": item["updatedAt"],
        }, application_id=item["id"], actor="manager")
        self.assertEqual(status, 200, result)
        self.assertEqual(result["item"]["name"], "商务自建草稿")
        self.assertEqual(result["item"]["application"]["applicantUserId"], "commercial")
        self.assertTrue(result["item"]["canEditApplication"])
        order = SalesOrderRecord.objects.get(pk=item["id"])
        self.assertEqual(order.created_by_id, "manager")
        self.assertEqual(order.execution_history[-1]["effectiveUserId"], "commercial")
        self.assertEqual(order.execution_history[-1]["actorId"], "manager")
        self.assertEqual(order.lines.count(), 0)

    def test_handler_confirms_own_unassigned_application_and_cannot_rewrite_it(self):
        status, submitted = self.call("commercial", "POST", {}, application=True)
        self.assertEqual(status, 201, submitted)
        item = submitted["item"]
        self.assertTrue(item["canEnterOrder"])
        resource = f"contracts/{item['id']}"
        status, failure = self.call("commercial", data={
            "action": "verify_order_review", "updatedAt": item["updatedAt"],
        }, resource=resource)
        self.assertEqual(status, 400, failure)
        self.assertEqual(failure["code"], "APPLICATION_REVIEW_INCOMPLETE")
        payload = {**self.review_payload(item), "action": "verify_order_review"}
        status, verified = self.call("commercial", data=payload, resource=resource)
        self.assertEqual(status, 200, verified)
        self.assertTrue(verified["item"]["orderReviewVerified"])
        self.assertFalse(verified["item"]["canEditApplication"])
        self.assertFalse(verified["item"]["canEnterOrder"])
        status, failure = self.call("commercial", data={
            "projectName": "不可回写申请", "updatedAt": verified["item"]["updatedAt"],
        }, application_id=item["id"])
        self.assertEqual(status, 403, failure)
        status, failure = self.call("commercial", data={
            **payload, "updatedAt": verified["item"]["updatedAt"],
        }, resource=resource)
        self.assertEqual(status, 409, failure)
        self.assertEqual(failure["code"], "ORDER_REVIEW_LOCKED")

    def test_handler_applicant_does_not_gain_confirmation_for_another_assigned_handler(self):
        status, submitted = self.call("other", "POST", {"businessUserId": "commercial"}, application=True)
        self.assertEqual(status, 201, submitted)
        item = submitted["item"]
        self.assertTrue(item["canEditApplication"])
        self.assertFalse(item["canEnterOrder"])
        payload = {**self.review_payload(item), "action": "verify_order_review"}
        status, failure = self.call("other", data=payload, resource=f"contracts/{item['id']}")
        self.assertEqual(status, 403, failure)
        self.assertEqual(failure["code"], "ORDER_ENTRY_FORBIDDEN")
        status, assigned = self.call("commercial", "GET", resource=f"contracts/{item['id']}")
        self.assertEqual(status, 200, assigned)
        self.assertTrue(assigned["item"]["canEnterOrder"])
        self.assertFalse(assigned["item"]["canEditApplication"])

    def test_unified_application_uses_proxy_target_roles_and_respects_role_exclusion(self):
        for user in ("finance", "no-role"):
            status, failure = self.call(user, "POST", {}, application=True, actor="commercial")
            self.assertEqual(status, 403, failure)
            self.assertEqual(failure["code"], "ORDER_APPLICATION_FORBIDDEN")
        status, result = self.call("commercial", "POST", {}, application=True, actor="sales")
        self.assertEqual(status, 201, result)
        item = result["item"]
        self.assertEqual(item["application"]["applicantUserId"], "commercial")
        order = SalesOrderRecord.objects.get(pk=item["id"])
        self.assertEqual(order.created_by_id, "sales")
        AppPermissionRule.objects.create(permission="handler", scope_type="excludedEmployee", target_id="commercial")
        status, failure = self.call("commercial", "POST", {}, application=True, actor="manager")
        self.assertEqual(status, 403, failure)
        status, failure = self.call("commercial", data={"updatedAt": item["updatedAt"]}, application_id=item["id"], actor="manager")
        self.assertEqual(status, 403, failure)
        self.assertEqual(failure["code"], "ORDER_APPLICATION_READ_ONLY")
        AppBusinessRoleAssignment.objects.create(employee_id="commercial", role="sales")
        status, result = self.call("commercial", "POST", {}, application=True)
        self.assertEqual(status, 201, result)
        self.assertTrue(result["item"]["canEditApplication"])
        self.assertFalse(result["item"]["canEnterOrder"])

    def test_empty_application_and_partial_products_round_trip_without_required_fields(self):
        status, result = self.call("sales", "POST", {}, application=True)
        self.assertEqual(status, 201, result)
        item = result["item"]
        self.assertEqual(item["name"], "")
        self.assertEqual(item["ownerUserId"], "")
        self.assertEqual(item["businessUserId"], "")
        payload = {"projectName": "半成品资料", "bindOpportunity": True, "opportunityId": "",
                   "productLines": [{"id": "draft-line", "productName": "待选设备", "quantity": "", "unitPrice": "", "taxRate": ""}],
                   "contractDetails": {"projectInfo": {"version": 1, "projectTime": "", "customerId": "", "orderType": ""},
                                       "delivery": {"leadTimeText": "", "address": ""}, "sectionOverrides": {"section2": ""}},
                   "ownerUserId": "", "businessUserId": "", "updatedAt": item["updatedAt"]}
        status, result = self.call("sales", data=payload, application_id=item["id"])
        self.assertEqual(status, 200, result)
        self.assertEqual(result["item"]["productLines"], [{**row, "customizationType": "standard"} for row in payload["productLines"]])
        for field in ("bindOpportunity", "ownerUserId", "businessUserId"):
            self.assertEqual(result["item"][field], payload[field])
        self.assertEqual(result["item"]["contractDetails"]["projectInfo"], payload["contractDetails"]["projectInfo"])
        self.assertEqual(result["item"]["application"]["submittedAt"], item["application"]["submittedAt"])
        order = SalesOrderRecord.objects.get(pk=item["id"])
        self.assertEqual(order.lines.count(), 0)
        self.assertEqual(order.contract_amount, 0)
        status, reloaded = self.call("commercial", "GET", resource=f"contracts/{item['id']}")
        self.assertEqual(status, 200, reloaded)
        self.assertTrue(reloaded["item"]["canEnterOrder"])
        self.assertEqual(reloaded["item"]["contractDetails"], result["item"]["contractDetails"])
        self.assertFalse(reloaded["item"]["canEditApplication"])

    def test_application_edit_checks_owner_revision_and_cannot_change_workflow(self):
        _, result = self.call("sales", "POST", {"projectName": "申请项目", "customerId": "C1", "businessUserId": "commercial"}, application=True)
        item = result["item"]
        self.assertEqual(self.call("sales", data={}, application_id=item["id"])[0], 400)
        self.assertEqual(self.call("sales", data={"updatedAt": "stale"}, application_id=item["id"])[0], 409)
        self.assertEqual(self.call("commercial", data={"updatedAt": item["updatedAt"]}, application_id=item["id"])[0], 403)
        self.assertEqual(self.call("other", "GET", application_id=item["id"])[0], 404)
        payload = {"projectName": "", "customerId": "", "businessUserId": "", "ownerUserId": "", "owner": "",
                   "locked": True, "contractLocked": True, "splitLocked": True, "archived": True,
                   "orderLifecycle": "confirmed", "canEnterOrder": True, "applicantUserId": "commercial",
                   "updatedAt": item["updatedAt"]}
        status, result = self.call("sales", data=payload, application_id=item["id"], actor="manager")
        self.assertEqual(status, 200, result)
        item = result["item"]
        self.assertEqual(item["name"], "")
        self.assertEqual(item["customerId"], "")
        self.assertFalse(item["contractLocked"])
        self.assertFalse(item["splitLocked"])
        self.assertFalse(item["archived"])
        self.assertFalse(item["canEnterOrder"])
        self.assertEqual(item["application"]["applicantUserId"], "sales")
        self.assertEqual(item["orderLifecycle"], "preorder")

    def test_review_keeps_strict_validation_then_uses_current_official_data_in_both_stages(self):
        _, result = self.call("sales", "POST", {"name": "原申请", "businessUserId": "commercial"}, application=True)
        item = result["item"]
        self.assertEqual(self.call("commercial", data={"updatedAt": item["updatedAt"]}, resource=f"contracts/{item['id']}")[0], 400)
        order = SalesOrderRecord.objects.get(pk=item["id"])
        self.assertFalse(any(event["action"] == "review_order" for event in order.execution_history))
        payload = self.review_payload(item)
        status, result = self.call("commercial", data=payload, resource=f"contracts/{item['id']}")
        self.assertEqual(status, 200, result)
        self.assertFalse(result["item"]["canEditApplication"])
        self.assertEqual(result["item"]["name"], "商务审核后名称")
        self.assertEqual(result["item"]["contractDetails"]["delivery"]["address"], "审核收货地址")
        status, read = self.call("sales", "GET", application_id=item["id"])
        self.assertEqual(status, 200, read)
        self.assertEqual(read["item"]["name"], "商务审核后名称")
        self.assertEqual(read["item"]["contractDetails"], result["item"]["contractDetails"])
        self.assertEqual(self.call("sales", data={"projectName": "绕过审核修改", "updatedAt": result["item"]["updatedAt"]}, application_id=item["id"])[0], 403)

    def test_no_unassigned_application_permission_is_added_to_historical_orders(self):
        self.order.business_user_id = ""
        self.order.save()
        self.assertEqual(self.call("commercial", data={"projectName": "不能认领历史订单"})[0], 403)

    def test_legacy_application_preserves_fields_and_prior_official_review_is_read_only(self):
        legacy = SalesOrderRecord.objects.create(project_name="旧申请", crm_customer_id="C1", owner_user_id="sales", business_user_id="commercial",
                                                execution_history=[{"action": "submit_application", "after": {
                                                    "applicantUserId": "sales", "applicantName": "业务员", "submittedAt": "2026-11-23T00:00:00Z", "requirements": "原说明"}}])
        status, result = self.call("sales", data={"updatedAt": legacy.updated_at.isoformat(), "contractDetails": {"delivery": {"address": "补充地址"}}}, application_id=legacy.pk)
        self.assertEqual(status, 200, result)
        self.assertEqual(result["item"]["name"], "旧申请")
        self.assertEqual(result["item"]["customerId"], "C1")
        self.assertEqual(result["item"]["businessUserId"], "commercial")
        self.assertEqual(result["item"]["application"]["requirements"], "原说明")
        legacy.execution_history = [{"action": "submit_application", "after": {"applicantUserId": "sales", "applicantName": "业务员"}}]
        legacy.details = {"delivery": {"address": "历史商务已保存"}}
        legacy.save()
        status, result = self.call("sales", "GET", application_id=legacy.pk)
        self.assertEqual(status, 200, result)
        self.assertFalse(result["item"]["canEditApplication"])
        self.assertEqual(self.call("sales", data={"updatedAt": legacy.updated_at.isoformat()}, application_id=legacy.pk)[0], 403)

    def test_unassigned_application_is_in_handler_list_and_assignment_closes_other_handler_review(self):
        _, result = self.call("sales", "POST", {}, application=True)
        item = result["item"]
        status, listing = self.call("other", "GET", resource="contracts")
        self.assertEqual(status, 200, listing)
        queued = next(row for row in listing["items"] if row["id"] == item["id"])
        self.assertTrue(queued["canEnterOrder"])
        self.assertEqual(self.call("other", "GET", application_id=item["id"])[0], 200)
        payload = self.review_payload(item)
        status, reviewed = self.call("commercial", data=payload, resource=f"contracts/{item['id']}")
        self.assertEqual(status, 200, reviewed)
        status, detail = self.call("other", "GET", resource=f"contracts/{item['id']}")
        self.assertFalse(detail["item"]["canEnterOrder"])
        self.assertEqual(self.call("other", "GET", application_id=item["id"])[0], 404)
        self.assertEqual(self.call("other", data={"projectName": "不能再审核"}, resource=f"contracts/{item['id']}")[0], 403)

    def review_payload(self, item):
        # Same shape emitted by the shared frontend contractPayload builder.
        return {"projectName": "商务审核后名称", "bindOpportunity": False, "opportunityId": "", "customerId": "C1",
                "businessUserId": "commercial", "ownerUserId": "sales", "owner": "业务员", "businessUserName": "负责商务",
                "buyerName": "学校", "sellerName": "我方公司", "companyEntityId": "ENTITY-1",
                "companyBusinessInfo": {"id": "ENTITY-1", "companyName": "我方公司", "fullName": "我方公司"},
                "productLines": [{"id": "reviewed-line", "productName": "设备", "specModel": "A1", "unit": "台", "quantity": 1, "salePrice": 100, "taxRate": 13}],
                "contractDetails": {"projectInfo": {"version": 1, "projectTime": "2026-11", "customerId": "C1", "orderType": "产品销售"},
                                    "buyerType": "终端用户", "buyerSourceId": "C1", "buyerBusinessInfo": {"fullName": "学校"},
                                    "delivery": {"address": "审核收货地址", "leadTimeText": "预付款后25天内发货"},
                                    "payment": {"mode": "manual", "manualTerm": "款到发货"},
                                    "sectionOverrides": {"section2": "按标准提供质保"}},
                "auxiliaryExpenses": [], "updatedAt": item["updatedAt"]}

    def test_incomplete_application_cannot_be_reviewed_by_direct_api_or_forged_contract_data(self):
        _, result = self.call("sales", "POST", {"contractNo": "FORGED", "contractType": "非标合同", "contractAttachment": [{"id": "fake"}],
                                                     "contractDetails": {"contractNo": "FORGED", "attachments": [{"id": "fake"}]}}, application=True)
        item = result["item"]
        self.assertEqual(item["contractNo"], "")
        self.assertEqual(item["contractType"], "标准合同")
        self.assertEqual(item["contractAttachment"], [])
        payload = self.review_payload(item)
        for patch_value in ({"productLines": []}, {"bindOpportunity": None}, {"bindOpportunity": True, "opportunityId": ""},
                            {"ownerUserId": ""}, {"projectName": ""}, {"customerId": ""}):
            status, failure = self.call("commercial", data={**payload, **patch_value}, resource=f"contracts/{item['id']}")
            self.assertEqual(status, 400, failure)
            self.assertEqual(failure["code"], "APPLICATION_REVIEW_INCOMPLETE")
        for field in ("quantity", "salePrice", "taxRate"):
            row = {**payload["productLines"][0], field: ""}
            self.assertEqual(self.call("commercial", data={**payload, "productLines": [row]}, resource=f"contracts/{item['id']}")[0], 400)
        for project in (None, {"version": 1, "projectTime": "", "customerId": "C1", "orderType": "产品销售"}):
            details = {**payload["contractDetails"]}
            if project is None:
                details.pop("projectInfo")
            else:
                details["projectInfo"] = project
            self.assertEqual(self.call("commercial", data={**payload, "contractDetails": details}, resource=f"contracts/{item['id']}")[0], 400)
        self.assertEqual(self.call("sales", data=payload, resource=f"contracts/{item['id']}", actor="commercial")[0], 403)
        status, reviewed = self.call("commercial", data=payload, resource=f"contracts/{item['id']}")
        self.assertEqual(status, 200, reviewed)
        self.assertFalse(reviewed["item"]["canEditApplication"])
        self.assertEqual(SalesOrderRecord.objects.get(pk=item["id"]).lines.count(), 1)

    def test_malformed_application_and_review_nested_fields_return_validation_errors(self):
        for details in ({"buyerType": []}, {"delivery": {"address": {}}}, {"projectInfo": {"projectTime": []}},
                        {"projectInfo": {"participants": "wrong"}}, {"payment": {"manualTerm": []}}):
            status, result = self.call("sales", "POST", {"contractDetails": details}, application=True)
            self.assertEqual(status, 400, result)
            self.assertEqual(result["code"], "APPLICATION_FIELDS_INVALID")
        _, result = self.call("sales", "POST", {}, application=True)
        item = result["item"]
        payload = self.review_payload(item)
        payload["contractDetails"]["buyerType"] = []
        status, result = self.call("commercial", data=payload, resource=f"contracts/{item['id']}")
        self.assertEqual(status, 400, result)
        self.assertEqual(result["code"], "APPLICATION_REVIEW_INCOMPLETE")

    def test_order_entry_is_for_assigned_handler_or_manager(self):
        for user in ("sales", "other", "finance", "no-role"):
            self.assertEqual(self.call(user, data={"projectName": "越权修改"})[0], 403)
        for user in ("commercial", "manager"):
            status, result = self.call(user, data={"projectName": "商务录入", "contractDetails": {"delivery": {"address": "新地址"}}})
            self.assertEqual(status, 200, result)
            self.assertTrue(result["item"]["canEnterOrder"])
            self.assertEqual(result["item"]["contractNo"], "")
        self.assertIsNone(result["item"]["application"], "Historical records must not gain a fabricated application")

    def test_sales_cannot_create_full_order_or_bypass_entry_with_action(self):
        self.assertEqual(self.call("sales", "POST", {"projectName": "项目"}, resource="contracts")[0], 403)
        self.assertEqual(self.call("sales", "POST", {"projectName": "兼容更新也不可绕过"})[0], 403)
        for action in ("lock_contract", "unlock_contract", "save_contract_number", "save_contract_attachments", "save_contract_info"):
            self.assertEqual(self.call("sales", data={"action": action})[0], 403)
        self.assertEqual(self.call("sales", data={"action": "unexpected", "projectName": "绕过"})[0], 400)
        self.assertEqual(self.call("sales", "POST", resource=f"contracts/{self.order.pk}/attachments")[0], 403)
        self.assertEqual(self.call("sales", "POST", resource="opportunities/contract-attachments/upload")[0], 403)

    def test_proxy_does_not_inherit_operator_roles_and_target_keeps_own(self):
        self.assertEqual(self.call("sales", data={"projectName": "不可录入"}, actor="commercial")[0], 403)
        self.assertEqual(self.call("no-role", "POST", application=True, actor="manager")[0], 403)
        self.assertEqual(self.call("commercial", data={"projectName": "代理商务录入"}, actor="sales")[0], 200)

    def test_contract_info_after_lock_requires_revision_and_preserves_order(self):
        self.order.locked_at = timezone.now()
        self.order.save()
        original = self.order.details.copy()
        payload = {"action": "save_contract_info", "contractNo": "HT-001", "contractType": "非标合同", "attachments": [], "projectName": "不能覆盖", "productLines": []}
        self.assertEqual(self.call("commercial", data=payload)[0], 400)
        self.assertEqual(self.call("commercial", data={**payload, "updatedAt": "stale"})[0], 409)
        payload["updatedAt"] = self.order.updated_at.isoformat()
        self.assertEqual(self.call("commercial", data={**payload, "contractNo": ""})[0], 400)
        self.assertEqual(self.call("commercial", data={**payload, "contractType": ""})[0], 400)
        status, result = self.call("commercial", data=payload)
        self.assertEqual(status, 200, result)
        self.order.refresh_from_db()
        self.assertEqual(self.order.project_name, "设备订单")
        self.assertEqual(self.order.details, original)
        self.assertEqual(self.order.order_no, "HT-001")
        self.assertTrue(self.order.locked_at)
        self.assertEqual(self.order.execution_history[-1]["action"], "save_contract_info")
        self.assertEqual(self.call("commercial", data=payload)[0], 409)

    def test_order_update_retains_later_contract_info(self):
        self.order.order_no = "HT-KEEP"
        self.order.contract_type = "非标合同"
        self.order.save()
        self.assertEqual(self.call("commercial", data={"projectName": "录入更新"})[0], 200)
        self.order.refresh_from_db()
        self.assertEqual((self.order.order_no, self.order.contract_type), ("HT-KEEP", "非标合同"))

    def test_permission_directory_outage_is_retryable_and_does_not_write(self):
        with patch("production_order_new_api.services.order_stage_access.get_request_app_permission", side_effect=AuthOrgClientError("Unavailable")):
            for user, method, payload, application in (
                ("sales", "GET", {}, True),
                ("sales", "POST", {"name": "项目", "customerId": "C1", "businessUserId": "commercial"}, True),
                ("commercial", "PUT", {"projectName": "不可写入"}, False),
            ):
                status, result = self.call(user, method, payload, application=application)
                self.assertEqual(status, 503, result)
                self.assertEqual(result["code"], "AUTH_ORG_UNAVAILABLE")
        with patch("production_order_new_api.api.sales_records.get_request_app_permission", side_effect=AuthOrgClientError("Unavailable")):
            self.assertEqual(self.call("commercial", data={"projectName": "不可写入"})[0], 503)
        self.order.refresh_from_db()
        self.assertEqual(self.order.project_name, "设备订单")
        self.assertEqual(SalesOrderRecord.objects.count(), 1)

    def verify(self, **extra):
        self.order.refresh_from_db()
        payload = self.review_payload({"updatedAt": self.order.updated_at.isoformat()})
        return self.call("commercial", data={**payload, "action": "verify_order_review", **extra})

    def test_review_verification_requires_complete_current_document_and_keeps_audit_identity(self):
        self.assertEqual(self.verify(updatedAt="")[0], 400)
        self.assertEqual(self.verify(updatedAt="stale")[0], 409)
        self.assertEqual(self.verify(productLines=[])[0], 400)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.locked_at)
        self.assertEqual(self.order.project_name, "设备订单")
        payload = self.review_payload({"updatedAt": self.order.updated_at.isoformat()})
        status, result = self.call("commercial", data={**payload, "action": "verify_order_review"}, actor="sales")
        self.assertEqual(status, 200, result)
        self.assertTrue(result["capabilities"]["orderReviewVerification"])
        item = result["item"]
        self.assertTrue(item["orderReviewVerified"])
        self.assertFalse(item["canEnterOrder"])
        self.assertFalse(item["canVerifyOrderReview"])
        self.assertTrue(item["canEditOrderContracts"])
        self.assertTrue(item["canManageSplit"])
        self.order.refresh_from_db()
        event = self.order.execution_history[-1]
        self.assertEqual(event["action"], "verify_order_review")
        self.assertEqual(event["actorId"], "sales")
        self.assertEqual(event["effectiveUserId"], "commercial")
        self.assertEqual(self.order.locked_by_id, "sales")
        self.assertEqual(self.order.lines.count(), 1)

    def test_verified_review_cannot_be_rewritten_or_unlocked_even_in_register_mode(self):
        status, result = self.verify()
        self.assertEqual(status, 200, result)
        self.order.refresh_from_db()
        self.order.contract_register_mode = True
        self.order.save()
        original = (self.order.project_name, self.order.details.copy(), self.order.locked_at)
        for method, payload in (("PUT", {"projectName": "篡改"}), ("POST", {"projectName": "兼容篡改"}),
                                ("PUT", {"action": "unlock_contract"}),
                                ("PUT", {"action": "verify_order_review"}), ("PUT", {"action": "lock_contract"})):
            status, rejected = self.call("commercial", method, {**payload, "updatedAt": self.order.updated_at.isoformat()})
            self.assertEqual(status, 409, rejected)
            self.assertEqual(rejected["code"], "ORDER_REVIEW_LOCKED")
        self.order.refresh_from_db()
        self.assertEqual((self.order.project_name, self.order.details, self.order.locked_at), original)

    def test_split_and_contract_branches_are_independent_of_verification(self):
        status, saved = self.call("commercial", data=self.review_payload({"updatedAt": self.order.updated_at.isoformat()}))
        self.assertEqual(status, 200, saved)
        self.assertFalse(saved["item"]["orderReviewVerified"])
        self.assertTrue(saved["item"]["canManageSplit"])
        self.assertTrue(saved["item"]["canEditOrderContracts"])
        status, saved = self.call("commercial", data={
            "action": "save_contract_info", "contractNo": "HT-INDEPENDENT", "contractType": "标准合同",
            "attachments": [], "updatedAt": saved["item"]["updatedAt"],
        })
        self.assertEqual(status, 200, saved)
        status, saved = self.call("commercial", data={
            "action": "save_split_products", "updatedAt": saved["item"]["updatedAt"],
            "splitProductLines": [{"id": "independent-split", "sourceContractLineId": "reviewed-line",
                                   "productName": "独立拆单设备", "quantity": 1, "perUnitQuantity": 1,
                                   "requestedDueDate": "2026-12-20"}],
        })
        self.assertEqual(status, 200, saved)
        status, split = self.call("commercial", data={"action": "lock_split_products", "updatedAt": saved["item"]["updatedAt"]})
        self.assertEqual(status, 200, split)
        self.assertTrue(split["item"]["splitLocked"])
        self.assertFalse(split["item"]["orderReviewVerified"])
        self.assertEqual(split["item"]["contractNo"], "HT-INDEPENDENT")
        self.assertEqual(split["item"]["stageWorkflow"]["stages"]["split"]["state"], "completed")
        source_id = self.order.lines.get().pk
        status, verified = self.verify()
        self.assertEqual(status, 200, verified)
        self.assertEqual(self.order.lines.get().pk, source_id)
        self.assertEqual(verified["item"]["splitProductLines"], split["item"]["splitProductLines"])
        self.assertEqual(verified["item"]["stageWorkflow"]["stages"]["split"]["state"], "completed")

    def test_application_can_complete_contract_before_order_review_without_losing_it(self):
        status, created = self.call("commercial", "POST", {}, application=True)
        self.assertEqual(status, 201, created)
        item = created["item"]
        resource = f"contracts/{item['id']}"
        status, saved = self.call("commercial", data={
            "action": "save_contract_info", "contractNo": "HT-FIRST", "contractType": "非标合同",
            "attachments": [], "updatedAt": item["updatedAt"],
        }, resource=resource)
        self.assertEqual(status, 200, saved)
        order = SalesOrderRecord.objects.get(pk=item["id"])
        order.stored_attachments.create(owner_type="order", name="合同.pdf", storage_key="independent-test.pdf")
        status, completed = self.call("commercial", data={
            "action": "confirm_stage", "stage": "agreements", "updatedAt": saved["item"]["updatedAt"],
        }, resource=resource)
        self.assertEqual(status, 200, completed)
        self.assertFalse(completed["item"]["orderReviewVerified"])
        self.assertEqual(completed["item"]["stageWorkflow"]["stages"]["agreements"]["state"], "completed")
        self.assertTrue(completed["item"]["canEditApplication"])
        status, reviewed = self.call("commercial", data={
            **self.review_payload(completed["item"]), "action": "verify_order_review",
        }, resource=resource)
        self.assertEqual(status, 200, reviewed)
        self.assertEqual(reviewed["item"]["contractNo"], "HT-FIRST")
        self.assertEqual(reviewed["item"]["contractType"], "非标合同")
        self.assertEqual(len(reviewed["item"]["contractAttachment"]), 1)
        self.assertEqual(reviewed["item"]["stageWorkflow"]["stages"]["agreements"]["state"], "completed")

    def test_early_registered_contract_total_is_not_masked_by_application_draft(self):
        from .models import ContractRegister
        from .services.order_execution import sync_contract_total
        status, created = self.call("commercial", "POST", {
            "contractAmount": 50, "contractDetails": {"contractAmountOverride": "50"},
        }, application=True)
        self.assertEqual(status, 201, created)
        order = SalesOrderRecord.objects.get(pk=created["item"]["id"])
        order.contract_register_mode = True
        order.save()
        ContractRegister.objects.create(order=order, contract_no="HT-EARLY-TOTAL", name="独立合同",
                                        status="signed", amount=100, party_a="客户", party_b="我司")
        sync_contract_total(order)
        status, loaded = self.call("commercial", "GET", resource=f"contracts/{order.pk}")
        self.assertEqual(status, 200, loaded)
        self.assertEqual(loaded["item"]["contractAmount"], 100)
        self.assertNotIn("contractAmountOverride", loaded["item"]["contractDetails"])
        self.assertEqual(loaded["item"]["application"]["formData"]["contractAmount"], 50)
        self.assertFalse(loaded["item"]["orderReviewVerified"])

    def test_verified_order_keeps_branches_independent(self):
        payload = self.review_payload({"updatedAt": self.order.updated_at.isoformat()})
        payload["contractDetails"]["delivery"]["date"] = "2026-12-20"
        status, verified = self.verify(contractDetails=payload["contractDetails"])
        self.assertEqual(status, 200, verified)
        self.assertEqual(verified["item"]["contractNo"], "")
        status, split = self.call("commercial", data={"action": "lock_split_products", "updatedAt": verified["item"]["updatedAt"]})
        self.assertEqual(status, 200, split)
        self.assertTrue(split["item"]["splitLocked"])
        self.assertEqual(split["item"]["contractNo"], "")
        status, contract = self.call("commercial", data={"action": "save_contract_info", "contractNo": "HT-AFTER-VERIFY", "contractType": "标准合同", "attachments": [],
                                                       "projectName": "合同分支不能改审核", "updatedAt": split["item"]["updatedAt"]})
        self.assertEqual(status, 200, contract)
        self.assertEqual(contract["item"]["name"], verified["item"]["name"])
        self.assertTrue(contract["item"]["splitLocked"])
        self.assertFalse(contract["item"]["canEnterOrder"])

    def test_split_save_rejects_invalid_quantities_without_replacing_saved_rows(self):
        status, verified = self.verify()
        self.assertEqual(status, 200, verified)
        row = {"id": "split-reviewed", "sourceContractLineId": "reviewed-line",
               "productName": "拆单设备", "quantity": "1.125", "perUnitQuantity": "0.125"}
        status, saved = self.call("commercial", data={
            "action": "save_split_products", "splitProductLines": [row],
            "updatedAt": verified["item"]["updatedAt"],
        })
        self.assertEqual(status, 200, saved)
        self.order.refresh_from_db()
        original = (self.order.split_product_lines, self.order.updated_at, self.order.locked_at)
        for field in ("quantity", "perUnitQuantity"):
            for value in (-1, "NaN", "Infinity", "0.0001", "1000000000000", True, {}, []):
                with self.subTest(field=field, value=value):
                    status, failure = self.call("commercial", data={
                        "action": "save_split_products", "splitProductLines": [{**row, field: value}],
                        "updatedAt": saved["item"]["updatedAt"],
                    })
                    self.assertEqual(status, 400, failure)
                    self.order.refresh_from_db()
                    self.assertEqual((self.order.split_product_lines, self.order.updated_at, self.order.locked_at), original)

    def test_split_lock_rejects_historical_invalid_quantities_without_locking(self):
        status, verified = self.verify()
        self.assertEqual(status, 200, verified)
        for field in ("quantity", "perUnitQuantity"):
            with self.subTest(field=field):
                self.order.refresh_from_db()
                self.order.split_product_lines = [{
                    "id": "historical-split", "sourceContractLineId": "reviewed-line",
                    "productName": "历史拆单设备", "quantity": 1, "perUnitQuantity": 1, field: -1,
                }]
                self.order.save(update_fields=["split_product_lines", "updated_at"])
                original = (self.order.split_product_lines, self.order.updated_at, self.order.locked_at)
                status, failure = self.call("commercial", data={
                    "action": "lock_split_products", "updatedAt": self.order.updated_at.isoformat(),
                })
                self.assertEqual(status, 400, failure)
                self.order.refresh_from_db()
                self.assertIsNone(self.order.split_locked_at)
                self.assertEqual((self.order.split_product_lines, self.order.updated_at, self.order.locked_at), original)

    def test_legacy_lock_action_uses_verification_validation_and_cannot_become_ui_only_lock(self):
        self.assertEqual(self.call("commercial", data={"action": "lock_contract", "updatedAt": self.order.updated_at.isoformat()})[0], 400)
        status, result = self.verify(action="lock_contract")
        self.assertEqual(status, 200, result)
        self.order.refresh_from_db()
        self.assertEqual(self.order.execution_history[-1]["action"], "verify_order_review")

    def test_review_cannot_write_contract_data_or_seed_split_through_compatibility_post(self):
        for payload in ({"contractNo": "BYPASS"}, {"contractType": "非标合同"}, {"contractDetails": {"contractNo": "BYPASS"}},
                        {"attachments": [{"id": "fake"}]}, {"splitProductLines": [{"id": "fake"}]}):
            status, result = self.call("commercial", "POST", {"projectName": "项目", **payload}, resource="contracts")
            self.assertEqual(status, 201, result)
            item = result["item"]
            self.assertEqual(item["application"]["applicantUserId"], "commercial")
            self.assertEqual(item["contractNo"], "")
            self.assertEqual(item["contractType"], "标准合同")
            self.assertEqual(item["contractAttachment"], [])
            self.assertEqual(item["splitProductLines"], [])
            self.assertFalse(item["orderReviewVerified"])
            order = SalesOrderRecord.objects.get(pk=item["id"])
            self.assertEqual(order.lines.count(), 0)
            self.assertEqual(order.stored_attachments.count(), 0)

    def test_legacy_creation_with_complete_data_is_still_an_unverified_application(self):
        payload = {**self.review_payload({"updatedAt": ""}), "action": "verify_order_review", "contractLocked": True}
        status, result = self.call("commercial", "POST", payload, resource="contracts", actor="manager")
        self.assertEqual(status, 201, result)
        item = result["item"]
        self.assertTrue(item["canEditApplication"])
        self.assertTrue(item["canEnterOrder"])
        self.assertFalse(item["orderReviewVerified"])
        self.assertEqual(item["productLines"], [{**row, "customizationType": "standard"} for row in payload["productLines"]])
        self.assertEqual(item["application"]["applicantUserId"], "commercial")
        order = SalesOrderRecord.objects.get(pk=item["id"])
        self.assertIsNone(order.locked_at)
        self.assertEqual(order.lines.count(), 0)
        self.assertEqual(order.contract_amount, 0)
        self.assertEqual(order.created_by_id, "manager")
        self.assertEqual([event["action"] for event in order.execution_history], ["submit_application"])
        self.assertEqual(order.execution_history[0]["effectiveUserId"], "commercial")
        self.assertEqual(order.execution_history[0]["actorId"], "manager")
        for user in ("sales", "finance", "no-role"):
            self.assertEqual(self.call(user, "POST", payload, resource="contracts", actor="manager")[0], 403)
        status, denied = self.call("commercial", data={
            "action": "save_contract_info", "contractNo": "BYPASS", "contractType": "标准合同",
            "attachments": [], "updatedAt": item["updatedAt"],
        }, resource=f"contracts/{item['id']}")
        self.assertEqual(status, 200, denied)
        item = denied["item"]
        self.assertEqual(item["contractNo"], "BYPASS")
        status, verified = self.call("commercial", data={
            **payload, "updatedAt": item["updatedAt"],
        }, resource=f"contracts/{item['id']}")
        self.assertEqual(status, 200, verified)
        self.assertTrue(verified["item"]["orderReviewVerified"])

    def test_contract_attachment_write_is_independent_and_still_permission_checked(self):
        with TemporaryDirectory() as root, override_settings(FINANCE_ATTACHMENT_ROOT=root):
            for user, expected in (("sales", 403), ("other", 403), ("commercial", 201)):
                request = self.factory.post("/", {"files": SimpleUploadedFile("contract.pdf", b"pdf", content_type="application/pdf"),
                                                   "updatedAt": self.order.updated_at.isoformat()})
                request.auth_user_id = user
                request.auth_user_name = user
                response = handle_local_sales_resource(request, f"contracts/{self.order.pk}/attachments")
                self.assertEqual(response.status_code, expected, response.content)
            self.assertEqual(self.order.stored_attachments.count(), 1)
            self.order.refresh_from_db()
            self.assertIsNone(self.order.locked_at)

    def test_verification_respects_effective_role_and_assignment(self):
        payload = {**self.review_payload({"updatedAt": self.order.updated_at.isoformat()}), "action": "verify_order_review"}
        for user in ("sales", "other", "finance", "no-role"):
            self.assertEqual(self.call(user, data=payload, actor="commercial")[0], 403)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.locked_at)

    def test_verified_application_stays_read_only_for_applicant_and_exposes_same_capability(self):
        status, submitted = self.call("sales", "POST", {}, application=True)
        self.assertEqual(status, 201, submitted)
        self.assertTrue(submitted["item"]["capabilities"]["orderReviewVerification"])
        payload = {**self.review_payload(submitted["item"]), "action": "verify_order_review"}
        status, verified = self.call("commercial", data=payload, resource=f"contracts/{submitted['item']['id']}")
        self.assertEqual(status, 200, verified)
        self.assertFalse(verified["item"]["canEditApplication"])
        status, denied = self.call("sales", data={"projectName": "不能改申请", "updatedAt": verified["item"]["updatedAt"]}, application_id=submitted["item"]["id"])
        self.assertEqual(status, 403, denied)
        self.assertEqual(SalesOrderRecord.objects.get(pk=submitted["item"]["id"]).project_name, "商务审核后名称")

    def test_verified_attachment_upload_rejects_stale_order_revision(self):
        status, verified = self.verify()
        self.assertEqual(status, 200, verified)
        request = self.factory.post("/", {"updatedAt": "stale", "files": SimpleUploadedFile("contract.pdf", b"pdf", content_type="application/pdf")})
        request.auth_user_id = "commercial"
        request.auth_user_name = "commercial"
        response = handle_local_sales_resource(request, f"contracts/{self.order.pk}/attachments")
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content)["code"], "SALES_RECORD_REVISION_CONFLICT")
        self.assertEqual(self.order.stored_attachments.count(), 0)
