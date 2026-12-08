from unittest.mock import patch

from ..audit.models import BusinessAction
from ..catalogs.models import Ledger
from .base import ProcurementTests


class LedgerManagementTests(ProcurementTests):
    def subject(self, subject_id):
        return {"id": subject_id, "name": f"主体-{subject_id}", "companyCode": f"COMP-{subject_id}"}

    def test_app_admin_can_list_create_update_and_disable_ledger(self):
        with patch("procurement_management_api.catalogs.views.company_subject", side_effect=self.subject):
            rows = self.api("get", "catalogs/ledgers/manage", user="admin", system_admin=True)
            self.assertEqual(rows["total"], 2)
            created = self.api(
                "post",
                "catalogs/ledgers/manage",
                {"code": "NEW", "subjectId": "99", "enabled": True},
                user="admin",
                system_admin=True,
                status=201,
            )["item"]
            self.assertEqual(created["name"], "主体-99")
            self.assertEqual(created["subjectName"], "主体-99")
            updated = self.api(
                "patch",
                f"catalogs/ledgers/manage/{created['id']}",
                {"expectedVersion": created["version"], "enabled": False},
                user="admin",
                system_admin=True,
            )["item"]
            self.assertFalse(updated["enabled"])
            self.assertEqual(Ledger.objects.get(pk=created["id"]).name, "主体-99")
            self.assertTrue(BusinessAction.objects.filter(object_id=created["id"], action="ledger.created").exists())

    def test_non_admin_cannot_write_ledger_master_data(self):
        response = self.api(
            "post",
            "catalogs/ledgers/manage",
            {"code": "NO", "subjectId": "99"},
            user="buyer",
            status=403,
        )
        self.assertEqual(response["code"], "APP_ADMIN_REQUIRED")

    def test_duplicate_subject_and_stale_version_are_rejected(self):
        with patch("procurement_management_api.catalogs.views.company_subject", side_effect=self.subject):
            response = self.api(
                "post",
                "catalogs/ledgers/manage",
                {"code": "DUP", "subjectId": self.ledger.subject_id},
                user="admin",
                system_admin=True,
                status=409,
            )
            self.assertEqual(response["code"], "LEDGER_SUBJECT_EXISTS")
            response = self.api(
                "patch",
                f"catalogs/ledgers/manage/{self.ledger.pk}",
                {"expectedVersion": 999, "enabled": False},
                user="admin",
                system_admin=True,
                status=409,
            )
            self.assertEqual(response["code"], "VERSION_CONFLICT")

    def test_company_subject_search_returns_authoritative_pinyin_fields(self):
        with patch("procurement_management_api.catalogs.views.company_subjects", return_value=[{
            "id": "subject-1", "companyName": "江颂扬", "pinyin": "jiang song yang", "pinyinInitials": "jsy",
        }]):
            result = self.api("get", "catalogs/company-subjects?q=jsy", user="admin", system_admin=True)
        self.assertEqual(result["items"], [{
            "value": "subject-1", "label": "江颂扬", "description": "subject-1",
            "pinyin": "jiang song yang", "pinyinInitials": "jsy",
        }])
