"""Exercise real row locks against concurrent requests on PostgreSQL."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection, connections
from django.test import RequestFactory, TransactionTestCase

from .models import AppUser, Opportunity, Solution, SolutionTemplate
from .views_sales import solution_working_draft
from .views_templates import solution_template_working_draft


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class WorkingDraftConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.user = AppUser.objects.create(auth_user_id="draft-race-admin", name="Draft race", can_use_system_admin=True)
        opportunity = Opportunity.objects.create(name="Isolated project", owner=self.user)
        self.solution = Solution.objects.create(opportunity=opportunity, created_by=self.user, version_no=1, review_status="approved")
        self.template = SolutionTemplate.objects.create(name="Isolated template", created_by=self.user, owner=self.user, scope="personal", business_type="product", payload={"items": []})

    def request(self, view, object_id, method, payload=None):
        request = getattr(RequestFactory(), method)("/working-draft", json.dumps(payload or {}), content_type="application/json") if method != "get" else RequestFactory().get("/working-draft")
        request.auth_user_id = self.user.auth_user_id
        request.auth_user_name = self.user.name
        request.auth_can_use_system_admin = True
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        response = view(request, object_id)
        return response.status_code, json.loads(response.content)

    def race(self, view, object_id, revision, *, shared=False):
        barrier = Barrier(2)

        def write(quantity):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return quantity, self.request(view, object_id, "put", {
                    "items": [{"quantity": quantity, "snapshot_json": {"name": "Device"}}],
                    "_draft_revision": revision,
                    **({"templateDesignDocuments": {"rendering": [{"name": "并发图纸.png", "url": f"/drawing/{quantity}.png"}]}}
                       if shared else {}),
                })
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, [5, 9]))
        self.assertEqual(sorted(status for _, (status, _) in results), [200, 409], results)
        winner = next(quantity for quantity, (status, _) in results if status == 200)
        _, stored = self.request(view, object_id, "get")
        self.assertEqual(stored["data"]["payload"]["items"][0]["quantity"], winner)
        if shared:
            self.assertEqual(stored["data"]["payload"]["templateDesignDocuments"]["rendering"][0]["url"], f"/drawing/{winner}.png")
            self.assertNotIn("roomDesignDocuments", stored["data"]["payload"])
        return stored["data"]["revision"]

    def test_solution_initial_creation_and_existing_draft_updates_serialize(self):
        revision = self.race(solution_working_draft, self.solution.pk, "0")
        self.race(solution_working_draft, self.solution.pk, revision)

    def test_template_initial_creation_and_existing_draft_updates_serialize(self):
        _, initial = self.request(solution_template_working_draft, self.template.pk, "get")
        revision = self.race(solution_template_working_draft, self.template.pk, initial["data"]["revision"])
        self.race(solution_template_working_draft, self.template.pk, revision)

    def test_company_shared_attachments_initial_and_existing_updates_serialize(self):
        self.template.scope = "company"
        self.template.owner = None
        self.template.save()
        _, initial = self.request(solution_template_working_draft, self.template.pk, "get")
        revision = self.race(solution_template_working_draft, self.template.pk, initial["data"]["revision"], shared=True)
        self.race(solution_template_working_draft, self.template.pk, revision, shared=True)
