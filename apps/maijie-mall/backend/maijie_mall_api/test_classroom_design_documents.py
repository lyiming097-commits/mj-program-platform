import json
from copy import deepcopy

from django.test import RequestFactory, TestCase

from ._test_draft_client import with_current_draft_revision
from .models import AppUser, Opportunity, Solution, SolutionItem, SolutionWorkingDraft
from .views_sales import _solution_import_base_payload, solution_working_draft, solutions
from .views_templates import _normalize_template_payload, _template_payload_from_solution, solution_templates


class ClassroomDesignDocumentsTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = AppUser.objects.create(auth_user_id="room-design-owner", name="方案作者", can_use_system_admin=True)
        self.opportunity = Opportunity.objects.create(name="图纸项目", owner=self.user, created_by=self.user, order_type="项目销售")
        self.documents = {"rendering": [{"name": "效果图.png", "url": "/api/maijie-mall/media/solutions/customization/drawing.png", "size": 123}]}
        self.solution = Solution.objects.create(
            opportunity=self.opportunity, name="图纸方案", created_by=self.user,
            version_no=1, review_status="approved", is_current=True,
            classroom_configs={"教室一": {"count": 2, "design_documents": deepcopy(self.documents)}},
        )
        SolutionItem.objects.create(solution=self.solution, classroom_type="教室一", snapshot_json={"name": "设备"})

    def request(self, method, payload):
        payload = with_current_draft_revision(payload, "/solutions", self.user.auth_user_id, self.solution)
        request = getattr(self.factory, method)("/solutions", data=json.dumps(payload), content_type="application/json")
        request.auth_user_id = self.user.auth_user_id
        request.auth_user_name = self.user.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def test_draft_and_version_keep_each_classrooms_image_references(self):
        payload = _solution_import_base_payload(self.solution, self.user)
        self.assertEqual(payload["roomDesignDocuments"], {"教室一": self.documents})
        response = solution_working_draft(self.request("put", payload), self.solution.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(SolutionWorkingDraft.objects.get(solution=self.solution).payload["roomDesignDocuments"]["教室一"], self.documents)
        response = solutions(self.request("post", {
            "name": self.solution.name, "change_description": "添加教室图纸",
            "items": payload["items"], "classroom_configs": self.solution.classroom_configs,
        }), self.solution.pk, action="versions")
        self.assertEqual(response.status_code, 201, response.content)
        version = Solution.objects.get(pk=json.loads(response.content)["data"]["id"])
        self.assertEqual(version.classroom_configs["教室一"]["design_documents"], self.documents)

    def test_template_round_trip_and_instantiation_keep_design_documents(self):
        payload = _template_payload_from_solution(self.solution)
        self.assertEqual(payload["roomDesignDocuments"], {"教室一": self.documents})
        normalized = _normalize_template_payload(payload, name="图纸模板", business_type="project")
        self.assertEqual(normalized["roomDesignDocuments"], payload["roomDesignDocuments"])
        response = solution_templates(self.request("post", {
            "name": "图纸模板", "scope": "company", "source_solution_id": self.solution.pk,
        }))
        self.assertEqual(response.status_code, 201, response.content)
        template_id = json.loads(response.content)["data"]["id"]
        target = Opportunity.objects.create(name="模板目标项目", owner=self.user, created_by=self.user, order_type="项目销售")
        response = solution_templates(self.request("post", {"opportunity_id": target.pk}), template_id, action="instantiate")
        self.assertEqual(response.status_code, 201, response.content)
        created = Solution.objects.get(pk=json.loads(response.content)["data"]["id"])
        self.assertEqual(created.classroom_configs["教室一"]["design_documents"], self.documents)
