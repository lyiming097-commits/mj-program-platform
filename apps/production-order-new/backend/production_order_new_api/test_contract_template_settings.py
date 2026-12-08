from copy import deepcopy

from django.test import TestCase

from .models import BusinessSetting
from .services import DomainError
from .services.settings import (
    CONTRACT_TEMPLATE_SECTION_KEYS,
    DEFAULT_BY_KEY,
    DEFAULT_CONTRACT_SECTION_TEMPLATES,
    contract_template_snapshot,
    normalize_contract_template_snapshot,
    ensure_default_settings,
    update_setting,
)


class ContractTemplateSettingTests(TestCase):
    def setUp(self):
        ensure_default_settings()

    @staticmethod
    def payload():
        return deepcopy(DEFAULT_BY_KEY["contract_template"])

    def test_default_setting_contains_all_pdf_section_templates(self):
        value = BusinessSetting.objects.get(key="contract_template").value

        self.assertEqual(tuple(value["sectionTemplates"]), CONTRACT_TEMPLATE_SECTION_KEYS)
        self.assertEqual(
            value["sectionTemplates"]["section4"],
            DEFAULT_CONTRACT_SECTION_TEMPLATES["section4"],
        )

    def test_existing_legacy_setting_is_backfilled_without_overwriting_custom_fields(self):
        setting = BusinessSetting.objects.get(key="contract_template")
        legacy = deepcopy(setting.value)
        legacy.pop("sectionTemplates")
        legacy["templateName"] = "历史自定义模板"
        legacy["clauses"]["quality"] = "历史质量条款"
        setting.value = legacy
        setting.save(update_fields=["value", "updated_at"])

        ensure_default_settings()
        setting.refresh_from_db()

        self.assertEqual(setting.value["templateName"], "历史自定义模板")
        self.assertEqual(setting.value["clauses"]["quality"], "历史质量条款")
        self.assertEqual(
            tuple(setting.value["sectionTemplates"]),
            CONTRACT_TEMPLATE_SECTION_KEYS,
        )

    def test_existing_sections_alias_is_migrated_without_losing_custom_text(self):
        setting = BusinessSetting.objects.get(key="contract_template")
        legacy = deepcopy(setting.value)
        legacy.pop("sectionTemplates")
        legacy["sections"] = {"section6": "历史版本自定义争议条款"}
        setting.value = legacy
        setting.save(update_fields=["value", "updated_at"])

        ensure_default_settings()
        setting.refresh_from_db()

        self.assertEqual(
            setting.value["sectionTemplates"]["section6"],
            "历史版本自定义争议条款",
        )
        self.assertEqual(tuple(setting.value["sectionTemplates"]), CONTRACT_TEMPLATE_SECTION_KEYS)
        self.assertEqual(
            setting.value["sectionTemplates"]["section5"],
            DEFAULT_CONTRACT_SECTION_TEMPLATES["section5"],
        )

    def test_partial_legacy_update_keeps_current_unsubmitted_sections(self):
        configured = self.payload()
        configured["sectionTemplates"]["section5"] = "当前已保存的违约条款"
        update_setting("contract_template", configured, actor="合同模板管理员")

        legacy_payload = self.payload()
        legacy_payload.pop("sectionTemplates")
        legacy_payload["sections"] = {"section6": "旧页面修改的争议条款"}
        saved = update_setting("contract_template", legacy_payload, actor="旧版页面")

        self.assertEqual(saved.value["sectionTemplates"]["section6"], "旧页面修改的争议条款")
        self.assertEqual(saved.value["sectionTemplates"]["section5"], "当前已保存的违约条款")

    def test_update_normalizes_templates_and_effective_snapshot(self):
        payload = self.payload()
        payload["version"] = " MJ-STD-2026.2 "
        payload["sectionTemplates"]["section6"] = " 争议提交〔sellerName〕所在地法院。 "

        saved = update_setting("contract_template", payload, actor="合同模板管理员")
        snapshot = contract_template_snapshot()

        self.assertEqual(saved.value["version"], "MJ-STD-2026.2")
        self.assertEqual(
            saved.value["sectionTemplates"]["section6"],
            "争议提交〔sellerName〕所在地法院。",
        )
        self.assertEqual(snapshot["version"], "MJ-STD-2026.2")
        self.assertEqual(snapshot["templateName"], payload["templateName"])
        self.assertEqual(
            snapshot["sectionTemplates"]["section6"],
            "争议提交〔sellerName〕所在地法院。",
        )

    def test_legacy_update_without_section_templates_preserves_current_templates(self):
        configured = self.payload()
        configured["sectionTemplates"]["section6"] = "管理员已配置的争议条款"
        update_setting("contract_template", configured, actor="合同模板管理员")

        legacy_payload = self.payload()
        legacy_payload.pop("sectionTemplates")
        legacy_payload["templateName"] = "旧版页面提交的名称"
        saved = update_setting("contract_template", legacy_payload, actor="旧版页面")

        self.assertEqual(saved.value["templateName"], "旧版页面提交的名称")
        self.assertEqual(
            saved.value["sectionTemplates"]["section6"],
            "管理员已配置的争议条款",
        )

    def test_update_rejects_missing_unknown_blank_and_invalid_token_sections(self):
        cases = []

        missing = self.payload()
        missing["sectionTemplates"].pop("section6")
        cases.append((missing, "CONTRACT_TEMPLATE_SECTION_REQUIRED"))

        unknown = self.payload()
        unknown["sectionTemplates"]["section8"] = "不存在的区块"
        cases.append((unknown, "INVALID_CONTRACT_TEMPLATE_SECTION"))

        blank = self.payload()
        blank["sectionTemplates"]["section6"] = ""
        cases.append((blank, "INVALID_SETTING_VALUE"))

        invalid_token = self.payload()
        invalid_token["sectionTemplates"]["section6"] = "未知字段：〔unknownField〕"
        cases.append((invalid_token, "INVALID_CONTRACT_TEMPLATE_TOKEN"))

        oversized = self.payload()
        oversized["sectionTemplates"]["section6"] = "字" * 30001
        cases.append((oversized, "INVALID_SETTING_VALUE"))

        for payload, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                with self.assertRaises(DomainError) as caught:
                    update_setting("contract_template", payload, actor="合同模板管理员")
                self.assertEqual(caught.exception.code, expected_code)

    def test_partial_historical_snapshot_uses_stable_defaults_for_missing_sections(self):
        configured = self.payload()
        configured["sectionTemplates"]["section5"] = "后来修改的全局违约条款"
        update_setting("contract_template", configured, actor="合同模板管理员")

        snapshot = normalize_contract_template_snapshot({
            "version": "HISTORY-1",
            "templateName": "历史模板",
            "sectionTemplates": {"section6": "历史争议条款"},
        })

        self.assertEqual(tuple(snapshot["sectionTemplates"]), CONTRACT_TEMPLATE_SECTION_KEYS)
        self.assertEqual(snapshot["sectionTemplates"]["section6"], "历史争议条款")
        self.assertEqual(
            snapshot["sectionTemplates"]["section5"],
            DEFAULT_CONTRACT_SECTION_TEMPLATES["section5"],
        )
        self.assertNotEqual(
            snapshot["sectionTemplates"]["section5"],
            configured["sectionTemplates"]["section5"],
        )
