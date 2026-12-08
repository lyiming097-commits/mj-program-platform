import json
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .crm_client import (
    CrmProjectClientPayload,
    CrmProjectClientError,
    create_crm_company_entity,
    download_crm_contract_attachment,
    delete_crm_company_entity,
    get_crm_company_entity,
    get_crm_customer,
    get_crm_opportunity,
    get_crm_opportunity_solution_products,
    list_crm_opportunities,
    list_crm_contracts,
    list_crm_customers,
    preview_crm_contract,
    review_crm_contract,
    list_crm_company_entities,
    update_crm_customer,
    update_crm_company_entity,
)


class FakeResponse:
    def __init__(self, payload, headers=None, status=200):
        self.payload = payload
        self.headers = headers or {"Content-Type": "application/json"}
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return self.payload


class CrmContractClientTests(TestCase):
    def test_customer_reference_present_accepts_snake_case_and_extra_snapshot(self):
        from .api.common import crm_customer_reference_present

        self.assertTrue(crm_customer_reference_present({
            "crm_customer_id": "CRM-SNAKE-1",
        }))
        self.assertTrue(crm_customer_reference_present({
            "extra": {
                "crm_customer_snapshot": {
                    "customer_id": "CRM-EXTRA-1",
                    "name": "扩展客户",
                },
            },
        }))
        self.assertFalse(crm_customer_reference_present({
            "extra": {"crm_customer_snapshot": {}},
        }))

    @patch("production_order_new_api.api.crm_guards.extract_request_auth_token")
    @patch("production_order_new_api.api.crm_guards.verify_crm_customer_payload")
    def test_require_crm_customer_verifies_snake_case_extra_reference(self, verify_customer, extract_token):
        from .api.crm_guards import require_crm_customer

        extract_token.return_value = "snake-extra-token"
        verify_customer.return_value = {
            "crmCustomerId": "CRM-SNAKE-2",
            "crmCustomerSnapshot": {
                "id": "CRM-SNAKE-2",
                "customerId": "CRM-SNAKE-2",
                "name": "权威客户",
            },
            "customer": "权威客户",
            "customerName": "权威客户",
        }
        request = RequestFactory().post(
            "/api/production-order-new/shipments",
            HTTP_X_REQUEST_ID="snake-extra-request",
        )
        payload = {
            "extra": {
                "crm_customer_snapshot": {
                    "customer_id": "CRM-SNAKE-2",
                    "name": "浏览器客户名",
                },
            },
        }

        result = require_crm_customer(payload, request)

        self.assertEqual(result["crmCustomerId"], "CRM-SNAKE-2")
        verify_customer.assert_called_once_with(
            payload,
            "snake-extra-token",
            request_id="snake-extra-request",
        )

    @patch("production_order_new_api.crm_client.get_crm_customer")
    def test_verify_crm_customer_payload_accepts_snake_case_and_extra_snapshot(self, get_customer):
        get_customer.return_value = {
            "item": {"id": "CRM-SNAKE-3", "name": "CRM权威客户"},
        }

        from .crm_client import verify_crm_customer_payload

        verified = verify_crm_customer_payload({
            "crm_customer_id": "CRM-SNAKE-3",
            "extra": {
                "crm_customer_snapshot": {
                    "customer_id": "CRM-SNAKE-3",
                    "name": "旧客户名",
                },
            },
        }, "snake-token")

        self.assertEqual(verified["crmCustomerId"], "CRM-SNAKE-3")
        self.assertEqual(verified["customer"], "CRM权威客户")
        self.assertEqual(verified["crmCustomerSnapshot"]["id"], "CRM-SNAKE-3")
        get_customer.assert_called_once_with("CRM-SNAKE-3", "snake-token", request_id="")

    @patch("production_order_new_api.crm_client.get_crm_customer")
    def test_verify_crm_customer_payload_rejects_alias_conflict_before_crm_call(self, get_customer):
        from .crm_client import verify_crm_customer_payload

        with self.assertRaises(CrmProjectClientError) as caught:
            verify_crm_customer_payload({
                "crm_customer_id": "CRM-SNAKE-A",
                "extra": {
                    "crm_customer_snapshot": {
                        "customer_id": "CRM-SNAKE-B",
                    },
                },
            }, "snake-token")

        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_MISMATCH")
        self.assertEqual(caught.exception.status_code, 409)
        get_customer.assert_not_called()

    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret"})
    @patch("production_order_new_api.crm_client.urllib.request.urlopen")
    def test_customer_calls_send_user_and_service_credentials(self, urlopen):
        urlopen.side_effect = [
            FakeResponse(b'{"ok":true,"items":[],"total":0}'),
            FakeResponse(b'{"ok":true,"item":{"id":"CUSTOMER-1"}}'),
            FakeResponse(b'{"ok":true,"item":{"id":"CUSTOMER-1","taxNumber":"CRM-TAX-1"}}'),
        ]

        list_crm_customers({"q": "学校", "page": 1, "pageSize": 20}, "user-token", request_id="customer-list")
        get_crm_customer("CUSTOMER-1", "user-token", request_id="customer-detail")
        update_crm_customer(
            "CUSTOMER-1",
            {"businessInfoOnly": True, "taxNumber": "CRM-TAX-1"},
            "user-token",
            request_id="customer-update",
        )

        list_request = urlopen.call_args_list[0].args[0]
        detail_request = urlopen.call_args_list[1].args[0]
        update_request = urlopen.call_args_list[2].args[0]
        self.assertIn("customers?q=%E5%AD%A6%E6%A0%A1", list_request.full_url)
        self.assertEqual(list_request.get_header("Authorization"), "Bearer user-token")
        self.assertEqual(list_request.get_header("X-internal-service"), "production-order-new-backend")
        self.assertEqual(list_request.get_header("X-internal-auth-secret"), "production-order-secret")
        self.assertEqual(list_request.get_header("X-request-id"), "customer-list")
        self.assertTrue(detail_request.full_url.endswith("customers/CUSTOMER-1"))
        self.assertEqual(detail_request.get_header("X-request-id"), "customer-detail")
        self.assertTrue(update_request.full_url.endswith("customers/CUSTOMER-1"))
        self.assertEqual(update_request.method, "POST")
        self.assertEqual(update_request.get_header("X-request-id"), "customer-update")
        self.assertEqual(
            json.loads(update_request.data.decode("utf-8")),
            {"businessInfoOnly": True, "taxNumber": "CRM-TAX-1"},
        )

    @patch("production_order_new_api.crm_client.get_crm_customer")
    @patch("production_order_new_api.crm_client._get")
    def test_project_order_installs_full_customer_snapshot_in_every_persisted_copy(
        self,
        crm_get,
        get_customer,
    ):
        crm_get.side_effect = [
            {"item": {
                "id": "OPP-CUSTOMER-SNAPSHOT",
                "name": "权威商机",
                "customerId": "CUSTOMER-SNAPSHOT-1",
                "customerName": "旧商机客户名",
            }},
            {"items": [{
                "id": "OPP-PRODUCT-1",
                "label": "权威产品",
                "quantityUnit": "套",
                "unitPrice": 1000,
                "quantity": 2,
            }]},
        ]
        get_customer.return_value = {"item": {
            "id": "CUSTOMER-SNAPSHOT-1",
            "name": "CRM权威客户",
            "shortName": "权威客户",
            "fullName": "CRM权威客户有限公司",
            "taxNumber": "91330100CRM000001",
            "bankName": "CRM测试银行",
            "bankAccount": "6222000000000001",
            "businessAddress": "杭州市测试路 1 号",
            "businessPhone": "0571-88886666",
        }}

        from .crm_client import verify_crm_order_payload

        forged = {
            "id": "CUSTOMER-SNAPSHOT-1",
            "name": "浏览器伪造客户",
            "taxNumber": "FORGED-TAX",
        }
        verified = verify_crm_order_payload({
            "crmOpportunityId": "OPP-CUSTOMER-SNAPSHOT",
            "crmProjectSnapshot": {
                "opportunityId": "OPP-CUSTOMER-SNAPSHOT",
                "customerId": "CUSTOMER-SNAPSHOT-1",
            },
            "crmCustomerId": "CUSTOMER-SNAPSHOT-1",
            "crmCustomerSnapshot": forged,
            "extra": {"orderMeta": {"projectName": "测试项目"}, "crmCustomer": forged},
            "contractDraft": {
                "contractType": "nonstandard",
                "crmCustomerId": "CUSTOMER-SNAPSHOT-1",
                "crmCustomerSnapshot": forged,
            },
            "products": [{"quantity": 1, "crmSolutionProductItemId": "OPP-PRODUCT-1"}],
        }, "snapshot-token")

        expected_tax_number = "91330100CRM000001"
        self.assertEqual(verified["customer"], "CRM权威客户")
        self.assertEqual(verified["crmCustomerSnapshot"]["taxNumber"], expected_tax_number)
        self.assertEqual(verified["crmCustomerSnapshot"]["bankName"], "CRM测试银行")
        self.assertEqual(verified["extra"]["crmCustomer"]["taxNumber"], expected_tax_number)
        self.assertEqual(verified["extra"]["crmCustomerSnapshot"]["taxNumber"], expected_tax_number)
        self.assertEqual(verified["contractDraft"]["crmCustomerSnapshot"]["taxNumber"], expected_tax_number)
        self.assertEqual(verified["contractDraft"]["customerName"], "CRM权威客户")
        self.assertEqual(verified["crmProjectSnapshot"]["customerName"], "CRM权威客户")
        get_customer.assert_called_once_with("CUSTOMER-SNAPSHOT-1", "snapshot-token", request_id="")

    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret"})
    @patch("production_order_new_api.crm_client.urllib.request.urlopen")
    def test_company_entity_client_supports_all_methods_and_preserves_status(self, urlopen):
        urlopen.side_effect = [
            FakeResponse(b'{"items":[]}', status=200),
            FakeResponse(b'{"item":{"id":7}}', status=200),
            FakeResponse(b'{"ok":true,"item":{"id":8}}', status=201),
            FakeResponse(b'{"ok":true,"item":{"id":8}}', status=200),
            FakeResponse(b'{"ok":true,"deletedId":"8"}', status=200),
        ]

        listed = list_crm_company_entities({}, "user-token", request_id="entity-list")
        detailed = get_crm_company_entity(7, "user-token", request_id="entity-detail")
        created = create_crm_company_entity({"companyName": "新增主体"}, "user-token", request_id="entity-create")
        updated = update_crm_company_entity(8, {"companyName": "修改主体"}, "user-token", request_id="entity-update")
        deleted = delete_crm_company_entity(8, "user-token", request_id="entity-delete")

        self.assertEqual(listed["items"], [])
        self.assertEqual(detailed["item"]["id"], 7)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(updated["item"]["id"], 8)
        self.assertEqual(deleted["deletedId"], "8")
        requests = [call.args[0] for call in urlopen.call_args_list]
        self.assertIn("integrations/production-order/company-entities", requests[0].full_url)
        self.assertTrue(requests[1].full_url.endswith("company-entities/7"))
        self.assertEqual(requests[2].method, "POST")
        self.assertEqual(requests[3].method, "PUT")
        self.assertEqual(requests[4].method, "DELETE")
        for request in requests:
            self.assertEqual(request.get_header("Authorization"), "Bearer user-token")
            self.assertEqual(request.get_header("X-internal-service"), "production-order-new-backend")
            self.assertEqual(request.get_header("X-internal-auth-secret"), "production-order-secret")

    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret"})
    @patch("production_order_new_api.crm_client.urllib.request.urlopen")
    def test_contract_calls_send_user_and_service_credentials(self, urlopen):
        urlopen.side_effect = [
            FakeResponse(b'{"ok":true,"items":[]}'),
            FakeResponse(b'{"ok":true,"item":{"id":"CONTRACT-1","status":"signed"}}'),
        ]

        list_crm_contracts({"status": "待审核", "page": 1}, "user-token", request_id="req-1")
        review_crm_contract(
            "CONTRACT-1",
            {"contractAmount": 100, "projectTotalAmount": 120},
            "user-token",
            request_id="req-2",
        )

        list_request = urlopen.call_args_list[0].args[0]
        review_request = urlopen.call_args_list[1].args[0]
        self.assertIn("status=%E5%BE%85%E5%AE%A1%E6%A0%B8", list_request.full_url)
        self.assertEqual(list_request.get_header("Authorization"), "Bearer user-token")
        self.assertEqual(list_request.get_header("X-internal-service"), "production-order-new-backend")
        self.assertEqual(list_request.get_header("X-internal-auth-secret"), "production-order-secret")
        self.assertEqual(list_request.get_header("X-request-id"), "req-1")
        self.assertEqual(review_request.method, "POST")
        self.assertIn("contracts/CONTRACT-1/review", review_request.full_url)
        self.assertEqual(json.loads(review_request.data), {"contractAmount": 100, "projectTotalAmount": 120})

    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret"})
    @patch("production_order_new_api.crm_client.urllib.request.urlopen")
    def test_contract_preview_follows_crm_preview_url_with_same_credentials(self, urlopen):
        urlopen.side_effect = [
            FakeResponse(b'{"previewUrl":"/api/crm/contract-pdf-previews/signed-token"}'),
            FakeResponse(b"%PDF-test", {
                "Content-Type": "application/pdf",
                "Content-Disposition": "inline; filename=contract.pdf",
            }),
        ]
        response = preview_crm_contract("CONTRACT-1", "user-token", request_id="preview-request")
        self.assertEqual(response["body"], b"%PDF-test")
        create_request = urlopen.call_args_list[0].args[0]
        file_request = urlopen.call_args_list[1].args[0]
        self.assertEqual(create_request.method, "POST")
        self.assertIn("contracts/CONTRACT-1/preview", create_request.full_url)
        self.assertIn("contract-pdf-previews/signed-token", file_request.full_url)
        self.assertEqual(file_request.get_header("Authorization"), "Bearer user-token")
        self.assertEqual(file_request.get_header("X-internal-service"), "production-order-new-backend")

    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret"})
    @patch("production_order_new_api.crm_client.urllib.request.urlopen")
    def test_contract_attachment_resolves_opportunity_before_download(self, urlopen):
        urlopen.side_effect = [
            FakeResponse(b'{"item":{"id":"CONTRACT-1","opportunityId":"OPP/1"}}'),
            FakeResponse(
                b"%PDF-attachment",
                {
                    "Content-Type": "application/pdf",
                    "Content-Disposition": "attachment; filename=合同.pdf",
                    "Content-Length": "16",
                },
            ),
        ]

        response = download_crm_contract_attachment(
            "CONTRACT-1",
            "contract-file-1",
            "user-token",
            request_id="attachment-request",
        )

        self.assertEqual(response["body"], b"%PDF-attachment")
        contract_request = urlopen.call_args_list[0].args[0]
        file_request = urlopen.call_args_list[1].args[0]
        self.assertIn("integrations/production-order/contracts/CONTRACT-1", contract_request.full_url)
        self.assertIn("opportunities/OPP%2F1/contract-attachments/contract-file-1", file_request.full_url)
        self.assertEqual(file_request.get_header("Authorization"), "Bearer user-token")
        self.assertEqual(file_request.get_header("X-internal-auth-secret"), "production-order-secret")
        self.assertEqual(file_request.get_header("X-request-id"), "attachment-request")

    @patch.dict("os.environ", {"AUTH_SERVICE_INTROSPECTION_SECRET": "production-order-secret"})
    @patch("production_order_new_api.crm_client.urllib.request.urlopen")
    def test_contract_attachment_requires_opportunity_reference(self, urlopen):
        urlopen.return_value = FakeResponse(b'{"item":{"id":"CONTRACT-1"}}')

        with self.assertRaises(CrmProjectClientError) as caught:
            download_crm_contract_attachment("CONTRACT-1", "file-1", "user-token")

        self.assertEqual(caught.exception.code, "CRM_CONTRACT_OPPORTUNITY_MISSING")
        self.assertEqual(urlopen.call_count, 1)

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_contracts.list_crm_contracts")
    def test_http_proxy_forwards_current_token(self, list_contracts, introspect):
        introspect.return_value = {
            "userId": "contract-user",
            "actorUserId": "contract-user",
            "name": "合同用户",
            "claims": {"sub": "contract-user", "businessRoles": ["manager"]},
        }
        list_contracts.return_value = {
            "ok": True,
            "items": [{"id": "CONTRACT-1", "status": "待审核"}],
            "total": 1,
            "page": 1,
            "pageSize": 20,
            "totalPages": 1,
        }

        response = self.client.get(
            "/api/production-order-new/crm-contracts",
            {
                "q": "总查询",
                "status": "待审核",
                "projectName": "智慧教室",
                "customerName": "测试学校",
                "dealerCustomerName": "渠道客户",
                "contractNo": "HT-001",
                "contractType": "标准合同",
                "sellerName": "迈杰教育",
                "signingDate": "2026-09-06",
                "contractAmount": "500000.00",
                "projectTotalAmount": "600000.00",
                "productCount": 3,
                "owner": "合同用户",
                "businessUser": "商务用户",
                "workflowStage": "合同",
                "opportunityId": "OPP-1",
                "page": 1,
                "pageSize": 30,
            },
            HTTP_AUTHORIZATION="Bearer browser-token",
            HTTP_X_REQUEST_ID="proxy-request",
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        self.assertEqual(response.json()["items"][0]["id"], "CONTRACT-1")
        self.assertEqual(list_contracts.call_args.args[0], {
            "q": "总查询",
            "status": "待审核",
            "projectName": "智慧教室",
            "customerName": "测试学校",
            "dealerCustomerName": "渠道客户",
            "contractNo": "HT-001",
            "contractType": "标准合同",
            "sellerName": "迈杰教育",
            "signingDate": "2026-09-06",
            "contractAmount": "500000.00",
            "projectTotalAmount": "600000.00",
            "productCount": "3",
            "owner": "合同用户",
            "businessUser": "商务用户",
            "workflowStage": "合同",
            "opportunityId": "OPP-1",
            "page": "1",
            "pageSize": "30",
        })
        self.assertEqual(list_contracts.call_args.args[1], "browser-token")
        self.assertEqual(list_contracts.call_args.kwargs["request_id"], "proxy-request")

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_contracts.list_crm_customers")
    def test_customer_http_proxy_forwards_current_token_and_filters(self, list_customers, introspect):
        introspect.return_value = {
            "userId": "customer-user",
            "actorUserId": "customer-user",
            "name": "客户用户",
            "claims": {"sub": "customer-user", "businessRoles": ["manager"]},
        }
        list_customers.return_value = {
            "ok": True,
            "items": [{"id": "CUSTOMER-1", "name": "测试客户"}],
            "total": 1,
            "page": 1,
            "pageSize": 20,
        }

        response = self.client.get(
            "/api/production-order-new/crm-customers",
            {
                "q": "测试",
                "province": "江苏省",
                "categoryLevel1": "教育行业",
                "categoryLevel2": "高等院校",
                "onlyDeleted": 1,
                "page": 1,
                "pageSize": 20,
            },
            HTTP_AUTHORIZATION="Bearer browser-token",
            HTTP_X_REQUEST_ID="customer-proxy",
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        self.assertEqual(response.json()["items"][0]["id"], "CUSTOMER-1")
        forwarded = list_customers.call_args.args[0]
        self.assertEqual(forwarded["q"], "测试")
        self.assertEqual(forwarded["province"], "江苏省")
        self.assertEqual(forwarded["categoryLevel1"], "教育行业")
        self.assertEqual(forwarded["categoryLevel2"], "高等院校")
        self.assertEqual(forwarded["onlyDeleted"], "1")
        self.assertEqual(list_customers.call_args.args[1], "browser-token")
        self.assertEqual(list_customers.call_args.kwargs["request_id"], "customer-proxy")

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_contracts.update_crm_customer")
    def test_customer_detail_http_proxy_forwards_business_information_update(
        self,
        update_customer,
        introspect,
    ):
        introspect.return_value = {
            "userId": "customer-user",
            "actorUserId": "customer-user",
            "name": "客户用户",
            "claims": {"sub": "customer-user", "businessRoles": ["manager"]},
        }
        update_customer.return_value = {
            "ok": True,
            "item": {"id": "CUSTOMER-1", "taxNumber": "CRM-TAX-UPDATED"},
        }
        payload = {
            "businessInfoOnly": True,
            "fullName": "测试客户有限公司",
            "taxNumber": "CRM-TAX-UPDATED",
        }

        response = self.client.post(
            "/api/production-order-new/crm-customers/CUSTOMER-1",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer browser-token",
            HTTP_X_REQUEST_ID="customer-update-proxy",
        )

        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        self.assertEqual(response.json()["item"]["taxNumber"], "CRM-TAX-UPDATED")
        update_customer.assert_called_once_with(
            "CUSTOMER-1",
            payload,
            "browser-token",
            request_id="customer-update-proxy",
        )

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_company_entity_http_proxy_forwards_crud_and_success_statuses(self, introspect):
        introspect.return_value = {
            "userId": "entity-user",
            "actorUserId": "entity-user",
            "claims": {"sub": "entity-user", "businessRoles": ["manager"]},
        }
        with patch("production_order_new_api.api.crm_contracts.list_crm_company_entities") as list_entities, patch(
            "production_order_new_api.api.crm_contracts.get_crm_company_entity"
        ) as get_entity, patch(
            "production_order_new_api.api.crm_contracts.create_crm_company_entity"
        ) as create_entity, patch(
            "production_order_new_api.api.crm_contracts.update_crm_company_entity"
        ) as update_entity, patch(
            "production_order_new_api.api.crm_contracts.delete_crm_company_entity"
        ) as delete_entity:
            list_entities.return_value = {"items": [{"id": 1}]}
            get_entity.return_value = {"item": {"id": 1}}
            create_entity.return_value = CrmProjectClientPayload(
                {"ok": True, "item": {"id": 2}}, status_code=201
            )
            update_entity.return_value = {"ok": True, "item": {"id": 2}}
            delete_entity.return_value = {"ok": True, "deletedId": "2"}

            listed = self.client.get(
                "/api/production-order-new/crm-company-entities",
                HTTP_AUTHORIZATION="Bearer browser-token",
                HTTP_X_REQUEST_ID="entity-list-proxy",
            )
            detailed = self.client.get(
                "/api/production-order-new/crm-company-entities/1",
                HTTP_AUTHORIZATION="Bearer browser-token",
            )
            created = self.client.post(
                "/api/production-order-new/crm-company-entities",
                data={"companyName": "新增主体"},
                content_type="application/json",
                HTTP_AUTHORIZATION="Bearer browser-token",
            )
            updated = self.client.put(
                "/api/production-order-new/crm-company-entities/2",
                data={"companyName": "修改主体"},
                content_type="application/json",
                HTTP_AUTHORIZATION="Bearer browser-token",
            )
            deleted = self.client.delete(
                "/api/production-order-new/crm-company-entities/2",
                HTTP_AUTHORIZATION="Bearer browser-token",
            )

        self.assertEqual(listed.status_code, 200)
        self.assertEqual(detailed.status_code, 200)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(list_entities.call_args.args[1], "browser-token")
        self.assertEqual(list_entities.call_args.kwargs["request_id"], "entity-list-proxy")
        self.assertEqual(create_entity.call_args.args[0], {"companyName": "新增主体"})
        self.assertEqual(update_entity.call_args.args[0], 2)
        self.assertEqual(delete_entity.call_args.args[0], 2)

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_contracts.review_crm_contract")
    def test_http_proxy_preserves_review_conflict(self, review_contract, introspect):
        introspect.return_value = {
            "userId": "contract-user",
            "actorUserId": "contract-user",
            "claims": {"sub": "contract-user"},
        }
        review_contract.side_effect = CrmProjectClientError(
            "该商机已完成合同审核，请刷新页面",
            409,
            "CONTRACT_ALREADY_REVIEWED",
        )

        response = self.client.post(
            "/api/production-order-new/crm-contracts/CONTRACT-1/review",
            data={"contractAmount": 100, "projectTotalAmount": 120},
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer browser-token",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "CONTRACT_ALREADY_REVIEWED")

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_contracts.preview_crm_contract")
    def test_http_preview_supports_same_origin_inline_and_download(self, preview_contract, introspect):
        introspect.return_value = {
            "userId": "contract-user",
            "actorUserId": "contract-user",
            "claims": {"sub": "contract-user"},
        }
        preview_contract.return_value = {
            "body": b"%PDF-test",
            "contentType": "application/pdf",
            "contentDisposition": "inline; filename=contract.pdf",
        }

        inline = self.client.get(
            "/api/production-order-new/crm-contracts/CONTRACT-1/preview",
            HTTP_AUTHORIZATION="Bearer browser-token",
        )
        download = self.client.get(
            "/api/production-order-new/crm-contracts/CONTRACT-1/preview",
            {"download": "1"},
            HTTP_AUTHORIZATION="Bearer browser-token",
        )

        self.assertEqual(inline.status_code, 200)
        self.assertEqual(inline["Content-Type"], "application/pdf")
        self.assertEqual(inline["Content-Disposition"], "inline; filename=contract.pdf")
        self.assertEqual(download["Content-Disposition"], "attachment; filename=contract.pdf")
        self.assertEqual(preview_contract.call_args_list[0].args[1], "browser-token")

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_contracts.download_crm_contract_attachment")
    def test_http_contract_attachment_supports_inline_and_download(self, download_attachment, introspect):
        introspect.return_value = {
            "userId": "contract-user",
            "actorUserId": "contract-user",
            "name": "合同用户",
            "claims": {"sub": "contract-user"},
        }
        download_attachment.return_value = {
            "body": b"%PDF-test",
            "contentType": "application/pdf",
            "contentDisposition": "attachment; filename=合同.pdf",
            "contentLength": "10",
        }

        inline = self.client.get(
            "/api/production-order-new/crm-contracts/CONTRACT-1/attachments/file-1",
            HTTP_AUTHORIZATION="Bearer browser-token",
            HTTP_X_REQUEST_ID="attachment-proxy",
        )
        download = self.client.get(
            "/api/production-order-new/crm-contracts/CONTRACT-1/attachments/file-1",
            {"download": "1"},
            HTTP_AUTHORIZATION="Bearer browser-token",
        )

        self.assertEqual(inline.status_code, 200)
        self.assertEqual(inline["Content-Type"], "application/pdf")
        self.assertIn("inline; filename=", inline["Content-Disposition"])
        self.assertIn("filename*=UTF-8''", inline["Content-Disposition"])
        self.assertEqual(inline["Cache-Control"], "private, no-store")
        self.assertEqual(inline["X-Content-Type-Options"], "nosniff")
        self.assertIn("attachment; filename=", download["Content-Disposition"])
        self.assertIn("filename*=UTF-8''", download["Content-Disposition"])
        self.assertEqual(download_attachment.call_args_list[0].args[:3], ("CONTRACT-1", "file-1", "browser-token"))
        self.assertEqual(download_attachment.call_args_list[0].kwargs["request_id"], "attachment-proxy")

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.crm_contracts.download_crm_contract_attachment")
    def test_http_contract_attachment_preserves_crm_errors(self, download_attachment, introspect):
        introspect.return_value = {
            "userId": "contract-user",
            "actorUserId": "contract-user",
            "claims": {"sub": "contract-user"},
        }
        download_attachment.side_effect = CrmProjectClientError(
            "合同文件不存在",
            404,
            "CRM_ATTACHMENT_NOT_FOUND",
        )

        response = self.client.get(
            "/api/production-order-new/crm-contracts/CONTRACT-1/attachments/file-1",
            HTTP_AUTHORIZATION="Bearer browser-token",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "CRM_ATTACHMENT_NOT_FOUND")

    @patch("platform_auth.middleware.introspect_auth_token")
    @patch("production_order_new_api.api.orders.get_crm_opportunity_solution_products")
    @patch("production_order_new_api.api.orders.get_crm_opportunity")
    @patch("production_order_new_api.api.orders.list_crm_opportunities")
    def test_opportunity_proxy_forwards_current_token(
        self,
        list_opportunities,
        get_opportunity,
        get_solution_products,
        introspect,
    ):
        introspect.return_value = {
            "userId": "project-user",
            "actorUserId": "project-user",
            "name": "项目下单员",
            "claims": {"sub": "project-user", "businessRoles": ["manager"]},
        }
        list_opportunities.return_value = {"items": [], "view": "list-lite", "hasNext": False}
        get_opportunity.return_value = {"item": {"id": "OPP-1", "name": "项目"}}
        get_solution_products.return_value = {"items": [{"id": "PRODUCT-1", "label": "产品"}]}

        response = self.client.get(
            "/api/production-order-new/crm-project-opportunities",
            {"q": "项目", "page": 1, "pageSize": 20},
            HTTP_AUTHORIZATION="Bearer browser-token",
            HTTP_X_REQUEST_ID="project-request",
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        self.client.get(
            "/api/production-order-new/crm-project-opportunities/OPP-1",
            HTTP_AUTHORIZATION="Bearer browser-token",
            HTTP_X_REQUEST_ID="project-request",
        )
        self.client.get(
            "/api/production-order-new/crm-project-opportunities/OPP-1/solution-products",
            HTTP_AUTHORIZATION="Bearer browser-token",
            HTTP_X_REQUEST_ID="project-request",
        )
        self.assertEqual(list_opportunities.call_args.args[1], "browser-token")
        self.assertEqual(list_opportunities.call_args.kwargs["request_id"], "project-request")
        self.assertEqual(get_opportunity.call_args.args[1], "browser-token")
        self.assertEqual(get_solution_products.call_args.args[1], "browser-token")
