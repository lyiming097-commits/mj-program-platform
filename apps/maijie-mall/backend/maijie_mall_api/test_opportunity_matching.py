from types import SimpleNamespace

from django.test import SimpleTestCase

from .opportunity_matching import match_crm_opportunity


def opportunity(pk, name, contract_no, source_id=None):
    return SimpleNamespace(
        pk=pk,
        name=name,
        source_opportunity_id=source_id or f"crm-{pk}",
        crm_raw_snapshot={"contractNo": contract_no},
        is_deleted=False,
    )


class CrmOpportunityMatchingTests(SimpleTestCase):
    def test_name_and_contract_must_point_to_the_same_project(self):
        target = opportunity(1, "项目 A", "DOC-001")
        result = match_crm_opportunity(
            [target], project_name="项目 A", document_number="DOC-001",
        )

        self.assertEqual(result.status, "name_and_contract")
        self.assertIs(result.opportunity, target)

    def test_name_normalizes_unicode_and_whitespace(self):
        target = opportunity(1, "项目 A", "")
        result = match_crm_opportunity(
            [target], project_name="  项目\u00a0Ａ  ", document_number="UNKNOWN",
        )

        self.assertEqual(result.status, "name_only")
        self.assertIs(result.opportunity, target)

    def test_contract_can_match_when_name_does_not(self):
        target = opportunity(1, "CRM 项目", "DOC-001")
        result = match_crm_opportunity(
            [target], project_name="Excel 项目", document_number="DOC-001",
        )

        self.assertEqual(result.status, "contract_only")
        self.assertIs(result.opportunity, target)

    def test_name_contract_conflict_is_not_guessed(self):
        name_target = opportunity(1, "项目 A", "DOC-OTHER")
        contract_target = opportunity(2, "项目 B", "DOC-001")
        result = match_crm_opportunity(
            [name_target, contract_target],
            project_name="项目 A",
            document_number="DOC-001",
        )

        self.assertEqual(result.status, "conflict")
        self.assertIsNone(result.opportunity)

    def test_multiple_candidates_are_not_guessed(self):
        result = match_crm_opportunity(
            [opportunity(1, "同名项目", ""), opportunity(2, "同名项目", "")],
            project_name="同名项目",
            document_number="UNKNOWN",
        )

        self.assertEqual(result.status, "ambiguous")
        self.assertIsNone(result.opportunity)

    def test_current_prefixed_crm_id_is_a_valid_match(self):
        target = opportunity(
            1,
            "有效项目",
            "DOC-001",
            source_id="opp-import-final-current",
        )
        result = match_crm_opportunity(
            [target], project_name="有效项目", document_number="DOC-001",
        )

        self.assertIs(result.opportunity, target)
