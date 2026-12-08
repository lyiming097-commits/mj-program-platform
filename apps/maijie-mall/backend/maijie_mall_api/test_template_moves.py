import importlib
import json
from copy import deepcopy

from django.apps import apps
from django.db import connection
from django.test import RequestFactory, TestCase
from django.urls import resolve

from .api_utils import current_user
from .models import AuditLog, Role, SolutionTemplate, SolutionTemplateCategory, SolutionTemplateWorkingDraft
from .views_templates import solution_template_move, solution_templates


class TemplateMoveTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = current_user(self.request())
        self.first = SolutionTemplateCategory.objects.create(name="教室", scope="personal", owner=self.owner)
        self.second = SolutionTemplateCategory.objects.create(name="空分类", scope="personal", owner=self.owner)
        self.rows = [self.template(f"模板{index}", sort_order=index) for index in range(1, 5)]

    def request(self, payload=None, *, user_id="move-owner", admin=False, method="post"):
        request = (self.factory.get("/solution-templates/1/move", payload or {}) if method == "get" else
            getattr(self.factory, method)("/solution-templates/1/move", json.dumps(payload or {}), content_type="application/json"))
        request.auth_user_id = user_id
        request.auth_user_name = user_id
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    def template(self, name, *, category=None, sort_order=0):
        category = category or self.first
        return SolutionTemplate.objects.create(name=name, scope=category.scope, owner=category.owner,
            category=category, sort_order=sort_order, business_type="project",
            payload={"name": name, "items": [{"quantity": 2}], "auxiliaryFees": {"total": 123}},
            usage_scenarios="测试场景", main_equipment="测试设备")

    def move(self, row, target, *, anchor=None, placement="end", **kwargs):
        payload = {"source_category_id": row.category_id, "category_id": target.pk, "placement": placement}
        if anchor:
            payload["anchor_template_id"] = anchor.pk
        return solution_template_move(self.request(payload, **kwargs), template_id=row.pk)

    def ids(self, category):
        return list(SolutionTemplate.objects.filter(category=category, is_deleted=False).values_list("pk", flat=True))

    def test_reorder_persists_both_directions_and_preserves_unfiltered_rows(self):
        a, b, c, d = self.rows
        response = self.move(d, self.first, anchor=b, placement="before")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.ids(self.first), [a.pk, d.pk, b.pk, c.pk])
        self.assertEqual(json.loads(response.content)["data"]["ordered_ids"], self.ids(self.first))
        self.assertEqual(self.move(a, self.first, anchor=c, placement="after").status_code, 200)
        self.assertEqual(self.ids(self.first), [d.pk, b.pk, c.pk, a.pk])
        listed = solution_templates(self.request(method="get"))
        self.assertEqual([item["id"] for item in json.loads(listed.content)["data"]], self.ids(self.first))
        self.assertEqual(resolve(f"/api/maijie-mall/solution-templates/{a.pk}/move").func, solution_template_move)

    def test_cross_category_and_empty_category_keep_payload_draft_and_timestamps(self):
        row = self.rows[0]
        before = deepcopy(row.payload)
        updated_at = row.updated_at
        draft = SolutionTemplateWorkingDraft.objects.create(template=row, user=self.owner, payload={"name": "未保存草稿"})
        response = self.move(row, self.second)
        self.assertEqual(response.status_code, 200, response.content)
        row.refresh_from_db()
        self.assertEqual(self.ids(self.second), [row.pk])
        self.assertEqual(self.ids(self.first), [item.pk for item in self.rows[1:]])
        self.assertEqual(row.payload, before)
        self.assertEqual(row.updated_at, updated_at)
        self.assertEqual(row.usage_scenarios, "测试场景")
        draft.refresh_from_db()
        self.assertEqual(draft.payload, {"name": "未保存草稿"})
        self.assertTrue(AuditLog.objects.filter(object_type="solution_template", object_id=str(row.pk), action="move").exists())
        next_row = self.rows[1]
        response = self.move(next_row, self.second, anchor=row, placement="before")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.ids(self.second), [next_row.pk, row.pk])

    def test_company_permissions_and_personal_isolation(self):
        shared = SolutionTemplateCategory.objects.create(name="公司", scope="company")
        company_row = self.template("公司模板", category=shared)
        for role_code in ("salesperson", "product_manager", "admin", "project_manager"):
            user = current_user(self.request(user_id=role_code))
            user.roles.add(Role.objects.get(code=role_code))
            response = self.move(company_row, shared, user_id=role_code)
            self.assertEqual(response.status_code, 200 if role_code in ("admin", "project_manager") else 403)
        self.assertEqual(self.move(company_row, shared, admin=True).status_code, 200)
        # Even a platform administrator cannot move somebody else's personal templates.
        self.assertEqual(self.move(self.rows[0], self.first, user_id="outsider", admin=True).status_code, 404)
        outsider = current_user(self.request(user_id="outsider"))
        private = SolutionTemplateCategory.objects.create(name="他人", scope="personal", owner=outsider)
        self.assertEqual(self.move(self.rows[0], private).status_code, 404)
        self.assertEqual(self.move(self.rows[0], shared, admin=True).status_code, 404)

    def test_stale_source_anchor_and_deleted_category_fail_without_moving(self):
        row, anchor = self.rows[:2]
        self.assertEqual(self.move(anchor, self.second).status_code, 200)
        response = self.move(row, self.first, anchor=anchor, placement="after")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(json.loads(response.content)["code"], "TEMPLATE_MOVE_CONFLICT")
        response = solution_template_move(self.request({"source_category_id": self.second.pk,
            "category_id": self.second.pk}), template_id=row.pk)
        self.assertEqual(response.status_code, 409)
        self.second.is_deleted = True
        self.second.save()
        self.assertEqual(self.move(row, self.second).status_code, 404)
        row.refresh_from_db()
        self.assertEqual(row.category_id, self.first.pk)
        anchor.is_deleted = True
        anchor.category = self.first
        anchor.save()
        self.assertEqual(self.move(row, self.first, anchor=anchor, placement="before").status_code, 409)

    def test_invalid_moves_and_deleted_templates_are_rejected(self):
        row = self.rows[0]
        for updates in ({"category_id": True}, {"category_id": 1.2}, {"placement": "top"},
                        {"placement": "before"}, {"placement": "after", "anchor_template_id": row.pk}):
            payload = {"source_category_id": self.first.pk, "category_id": self.first.pk, **updates}
            response = solution_template_move(self.request(payload), template_id=row.pk)
            self.assertEqual(response.status_code, 422, response.content)
        self.assertEqual(solution_template_move(self.request(method="get"), template_id=row.pk).status_code, 405)
        row.is_deleted = True
        row.save()
        self.assertEqual(self.move(row, self.second).status_code, 404)

    def test_initial_order_migration_preserves_legacy_order_per_category(self):
        previous = list(SolutionTemplate.objects.order_by("-updated_at", "-id").values_list("pk", flat=True))
        migrate = importlib.import_module("maijie_mall_api.migrations.0068_alter_solutiontemplate_options_and_more").preserve_template_order
        migrate(apps, connection.schema_editor())
        self.assertEqual(self.ids(self.first), previous)
        # Editing content must not undo a manual ordering.
        row = SolutionTemplate.objects.get(pk=previous[-1])
        row.name = "改名"
        row.save()
        self.assertEqual(self.ids(self.first), previous)
