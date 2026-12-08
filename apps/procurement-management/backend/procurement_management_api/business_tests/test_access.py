from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from ..access.models import BusinessRoleRule
from ..access.queries import roles_for
from ..audit.models import BusinessAction
from ..models import AppConfigurationRevision, AppPermissionRule
from ..org_client import AuthOrgClientError
from .base import ProcurementTests, organization, PREFIX


class AccessTests(ProcurementTests):
    def test_app_admin_has_all_business_permissions(self):
        AppPermissionRule.objects.create(permission="admin", scope_type="employee", target_id="admin")
        self.api("get", "access/rules", user="admin")
        self.demand()
        self.api("post", "demands", self.demand_payload(), user="admin", status=201)
        self.assertEqual(self.api("get", "tasks", user="admin")["total"], 2)
        self.assertEqual(self.api("get", "access/me", user="admin")["roles"], ["admin"])

    def test_department_sub_and_exclusion_win_without_manager_inheritance(self):
        BusinessRoleRule.objects.all().delete()
        BusinessRoleRule.objects.create(
            role="purchaser",
            scope_type="departmentSub",
            target_id="1",
            target_name="总部",
            created_by_user_id="manager",
        )
        departments, employees, _ = organization()
        self.assertEqual(roles_for("buyer", departments, employees), {"purchaser"})
        BusinessRoleRule.objects.create(
            role="purchaser",
            scope_type="excludedEmployee",
            target_id="buyer",
            target_name="buyer",
            created_by_user_id="manager",
        )
        BusinessRoleRule.objects.create(
            role="purchaser",
            scope_type="employee",
            target_id="buyer",
            target_name="buyer",
            created_by_user_id="manager",
        )
        self.assertEqual(roles_for("buyer", departments, employees), set())

    def test_all_list_detail_stats_export_use_same_scope(self):
        doc = self.demand()
        task = doc["taskIds"][0]
        self.assertEqual(self.api("get", "tasks", user="sales")["total"], 1)
        self.assertEqual(self.api("get", "tasks", user="handler")["total"], 1)
        self.assertEqual(self.api("get", "tasks", user="finance")["total"], 1)
        self.assertEqual(self.api("get", "tasks", user="outsider")["total"], 0)
        self.api("get", f"tasks/{task}", user="outsider", status=404)
        self.assertEqual(
            self.api("get", "workbench/summary", user="outsider")["item"]["total"], 0
        )
        req = self.factory.get(PREFIX + "workbench/export")
        req.auth_user_id = "outsider"
        from django.urls import resolve

        response = resolve(req.path).func(req)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(str(self.item.pk).encode(), response.content)
        self.assertEqual(len(response.content.decode().splitlines()), 1)

    def test_purchasers_see_all_sources(self):
        self.demand(requesterUserId="handler")
        self.assertEqual(self.api("get", "tasks", user="sales")["total"], 1)

    def test_effective_identity_governs_proxy_and_audit_keeps_actor(self):
        doc = self.api(
            "post",
            "demands",
            self.demand_payload(requesterUserId="sales"),
            user="sales",
            actor="manager",
            status=201,
        )["item"]
        action = BusinessAction.objects.get(object_id=doc["id"])
        self.assertEqual(
            (action.effective_user_id, action.actor_user_id, action.is_proxy),
            ("sales", "manager", True),
        )
        self.api(
            "post",
            "purchases",
            self.purchase_payload(),
            user="outsider",
            actor="manager",
            status=403,
        )

    def test_live_org_failure_fails_closed(self):
        with patch(
            "procurement_management_api.access.queries.get_auth_organization_snapshot",
            side_effect=AuthOrgClientError("不可用"),
        ):
            self.api("get", "tasks", status=503)

    def test_roles_revision_and_org_revision_conflicts(self):
        payload = {"revision": "1", "orgRevision": "9", "items": []}
        self.api("put", "access/rules", payload, user="admin", system_admin=True, status=409)
        payload["orgRevision"] = "10"
        result = self.api("put", "access/rules", payload, user="admin", system_admin=True)
        self.assertEqual(result["revision"], "2")
        self.api("put", "access/rules", payload, user="admin", system_admin=True, status=409)
        self.assertEqual(
            AppConfigurationRevision.objects.get(key="business-roles").revision, 2
        )

    def test_purchaser_reads_complete_business_fields(self):
        from ..tasks.models import ProcurementTask
        from ..demands.models import DemandLine
        from django.utils import timezone

        task = self.received_task()
        ProcurementTask.objects.filter(pk=task["id"]).update(
            delivered_at=timezone.now(), note="生产内部备注"
        )
        DemandLine.objects.filter(document__task_links__task_id=task["id"]).update(
            note="来源内部备注",
            customization_content="客户定制内容",
            custom_requirements={"private": "客户要求"},
        )
        result = self.api("get", f"tasks/{task['id']}", user="finance")["item"]
        self.assertEqual(result["note"], "生产内部备注")
        self.assertIn("note", result["sources"][0])
        self.assertIn("note", result["sources"][0]["lines"][0])
        self.assertIn("customRequirements", result["sources"][0]["lines"][0])
        self.assertIn("customizationContent", result["sources"][0]["lines"][0])

    def test_attachment_scope_and_failed_upload_leave_no_file(self):
        doc = self.demand()
        from django.urls import resolve

        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):

            def upload(user, version):
                req = self.factory.post(
                    PREFIX + "attachments",
                    {
                        "objectType": "demand",
                        "objectId": doc["id"],
                        "expectedVersion": version,
                        "file": SimpleUploadedFile("合同.txt", b"private"),
                    },
                    format="multipart",
                )
                req.auth_user_id = user
                return resolve(req.path).func(req)

            response = upload("sales", doc["version"])
            self.assertEqual(response.status_code, 201, response.data)
            attachment_id = response.data["item"]["id"]
            self.api("get", f"attachments/{attachment_id}", user="outsider", status=404)
            denied = upload("outsider", doc["version"])
            self.assertEqual(denied.status_code, 404)
            from pathlib import Path

            self.assertEqual(len(list(Path(media).glob("*/content"))), 1)

    def test_personal_views_are_user_owned_and_accept_prototype_presets(self):
        config = self.api("get", "progress-views/configuration")["item"]
        self.assertEqual(len(config["fields"]), 68)
        self.assertEqual(len({field["key"] for field in config["fields"]}), 68)
        self.assertEqual(len(config["presets"]), 20)
        preset = config["presets"][1].copy()
        preset.pop("id")
        preset.pop("label")
        view = self.api(
            "post",
            "progress-views",
            {"name": "我的视图", "configuration": preset},
            user="buyer",
            status=201,
        )["item"]
        self.api(
            "put",
            f"progress-views/{view['id']}",
            {
                "expectedVersion": view["version"],
                "name": "盗改",
                "configuration": preset,
            },
            user="buyer2",
            status=404,
        )

    def test_shared_purchase_is_visible_to_all_purchasers(self):
        first = self.received_task()
        doc = self.demand(requesterUserId="handler")
        task = self.task(doc["taskIds"][0])
        task = self.api(
            "post",
            f"tasks/{task['id']}/review",
            {
                "expectedVersion": task["version"],
                "sourceSignature": task["sourceSignature"],
                "decision": "approve",
                "ownerUserId": "buyer",
                "assignments": [
                    {"productId": p["id"], "purchaserUserId": "buyer"}
                    for p in task["products"]
                ],
            },
        )["item"]
        second = self.api(
            "post",
            f"tasks/{task['id']}/receive",
            {
                "expectedVersion": task["version"],
                "sourceSignature": task["sourceSignature"],
                "confirmedDeliveryDate": self.due,
            },
            user="buyer",
        )["item"]
        order = self.purchase()
        items = [
            {
                "orderLineId": order["lines"][0]["id"],
                "taskId": t["id"],
                "taskProductId": t["products"][0]["id"],
                "quantity": "5",
            }
            for t in [first, second]
        ]
        self.api(
            "post",
            f"purchases/{order['id']}/allocations",
            {"expectedVersion": order["version"], "items": items},
            user="buyer",
        )
        self.api("get", f"purchases/{order['id']}", user="sales")

    def test_pagination_caps_at_100_and_unknown_uuid_is_controlled_error(self):
        self.demand()
        result = self.api("get", "tasks?pageSize=200")
        self.assertEqual(result["pageSize"], 100)
        self.assertEqual(result["totalPages"], 1)
        self.api("get", "inventory/snapshots?ledgerId=invalid", status=400)

    def test_invalid_method_resource_combinations_are_405(self):
        doc = self.demand()
        self.api("post", f"demands/{doc['id']}", {}, status=405)
        self.api("put", "demands", {}, status=405)
        self.api("put", "purchases", {}, status=405)

    def test_personal_view_delete_is_versioned(self):
        payload = {"name": "临时", "configuration": {"columns": ["product"]}}
        view = self.api("post", "progress-views", payload, user="buyer", status=201)[
            "item"
        ]
        self.api("get", f"progress-views/{view['id']}", user="buyer")
        self.api(
            "delete",
            f"progress-views/{view['id']}",
            {"expectedVersion": 99},
            user="buyer",
            status=409,
        )
        self.api(
            "delete",
            f"progress-views/{view['id']}",
            {"expectedVersion": view["version"]},
            user="buyer",
        )
        self.assertEqual(self.api("get", "progress-views", user="buyer")["total"], 0)

    def test_attachment_failure_after_file_write_rolls_back_and_cleans_file(self):
        from django.db import IntegrityError
        from pathlib import Path
        from ..attachments.services import upload
        from ..attachments.models import Attachment

        doc = self.demand()
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            with patch(
                "procurement_management_api.attachments.storage.AttachmentLink.objects.create",
                side_effect=IntegrityError("link failure"),
            ):
                with self.assertRaises(IntegrityError):
                    upload(
                        self.ctx("sales"),
                        {
                            "objectType": "demand",
                            "objectId": doc["id"],
                            "expectedVersion": doc["version"],
                            "file": SimpleUploadedFile("x.txt", b"private"),
                        },
                    )
            self.assertFalse(list(Path(media).iterdir()))
            self.assertFalse(Attachment.objects.exists())

    def test_source_attachment_change_invalidates_approval(self):
        from ..attachments.services import upload
        from ..tasks.models import ProcurementTask

        task = self.approved_task()
        doc_id = task["sources"][0]["id"]
        doc_version = task["sources"][0]["version"]
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            upload(
                self.ctx("sales"),
                {
                    "objectType": "demand",
                    "objectId": doc_id,
                    "expectedVersion": doc_version,
                    "file": SimpleUploadedFile("补充说明.txt", b"revised source"),
                },
            )
        changed = ProcurementTask.objects.get(pk=task["id"])
        self.assertEqual(changed.status, "pending_review")
        self.assertEqual(
            list(changed.reviews.order_by("round_no").values_list("status", flat=True)),
            ["invalidated", "pending"],
        )
