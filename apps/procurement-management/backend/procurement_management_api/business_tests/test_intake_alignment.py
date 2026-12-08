from .base import configure_category_purchaser
from unittest.mock import patch
from ..catalogs.models import ProductSeries
from ..demands.models import DemandDocument
from ..tasks.models import ProcurementTask, TaskAssignment
from .base import ProcurementTests, organization


class IntakeAlignmentTests(ProcurementTests):
    def pending(self, **kwargs):
        return self.task(self.demand(**kwargs)["taskIds"][0])

    def approve(self, task, **kwargs):
        payload = dict(expectedVersion=task["version"], sourceSignature=task["sourceSignature"],
                       decision="approve", assignments=[dict(productId=p["id"], purchaserUserId="buyer") for p in task["products"]])
        payload.update(kwargs)
        return self.api("post", f"tasks/{task['id']}/review", payload)

    def receive(self, task, *, user="buyer", status=200, **kwargs):
        payload = dict(expectedVersion=task["version"], sourceSignature=task["sourceSignature"],
                       confirmedDeliveryDate=self.due, note="接收说明")
        payload.update(kwargs)
        return self.api("post", f"tasks/{task['id']}/receive", payload, user=user, status=status)

    def test_approval_freezes_product_assignments_and_receipt_records_actual_person(self):
        task = self.approve(self.pending(note="来源说明"))["item"]
        self.assertEqual(task["status"], "pending_receive")
        self.assertEqual(task["ownerUserId"], "")
        snapshot = task["reviews"][0]["assignmentSnapshot"][0]
        self.assertEqual(snapshot["seriesName"], "测试系列")
        self.assertEqual(snapshot["purchaserName"], "buyer")
        task = self.receive(task)["item"]
        self.assertEqual((task["status"], task["ownerUserId"], task["receivedByUserId"]), ("running", "", "buyer"))
        self.assertEqual(task["receivedNote"], "接收说明")
        self.assertEqual(task["sources"][0]["note"], "来源说明")
        self.assertEqual(task["sources"][0]["status"], "accepted")
        self.assertIsNotNone(task["receivedAt"])
        self.api("get", f"tasks/{task['id']}", user="handler")
        self.receive(task, status=400)

    def test_missing_catalog_cannot_be_bypassed_with_manual_assignment_but_can_return(self):
        for field, value, message in [("series", None, "缺少产品系列")]:
            task = self.pending()
            product = ProcurementTask.objects.get(pk=task["id"]).products.get()
            setattr(product, field, value)
            product.save()
            task = self.task(task["id"])
            response = self.api("post", f"tasks/{task['id']}/review", dict(
                expectedVersion=task["version"], sourceSignature=task["sourceSignature"], decision="approve", ownerUserId="handler",
                assignments=[dict(productId=product.pk, purchaserUserId="buyer2")]), status=400)
            self.assertIn(message, response["error"])
            self.assertFalse(TaskAssignment.objects.filter(task_id=task["id"]).exists())
            self.api("post", f"tasks/{task['id']}/review", dict(expectedVersion=task["version"],
                     sourceSignature=task["sourceSignature"], decision="return", note="补齐资料"))

    def test_missing_unknown_and_wrong_role_default_allow_explicit_assignment(self):
        for owner in ["", "unknown", "outsider"]:
            with self.subTest(owner=owner):
                series = self.item.series
                configure_category_purchaser(series, owner)
                task = self.pending()
                group = task["intakeSeries"][0]
                self.assertEqual(group["defaultPurchaserUserId"], "")
                self.assertEqual(group["issues"], [])
                self.assertTrue(group["warnings"])
                approved = self.approve(task, assignments=[dict(productId=task["products"][0]["id"], purchaserUserId="buyer2")])["item"]
                self.assertEqual(approved["assignments"][0]["purchaserUserId"], "buyer2")
                self.assertEqual(approved["reviews"][0]["assignmentSnapshot"][0]["purchaserName"], "buyer2")

    def test_inactive_default_allows_valid_manual_assignment_and_receipt(self):
        deps, people, revision = organization()
        for person in people:
            if person["userId"] == "buyer":
                person["accountStatus"] = "disabled"
        with patch("procurement_management_api.access.queries.get_auth_organization_snapshot", return_value=(deps, people, revision)):
            task = self.pending()
            self.assertEqual(task["intakeSeries"][0]["defaultPurchaserUserId"], "")
            self.assertEqual(task["intakeSeries"][0]["issues"], [])
            task = self.approve(task, assignments=[dict(productId=task["products"][0]["id"], purchaserUserId="buyer2")])["item"]
            received = self.receive(task, user="buyer2")["item"]
            self.assertEqual(received["status"], "running")
            self.assertEqual(received["assignments"][0]["purchaserUserId"], "buyer2")

    def test_valid_default_can_be_overridden_without_changing_global_settings(self):
        task = self.pending()
        self.assertEqual(task["intakeSeries"][0]["defaultPurchaserUserId"], "buyer")
        approved = self.approve(task, assignments=[dict(productId=task["products"][0]["id"], purchaserUserId="buyer2")])["item"]
        self.assertEqual(approved["assignments"][0]["purchaserUserId"], "buyer2")
        self.assertEqual(self.pending()["intakeSeries"][0]["defaultPurchaserUserId"], "buyer")

    def test_disabled_series_still_blocks_manual_assignment(self):
        series = self.item.series
        series.enabled = False
        series.save(update_fields=["enabled"])
        task = self.pending()
        result = self.api("post", f"tasks/{task['id']}/review", dict(expectedVersion=task["version"],
            sourceSignature=task["sourceSignature"], decision="approve",
            assignments=[dict(productId=task["products"][0]["id"], purchaserUserId="buyer2")]), status=400)
        self.assertEqual(result["code"], "INTAKE_CATALOG_INCOMPLETE")
        self.assertFalse(TaskAssignment.objects.filter(task_id=task["id"]).exists())

    def test_manual_assignment_keeps_effective_approval_permission_and_version_guards(self):
        configure_category_purchaser(self.item.series, "")
        task = self.pending()
        payload = dict(expectedVersion=task["version"], sourceSignature=task["sourceSignature"], decision="approve",
            assignments=[dict(productId=task["products"][0]["id"], purchaserUserId="buyer2")])
        for user in ["buyer", "outsider"]:
            self.api("post", f"tasks/{task['id']}/review", payload, user=user, actor="manager", status=403)
        for values in [dict(expectedVersion=999), dict(sourceSignature="stale")]:
            self.api("post", f"tasks/{task['id']}/review", {**payload, **values}, status=409)
        self.assertFalse(TaskAssignment.objects.filter(task_id=task["id"]).exists())
        approved = self.api("post", f"tasks/{task['id']}/review", payload, user="supervisor", actor="manager")["item"]
        self.assertEqual(approved["assignments"][0]["purchaserUserId"], "buyer2")
        self.assertEqual(approved["reviews"][0]["reviewerUserId"], "supervisor")
        self.api("post", f"tasks/{task['id']}/review", payload, status=409)

    def test_same_series_must_share_assignee_and_multiple_series_can_differ(self):
        line = dict(itemId=str(self.item.pk), itemName=self.item.name, unit="件", quantity="2")
        task = self.pending(lines=[line, line])
        rows = [dict(productId=p["id"], purchaserUserId=u) for p, u in zip(task["products"], ["buyer", "buyer2"])]
        self.api("post", f"tasks/{task['id']}/review", dict(expectedVersion=task["version"],
                 sourceSignature=task["sourceSignature"], decision="approve", assignments=rows), status=400)
        series = ProductSeries.objects.create(code="SECOND", name="第二系列", default_purchaser_user_id="buyer2", created_by_user_id="manager")
        configure_category_purchaser(series, "buyer2")
        ProcurementTask.objects.get(pk=task["id"]).products.filter(pk=task["products"][1]["id"]).update(series=series)
        task = self.task(task["id"])
        task = self.approve(task, assignments=rows)["item"]
        self.assertEqual(len(task["intakeSeries"]), 2)
        self.assertEqual(len(task["reviews"][0]["assignmentSnapshot"]), 2)

    def test_handler_visibility_does_not_grant_receipt_but_can_request_change(self):
        task = self.approve(self.pending())["item"]
        self.receive(task, user="handler", productIds=[p['id'] for p in task['products']], status=403)
        task = self.approve(self.pending(handlerUserId=""), ownerUserId="buyer")["item"]
        self.receive(task, user="handler", status=400)
        task = self.approve(self.pending())["item"]
        self.api("post", f"tasks/{task['id']}/source-change", dict(expectedVersion=task["version"],
                 sourceSignature=task["sourceSignature"], note="核对来源"), user="handler")
        self.assertEqual(self.task(task["id"])["status"], "returned")

    def test_designated_handler_can_see_task_without_source_handler_assignment(self):
        task = self.approve(self.pending(handlerUserId=""))["item"]
        self.api("get", f"tasks/{task['id']}", user="handler")
        self.receive(task)
        self.api("get", f"tasks/{task['id']}", user="handler")
        unrelated = self.pending(handlerUserId="")
        self.api("get", f"tasks/{unrelated['id']}", user="handler")

    def test_unknown_or_wrong_role_series_assignee_is_rejected_atomically(self):
        task = self.pending()
        for user_id in ["", "unknown", "outsider"]:
            with self.subTest(user_id=user_id):
                self.api("post", f"tasks/{task['id']}/review", dict(
                    expectedVersion=task["version"], sourceSignature=task["sourceSignature"],
                    decision="approve", assignments=[dict(productId=task["products"][0]["id"], purchaserUserId=user_id)]), status=400)
                current = self.task(task["id"])
                self.assertEqual(current["status"], "pending_review")
                self.assertEqual(current["assignments"], [])

    def test_inactive_explicit_assignee_rejected_without_partial_writes(self):
        task = self.pending()
        deps, people, revision = organization()
        for person in people:
            if person["userId"] == "buyer2":
                person["accountStatus"] = "disabled"
        with patch("procurement_management_api.access.queries.get_auth_organization_snapshot", return_value=(deps, people, revision)):
            self.api("post", f"tasks/{task['id']}/review", dict(expectedVersion=task["version"],
                sourceSignature=task["sourceSignature"], decision="approve",
                assignments=[dict(productId=task["products"][0]["id"], purchaserUserId="buyer2")]), status=400)
        self.assertEqual(self.task(task["id"])["status"], "pending_review")
        self.assertFalse(TaskAssignment.objects.filter(task_id=task["id"]).exists())

    def test_unauthorized_invalid_owner_and_stale_version_preserve_pending_receipt(self):
        task = self.approve(self.pending())["item"]
        self.receive(task, user="outsider", status=404)
        self.receive(task, expectedVersion=999, status=409)
        self.receive(task, sourceSignature="stale", status=409)
        self.assertEqual(self.task(task["id"])["status"], "pending_receive")
        self.assertEqual(DemandDocument.objects.get().status, "submitted")

    def test_inactive_assignee_and_source_changes_block_receipt(self):
        task = self.approve(self.pending())["item"]
        deps, people, revision = organization()
        for person in people:
            if person["userId"] == "buyer":
                person["accountStatus"] = "disabled"
        with patch("procurement_management_api.access.queries.get_auth_organization_snapshot", return_value=(deps, people, revision)):
            response = self.receive(task, status=403)
            self.assertEqual(response["code"], "INACTIVE_USER")
        DemandDocument.objects.filter(task_links__task_id=task["id"]).update(note="变化")
        self.receive(task, status=409)

    def test_legacy_receipt_ignores_owner_field_and_keeps_old_assignment_snapshots(self):
        task = self.approved_task()
        review = ProcurementTask.objects.get(pk=task["id"]).reviews.get()
        review.assignment_snapshot = [{"task_product_id": task["products"][0]["id"], "purchaser_user_id": "buyer"}]
        review.save()
        self.api("post", f"tasks/{task['id']}/receive", dict(expectedVersion=task["version"],
                 sourceSignature=task["sourceSignature"], confirmedDeliveryDate=self.due), user="buyer")
        task = self.approve(self.pending())["item"]
        self.receive(task, ownerUserId="handler")  # Older clients may echo the approved owner.

    def test_series_change_after_approval_invalidates_new_snapshot(self):
        task = self.approve(self.pending())["item"]
        series = ProductSeries.objects.create(code="CHANGED", name="变更系列", default_purchaser_user_id="buyer", created_by_user_id="manager")
        ProcurementTask.objects.get(pk=task["id"]).products.update(series=series)
        result = self.receive(task, status=409)
        self.assertEqual(result["code"], "APPROVAL_INVALIDATED")

    def test_receipt_failure_rolls_back_task_source_and_audit(self):
        task = self.approve(self.pending())["item"]
        with patch("procurement_management_api.tasks.intake.log", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.receive(task)
        current = self.task(task["id"])
        self.assertEqual((current["status"], current["ownerUserId"], current["receivedNote"]), ("pending_receive", "", ""))
        self.assertEqual(current["sources"][0]["status"], "submitted")

    def test_approval_ignores_legacy_owner_but_keeps_authorization_and_return(self):
        for owner in [None, "", "unknown", "outsider", "handler"]:
            task = self.pending()
            payload = dict(expectedVersion=task["version"], sourceSignature=task["sourceSignature"],
                           decision="approve", assignments=[dict(productId=p["id"], purchaserUserId="buyer") for p in task["products"]])
            if owner is not None:
                payload["ownerUserId"] = owner
            self.api("post", f"tasks/{task['id']}/review", payload, user="outsider", status=403)
            approved = self.api("post", f"tasks/{task['id']}/review", payload)["item"]
            self.assertEqual((approved["status"], approved["ownerUserId"]), ("pending_receive", ""))
            received = self.receive(approved, ownerUserId="ignored-legacy-person")["item"]
            self.assertEqual((received["status"], received["ownerUserId"]), ("running", ""))
        task = self.pending()
        self.api("post", f"tasks/{task['id']}/review", dict(expectedVersion=task["version"],
            sourceSignature=task["sourceSignature"], decision="return", note="请核对需求"))
        self.assertEqual(self.task(task["id"])["status"], "returned")

    def test_inactive_legacy_owner_does_not_block_approval_or_receipt(self):
        from ..tasks.queries import task_signature
        task = self.approve(self.pending())["item"]
        row = ProcurementTask.objects.get(pk=task["id"])
        row.owner_user_id = "handler"
        row.save(update_fields=["owner_user_id"])
        review = row.reviews.get()
        review.source_signature = task_signature(row)
        review.save(update_fields=["source_signature"])
        task = self.task(task["id"])
        pending = self.pending()
        deps, people, revision = organization()
        for person in people:
            if person["userId"] == "handler":
                person["accountStatus"] = "disabled"
        with patch("procurement_management_api.access.queries.get_auth_organization_snapshot", return_value=(deps, people, revision)):
            result = self.receive(task, ownerUserId="unknown")["item"]
            self.assertEqual((result["status"], result["ownerUserId"]), ("running", "handler"))
            self.api("post", f"tasks/{pending['id']}/review", dict(expectedVersion=pending["version"],
                sourceSignature=pending["sourceSignature"], decision="approve", ownerUserId="handler",
                assignments=[dict(productId=p["id"], purchaserUserId="buyer") for p in pending["products"]]))

    def test_owner_change_after_approval_invalidates_signature(self):
        task = self.approve(self.pending())["item"]
        ProcurementTask.objects.filter(pk=task["id"]).update(owner_user_id="buyer")
        result = self.receive(self.task(task["id"]), status=409)
        self.assertEqual(result["code"], "APPROVAL_INVALIDATED")
