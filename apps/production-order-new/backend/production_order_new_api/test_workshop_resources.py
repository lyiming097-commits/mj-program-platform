from datetime import timedelta
import json
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from .models import WorkshopReservation, WorkshopResource, WorkshopTask
from .services import DomainError
from .services.settings import ensure_default_settings
from .services.tasks import (
    create_workshop_fault,
    create_workshop_resource,
    delete_workshop_resource,
    recover_workshop_fault,
    reorder_workshop,
    restore_workshop_resource,
    set_workshop_resource_active,
    update_workshop_resource,
)


class WorkshopResourceLifecycleTests(TestCase):
    actor = {"actor_id": "resource-test-user", "actor_name": "资源测试员"}

    def setUp(self):
        ensure_default_settings()

    def create_resource(self, resource_no="RESOURCE-LIFECYCLE-01"):
        return create_workshop_resource({
            "resourceNo": resource_no,
            "workshop": "sheet",
            "resourceType": "device",
            "name": "钣金设备一",
            "capacity": 2,
            "dailyHours": 6,
            "detail": {"externalCode": "EXT-01"},
        }, **self.actor)

    def test_reorder_standalone_task_is_compatible_with_nullable_order_join(self):
        """A nullable order relation must not make PostgreSQL row locking fail."""
        task = WorkshopTask.objects.create(
            task_no="RESOURCE-REORDER-STANDALONE",
            workshop="sheet",
            process_name="独立排产",
            quantity=1,
        )

        reordered = list(reorder_workshop("sheet", [task.task_no], **self.actor))

        self.assertIn(task.task_no, [item.task_no for item in reordered])
        task.refresh_from_db()
        self.assertEqual(task.queue_position, 1)

    def test_edit_preserves_detail_and_updates_lifecycle_history(self):
        resource = self.create_resource()
        updated = update_workshop_resource(resource.resource_no, {
            "name": "钣金设备二",
            "capacity": 3,
            "dailyHours": 7,
        }, **self.actor)
        self.assertEqual(updated.name, "钣金设备二")
        self.assertEqual(updated.capacity, 3)
        self.assertEqual(updated.detail["externalCode"], "EXT-01")
        self.assertEqual(updated.detail["lifecycleHistory"][-1]["action"], "update")

    def test_deactivate_blocks_future_reservations_and_delete_blocks_active_fault(self):
        resource = self.create_resource("RESOURCE-LIFECYCLE-02")
        task = WorkshopTask.objects.create(
            task_no="RESOURCE-TASK-01",
            workshop="sheet",
            process_name="冲压",
            quantity=1,
        )
        start = timezone.now() + timedelta(hours=2)
        WorkshopReservation.objects.create(
            task=task,
            resource=resource,
            planned_start=start,
            planned_end=start + timedelta(hours=1),
            hours=1,
            quantity=1,
            status="locked",
        )
        with self.assertRaisesRegex(DomainError, "未来有效预约"):
            set_workshop_resource_active(resource.resource_no, False, **self.actor)

        reservation = resource.reservations.first()
        reservation.status = "released"
        reservation.save(update_fields=["status"])
        fault = create_workshop_fault({
            "resourceNo": resource.resource_no,
            "reason": "主轴异常",
            "startedAt": timezone.now().isoformat(),
            "impactAction": "release",
        }, **self.actor)
        with self.assertRaisesRegex(DomainError, "未恢复故障"):
            delete_workshop_resource(resource.resource_no, **self.actor)
        recover_workshop_fault(fault.id, "维修完成", **self.actor)
        deleted = delete_workshop_resource(resource.resource_no, **self.actor)
        self.assertFalse(deleted.active)
        self.assertTrue(deleted.detail["deleted"])

    def test_restore_soft_deleted_resource_reenables_it(self):
        resource = self.create_resource("RESOURCE-LIFECYCLE-03")
        delete_workshop_resource(resource.resource_no, **self.actor)
        with self.assertRaisesRegex(DomainError, "回收站"):
            update_workshop_resource(resource.resource_no, {"name": "不应保存"}, **self.actor)
        restored = restore_workshop_resource(resource.resource_no, **self.actor)
        self.assertTrue(restored.active)
        self.assertFalse(restored.detail["deleted"])
        self.assertEqual(restored.detail["lifecycleHistory"][-1]["action"], "restore")

    @patch("platform_auth.middleware.introspect_auth_token")
    def test_resource_http_lifecycle_routes_round_trip(self, introspect):
        introspect.return_value = {
            "userId": "resource-http-user",
            "name": "资源接口员",
            "actorUserId": "resource-http-user",
            "actorName": "资源接口员",
            "claims": {"sub": "resource-http-user", "businessRoles": ["manager"]},
        }
        resource = self.create_resource("RESOURCE-LIFECYCLE-HTTP")
        headers = {"HTTP_AUTHORIZATION": "Bearer resource-http-token"}
        edited = self.client.patch(
            "/api/production-order-new/workshop-resources",
            data=json.dumps({"resourceNo": resource.resource_no, "name": "HTTP 编辑设备", "capacity": 4}),
            content_type="application/json",
            **headers,
        )
        self.assertEqual(edited.status_code, 200, edited.content.decode("utf-8"))
        self.assertEqual(edited.json()["item"]["name"], "HTTP 编辑设备")

        disabled = self.client.post(
            f"/api/production-order-new/workshop-resources/{resource.resource_no}/deactivate",
            data="{}",
            content_type="application/json",
            **headers,
        )
        self.assertEqual(disabled.status_code, 200, disabled.content.decode("utf-8"))
        self.assertEqual(disabled.json()["item"]["lifecycleStatus"], "inactive")

        deleted = self.client.delete(f"/api/production-order-new/workshop-resources/{resource.resource_no}/delete", **headers)
        self.assertEqual(deleted.status_code, 200, deleted.content.decode("utf-8"))
        self.assertTrue(deleted.json()["item"]["deleted"])

        hidden = self.client.get("/api/production-order-new/workshop-resources", **headers)
        self.assertEqual(hidden.status_code, 200)
        self.assertFalse(any(item["resourceNo"] == resource.resource_no for item in hidden.json()["items"]))
        restored = self.client.post(
            f"/api/production-order-new/workshop-resources/{resource.resource_no}/restore",
            data="{}",
            content_type="application/json",
            **headers,
        )
        self.assertEqual(restored.status_code, 200, restored.content.decode("utf-8"))
        self.assertEqual(restored.json()["item"]["lifecycleStatus"], "active")
