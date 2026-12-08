import json
from copy import deepcopy

from django.test import RequestFactory, TestCase
from django.urls import resolve

from .api_utils import current_user
from .models import Opportunity, Role, SolutionItem, SolutionTemplate, SolutionTemplateCategory, SolutionTemplateWorkingDraft
from .views_templates import solution_template_group, solution_template_move, solution_templates


class TemplateVariantTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = current_user(self.request())
        self.category = SolutionTemplateCategory.objects.create(name="教室", scope="personal", owner=self.owner)
        self.other = SolutionTemplateCategory.objects.create(name="其它", scope="personal", owner=self.owner)
        self.a = self.template("单班教室版本1", "讲台1", 1)
        self.b = self.template("单班教室版本2", "讲台2", 2)
        self.c = self.template("另一模板", "显示屏", 3)

    def request(self, payload=None, *, user_id="variant-owner", admin=False, method="post"):
        request = self.factory.get("/solution-templates", payload or {}) if method == "get" else getattr(self.factory, method)(
            "/solution-templates", json.dumps(payload or {}), content_type="application/json",
        )
        request.auth_user_id, request.auth_user_name = user_id, user_id
        request.auth_actor_user_id = request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    def template(self, name, equipment, order, category=None):
        category = category or self.category
        return SolutionTemplate.objects.create(
            name=name, scope=category.scope, owner=category.owner, category=category,
            sort_order=order, business_type="project", main_equipment=f"黑板\n{equipment}\n摄像机",
            payload={"items": [{"quantity": 2, "classroom_type": "教室", "unit_price": 200,
                                "snapshot_json": {"name": equipment}, "a1_unit_price": 50}], "roomCounts": {"教室": 1}},
        )

    def snapshot(self, template, prefix="source"):
        return {f"{prefix}_category_id": template.category_id,
                f"{prefix}_group_id": str(template.variant_group) if template.variant_group else None}

    def merge(self, source=None, target=None, **kwargs):
        source, target = source or self.b, target or self.a
        source.refresh_from_db()
        target.refresh_from_db()
        return solution_template_group(self.request({"target_template_id": target.pk, "group_name": "单班教室",
            **self.snapshot(source), **self.snapshot(target, "target")}, **kwargs), template_id=source.pk)

    def test_merge_persists_group_but_keeps_payload_drafts_names_and_timestamps(self):
        before = [(row.pk, deepcopy(row.payload), row.name, row.updated_at) for row in (self.a, self.b)]
        draft = SolutionTemplateWorkingDraft.objects.create(template=self.b, user=self.owner, payload={"name": "未保存"})
        self.assertEqual(self.merge().status_code, 200)
        for pk, payload, name, updated_at in before:
            row = SolutionTemplate.objects.get(pk=pk)
            self.assertIsNotNone(row.variant_group)
            self.assertEqual(row.variant_group_name, "单班教室")
            self.assertEqual((row.payload, row.name, row.updated_at), (payload, name, updated_at))
        self.a.refresh_from_db(); self.b.refresh_from_db()
        self.assertEqual(self.a.variant_group, self.b.variant_group)
        draft.refresh_from_db()
        self.assertEqual(draft.payload, {"name": "未保存"})
        listed = json.loads(solution_templates(self.request(method="get")).content)["data"]
        self.assertEqual(len(listed), 3, "接口仍保留每个可导入的实际模板版本")
        self.assertEqual(listed[0]["variant_group_id"], str(self.a.variant_group))
        self.assertEqual(listed[0]["variant_group_name"], "单班教室")
        self.assertNotIn("payload", listed[0])
        self.assertEqual(resolve(f"/api/maijie-mall/solution-templates/{self.b.pk}/merge").func, solution_template_group)

    def test_nested_merges_are_flat_and_can_split_without_loss(self):
        self.assertEqual(self.merge().status_code, 200)
        self.assertEqual(self.merge(self.c, self.a).status_code, 200)
        self.assertEqual(SolutionTemplate.objects.values("variant_group").distinct().count(), 1)
        self.b.refresh_from_db()
        response = solution_template_group(self.request(self.snapshot(self.b)), template_id=self.b.pk, action="ungroup")
        self.assertEqual(response.status_code, 200)
        self.b.refresh_from_db(); self.a.refresh_from_db()
        self.assertIsNone(self.b.variant_group)
        self.assertEqual(self.b.variant_group_name, "")
        self.assertIsNotNone(self.a.variant_group)
        self.assertEqual(solution_template_group(self.request(self.snapshot(self.a)), template_id=self.a.pk, action="ungroup").status_code, 200)
        self.assertFalse(SolutionTemplate.objects.filter(variant_group__isnull=False).exists())
        self.assertFalse(SolutionTemplate.objects.exclude(variant_group_name="").exists())
        self.assertEqual(SolutionTemplate.objects.count(), 3)

    def test_group_name_is_required_and_invalid_names_do_not_merge(self):
        payload = {"target_template_id": self.a.pk, **self.snapshot(self.b), **self.snapshot(self.a, "target")}
        for value in (None, "", "  ", 123, "名" * 201):
            response = solution_template_group(self.request({**payload, "group_name": value}), template_id=self.b.pk)
            self.assertEqual(response.status_code, 422, response.content)
            self.assertFalse(SolutionTemplate.objects.filter(variant_group__isnull=False).exists())
        response = solution_template_group(self.request({**payload, "group_name": "  合并后的单班教室  "}), template_id=self.b.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(set(SolutionTemplate.objects.filter(pk__in=[self.a.pk, self.b.pk]).values_list("variant_group_name", flat=True)), {"合并后的单班教室"})
        self.a.refresh_from_db(); self.c.refresh_from_db()
        response = solution_template_group(self.request({"target_template_id": self.a.pk, "group_name": "包含三个版本",
            **self.snapshot(self.c), **self.snapshot(self.a, "target")}), template_id=self.c.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(set(SolutionTemplate.objects.values_list("variant_group_name", flat=True)), {"包含三个版本"})

    def test_company_permissions_personal_isolation_and_business_types(self):
        company = SolutionTemplateCategory.objects.create(name="公司", scope="company")
        a, b = self.template("公司1", "讲台1", 1, company), self.template("公司2", "讲台2", 2, company)
        for role in ("salesperson", "product_manager", "project_manager"):
            user = current_user(self.request(user_id=role))
            user.roles.add(Role.objects.get(code=role))
            response = self.merge(a, b, user_id=role)
            self.assertEqual(response.status_code, 200 if role == "project_manager" else 403, response.content)
        # Private templates remain private even for administrators.
        self.assertEqual(self.merge(user_id="outsider", admin=True).status_code, 404)
        self.assertEqual(self.merge(self.a, a, admin=True).status_code, 404)
        self.b.business_type = "product"; self.b.save()
        self.assertEqual(self.merge().status_code, 422)

    def test_stale_or_invalid_operations_do_not_change_the_group(self):
        stale = {"target_template_id": self.a.pk, **self.snapshot(self.b), **self.snapshot(self.a, "target")}
        self.assertEqual(self.merge().status_code, 200)
        response = solution_template_group(self.request(stale), template_id=self.b.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.merge().status_code, 409)
        self.assertEqual(solution_template_group(self.request({"target_template_id": True}), template_id=self.a.pk).status_code, 422)
        self.assertEqual(solution_template_group(self.request(method="get"), template_id=self.a.pk).status_code, 405)
        self.c.is_deleted = True; self.c.save()
        self.assertEqual(self.merge(self.b, self.c).status_code, 404)

    def test_dragging_moves_group_and_does_not_insert_into_another_group(self):
        self.assertEqual(self.merge().status_code, 200)
        self.a.refresh_from_db(); self.b.refresh_from_db()
        response = solution_template_move(self.request({"category_id": self.other.pk, "placement": "end", **self.snapshot(self.b)}), template_id=self.b.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(set(SolutionTemplate.objects.filter(category=self.other).values_list("pk", flat=True)), {self.a.pk, self.b.pk})
        self.a.refresh_from_db()
        response = solution_template_move(self.request({"category_id": self.other.pk, "placement": "after", "anchor_template_id": self.a.pk,
            **self.snapshot(self.c)}), template_id=self.c.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(list(SolutionTemplate.objects.filter(category=self.other).values_list("pk", flat=True)), [self.a.pk, self.b.pk, self.c.pk])

    def test_selected_version_is_instantiated_with_its_own_products_and_prices(self):
        self.assertEqual(self.merge().status_code, 200)
        for template, name in ((self.a, "讲台1"), (self.b, "讲台2")):
            opportunity = Opportunity.objects.create(name=name, owner=self.owner, order_type="项目销售")
            response = solution_templates(self.request({"opportunity_id": opportunity.pk, "name": name}), template_id=template.pk, action="instantiate")
            self.assertEqual(response.status_code, 201, response.content)
            solution_id = json.loads(response.content)["data"]["id"]
            row = SolutionItem.objects.get(solution_id=solution_id)
            self.assertEqual(row.snapshot_json["name"], name)
            self.assertEqual(float(row.a1_unit_price), 50)
            self.assertEqual(float(row.quantity), 2)

    def test_moving_single_version_in_metadata_detaches_only_that_version(self):
        self.assertEqual(self.merge().status_code, 200)
        response = solution_templates(self.request({"category_id": self.other.pk}, method="put"), template_id=self.a.pk, action="preview")
        self.assertEqual(response.status_code, 200)
        self.a.refresh_from_db(); self.b.refresh_from_db()
        self.assertIsNone(self.a.variant_group)
        self.assertEqual(self.a.variant_group_name, "")
        self.assertEqual(self.b.category_id, self.category.pk)
