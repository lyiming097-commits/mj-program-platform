"""Exercise template exports through routing, auth and real Excel generation."""
import io
from copy import deepcopy
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from openpyxl import load_workbook

from .models import (
    AppUser, Opportunity, Permission, Role, Solution, SolutionItem,
    SolutionTemplate, SolutionTemplateWorkingDraft, SolutionWorkingDraft,
)
from .working_drafts import draft_revision


@override_settings(ALLOWED_HOSTS=["testserver"])
class SolutionTemplateExportTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.owner = AppUser.objects.create(auth_user_id="template-export-owner", name="模板作者")
        self.reader = AppUser.objects.create(auth_user_id="template-export-reader", name="模板读者")
        self.owner.roles.add(Role.objects.get(code="salesperson"))
        self.reader.roles.add(Role.objects.get(code="salesperson"))
        self.no_export = AppUser.objects.create(auth_user_id="template-export-denied", name="无导出权限")
        role = Role.objects.create(code="template_reader_without_export", name="仅阅读模板")
        role.permissions.add(Permission.objects.get(code="opportunity.menu"))
        self.no_export.roles.add(role)

    def request(self, path, params=None, *, user=None, method="get"):
        user = user or self.owner
        identity = {"userId": user.auth_user_id, "name": user.name, "canUseSystemAdmin": False}
        with patch("platform_auth.middleware.introspect_auth_token", return_value=identity):
            return getattr(self.client, method)(
                "/api/maijie-mall" + path, {k: v for k, v in (params or {}).items() if v is not None},
                HTTP_AUTHORIZATION="Bearer isolated-template-export",
                HTTP_ORIGIN="http://testserver",
            )

    def template(self, *, business="project", scope="personal", **kwargs):
        row = {
            "id": "pending-template-row", "quantity": 2.5, "classroom_type": "教室一",
            "a1_unit_price": 60, "actual_factory_unit_price": 100,
            "dealer_unit_price": 100, "bid_unit_price": 100,
            "snapshot_json": {
                "name": "模板独有设备", "model": "TEMPLATE-ONLY", "unit": "台",
                "archive_parameters": [{"scheme": "方案参数独有", "tender": "招标参数独有", "bid": "投标参数独有"}],
                "pricing_overrides": {"proposed_budget_unit_price": 150},
            },
        }
        payload = {
            "name": "单班教室（版本2）", "items": [row],
            "roomCounts": {"教室一": 2}, "roomNumbers": {"教室一": ["101", "102"]},
            "auxiliaryFees": {"mode": "manual", "items": []},
        }
        return SolutionTemplate.objects.create(
            name=payload["name"], scope=scope, business_type=business,
            owner=self.owner if scope == "personal" else None, created_by=self.owner,
            payload=payload, **kwargs,
        )

    def export(self, template, **params):
        return self.request(f"/exports/solution-templates/{template.pk}", {
            "sections": "products,classrooms", **params,
        })

    def workbook(self, response):
        self.assertEqual(response.status_code, 200, response.content[:400])
        self.assertIn("spreadsheetml", response["Content-Type"])
        self.assertIn("attachment;", response["Content-Disposition"])
        return load_workbook(io.BytesIO(response.content))

    def cells(self, workbook):
        return [cell for sheet in workbook for row in sheet.iter_rows(values_only=True) for cell in row]

    def test_four_template_types_export_both_field_modes_and_all_parameter_types_without_solution(self):
        self.assertFalse(Solution.objects.exists())
        for business in ("project", "product"):
            for scope in ("company", "personal"):
                template = self.template(business=business, scope=scope)
                for mode in ("minimal", "full"):
                    for parameter, text in (("scheme", "方案参数独有"), ("tender", "招标参数独有"), ("bid", "投标参数独有")):
                        with self.subTest(business=business, scope=scope, mode=mode, parameter=parameter):
                            workbook = self.workbook(self.export(template, **{
                                f"{'project' if business == 'project' else 'product'}_field_mode": mode,
                                "parameter_type": parameter,
                            }))
                            values = self.cells(workbook)
                            self.assertIn("TEMPLATE-ONLY", values)
                            self.assertTrue(any(text in str(v) for v in values))
                            if mode == "full":
                                self.assertIn("金蝶代码", values)
                            else:
                                self.assertNotIn("金蝶代码", values)
                            self.assertTrue(any(isinstance(v, str) and v.startswith("=") for v in values))
                            self.assertIn(2.5, values)
                            if business == "project":
                                self.assertIn("教室一", workbook.sheetnames)
                                self.assertIn("教室列表清单", workbook.sheetnames)
                self.assertFalse(Solution.objects.exists(), "导出不应创建临时方案或版本")

    def test_same_numbered_solution_and_its_draft_never_supply_template_export(self):
        template = self.template(business="product")
        opportunity = Opportunity.objects.create(name="同号项目", owner=self.reader, order_type="产品销售")
        solution = Solution.objects.create(id=template.pk, opportunity=opportunity, created_by=self.reader, version_no=1)
        SolutionItem.objects.create(solution=solution, quantity=1, snapshot_json={"name": "同号方案绝不能导出"})
        unrelated = SolutionWorkingDraft.objects.create(solution=solution, user=self.owner, payload={"items": []})
        draft = SolutionTemplateWorkingDraft.objects.create(template=template, user=self.owner, payload=deepcopy(template.payload))
        workbook = self.workbook(self.export(template, use_working_draft="1", _draft_revision=draft_revision(draft, template)))
        values = self.cells(workbook)
        self.assertIn("TEMPLATE-ONLY", values)
        self.assertNotIn("同号方案绝不能导出", values)
        unrelated.refresh_from_db()
        self.assertEqual(unrelated.payload, {"items": []})

    def test_current_personal_draft_is_exported_without_changing_saved_template(self):
        template = self.template()
        original = deepcopy(template.payload)
        payload = deepcopy(original)
        payload["items"][0]["quantity"] = 7.5
        payload["items"][0]["snapshot_json"]["model"] = "CURRENT-DRAFT"
        draft = SolutionTemplateWorkingDraft.objects.create(template=template, user=self.owner, payload=payload)
        before_updated = draft.updated_at
        response = self.export(template, use_working_draft="1", _draft_revision=draft_revision(draft, template))
        values = self.cells(self.workbook(response))
        self.assertIn("CURRENT-DRAFT", values)
        self.assertIn(7.5, values)
        self.assertNotIn("TEMPLATE-ONLY", values)
        template.refresh_from_db(); draft.refresh_from_db()
        self.assertEqual(template.payload, original)
        self.assertEqual(draft.payload, payload)
        self.assertEqual(draft.updated_at, before_updated)
        self.assertIn("TEMPLATE-ONLY", self.cells(self.workbook(self.export(template))))

    def test_stale_or_missing_template_revision_is_rejected_and_draft_preserved(self):
        template = self.template()
        initial = draft_revision(None, template)
        draft = SolutionTemplateWorkingDraft.objects.create(template=template, user=self.owner, payload=deepcopy(template.payload))
        for revision in (None, initial, "0"):
            with self.subTest(revision=revision):
                response = self.export(template, use_working_draft="1", _draft_revision=revision)
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.json()["code"], "WORKING_DRAFT_CONFLICT")
        draft.refresh_from_db()
        self.assertEqual(draft.payload, template.payload)

    def test_reader_can_export_company_saved_content_without_authors_draft(self):
        template = self.template(scope="company")
        payload = deepcopy(template.payload)
        payload["items"][0]["snapshot_json"]["model"] = "AUTHORS-PRIVATE-DRAFT"
        SolutionTemplateWorkingDraft.objects.create(template=template, user=self.owner, payload=payload)
        response = self.request(f"/exports/solution-templates/{template.pk}", {
            "use_working_draft": "1", "_draft_revision": draft_revision(None, template),
        }, user=self.reader)
        values = self.cells(self.workbook(response))
        self.assertIn("TEMPLATE-ONLY", values)
        self.assertNotIn("AUTHORS-PRIVATE-DRAFT", values)

    def test_personal_deleted_and_permissionless_exports_are_rejected(self):
        personal = self.template()
        company = self.template(scope="company")
        deleted = self.template(is_deleted=True)
        self.assertEqual(self.request(f"/exports/solution-templates/{personal.pk}", user=self.reader).status_code, 404)
        self.assertEqual(self.request(f"/exports/solution-templates/{deleted.pk}").status_code, 404)
        self.assertEqual(self.request(f"/exports/solution-templates/{company.pk}", user=self.no_export).status_code, 403)
        self.assertEqual(self.client.get(f"/api/maijie-mall/exports/solution-templates/{company.pk}").status_code, 401)
        self.assertEqual(self.request(f"/exports/solution-templates/{company.pk}", method="post").status_code, 405)

    def test_empty_template_and_unsaved_revision_export_without_business_writes(self):
        template = self.template()
        template.payload = {"items": [], "roomCounts": {"空教室": 1}}
        template.save()
        workbook = self.workbook(self.export(template, use_working_draft="1", _draft_revision=draft_revision(None, template)))
        self.assertIn("空教室", workbook.sheetnames)
        self.assertFalse(Solution.objects.exists())
        self.assertFalse(SolutionTemplateWorkingDraft.objects.exists())
