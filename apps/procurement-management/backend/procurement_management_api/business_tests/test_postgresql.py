from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, connections, transaction, IntegrityError, close_old_connections
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from ..shared.errors import DomainError
from ..shared.imports import import_snapshots, source_key
from ..tasks.models import TaskSource, ProcurementTask, TaskProductSource
from ..purchases.models import PurchaseAllocation, ReturnRequest
from ..models import AppConfigurationRevision
from .base import ProcurementMixin


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL")
class PostgreSQLTests(ProcurementMixin, TransactionTestCase):
    def race(self, callbacks):
        barrier = Barrier(len(callbacks))

        def run(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                callback()
                return "ok"
            except DomainError as exc:
                return exc.code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:
            return list(pool.map(run, callbacks))

    def test_concurrent_receipt_records_only_one_receiver(self):
        from ..tasks.services import receive_task

        task = self.approved_task()
        data = {
            "expectedVersion": task["version"],
            "sourceSignature": task["sourceSignature"],
            "note": "并发接收",
        }
        outcomes = self.race([
            lambda: receive_task(self.ctx("buyer"), task["id"], data),
            lambda: receive_task(self.ctx("buyer"), task["id"], data),
        ])
        self.assertEqual(outcomes.count("ok"), 1)
        self.assertIn("VERSION_CONFLICT", outcomes)
        current = ProcurementTask.objects.get(pk=task["id"])
        self.assertEqual(current.owner_user_id, "")
        self.assertEqual(current.received_by_user_id, "buyer")

    def test_different_purchasers_receiving_concurrently_preserve_each_product(self):
        from ..tasks.services import receive_task
        from ..tasks.models import TaskAssignment
        from .receipt_fixtures import approved_multi

        task = approved_multi(self)
        data = {"expectedVersion": task["version"], "sourceSignature": task["sourceSignature"], "note": "分别接收"}
        selections = {
            user: [row["taskProductId"] for row in task["assignments"] if row["purchaserUserId"] == user]
            for user in ("buyer", "buyer2")
        }
        outcomes = self.race([
            lambda: receive_task(self.ctx("buyer"), task["id"], {**data, "productIds": selections["buyer"]}),
            lambda: receive_task(self.ctx("buyer2"), task["id"], {**data, "productIds": selections["buyer2"]}),
        ])
        self.assertCountEqual(outcomes, ["ok", "VERSION_CONFLICT"])
        current = self.task(task["id"])
        self.assertEqual(current["status"], "partially_received")
        remaining = TaskAssignment.objects.filter(task_id=task["id"], received_at__isnull=True).first().purchaser_user_id
        receive_task(self.ctx(remaining), task["id"], {**data, "expectedVersion": current["version"]})
        current = self.task(task["id"])
        self.assertEqual(current["status"], "running")
        self.assertEqual(current["receiptSummary"]["received"], 3)
        self.assertEqual({a["receivedByUserId"] for a in current["assignments"]}, {"buyer", "buyer2"})

    def test_concurrent_reassignments_only_commit_the_winning_assignment(self):
        from ..tasks.services import receive_task
        from ..tasks.models import TaskAssignment
        from .receipt_fixtures import approved_multi

        task = approved_multi(self)
        product = task['products'][0]['id']
        data = {'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'], 'productIds': []}
        outcomes = self.race([
            lambda: receive_task(self.ctx('buyer'), task['id'], {**data, 'reassignments': [{'productId': product, 'purchaserUserId': 'buyer2'}]}),
            lambda: receive_task(self.ctx('buyer'), task['id'], {**data, 'reassignments': [{'productId': product, 'purchaserUserId': 'manager'}]}),
        ])
        self.assertCountEqual(outcomes, ['ok', 'VERSION_CONFLICT'])
        row = TaskAssignment.objects.get(task_product_id=product)
        self.assertIn(row.purchaser_user_id, ['buyer2', 'manager'])
        self.assertIsNone(row.received_at)
        self.assertEqual(row.signature_purchaser_user_id, 'buyer')
        self.assertEqual(self.task(task['id'])['sourceSignature'], task['sourceSignature'])

    def test_composite_ledger_fk_rejects_cross_ledger_reference(self):
        self.demand()
        task = ProcurementTask.objects.get()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TaskSource.objects.filter(task=task).update(ledger=self.other)
                with connection.cursor() as cursor:
                    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        self.assertEqual(task.sources.get().ledger_id, self.ledger.pk)

    def test_task_source_triple_and_quantity_constraints(self):
        first = self.received_task()
        second = self.received_task()
        source = TaskProductSource.objects.filter(task_id=first["id"]).get()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TaskProductSource.objects.filter(pk=source.pk).update(
                    task_id=second["id"]
                )
                with connection.cursor() as cursor:
                    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TaskProductSource.objects.filter(pk=source.pk).update(quantity=-1)

    def test_contract_snapshot_cannot_be_mutated(self):
        order = self.generated()
        from ..purchases.models import PurchaseContractVersion

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PurchaseContractVersion.objects.filter(
                    pk=order["generatedContractId"]
                ).update(header_snapshot={"changed": True})

    def test_concurrent_intake_approval_only_one_wins(self):
        from ..tasks.services import review_task

        doc = self.demand()
        task = self.task(doc["taskIds"][0])
        data = {
            "expectedVersion": task["version"],
            "sourceSignature": task["sourceSignature"],
            "decision": "approve",
            "ownerUserId": "buyer",
            "assignments": [
                {"productId": p["id"], "purchaserUserId": "buyer"}
                for p in task["products"]
            ],
            "note": "",
        }
        results = self.race(
            [
                lambda: review_task(self.ctx("manager"), task["id"], data),
                lambda: review_task(self.ctx("manager2"), task["id"], data),
            ]
        )
        self.assertCountEqual(results, ["ok", "VERSION_CONFLICT"])

    def test_concurrent_allocation_cannot_overbook_task(self):
        from ..purchases.services import allocate
        from decimal import Decimal

        task = self.received_task()
        first = self.purchase()
        second = self.purchase()

        def command(order, qty):
            return {
                "expectedVersion": order["version"],
                "items": [
                    {
                        "orderLineId": order["lines"][0]["id"],
                        "taskId": task["id"],
                        "taskProductId": task["products"][0]["id"],
                        "quantity": Decimal(qty),
                        "allocationKind": "task",
                    }
                ],
            }

        results = self.race(
            [
                lambda: allocate(self.ctx("buyer"), first["id"], command(first, "6")),
                lambda: allocate(self.ctx("buyer"), second["id"], command(second, "5")),
            ]
        )
        self.assertEqual(results.count("ok"), 1)
        self.assertIn("DEMAND_EXCEEDED", results)
        self.assertLessEqual(
            sum(PurchaseAllocation.objects.values_list("quantity", flat=True)), 10
        )

    def test_concurrent_returns_do_not_exceed_abnormal_quota(self):
        from decimal import Decimal
        from ..purchases.return_services import request_return

        order = self.ordered()
        self.warehouse(order)
        data = {
            "expectedVersion": order["version"],
            "orderLineId": order["lines"][0]["id"],
            "quantity": Decimal("3"),
            "reason": "异常",
            "issueDescription": "",
        }
        results = self.race(
            [
                lambda: request_return(self.ctx("buyer"), order["id"], data),
                lambda: request_return(self.ctx("buyer"), order["id"], data),
            ]
        )
        self.assertEqual(results.count("ok"), 1)
        self.assertLessEqual(
            sum(ReturnRequest.objects.values_list("quantity", flat=True)), 4
        )

    def test_snapshot_concurrent_replay_and_old_version_order(self):
        from django.utils import timezone

        payload = {
            "ledgerId": str(self.ledger.pk),
            "itemId": str(self.item.pk),
            "sourceApp": "warehouse",
            "warehouseExternalId": "W",
            "warehouseName": "主仓",
            "qualifiedOnHand": "20",
            "asOf": timezone.now().isoformat(),
        }
        row = {
            "kind": "inventory",
            "key": source_key("inventory", payload),
            "revision": 2,
            "payload": payload,
        }
        results = self.race(
            [
                lambda: import_snapshots(self.ctx(), [row], apply=True),
                lambda: import_snapshots(self.ctx(), [row], apply=True),
            ]
        )
        self.assertEqual(results, ["ok", "ok"])
        row["revision"] = 1
        row["payload"] = {**payload, "qualifiedOnHand": "999"}
        result = import_snapshots(self.ctx(), [row], apply=True)
        self.assertEqual(result[0]["result"], "ignoredOlder")
        from ..inventory.models import InventorySnapshot

        self.assertEqual(
            InventorySnapshot.objects.get(is_current=True).qualified_on_hand, 20
        )

    def test_upgrade_from_0001_preserves_both_platform_tables(self):
        self.prepare_permission_migration_baseline()
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes("procurement_management_api")
        try:
            executor.migrate([("procurement_management_api", "0001_initial")])
            old = executor.loader.project_state(
                [("procurement_management_api", "0001_initial")]
            ).apps
            Rule = old.get_model("procurement_management_api", "AppPermissionRule")
            Revision = old.get_model(
                "procurement_management_api", "AppConfigurationRevision"
            )
            rule = Rule.objects.create(
                permission="admin",
                scope_type="employee",
                target_id="legacy",
                target_name="原管理员",
            )
            Revision.objects.create(key="legacy", revision=7)
            MigrationExecutor(connection).migrate(latest)
            from ..models import AppPermissionRule

            self.assertEqual(
                AppPermissionRule.objects.get(pk=rule.pk).target_id, "legacy"
            )
            self.assertEqual(
                AppConfigurationRevision.objects.get(key="legacy").revision, 7
            )
        finally:
            MigrationExecutor(connection).migrate(latest)

    def test_concurrent_source_edit_and_approval_cannot_leave_stale_approval(self):
        from ..tasks.services import review_task
        from ..demands.services import save_demand
        from ..demands.serializers import DemandUpdate

        doc = self.demand()
        task = self.task(doc["taskIds"][0])
        approve = {
            "expectedVersion": task["version"],
            "sourceSignature": task["sourceSignature"],
            "decision": "approve",
            "ownerUserId": "buyer",
            "assignments": [
                {"productId": p["id"], "purchaserUserId": "buyer"}
                for p in task["products"]
            ],
            "note": "",
        }
        parser = DemandUpdate(
            data=self.demand_payload(expectedVersion=doc["version"], title="修改来源")
        )
        parser.is_valid(raise_exception=True)
        results = self.race(
            [
                lambda: review_task(self.ctx(), task["id"], approve),
                lambda: save_demand(self.ctx(), parser.validated_data, doc["id"]),
            ]
        )
        self.assertIn("ok", results)
        self.assertTrue(set(results) <= {"ok", "VERSION_CONFLICT"})
        current = ProcurementTask.objects.get(pk=task["id"])
        self.assertEqual(current.status, "pending_review")
        self.assertFalse(current.reviews.filter(status="approved").exists())
