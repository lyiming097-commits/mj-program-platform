from django.test import TestCase

from .serializers import serialize_contract
from .services import DomainError
from .services.contracts import save_contract
from .services.orders import create_order
from .services.settings import (
    contract_signing_unit_profile,
    ensure_default_settings,
    update_setting,
)


class SigningUnitProfileTests(TestCase):
    actor = {"actor_id": "profile-test", "actor_name": "主体资料测试员"}

    def setUp(self):
        ensure_default_settings()

    def test_default_profiles_match_contract_template_entities(self):
        profile = contract_signing_unit_profile("宝诺智能")
        self.assertEqual(profile["fullName"], "杭州宝诺智能科技有限公司")
        self.assertEqual(profile["taxNo"], "91330110MA27X5FG7A")
        self.assertEqual(profile["bank"], "招商银行股份有限公司杭州余杭支行")
        self.assertEqual(profile["account"], "5719 0935 6510 302")
        self.assertEqual(profile["deliveryLeadTime"], "货款到账后20天左右。")

    def test_profile_setting_normalizes_optional_legal_fields(self):
        saved = update_setting(
            "contract_signing_unit_profiles",
            {
                "测试主体": {
                    "fullName": "测试主体有限公司",
                    "taxNo": " TAX-001 ",
                    "bank": " 测试银行 ",
                    "account": " 001 ",
                    "bankLine": " 测试收款账户 ",
                    "deliveryLeadTime": " 货款到账后10天 ",
                },
            },
            actor="主体资料测试员",
        )
        self.assertEqual(saved.value["测试主体"]["fullName"], "测试主体有限公司")
        self.assertEqual(saved.value["测试主体"]["taxNo"], "TAX-001")
        self.assertEqual(saved.value["测试主体"]["title"], "销售合同")
        self.assertEqual(saved.value["测试主体"]["productMode"], "standard")

    def test_contract_save_snapshots_selected_profile_and_serializer_exposes_it(self):
        order = create_order(
            {
                "orderNo": "PROFILE-SNAPSHOT-001",
                "title": "签约主体快照测试",
                "customer": "内部需求",
                "orderType": "internal",
                "internalAttribute": "内部研发",
                "shipDate": "2026-12-20",
                "products": [{"name": "测试产品", "quantity": 1, "unit": "件", "unitPrice": 100}],
            },
            **self.actor,
        )
        contract = save_contract(
            order.order_no,
            {
                "contractType": "standard",
                "signingUnit": "宝诺智能",
                "customerName": "内部需求",
                "projectName": "签约主体快照测试",
            },
            **self.actor,
        )
        expected = contract_signing_unit_profile("宝诺智能")
        self.assertEqual(contract.signing_unit_profile, expected)

        update_setting(
            "contract_signing_unit_profiles",
            {"宝诺智能": {**expected, "bank": "已变更银行"}},
            actor="主体资料测试员",
        )
        contract.refresh_from_db()
        self.assertEqual(contract.signing_unit_profile["bank"], expected["bank"])
        self.assertEqual(serialize_contract(contract)["signingUnitProfile"], expected)

    def test_switching_draft_signing_unit_refreshes_snapshot(self):
        order = create_order(
            {
                "orderNo": "PROFILE-SWITCH-001",
                "title": "签约主体切换测试",
                "customer": "内部需求",
                "orderType": "internal",
                "internalAttribute": "内部研发",
                "shipDate": "2026-12-20",
                "products": [{"name": "测试产品", "quantity": 1, "unit": "件", "unitPrice": 100}],
            },
            **self.actor,
        )
        save_contract(
            order.order_no,
            {"contractType": "standard", "signingUnit": "宝诺智能", "projectName": "签约主体切换测试"},
            **self.actor,
        )
        contract = save_contract(
            order.order_no,
            {"contractType": "standard", "signingUnit": "优学时代", "projectName": "签约主体切换测试"},
            **self.actor,
        )
        self.assertEqual(contract.signing_unit, "优学时代")
        self.assertEqual(contract.signing_unit_profile["fullName"], "浙江优学时代教育装备有限公司")
        self.assertEqual(contract.signing_unit_profile["bank"], "招商银行股份有限公司杭州余杭支行")

    def test_profile_only_label_is_selectable_without_duplicate_legacy_option(self):
        update_setting(
            "contract_signing_unit_profiles",
            {
                "资料主体": {
                    "fullName": "资料主体有限公司",
                    "bank": "资料银行",
                    "account": "001",
                },
            },
            actor="主体资料测试员",
        )
        order = create_order(
            {
                "orderNo": "PROFILE-ONLY-001",
                "title": "资料主体选择测试",
                "customer": "内部需求",
                "orderType": "internal",
                "internalAttribute": "内部研发",
                "shipDate": "2026-12-20",
                "products": [{"name": "测试产品", "quantity": 1, "unit": "件", "unitPrice": 100}],
            },
            **self.actor,
        )
        contract = save_contract(
            order.order_no,
            {"contractType": "standard", "signingUnit": "资料主体", "projectName": "资料主体选择测试"},
            **self.actor,
        )
        self.assertEqual(contract.signing_unit_profile["fullName"], "资料主体有限公司")

    @staticmethod
    def crm_signing_profile():
        return {
            "source": "crm",
            "crmCompanyEntityId": "23",
            "category": "德昌",
            "fullName": "杭州德昌视讯科技有限公司",
            "title": "销售合同",
            "taxNo": "9133011068909048XK",
            "bank": "招商银行股份有限公司杭州余杭支行",
            "account": "5719 0593 9710 907",
            "bankLine": "单位名称：杭州德昌视讯科技有限公司；账号：5719 0593 9710 907；开户行：招商银行股份有限公司杭州余杭支行",
            "address": "杭州市余杭区龙潭路7号",
            "phone": "0571-57889226",
            "deliveryLeadTime": "",
            "productMode": "standard",
            "snapshotAt": "2026-08-30T00:00:00+00:00",
        }

    def test_crm_project_contract_accepts_verified_company_entity_profile(self):
        profile = self.crm_signing_profile()
        order = create_order({
            "orderNo": "CRM-SIGNING-PROFILE-001",
            "title": "CRM主体合同",
            "customer": "CRM客户",
            "orderType": "external",
            "orderSource": "crm_project",
            "crmOpportunityId": "CRM-SIGNING-OPP-001",
            "crmProjectSnapshot": {
                "source": "crm",
                "opportunityId": "CRM-SIGNING-OPP-001",
                "opportunityName": "CRM主体合同",
                "customerId": "CRM-SIGNING-CUSTOMER-001",
                "customerName": "CRM客户",
            },
            "paymentTerms": "款到发货",
            "products": [{
                "productNo": "CRM-SIGNING-P01",
                "quantity": 1,
                "crmSolutionProductItemId": "CRM-SIGNING-P01",
                "crmSolutionProductSnapshot": {
                    "source": "crm",
                    "itemId": "CRM-SIGNING-P01",
                    "opportunityId": "CRM-SIGNING-OPP-001",
                    "label": "CRM测试产品",
                    "unit": "件",
                    "unitPrice": 100,
                    "quantity": 1,
                },
            }],
            "contractDraft": {
                "contractType": "standard",
                "crmCompanyEntityId": "23",
                "signingUnit": profile["fullName"],
                "signingUnitProfile": profile,
            },
        }, **self.actor)

        contract = order.contract
        self.assertEqual(contract.signing_unit, profile["fullName"])
        self.assertEqual(contract.signing_unit_profile, profile)
        self.assertEqual(serialize_contract(contract)["signingUnitProfile"]["crmCompanyEntityId"], "23")

    def test_manual_contract_accepts_verified_crm_company_entity_profile(self):
        profile = self.crm_signing_profile()
        order = create_order({
            "orderNo": "MANUAL-SIGNING-PROFILE-001",
            "title": "手工订单主体校验",
            "customer": "CRM客户",
            "orderType": "external",
            "crmCustomerId": "CRM-MANUAL-CUSTOMER-001",
            "crmCustomerSnapshot": {
                "source": "crm",
                "id": "CRM-MANUAL-CUSTOMER-001",
                "customerId": "CRM-MANUAL-CUSTOMER-001",
                "name": "CRM客户",
            },
            "paymentTerms": "款到发货",
            "products": [{"name": "测试产品", "quantity": 1, "unit": "件", "unitPrice": 100}],
        }, **self.actor)

        contract = save_contract(order.order_no, {
            "contractType": "standard",
            "crmCompanyEntityId": "23",
            "signingUnit": profile["fullName"],
            "signingUnitProfile": profile,
        }, **self.actor)

        self.assertEqual(contract.signing_unit, profile["fullName"])
        self.assertEqual(contract.signing_unit_profile, profile)
