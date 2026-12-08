from decimal import Decimal
from copy import deepcopy
from unittest.mock import patch

from django.test import TestCase

from .models import (
    ContractApprovalTask,
    Expense,
    OrderProduct,
    PaymentReceipt,
    ProductionOrder,
    Shipment,
    ShipmentItem,
    UrgeTask,
    WorkflowRecord,
    StageExecutionBatch,
    WorkshopTask,
)
from .services import DomainError
from .services.contracts import decide_approval_task, save_contract, sign_contract, submit_contract_review
from .services.finance import allocate_expense, allocate_receipt, create_expense, create_finance_task, create_receipt
from .services.orders import (
    accept_order,
    create_order,
    delete_order,
    filter_orders,
    restore_order,
    set_product_split_mode,
    transition_product,
)
from .services.shipping import confirm_arrival, create_shipment
from .services.crm_customers import normalize_customer_identity
from .services.settings import ensure_default_settings, update_setting
from .services.tasks import (
    advance_workshop_task,
    complete_urge,
    create_urge,
    create_workshop_resource,
    create_workshop_task,
    reorder_workshop,
    reserve_workshop_resource,
)
from .crm_client import (
    CrmProjectClientError,
    verify_crm_order_payload,
    verify_crm_signing_unit_payload,
)
from .serializers import serialize_product


ACTIVE_EMPLOYEES = [{
    "userId": "workshop-owner",
    "rawName": "周工",
    "status": "active",
    "accountStatus": "enabled",
}]


class DomainWorkflowTests(TestCase):
    actor = {"actor_id": "u-test", "actor_name": "测试经办人"}
    standard_clauses = {
        "quality": "乙方提供的产品应符合本合同附件《产品清单》中约定的规格、型号、技术参数及配置要求。",
        "invoice": "乙方发货后三个工作日内开具增值税专用发票，并交付给甲方。",
        "custodySignoff": "货物到达甲方交货地点后，甲方应及时清点并在货物明细签收单或包装清单上签字；一周内未提出书面异议视为默认签收无异议。",
        "ownershipTransfer": "乙方确认收到甲方的全额货款后，双方认同货物的所有权完成交接；如仅收到部分货款，甲方仅拥有实际支付部分货款对应的物权。",
        "breach": "任何一方违约，应承担继续履行、采取补救措施或赔偿损失等违约责任。",
        "forceMajeure": "因不可抗力导致不能履行合同的，受影响方应及时通知对方并在合理期限内提供证明。",
        "dispute": "因本合同发生争议，双方应友好协商；协商不成的，提交我方所在地人民法院处理。",
        "other": "本合同自双方盖章之日起生效；本合同壹式贰份，供需双方各执壹份；履行过程中如需变更，须经双方协商一致并签订书面补充协议。",
    }

    def create_external_order(self, suffix="001", quantity=2):
        return create_order({
            "orderNo": f"TEST-{suffix}",
            "title": f"测试生产订单 {suffix}",
            "customer": "测试学校",
            "orderType": "external",
            "crmCustomerId": "CRM-TEST-SCHOOL",
            "crmCustomerSnapshot": {
                "source": "crm",
                "id": "CRM-TEST-SCHOOL",
                "customerId": "CRM-TEST-SCHOOL",
                "name": "测试学校",
            },
            "sales": "张敏",
            "owner": "李强",
            "paymentTerms": "款到发货",
            "shipDate": "2026-08-30",
            "products": [{
                "productNo": f"TEST-P-{suffix}",
                "name": "测试实验套装",
                "productType": "standard",
                "quantity": quantity,
                "unit": "套",
                "unitPrice": 1000,
                "costPrice": 600,
                "dueDate": "2026-08-28",
            }],
        }, **self.actor)

    def test_external_order_preserves_core_delivery_requirements(self):
        order = create_order({
            "orderNo": "TEST-DELIVERY-REQUIREMENTS",
            "title": "核心发货字段保存",
            "customer": "测试学校",
            "orderType": "external",
            "crmCustomerId": "CRM-DELIVERY-CUSTOMER",
            "crmCustomerSnapshot": {
                "source": "crm",
                "id": "CRM-DELIVERY-CUSTOMER",
                "customerId": "CRM-DELIVERY-CUSTOMER",
                "name": "测试学校",
            },
            "paymentTerms": "款到发货",
            "shipDate": "2026-09-30",
            "shippingRequirements": {
                "date": "2026-09-29",
                "standardLeadDays": "25",
                "leadTimeText": "预付款到账后 25 天",
                "address": "测试校区仓库，王老师，13800000000",
                "consignee": "王老师",
                "phone": "13800000000",
                "packageRequirement": "防潮包装",
                "transportRequirement": "运输途中不得倒置",
            },
            "products": [{
                "productNo": "TEST-DELIVERY-REQUIREMENTS-P01",
                "name": "测试产品",
                "quantity": 1,
                "unit": "套",
                "unitPrice": 100,
            }],
        }, **self.actor)

        self.assertEqual(order.ship_date.isoformat(), "2026-09-30")
        self.assertNotIn("date", order.shipping_requirements)
        self.assertEqual(order.shipping_requirements, {
            "standardLeadDays": 25,
            "leadTimeText": "预付款到账后 25 天",
            "address": "测试校区仓库，王老师，13800000000",
            "consignee": "王老师",
            "phone": "13800000000",
            "packageRequirement": "防潮包装",
            "transportRequirement": "运输途中不得倒置",
        })

    def test_external_order_rejects_invalid_standard_lead_days(self):
        with self.assertRaises(DomainError) as caught:
            create_order({
                "orderNo": "TEST-DELIVERY-INVALID-LEAD-DAYS",
                "title": "非法标准货期",
                "customer": "测试学校",
                "orderType": "external",
                "crmCustomerId": "CRM-DELIVERY-CUSTOMER",
                "crmCustomerSnapshot": {
                    "source": "crm",
                    "id": "CRM-DELIVERY-CUSTOMER",
                    "customerId": "CRM-DELIVERY-CUSTOMER",
                    "name": "测试学校",
                },
                "paymentTerms": "款到发货",
                "shippingRequirements": {"standardLeadDays": "25.5"},
                "products": [{
                    "productNo": "TEST-DELIVERY-INVALID-LEAD-DAYS-P01",
                    "name": "测试产品",
                    "quantity": 1,
                    "unit": "套",
                    "unitPrice": 100,
                }],
            }, **self.actor)

        self.assertEqual(caught.exception.code, "INVALID_STANDARD_LEAD_DAYS")

    def test_crm_project_order_snapshots_solution_products_and_blocks_excess_quantity(self):
        payload = {
            "orderNo": "TEST-CRM-001",
            "title": "CRM项目下单",
            "customer": "CRM项目客户",
            "orderType": "external",
            "orderSource": "crm_project",
            "crmOpportunityId": "CRM-OPP-001",
            "crmProjectSnapshot": {
                "opportunityId": "CRM-OPP-001",
                "opportunityName": "智慧教室建设项目",
                "customerId": "CRM-CUSTOMER-001",
                "customerName": "CRM项目客户",
                "stage": "contract",
                "status": "active",
                "ownerId": "crm-owner",
                "owner": "项目负责人",
                "amount": 12805,
                "totalAmount": 12805,
                "expectedCompletionEndDate": "2026-10-31",
                "snapshotAt": "2026-08-18T08:00:00+00:00",
            },
            "paymentTerms": "款到发货",
            "shipDate": "2026-10-31",
            "products": [{
                "productNo": "CRM-KD-001",
                "name": "伪造产品名称",
                "quantity": 3,
                "unit": "箱",
                "unitPrice": 1,
                "crmSolutionProductItemId": "CRM-PRODUCT-001",
                "crmSolutionProductSnapshot": {
                    "itemId": "CRM-PRODUCT-001",
                    "opportunityId": "CRM-OPP-001",
                    "productId": "1001",
                    "label": "智慧教室互动终端",
                    "brand": "迈杰",
                    "model": "MJ-CLASS-01",
                    "kingdeeCode": "CRM-KD-001",
                    "unit": "套",
                    "unitPrice": 1280.5,
                    "quantity": 5,
                    "snapshotAt": "2026-08-18T08:00:00+00:00",
                },
            }],
        }
        order = create_order(payload, **self.actor)
        product = order.products.get()

        self.assertEqual(order.title, "智慧教室建设项目")
        self.assertEqual(order.customer, "CRM项目客户")
        self.assertEqual(order.total_amount, Decimal("3841.50"))
        self.assertEqual(order.extra["crmProject"]["opportunityId"], "CRM-OPP-001")
        self.assertEqual(order.extra["crmProject"]["opportunityName"], "智慧教室建设项目")
        self.assertEqual(product.name, "智慧教室互动终端")
        self.assertEqual(product.specification, "MJ-CLASS-01")
        self.assertEqual(product.unit, "套")
        self.assertEqual(product.unit_price, Decimal("1280.50"))
        self.assertEqual(product.custom_requirements["crmSolutionProduct"]["itemId"], "CRM-PRODUCT-001")
        self.assertEqual(product.custom_requirements["crmSolutionProduct"]["orderedQuantity"], 3.0)

        excess = deepcopy(payload)
        excess["orderNo"] = "TEST-CRM-EXCESS"
        excess["products"][0]["quantity"] = 6
        with self.assertRaisesRegex(DomainError, "不能超过CRM方案产品数量"):
            create_order(excess, **self.actor)

    def test_internal_product_code_survives_create_and_detail_serialization(self):
        order = create_order({
            "orderNo": "TEST-INTERNAL-CODE-001",
            "title": "内部产品代码回显",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{
                "productNo": "TEST-INTERNAL-CODE-001-P01",
                "productCode": "MJ-INTERNAL-001",
                "name": "内部测试产品",
                "quantity": 2,
                "unit": "套",
                "unitPrice": 100,
            }],
        }, **self.actor)
        product = order.products.get()
        self.assertEqual(product.custom_requirements["productCode"], "MJ-INTERNAL-001")
        self.assertEqual(product.custom_requirements["kingdeeCode"], "MJ-INTERNAL-001")
        self.assertEqual(serialize_product(product)["productCode"], "MJ-INTERNAL-001")

        # Older rows used nested catalog/Kingdee aliases; detail serialization
        # must continue to expose the same stable productCode field.
        product.custom_requirements = {"catalogSnapshot": {"kingdeeCode": "LEGACY-KD-001"}}
        product.save(update_fields=["custom_requirements", "updated_at"])
        self.assertEqual(serialize_product(product)["productCode"], "LEGACY-KD-001")

    def test_internal_order_persists_editable_product_fields_without_catalog_overwrite(self):
        ensure_default_settings()
        update_setting("product_catalog", {
            "categories": [{"id": "internal-test", "label": "内部测试", "children": ["成品"]}],
            "products": [{
                "code": "MJ-INTERNAL-EDIT-001",
                "name": "产品库原名称",
                "categoryId": "internal-test",
                "subCategory": "成品",
                "brand": "迈杰",
                "unit": "套",
                "standardLeadDays": 10,
                "processHours": {"sheet": 0, "wood": 0, "assembly": 0},
            }],
        }, actor="内部产品编辑测试")

        order = create_order({
            "orderNo": "TEST-INTERNAL-EDIT-001",
            "title": "内部产品字段编辑",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{
                "productNo": "TEST-INTERNAL-EDIT-001-P01",
                "productCode": "MJ-INTERNAL-EDIT-001",
                "name": "订单内修改后的名称",
                "specification": "EDIT-SPEC-88",
                "unit": "箱",
                "factoryPrice": 456.78,
                "quantity": 2.5,
                "costPrice": 321.09,
                "dueDate": "2026-09-18",
            }],
        }, **self.actor)

        product = order.products.get()
        self.assertEqual(product.name, "订单内修改后的名称")
        self.assertEqual(product.specification, "EDIT-SPEC-88")
        self.assertEqual(product.unit, "箱")
        self.assertEqual(product.unit_price, Decimal("456.78"))
        self.assertEqual(product.quantity, Decimal("2.500"))
        self.assertEqual(product.cost_price, Decimal("321.09"))
        self.assertEqual(product.due_date.isoformat(), "2026-09-18")
        self.assertEqual(product.custom_requirements["productCode"], "MJ-INTERNAL-EDIT-001")
        self.assertEqual(product.custom_requirements["catalogSnapshot"]["name"], "产品库原名称")
        self.assertEqual(product.custom_requirements["catalogSnapshot"]["unit"], "套")

        serialized = serialize_product(product)
        self.assertEqual(serialized["name"], "订单内修改后的名称")
        self.assertEqual(serialized["specification"], "EDIT-SPEC-88")
        self.assertEqual(serialized["unit"], "箱")
        self.assertEqual(serialized["unitPrice"], 456.78)
        self.assertEqual(serialized["quantity"], 2.5)
        self.assertEqual(serialized["costPrice"], 321.09)
        self.assertEqual(serialized["dueDate"], "2026-09-18")

    @patch("production_order_new_api.api.orders.verify_crm_order_payload", side_effect=lambda payload, _token: payload)
    @patch("platform_auth.middleware.introspect_auth_token")
    def test_crm_project_order_http_create_and_detail_round_trip(self, introspect, verify_crm):
        introspect.return_value = {
            "userId": "crm-order-user",
            "name": "CRM订单测试员",
            "actorUserId": "crm-order-user",
            "actorName": "CRM订单测试员",
            "canUseSystemAdmin": False,
            "claims": {"sub": "crm-order-user", "businessRoles": ["manager"]},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer crm-order-test-token"}
        response = self.client.post(
            "/api/production-order-new/orders",
            data={
                "orderNo": "TEST-CRM-HTTP",
                "title": "前端提交名称",
                "customer": "前端提交客户",
                "orderType": "external",
                "orderSource": "crm_project",
                "crmOpportunityId": "CRM-OPP-HTTP",
                "crmProjectSnapshot": {
                    "opportunityId": "CRM-OPP-HTTP",
                    "opportunityName": "HTTP CRM项目",
                    "customerId": "CRM-CUSTOMER-HTTP",
                    "customerName": "HTTP CRM客户",
                    "expectedCompletionEndDate": "2026-11-20",
                },
                "products": [{
                    "productNo": "TEST-CRM-HTTP-P01",
                    "quantity": 2,
                    "crmSolutionProductSnapshot": {
                        "itemId": "CRM-PRODUCT-HTTP",
                        "opportunityId": "CRM-OPP-HTTP",
                        "label": "HTTP CRM产品",
                        "unit": "套",
                        "unitPrice": 880,
                        "quantity": 4,
                    },
                }],
            },
            content_type="application/json",
            **headers,
        )
        self.assertEqual(response.status_code, 201, response.content.decode("utf-8"))
        created = response.json()["item"]
        self.assertEqual(created["title"], "HTTP CRM项目")
        self.assertEqual(created["customer"], "HTTP CRM客户")
        self.assertEqual(created["extra"]["crmProject"]["opportunityId"], "CRM-OPP-HTTP")
        self.assertEqual(created["products"][0]["customRequirements"]["crmSolutionProduct"]["itemId"], "CRM-PRODUCT-HTTP")

        detail = self.client.get("/api/production-order-new/orders/TEST-CRM-HTTP", **headers)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["item"]["extra"]["crmProject"]["opportunityName"], "HTTP CRM项目")
        self.assertEqual(detail.json()["item"]["products"][0]["customRequirements"]["crmSolutionProduct"]["quantity"], 4.0)
        verify_crm.assert_called_once()
        self.assertEqual(verify_crm.call_args.args[1], "crm-order-test-token")

    @patch(
        "production_order_new_api.api.orders.verify_crm_signing_unit_payload",
        side_effect=lambda payload, _token: payload,
    )
    @patch(
        "production_order_new_api.api.orders.verify_crm_customer_payload",
        side_effect=lambda payload, _token, **_kwargs: payload,
    )
    @patch("platform_auth.middleware.introspect_auth_token")
    def test_unbound_sales_order_http_verifies_crm_company_entity(
        self,
        introspect,
        verify_customer,
        verify_signing_unit,
    ):
        introspect.return_value = {
            "userId": "manual-order-user",
            "name": "手工订单测试员",
            "actorUserId": "manual-order-user",
            "actorName": "手工订单测试员",
            "claims": {"sub": "manual-order-user", "businessRoles": ["manager"]},
        }
        profile = {
            "source": "crm",
            "crmCompanyEntityId": "21",
            "category": "宝诺智能",
            "fullName": "杭州宝诺智能科技有限公司",
            "title": "销售合同",
            "taxNo": "91330110MA27X5FG7A",
            "bank": "招商银行股份有限公司杭州余杭支行",
            "account": "5719 0935 6510 302",
            "bankLine": "单位名称：杭州宝诺智能科技有限公司；账号：5719 0935 6510 302；开户行：招商银行股份有限公司杭州余杭支行",
            "address": "杭州市余杭区龙潭路7号",
            "phone": "0571-57889226",
            "deliveryLeadTime": "",
            "productMode": "standard",
            "snapshotAt": "2026-08-30T00:00:00+00:00",
        }
        response = self.client.post(
            "/api/production-order-new/orders",
            data={
                "orderNo": "TEST-MANUAL-CRM-ENTITY-HTTP",
                "title": "未绑定商机销售订单",
                "customer": "CRM客户",
                "orderType": "external",
                "crmCustomerId": "CRM-MANUAL-CUSTOMER",
                "crmCustomerSnapshot": {
                    "source": "crm",
                    "id": "CRM-MANUAL-CUSTOMER",
                    "customerId": "CRM-MANUAL-CUSTOMER",
                    "name": "CRM客户",
                },
                "paymentTerms": "款到发货",
                "products": [{
                    "productNo": "TEST-MANUAL-CRM-ENTITY-P01",
                    "name": "手工订单产品",
                    "quantity": 1,
                    "unit": "件",
                    "unitPrice": 100,
                }],
                "contractDraft": {
                    "contractType": "standard",
                    "crmCompanyEntityId": "21",
                    "signingUnit": profile["fullName"],
                    "signingUnitProfile": profile,
                },
            },
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer manual-entity-token",
        )

        self.assertEqual(response.status_code, 201, response.content.decode("utf-8"))
        verify_customer.assert_called_once()
        verify_signing_unit.assert_called_once()
        self.assertEqual(verify_signing_unit.call_args.args[1], "manual-entity-token")
        contract = response.json()["item"]["contract"]
        self.assertEqual(contract["signingUnit"], profile["fullName"])
        self.assertEqual(contract["signingUnitProfile"]["crmCompanyEntityId"], "21")

    @patch(
        "production_order_new_api.api.orders.verify_crm_order_payload",
        side_effect=CrmProjectClientError("CRM项目未绑定客户", 400, "CRM_CUSTOMER_REQUIRED"),
    )
    @patch("platform_auth.middleware.introspect_auth_token")
    def test_crm_project_http_error_keeps_actionable_upstream_code(self, introspect, verify_crm):
        introspect.return_value = {
            "userId": "crm-error-user",
            "name": "CRM错误测试员",
            "actorUserId": "crm-error-user",
            "actorName": "CRM错误测试员",
            "claims": {"sub": "crm-error-user", "businessRoles": ["manager"]},
        }
        response = self.client.post(
            "/api/production-order-new/orders",
            data={
                "orderNo": "TEST-CRM-ERROR-CODE",
                "title": "CRM错误码测试",
                "orderType": "external",
                "sourceType": "crm",
                "crmProject": {"id": "CRM-ERROR-OPP"},
            },
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer crm-error-token",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "CRM_CUSTOMER_REQUIRED")
        verify_crm.assert_called_once()

    @patch("production_order_new_api.crm_client.get_crm_customer")
    @patch("production_order_new_api.crm_client._get")
    def test_crm_http_client_replaces_forged_snapshots_and_rejects_foreign_products(self, crm_get, get_customer):
        crm_get.side_effect = [
            {"item": {
                "id": "CRM-VERIFY-001",
                "name": "CRM权威项目",
                "customerId": "CUSTOMER-VERIFY",
                "customerName": "CRM权威客户",
                "stage": "contract",
                "status": "active",
                "owner": "CRM负责人",
                "ownerUserId": "crm-owner",
                "expectedCompletionEndDate": "2026-12-20",
            }},
            {"items": [{
                "id": "CRM-VERIFY-P01",
                "opportunityId": "CRM-VERIFY-001",
                "label": "CRM权威产品",
                "quantityUnit": "套",
                "unitPrice": 1500,
                "salespersonPrice": 1800,
                "quantity": 3,
                "model": "VERIFY-MODEL",
                "isEliminated": False,
            }]},
        ]
        get_customer.return_value = {"item": {
            "id": "CUSTOMER-VERIFY",
            "name": "CRM权威客户",
            "fullName": "CRM权威客户有限公司",
        }}
        verified = verify_crm_order_payload({
            "crmOpportunityId": "CRM-VERIFY-001",
            "crmProjectSnapshot": {
                "opportunityId": "CRM-VERIFY-001",
                "opportunityName": "伪造项目",
                "customerName": "伪造客户",
            },
            "products": [{
                "productNo": "CRM-VERIFY-ORDER-P01",
                "quantity": 2,
                "crmSolutionProductItemId": "CRM-VERIFY-P01",
                "crmSolutionProductSnapshot": {
                    "itemId": "CRM-VERIFY-P01",
                    "label": "伪造产品",
                    "unitPrice": 1,
                    "quantity": 999,
                },
            }],
        }, "verified-token")
        self.assertEqual(verified["crmProjectSnapshot"]["opportunityName"], "CRM权威项目")
        self.assertEqual(verified["products"][0]["name"], "CRM权威产品")
        self.assertEqual(verified["products"][0]["unitPrice"], 1800)
        self.assertEqual(verified["products"][0]["crmSolutionProductSnapshot"]["unitPrice"], 1500)
        self.assertEqual(verified["products"][0]["crmSolutionProductSnapshot"]["salespersonPrice"], 1800)
        self.assertEqual(verified["products"][0]["crmSolutionProductSnapshot"]["quantity"], 3)
        self.assertEqual(
            [call.args for call in crm_get.call_args_list],
            [
                ("opportunities/CRM-VERIFY-001", "verified-token"),
                ("opportunities/CRM-VERIFY-001/solution-products", "verified-token"),
            ],
        )

        crm_get.side_effect = [
            {"item": {
                "id": "CRM-VERIFY-001",
                "name": "CRM权威项目",
                "customerId": "CUSTOMER-VERIFY",
                "customerName": "CRM权威客户",
            }},
            {"items": [{
                "id": "CRM-VERIFY-P01",
                "opportunityId": "CRM-VERIFY-001",
                "label": "零价样品",
                "quantityUnit": "套",
                "unitPrice": 1500,
                "salespersonPrice": 0,
                "quantity": 1,
                "isEliminated": False,
            }]},
        ]
        zero_price = verify_crm_order_payload({
            "crmOpportunityId": "CRM-VERIFY-001",
            "products": [{"quantity": 1, "crmSolutionProductItemId": "CRM-VERIFY-P01"}],
        }, "verified-token")
        self.assertEqual(zero_price["products"][0]["unitPrice"], 0)
        self.assertEqual(zero_price["products"][0]["crmSolutionProductSnapshot"]["salespersonPrice"], 0)

        crm_get.side_effect = [
            {"item": {"id": "CRM-VERIFY-001", "name": "CRM权威项目", "customerId": "CUSTOMER-VERIFY", "customerName": "CRM权威客户"}},
            {"items": []},
        ]
        with self.assertRaisesRegex(CrmProjectClientError, "不属于当前CRM方案"):
            verify_crm_order_payload({
                "crmOpportunityId": "CRM-VERIFY-001",
                "products": [{"quantity": 1, "crmSolutionProductItemId": "FOREIGN-PRODUCT"}],
            }, "verified-token")

    @patch("production_order_new_api.crm_client.get_crm_customer")
    @patch("production_order_new_api.crm_client.get_crm_company_entity")
    @patch("production_order_new_api.crm_client._get")
    def test_crm_order_replaces_submitted_signing_profile_with_company_entity(self, crm_get, get_entity, get_customer):
        crm_get.side_effect = [
            {"item": {
                "id": "CRM-ENTITY-OPP",
                "name": "CRM主体项目",
                "customerId": "CRM-ENTITY-CUSTOMER",
                "customerName": "CRM主体客户",
            }},
            {"items": [{
                "id": "CRM-ENTITY-P01",
                "label": "CRM主体产品",
                "quantityUnit": "套",
                "unitPrice": 800,
                "quantity": 2,
            }]},
        ]
        get_entity.return_value = {"item": {
            "id": 17,
            "category": "迈杰",
            "companyName": "杭州迈杰教育科技有限公司",
            "taxNumber": "91330110685829101A",
            "bankName": "招商银行股份有限公司杭州余杭支行",
            "bankAccount": "5719 0586 6410 606",
            "address": "杭州市余杭区龙潭路7号",
            "phone": "0571-57898509",
        }}
        get_customer.return_value = {"item": {
            "id": "CRM-ENTITY-CUSTOMER",
            "name": "CRM主体客户",
            "fullName": "CRM主体客户有限公司",
        }}

        verified = verify_crm_order_payload({
            "crmOpportunityId": "CRM-ENTITY-OPP",
            "products": [{"quantity": 1, "crmSolutionProductItemId": "CRM-ENTITY-P01"}],
            "contractDraft": {
                "contractType": "standard",
                "crmCompanyEntityId": "17",
                "signingUnit": "杭州迈杰教育科技有限公司",
                "signingUnitProfile": {
                    "fullName": "伪造主体",
                    "taxNo": "FORGED",
                },
            },
        }, "entity-token")

        draft = verified["contractDraft"]
        profile = draft["signingUnitProfile"]
        self.assertEqual(draft["crmCompanyEntityId"], "17")
        self.assertEqual(draft["signingUnit"], "杭州迈杰教育科技有限公司")
        self.assertEqual(profile["source"], "crm")
        self.assertEqual(profile["crmCompanyEntityId"], "17")
        self.assertEqual(profile["taxNo"], "91330110685829101A")
        self.assertEqual(profile["bank"], "招商银行股份有限公司杭州余杭支行")
        self.assertEqual(profile["address"], "杭州市余杭区龙潭路7号")
        get_entity.assert_called_once_with("17", "entity-token")

    @patch("production_order_new_api.crm_client.get_crm_company_entity")
    def test_unbound_sales_order_replaces_signing_profile_with_company_entity(self, get_entity):
        get_entity.return_value = {"item": {
            "id": 21,
            "category": "宝诺智能",
            "companyName": "杭州宝诺智能科技有限公司",
            "taxNumber": "91330110MA27X5FG7A",
            "bankName": "招商银行股份有限公司杭州余杭支行",
            "bankAccount": "5719 0935 6510 302",
            "address": "杭州市余杭区龙潭路7号",
            "phone": "0571-57889226",
        }}

        verified = verify_crm_signing_unit_payload({
            "orderSource": "manual",
            "contractDraft": {
                "contractType": "standard",
                "crmCompanyEntityId": "21",
                "signingUnit": "宝诺智能",
                "signingUnitProfile": {"fullName": "浏览器伪造主体"},
            },
        }, "manual-entity-token")

        draft = verified["contractDraft"]
        self.assertEqual(draft["signingUnit"], "杭州宝诺智能科技有限公司")
        self.assertEqual(draft["crmCompanyEntityId"], "21")
        self.assertEqual(draft["signingUnitProfile"]["source"], "crm")
        self.assertEqual(draft["signingUnitProfile"]["taxNo"], "91330110MA27X5FG7A")
        get_entity.assert_called_once_with("21", "manual-entity-token")

    @patch("production_order_new_api.crm_client.get_crm_company_entity")
    @patch("production_order_new_api.crm_client._get")
    def test_crm_order_rejects_signing_unit_that_conflicts_with_entity(self, crm_get, get_entity):
        crm_get.return_value = {"item": {
            "id": "CRM-ENTITY-MISMATCH-OPP",
            "name": "CRM主体冲突项目",
            "customerId": "CRM-ENTITY-MISMATCH-CUSTOMER",
            "customerName": "CRM主体冲突客户",
        }}
        get_entity.return_value = {"item": {
            "id": 18,
            "category": "宝诺",
            "companyName": "杭州宝诺智能科技有限公司",
            "taxNumber": "91330110MA27X5FG7A",
            "bankName": "测试银行",
            "bankAccount": "001",
            "address": "测试地址",
            "phone": "0571-00000000",
        }}

        with self.assertRaises(CrmProjectClientError) as caught:
            verify_crm_order_payload({
                "crmOpportunityId": "CRM-ENTITY-MISMATCH-OPP",
                "products": [{"quantity": 1, "crmSolutionProductItemId": "CRM-ENTITY-MISMATCH-P01"}],
                "contractDraft": {
                    "contractType": "standard",
                    "crmCompanyEntityId": 18,
                    "signingUnit": "伪造签约单位",
                },
            }, "entity-token")
        self.assertEqual(caught.exception.code, "CRM_COMPANY_ENTITY_MISMATCH")
        self.assertEqual(crm_get.call_count, 1)

    @patch("production_order_new_api.crm_client._get")
    def test_crm_standard_contract_requires_company_entity_id(self, crm_get):
        crm_get.return_value = {"item": {
            "id": "CRM-ENTITY-REQUIRED-OPP",
            "name": "CRM主体必填项目",
            "customerId": "CRM-ENTITY-REQUIRED-CUSTOMER",
            "customerName": "CRM主体必填客户",
        }}
        with self.assertRaises(CrmProjectClientError) as caught:
            verify_crm_order_payload({
                "crmOpportunityId": "CRM-ENTITY-REQUIRED-OPP",
                "products": [{"quantity": 1, "crmSolutionProductItemId": "CRM-ENTITY-REQUIRED-P01"}],
                "contractDraft": {
                    "contractType": "standard",
                    "signingUnit": "杭州迈杰教育科技有限公司",
                },
            }, "entity-token")
        self.assertEqual(caught.exception.code, "CRM_COMPANY_ENTITY_REQUIRED")
        self.assertEqual(crm_get.call_count, 1)

    @patch("production_order_new_api.crm_client.get_crm_customer")
    @patch("production_order_new_api.crm_client._get")
    def test_crm_http_client_accepts_legacy_project_and_product_aliases(self, crm_get, get_customer):
        crm_get.side_effect = [
            {"item": {
                "id": "CRM-ALIAS-001",
                "name": "兼容项目",
                "customerId": "CRM-ALIAS-CUSTOMER",
                "customerName": "兼容客户",
            }},
            {"items": [{
                "id": "CRM-ALIAS-P01",
                "label": "兼容产品",
                "quantityUnit": "套",
                "quantity": 2,
                "unitPrice": 100,
            }]},
        ]
        get_customer.return_value = {"item": {
            "id": "CRM-ALIAS-CUSTOMER",
            "name": "兼容客户",
            "fullName": "兼容客户有限公司",
        }}
        verified = verify_crm_order_payload({
            "sourceType": "crm",
            "crmProjectSnapshot": {},
            "crmProject": {"id": "CRM-ALIAS-001", "customerId": "CRM-ALIAS-CUSTOMER"},
            "products": [{
                "productNo": "ALIAS-P01",
                "quantity": 1,
                "crmProductSnapshot": {},
                "crmProjectProduct": {"itemId": "CRM-ALIAS-P01"},
            }],
        }, "alias-token")
        self.assertEqual(verified["crmProjectSnapshot"]["opportunityId"], "CRM-ALIAS-001")
        self.assertEqual(verified["crmCustomerId"], "CRM-ALIAS-CUSTOMER")
        self.assertEqual(verified["products"][0]["crmSolutionProductSnapshot"]["itemId"], "CRM-ALIAS-P01")

    @patch("production_order_new_api.crm_client._get")
    def test_crm_project_rejects_customer_id_mismatch_before_snapshot_overwrite(self, crm_get):
        crm_get.return_value = {"item": {
            "id": "CRM-MISMATCH-OPP",
            "name": "权威CRM项目",
            "customerId": "CRM-AUTH-CUSTOMER",
            "customerName": "权威客户",
        }}
        with self.assertRaises(CrmProjectClientError) as caught:
            verify_crm_order_payload({
                "crmOpportunityId": "CRM-MISMATCH-OPP",
                "crmCustomerId": "CRM-SUBMITTED-CUSTOMER",
                "crmCustomerSnapshot": {
                    "id": "CRM-SUBMITTED-CUSTOMER",
                    "name": "提交客户",
                },
                "crmProjectSnapshot": {
                    "opportunityId": "CRM-MISMATCH-OPP",
                    "customerId": "CRM-SUBMITTED-CUSTOMER",
                    "customerName": "提交客户",
                },
                "products": [{"quantity": 1, "crmSolutionProductItemId": "CRM-P01"}],
            }, "mismatch-token")
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_MISMATCH")
        self.assertEqual(crm_get.call_count, 1)

    @patch("production_order_new_api.crm_client.get_crm_customer")
    def test_customer_aliases_ignore_empty_snapshot_and_reject_conflicts(self, get_customer):
        get_customer.return_value = {
            "item": {"id": "CRM-CUSTOMER-ALIAS", "name": "CRM权威客户"},
        }
        from .crm_client import verify_crm_customer_payload

        verified = verify_crm_customer_payload({
            "crmCustomerSnapshot": {},
            "crmCustomer": {"id": "CRM-CUSTOMER-ALIAS", "name": "旧客户名"},
        }, "customer-alias-token")
        self.assertEqual(verified["crmCustomerId"], "CRM-CUSTOMER-ALIAS")
        self.assertEqual(verified["customer"], "CRM权威客户")
        self.assertEqual(get_customer.call_args.args[0], "CRM-CUSTOMER-ALIAS")

        identity = normalize_customer_identity({
            "crmCustomerSnapshot": {},
            "crmCustomer": {"id": "CRM-CUSTOMER-ALIAS", "name": "兼容客户"},
        })
        self.assertEqual(identity[0], "CRM-CUSTOMER-ALIAS")
        self.assertEqual(identity[2], "兼容客户")

        with self.assertRaises(CrmProjectClientError) as caught:
            verify_crm_customer_payload({
                "crmCustomerSnapshot": {"id": "CRM-CUSTOMER-A"},
                "crmCustomer": {"id": "CRM-CUSTOMER-B"},
            }, "customer-alias-token")
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_MISMATCH")

    def test_customer_identity_accepts_snake_case_and_extra_snapshot_aliases(self):
        customer_id, snapshot, name = normalize_customer_identity({
            "crm_customer_id": "CRM-CUSTOMER-SNAKE",
            "extra": {
                "crm_customer_snapshot": {
                    "customer_id": "CRM-CUSTOMER-SNAKE",
                    "customer_name": "兼容客户",
                },
            },
        })
        self.assertEqual(customer_id, "CRM-CUSTOMER-SNAKE")
        self.assertEqual(snapshot["id"], "CRM-CUSTOMER-SNAKE")
        self.assertEqual(snapshot["customerId"], "CRM-CUSTOMER-SNAKE")
        self.assertEqual(name, "兼容客户")

    def test_customer_identity_rejects_conflicting_extra_alias(self):
        with self.assertRaises(DomainError) as caught:
            normalize_customer_identity({
                "crmCustomerId": "CRM-CUSTOMER-A",
                "extra": {"crm_customer_id": "CRM-CUSTOMER-B"},
            })
        self.assertEqual(caught.exception.code, "CRM_CUSTOMER_MISMATCH")
        self.assertEqual(caught.exception.status, 409)

    def test_customer_identity_uses_nested_customer_id_when_snapshot_is_empty(self):
        customer_id, snapshot, name = normalize_customer_identity({
            "crmCustomerSnapshot": {},
            "crmCustomer": {
                "customer_id": "CRM-CUSTOMER-NESTED",
                "name": "嵌套客户",
            },
        })
        self.assertEqual(customer_id, "CRM-CUSTOMER-NESTED")
        self.assertEqual(snapshot["id"], "CRM-CUSTOMER-NESTED")
        self.assertEqual(snapshot["customerId"], "CRM-CUSTOMER-NESTED")
        self.assertEqual(name, "嵌套客户")

    def complete_contract_payload(self, order, **overrides):
        product = order.products.first()
        payload = {
            "contractNo": "HT-20260801-99",
            "contractType": "standard",
            "signingUnit": "迈杰教育",
            "customerName": order.customer,
            "projectName": order.title,
            "proposedSignDate": "2026-08-01",
            "deliveryDate": "2026-08-30",
            "paymentTerms": "款到发货",
            "paymentPlan": {"mode": "standard", "advancePercent": 100},
            "deliveryInfo": {"leadTimeText": "款到后 25 天", "address": "测试学校收货人", "packageRequirement": "标准包装", "transportRequirement": "物流运输"},
            "clauses": self.standard_clauses,
            "internalData": {"grossProfit": "40%", "reviewNote": "内部核对通过", "supplierPayment": "到货付款"},
            "fees": [{"name": name, "owner": "客户承担", "amount": 0} for name in ["运输费用", "卸货费用", "搬楼费用", "安装费用", "上门调试费用"]],
            "lines": [{
                "productNo": product.product_no,
                "productCode": product.product_no,
                "productName": product.name,
                "quantity": product.quantity,
                "unit": product.unit,
                "unitPrice": product.unit_price,
                "costPrice": product.cost_price,
                "taxRate": 13,
                "standardLeadDays": 25,
            }],
        }
        payload.update(overrides)
        return payload

    def approve_contract_workflow(self, order):
        reviews = order.contract.reviews.filter(kind__in=["contract", "risk"]).exclude(stage_id="final")
        for review in reviews:
            for task in ContractApprovalTask.objects.filter(level__review=review).order_by("level__sequence"):
                decide_approval_task(task.id, "approve", "阶段审批同意", **self.actor)
        final = order.contract.reviews.get(kind="contract", stage_id="final")
        for task in ContractApprovalTask.objects.filter(level__review=final).order_by("level__sequence"):
            decide_approval_task(task.id, "approve", "最终审核同意", **self.actor)
        final.refresh_from_db()
        return final

    def approve_and_accept(self, order):
        save_contract(order.order_no, self.complete_contract_payload(order), **self.actor)
        submit_contract_review(order.order_no, **self.actor)
        review = self.approve_contract_workflow(order)
        self.assertEqual(review.status, "approved")
        contract = sign_contract(order.order_no, {"signDate": "2026-08-01", "signedFiles": ["signed.pdf"]}, **self.actor)
        self.assertEqual(contract.status, "signed")
        return accept_order(order.order_no, **self.actor)

    def test_role_visibility_matches_prototype_rules(self):
        manager = filter_orders(ProductionOrder.objects.all(), role="manager")
        sales = filter_orders(ProductionOrder.objects.all(), role="sales")
        handler = filter_orders(ProductionOrder.objects.all(), role="handler")
        finance = filter_orders(ProductionOrder.objects.all(), role="finance")
        self.assertEqual(manager.count(), 24)
        self.assertTrue(sales.exists())
        self.assertTrue(all(order.sales == "张敏" for order in sales))
        self.assertTrue(all(order.owner == "李强" for order in handler))
        self.assertTrue(all(order.stage in {"closing", "done"} or order.products.filter(current_step="delivered").exists() for order in finance))

    def test_contract_approval_is_sequential_before_signing_and_acceptance(self):
        order = self.create_external_order()
        accepted = self.approve_and_accept(order)
        self.assertEqual(accepted.stage, "running")
        self.assertEqual(accepted.current_step, "purchase")
        self.assertEqual(accepted.products.get().current_step, "purchase")

    def test_later_contract_level_cannot_approve_early(self):
        order = self.create_external_order("002")
        save_contract(order.order_no, self.complete_contract_payload(order), **self.actor)
        review = submit_contract_review(order.order_no, **self.actor)
        later_task = ContractApprovalTask.objects.filter(level__review=review).order_by("-level__sequence").first()
        with self.assertRaisesRegex(DomainError, "上一级审批"):
            decide_approval_task(later_task.id, "approve", **self.actor)

    def test_product_cannot_skip_node_and_quality_can_return_to_rework(self):
        order = self.create_external_order("003")
        self.approve_and_accept(order)
        product = OrderProduct.objects.get(pk="TEST-P-003")
        with self.assertRaisesRegex(DomainError, "当前节点"):
            transition_product(order.order_no, product.product_no, {"action": "complete", "stepId": "quality"}, **self.actor)
        with self.assertRaisesRegex(DomainError, "分批业务操作"):
            transition_product(order.order_no, product.product_no, {"action": "complete", "stepId": "purchase"}, **self.actor)
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": 2,
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "assembly_delivery", "stepId": "assembly", "quantity": 2,
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inspection",
            "stepId": "quality",
            "quantity": 2,
            "conclusion": "检验不合格，返工处理",
            "attachments": ["inspection-failed.jpg"],
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "assembly")
        self.assertTrue(StageExecutionBatch.objects.filter(
            product=product,
            step_id="assembly",
            action="assembly_delivery",
            status="returned",
        ).exists())

        transition_product(order.order_no, product.product_no, {
            "action": "assembly_delivery", "stepId": "assembly", "quantity": 2,
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inspection",
            "stepId": "quality",
            "quantity": 2,
            "conclusion": "检验合格",
            "attachments": ["inspection-passed.jpg"],
        }, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "warehouse")

    def prepare_for_shipping(self, suffix="004", quantity=2):
        order = self.create_external_order(suffix, quantity)
        self.approve_and_accept(order)
        product = order.products.get()
        set_product_split_mode(order.order_no, product.product_no, "no_split", **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": quantity,
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "assembly_delivery", "stepId": "assembly", "quantity": quantity,
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "inspection",
            "stepId": "quality",
            "quantity": quantity,
            "conclusion": "检验合格",
            "attachments": ["inspection.jpg"],
        }, **self.actor)
        transition_product(order.order_no, product.product_no, {
            "action": "warehouse_entry",
            "stepId": "warehouse",
            "quantity": quantity,
            "warehouse": "成品库 A-01",
            "receiptNo": f"RK-{suffix}",
            "attachments": ["warehouse-receipt.pdf"],
        }, **self.actor)
        product.refresh_from_db()
        return order, product

    def test_partial_shipments_reconcile_to_delivery(self):
        order, product = self.prepare_for_shipping()
        first = create_shipment({
            "orderNo": order.order_no,
            "customer": order.customer,
            "shippingAddress": "测试学校仓库",
            "items": [{"productNo": product.product_no, "quantity": 1}],
        }, **self.actor)
        confirm_arrival(first.shipment_no, {"items": [{"id": first.items.get().id, "deliveredQuantity": 1}], "receiptFiles": ["receipt-1.jpg"]}, **self.actor)
        product.refresh_from_db()
        self.assertEqual(product.current_step, "shipped")
        second = create_shipment({
            "orderNo": order.order_no,
            "customer": order.customer,
            "shippingAddress": "测试学校仓库",
            "items": [{"productNo": product.product_no, "quantity": 1}],
        }, **self.actor)
        confirm_arrival(second.shipment_no, {"items": [{"id": second.items.get().id, "deliveredQuantity": 1}], "receiptFiles": ["receipt-2.jpg"]}, **self.actor)
        product.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(product.current_step, "delivered")
        self.assertEqual(order.stage, "closing")

    def test_shipment_rejects_quantity_above_remaining(self):
        order, product = self.prepare_for_shipping("005", 2)
        with self.assertRaisesRegex(DomainError, "超过未发数量"):
            create_shipment({
                "orderNo": order.order_no,
                "customer": order.customer,
                "shippingAddress": "测试学校仓库",
                "items": [{"productNo": product.product_no, "quantity": 3}],
            }, **self.actor)
        self.assertFalse(Shipment.objects.filter(order=order).exists())

    def test_receipt_claim_requires_same_customer_and_available_amount(self):
        receipt = create_receipt({"customer": "测试学校", "amount": 2000}, **self.actor)
        target = ProductionOrder.objects.get(order_no="MJ-2026-0601")
        with self.assertRaisesRegex(DomainError, "不一致"):
            allocate_receipt(receipt.receipt_no, [{"orderNo": target.order_no, "amount": 100}], **self.actor)
        order = self.create_external_order("006")
        with self.assertRaisesRegex(DomainError, "超过"):
            allocate_receipt(receipt.receipt_no, [{"orderNo": order.order_no, "amount": 2001}], **self.actor)
        allocate_receipt(receipt.receipt_no, [{"orderNo": order.order_no, "amount": 2000}], **self.actor)
        receipt.refresh_from_db()
        self.assertEqual(receipt.status, "claimed")

    def test_expense_can_be_split_across_multiple_orders(self):
        second_order = self.create_external_order("EXPENSE-SPLIT")
        expense = create_expense({"category": "运输费用", "amount": 300, "customer": "绍兴未来学校"}, **self.actor)
        allocate_expense(expense.expense_no, [
            {"orderNo": "MJ-2026-0618", "amount": 100},
            {"orderNo": second_order.order_no, "amount": 200},
        ], **self.actor)
        expense.refresh_from_db()
        self.assertEqual(expense.status, "allocated")
        self.assertEqual(expense.allocations.count(), 2)

    def test_finance_task_rejects_mixed_customers(self):
        with self.assertRaisesRegex(DomainError, "同一客户"):
            create_finance_task("invoice", {
                "items": [
                    {"orderNo": "MJ-2026-0618", "productNo": "P-0618-01", "amount": 100},
                    {"orderNo": "MJ-2026-0620", "productNo": "P-0620-01", "amount": 100},
                ],
            }, **self.actor)

    def test_finance_order_task_requires_product_scope(self):
        with self.assertRaisesRegex(DomainError, "具体产品"):
            create_finance_task("invoice", {
                "items": [{"orderNo": "MJ-2026-0618", "amount": 100}],
            }, **self.actor)

    @patch("production_order_new_api.services.tasks.get_auth_organization_snapshot", return_value=([], ACTIVE_EMPLOYEES, 1))
    def test_urge_and_workshop_tasks_preserve_operational_state(self, _directory):
        urge = create_urge({
            "orderNo": "MJ-2026-0612",
            "stepId": "assembly",
            "recipientId": "workshop-owner",
            "content": "请确认装配计划",
            "dueDate": "2026-06-28",
        }, **self.actor)
        complete_urge(
            urge.ticket_no,
            "排产已确认",
            actor_id="workshop-owner",
            actor_name="周工",
        )
        urge.refresh_from_db()
        self.assertEqual(urge.status, "done")
        with self.assertRaisesRegex(DomainError, "不能超过订单交付日期"):
            create_urge({
                "orderNo": "MJ-2026-0612",
                "recipientId": "workshop-owner",
                "content": "超期催办应被拒绝",
                "dueDate": "2026-06-30",
            }, **self.actor)

        workshop_order = create_order({
            "orderNo": "TEST-WORKSHOP-FLOW",
            "title": "车间状态测试订单",
            "customer": "内部需求",
            "orderType": "internal",
            "internalAttribute": "内部研发",
            "products": [{"productNo": "TEST-WORKSHOP-P", "name": "车间测试产品", "quantity": 2, "unit": "套"}],
        }, **self.actor)
        accept_order(workshop_order.order_no, **self.actor)
        workshop_product = workshop_order.products.get()
        set_product_split_mode(workshop_order.order_no, workshop_product.product_no, "no_split", **self.actor)
        transition_product(workshop_order.order_no, workshop_product.product_no, {
            "action": "inventory_call", "stepId": "purchase", "quantity": 2,
        }, **self.actor)
        workshop = create_workshop_task({
            "orderNo": workshop_order.order_no,
            "productNo": workshop_product.product_no,
            "workshop": "assembly",
            "processName": "整机装配",
            "quantity": 2,
        }, **self.actor)
        resource = create_workshop_resource({
            "resourceNo": "TEST-WS-RESOURCE",
            "workshop": "assembly",
            "resourceType": "group",
            "name": "装配1组",
            "capacity": 1,
        }, **self.actor)
        reserve_workshop_resource(workshop.task_no, {
            "resourceNo": resource.resource_no,
            "plannedStart": "2026-08-20T08:00:00+00:00",
            "plannedEnd": "2026-08-20T12:00:00+00:00",
            "quantity": 1,
        }, **self.actor)
        advance_workshop_task(workshop.task_no, "start", {}, **self.actor)
        advance_workshop_task(workshop.task_no, "complete", {"completedQuantity": 2}, **self.actor)
        advance_workshop_task(workshop.task_no, "inspect", {"conclusion": "检验合格", "attachments": ["workshop-inspection.pdf"]}, **self.actor)
        advance_workshop_task(workshop.task_no, "handoff", {}, **self.actor)
        workshop.refresh_from_db()
        self.assertEqual(workshop.status, "handoff")

    @patch("production_order_new_api.services.tasks.get_auth_organization_snapshot", return_value=([], ACTIVE_EMPLOYEES, 1))
    def test_recycle_bin_preserves_relations_and_blocks_business_actions(self, _directory):
        order = self.create_external_order("RECYCLE")
        save_contract(order.order_no, {
            "signingUnit": "迈杰教育",
            "customerName": order.customer,
            "deliveryDate": "2026-08-30",
            "paymentTerms": "款到发货",
            "lines": [{
                "productNo": order.products.get().product_no,
                "productName": "测试实验套装",
                "quantity": 2,
                "unit": "套",
                "unitPrice": 1000,
            }],
        }, **self.actor)
        urge = create_urge({
            "orderNo": order.order_no,
            "recipientId": "workshop-owner",
            "content": "请确认生产计划",
        }, **self.actor)
        workshop = create_workshop_task({
            "orderNo": order.order_no,
            "productNo": order.products.get().product_no,
            "workshop": "assembly",
            "quantity": 2,
        }, **self.actor)
        relation_counts = (
            order.products.count(),
            int(hasattr(order, "contract")),
            UrgeTask.objects.filter(order=order).count(),
            WorkshopTask.objects.filter(order=order).count(),
        )

        delete_order(order.order_no, **self.actor)
        order.refresh_from_db()
        self.assertIsNotNone(order.deleted_at)
        self.assertEqual(order.deleted_by, self.actor["actor_name"])
        self.assertFalse(filter_orders(ProductionOrder.objects.all()).filter(pk=order.pk).exists())
        self.assertTrue(filter_orders(ProductionOrder.objects.all(), only_deleted=True).filter(pk=order.pk).exists())
        with self.assertRaisesRegex(DomainError, "回收站"):
            advance_workshop_task(workshop.task_no, "start", {}, **self.actor)

        restore_order(order.order_no, **self.actor)
        order.refresh_from_db()
        self.assertIsNone(order.deleted_at)
        self.assertEqual(order.deleted_by, "")
        self.assertTrue(filter_orders(ProductionOrder.objects.all()).filter(pk=order.pk).exists())
        self.assertEqual(relation_counts, (
            order.products.count(),
            int(hasattr(order, "contract")),
            UrgeTask.objects.filter(order=order).count(),
            WorkshopTask.objects.filter(order=order).count(),
        ))
        self.assertEqual(
            list(WorkflowRecord.objects.filter(order=order, action__in=["delete", "restore"]).values_list("action", flat=True)),
            ["restore", "delete"],
        )

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_recycle_bin_http_flow(self, introspect):
        introspect.return_value = {
            "userId": "recycle-user",
            "name": "回收站测试员",
            "actorUserId": "recycle-user",
            "actorName": "回收站测试员",
            "canUseSystemAdmin": False,
            "claims": {"sub": "recycle-user", "businessRoles": ["manager"]},
        }
        order = self.create_external_order("RECYCLE-HTTP")
        headers = {"HTTP_AUTHORIZATION": "Bearer recycle-test-token"}
        path = f"/api/production-order-new/orders/{order.order_no}"

        deleted = self.client.delete(path, **headers)
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.json()["item"]["deleted"])
        normal_list = self.client.get(f"/api/production-order-new/orders?q={order.order_no}", **headers)
        self.assertEqual(normal_list.json()["total"], 0)
        recycle_list = self.client.get(
            f"/api/production-order-new/orders?onlyDeleted=1&q={order.order_no}",
            **headers,
        )
        self.assertEqual(recycle_list.json()["total"], 1)
        self.assertEqual(self.client.get(path, **headers).status_code, 404)
        deleted_detail = self.client.get(f"{path}?includeDeleted=1", **headers)
        self.assertEqual(deleted_detail.status_code, 200)
        self.assertTrue(deleted_detail.json()["item"]["deleted"])

        restored = self.client.post(
            path,
            data={"restore": True},
            content_type="application/json",
            **headers,
        )
        self.assertEqual(restored.status_code, 200)
        self.assertTrue(restored.json()["restored"])
        self.assertFalse(restored.json()["item"]["deleted"])
        self.assertEqual(self.client.get(path, **headers).status_code, 200)

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_domain_http_api_returns_structured_records(self, introspect):
        introspect.return_value = {
            "userId": "domain-user",
            "name": "接口测试员",
            "actorUserId": "domain-user",
            "actorName": "接口测试员",
            "canUseSystemAdmin": False,
            "claims": {"sub": "domain-user", "businessRoles": ["manager"]},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer domain-test-token"}
        response = self.client.get("/api/production-order-new/orders/MJ-2026-0612", **headers)
        self.assertEqual(response.status_code, 200)
        payload = response.json()["item"]
        self.assertEqual(payload["orderNo"], "MJ-2026-0612")
        self.assertEqual(len(payload["products"]), 10)
        self.assertIn("contract", payload)

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_all_read_endpoints_are_connected(self, introspect):
        introspect.return_value = {
            "userId": "matrix-user",
            "name": "接口巡检员",
            "actorUserId": "matrix-user",
            "actorName": "接口巡检员",
            "canUseSystemAdmin": True,
            "claims": {"sub": "matrix-user"},
        }
        headers = {"HTTP_AUTHORIZATION": "Bearer endpoint-matrix-token"}
        paths = [
            "/api/production-order-new/dashboard?role=manager",
            "/api/production-order-new/orders?role=manager&pageSize=100",
            "/api/production-order-new/orders/MJ-2026-0612",
            "/api/production-order-new/orders/MJ-2026-0612/contract",
            "/api/production-order-new/shipments",
            "/api/production-order-new/finance/invoice/tasks",
            "/api/production-order-new/finance/payment/tasks",
            "/api/production-order-new/payment-receipts",
            "/api/production-order-new/expenses",
            "/api/production-order-new/bonuses",
            "/api/production-order-new/urge-tasks",
            "/api/production-order-new/workshop-tasks",
            "/api/production-order-new/customer-relations",
            "/api/production-order-new/business-settings",
        ]
        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path, **headers)
                self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
                self.assertTrue(response.json()["ok"])

        production_detail = self.client.get(
            "/api/production-order-new/orders/MJ-2026-0612?role=production",
            **headers,
        )
        self.assertEqual(production_detail.status_code, 200)
        self.assertIsNone(production_detail.json()["item"]["totalAmount"])
        self.assertIsNone(production_detail.json()["item"]["contract"])

        hidden_sales_order = self.client.get(
            "/api/production-order-new/orders/MJ-2026-P001?role=sales",
            **headers,
        )
        self.assertEqual(hidden_sales_order.status_code, 404)

        workspace = self.client.get("/api/production-order-new/workspace", **headers)
        self.assertEqual(workspace.status_code, 200)
        self.assertEqual(workspace.json()["schemaVersion"], 1)

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_shipment_crm_context_includes_legacy_order_bound_identity(self, introspect):
        """CRM context must include shipments whose legacy row lacks its own id."""
        introspect.return_value = {
            "userId": "shipment-context-manager",
            "name": "发货上下文管理员",
            "actorUserId": "shipment-context-manager",
            "actorName": "发货上下文管理员",
            "claims": {"sub": "shipment-context-manager", "businessRoles": ["manager"]},
        }
        order = self.create_external_order("SHIPMENT-CRM-CONTEXT", quantity=2)
        order.crm_customer_id = "CRM-LEGACY-SHIPMENT"
        order.crm_customer_snapshot = {
            "id": "CRM-LEGACY-SHIPMENT",
            "customerId": "CRM-LEGACY-SHIPMENT",
            "name": order.customer,
        }
        order.save(update_fields=["crm_customer_id", "crm_customer_snapshot", "updated_at"])
        shipment = Shipment.objects.create(
            shipment_no="SHIP-LEGACY-CRM-CONTEXT",
            kind="order",
            order=order,
            customer=order.customer,
            shipping_address="历史发货地址",
            status="in_transit",
        )
        ShipmentItem.objects.create(
            shipment=shipment,
            product=order.products.get(),
            product_name="测试实验套装",
            quantity=1,
            unit="套",
        )

        response = self.client.get(
            "/api/production-order-new/shipments?role=manager&crmCustomerId=CRM-LEGACY-SHIPMENT",
            HTTP_AUTHORIZATION="Bearer shipment-context-token",
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        payload = response.json()
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["items"][0]["shipmentNo"], shipment.shipment_no)
        self.assertEqual(payload["items"][0]["crmCustomerId"], "CRM-LEGACY-SHIPMENT")
        self.assertEqual(payload["statistics"]["batchCount"], 1)

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_multi_role_identity_keeps_financial_fields_without_legacy_role_query(self, introspect):
        """Financial visibility must use the verified role union.

        A user can be both a production operator and a finance operator.  The
        browser does not send the old presentation ``role`` query parameter,
        so selecting the first display role must not hide fields that the
        second verified role is allowed to see.
        """
        introspect.return_value = {
            "userId": "multi-role-finance-user",
            "name": "生产财务复合角色",
            "actorUserId": "multi-role-finance-user",
            "actorName": "生产财务复合角色",
            "canUseSystemAdmin": False,
            "claims": {
                "sub": "multi-role-finance-user",
                "businessRoles": ["production", "finance"],
            },
        }
        response = self.client.get(
            "/api/production-order-new/orders/MJ-2026-0612",
            HTTP_AUTHORIZATION="Bearer multi-role-finance-token",
        )
        self.assertEqual(response.status_code, 200, response.content.decode("utf-8"))
        item = response.json()["item"]
        self.assertIsNotNone(item["totalAmount"])
        self.assertIsNotNone(item["contract"])
        self.assertTrue(all(product["unitPrice"] is not None for product in item["products"]))
