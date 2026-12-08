from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase
from django.urls import resolve
from django.utils import timezone
from rest_framework.test import APIRequestFactory
from ..catalogs.models import Ledger, Item, ProductSeries, Supplier, SupplierLedgerProfile
from ..access.models import BusinessRoleRule
from ..models import AppPermissionRule
from ..shared.serializers import wire

PREFIX = "/api/procurement-management/"
USERS = {
    "manager": "manager",
    "manager2": "manager",
    "buyer": "purchaser",
    "buyer2": "purchaser",
    "handler": "handler",
    "sales": "sales",
    "production": "production",
    "finance": "finance",
    "supervisor": "supervisor",
}


def organization():
    departments = [
        {"deptId": 1, "name": "总部", "parentDeptId": None},
        {"deptId": 2, "name": "采购部", "parentDeptId": 1},
        {"deptId": 3, "name": "业务部", "parentDeptId": 1},
    ]
    employees = [
        {
            "userId": u,
            "name": u,
            "rawName": u,
            "status": "active",
            "accountStatus": "enabled",
            "departmentIds": [2 if r in ["manager", "purchaser"] else 3],
            "departments": [{"deptId": 2 if r in ["manager", "purchaser"] else 3}],
        }
        for u, r in {**USERS, "outsider": "", "admin": ""}.items()
    ]
    return departments, employees, 10


def create_rules():
    AppPermissionRule.objects.bulk_create([
        AppPermissionRule(permission="admin", scope_type="employee", target_id=user,
                          target_name=user) for user in ("manager", "manager2")
    ])
    BusinessRoleRule.objects.bulk_create([
        BusinessRoleRule(role="supervisor" if user in {"finance", "supervisor"} else "purchaser", scope_type="employee", target_id=user,
                         target_name=user, created_by_user_id="manager")
        for user in USERS if user not in {"manager", "manager2"}
    ])


def fixtures():
    ledger = Ledger.objects.create(
        code="MJ", name="测试账套", subject_id="17", created_by_user_id="manager"
    )
    other = Ledger.objects.create(
        code="OTHER", name="另一账套", subject_id="18", created_by_user_id="manager"
    )
    series = ProductSeries.objects.create(
        code="TEST-SERIES", name="测试系列", default_purchaser_user_id="buyer", created_by_user_id="manager"
    )
    item = Item.objects.create(
        series=series,
        code="ITEM-1",
        name="测试物料",
        unit="件",
        kind="finished",
        default_supply="buy",
        created_by_user_id="manager",
    )
    supplier = Supplier.objects.create(
        code="SUP", name="测试供应商", created_by_user_id="manager"
    )
    profile = SupplierLedgerProfile.objects.create(
        ledger=ledger, supplier=supplier, created_by_user_id="manager"
    )
    return ledger, other, item, profile


def configure_category_purchaser(series, user_id):
    """Give isolated fixtures an explicit source category; never configure series rules."""
    from ..settings.models import GlobalProcurementSettings
    from ..settings.defaults import default_data
    from ..settings.resolver import invalidate_read_cache
    if not series.source_category_id:
        series.source_category_id = 1_000_000_000 + series.pk.int % 1_000_000_000
    series.source_category_level = 3
    series.save(update_fields=["source_category_id", "source_category_level"])
    settings, _ = GlobalProcurementSettings.objects.get_or_create(key="global", defaults={"data": default_data(), "created_by_user_id": "test"})
    rules = settings.data.setdefault("productRules", {}).setdefault("categoryPurchasers", [])
    rules[:] = [row for row in rules if (row["categoryId"], row["level"]) != (series.source_category_id, 3)]
    if user_id:
        rules.append({"categoryId": series.source_category_id, "level": 3, "userId": user_id})
    settings.save(update_fields=["data"])
    invalidate_read_cache()


class ProcurementMixin:
    def setUp(self):
        # Migration initialization audit is outside each isolated business scenario.
        from ..audit.models import BusinessAction
        BusinessAction.objects.filter(action__in=["settings_scope_reset", "two_level_permissions_conversion", "series_purchaser_rules_removed"]).delete()
        self.factory = APIRequestFactory()
        self.org_patch = patch(
            "procurement_management_api.access.queries.get_auth_organization_snapshot",
            return_value=organization(),
        )
        self.org_patch.start()
        self.addCleanup(self.org_patch.stop)
        self.subject_patch = patch(
            "procurement_management_api.catalogs.import_services.company_subject",
            side_effect=lambda x: {"id": int(x), "name": "测试主体"},
        )
        self.subject_patch.start()
        self.addCleanup(self.subject_patch.stop)
        from ..models import AppConfigurationRevision

        for key in ["business-roles", "snapshot-imports", "workspace-preferences"]:
            revision, _ = AppConfigurationRevision.objects.get_or_create(key=key)
            revision.revision = 1
            revision.save()
        create_rules()
        self.ledger, self.other, self.item, self.profile = fixtures()
        from .parts_warehouse import PartsWarehouse
        self.default_warehouse = PartsWarehouse(self.ledger, lambda: Item.objects.filter(enabled=True).order_by('created_at', 'pk'))
        stock_patch = patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=self.default_warehouse.page)
        stock_patch.start()
        self.addCleanup(stock_patch.stop)
        from .reservation_warehouse import ReservationWarehouse
        self.reservation_warehouse = ReservationWarehouse(self.default_warehouse)
        for method in ('command', 'facts'):
            mock = patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.' + method,
                side_effect=getattr(self.reservation_warehouse, method))
            mock.start()
            self.addCleanup(mock.stop)
        # Explicit test configuration: production deliberately resets series defaults.
        from ..settings.models import GlobalProcurementSettings
        from ..settings.defaults import default_data
        settings, _ = GlobalProcurementSettings.objects.get_or_create(key="global", defaults={"data": default_data(), "created_by_user_id": "test"})
        configure_category_purchaser(self.item.series, "buyer")


    @property
    def due(self):
        return (timezone.localdate() + timedelta(days=7)).isoformat()

    def api(
        self,
        method,
        path,
        data=None,
        *,
        user="manager",
        status=200,
        actor=None,
        system_admin=False,
    ):
        url = PREFIX + path
        request = getattr(self.factory, method.lower())(
            url, data=wire(data or {}), format="json"
        )
        request.auth_user_id = user
        request.auth_user_name = user
        request.auth_actor_user_id = actor or user
        request.auth_is_proxy = bool(actor and actor != user)
        request.auth_can_use_system_admin = system_admin
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(
            response.status_code, status, getattr(response, "data", response)
        )
        import json
        return response.data if hasattr(response, "data") else json.loads(response.content)

    def demand_payload(self, **overrides):
        result = {
            "ledgerId": str(self.ledger.pk),
            "kind": "internal",
            "title": "内部需求",
            "requesterUserId": "sales",
            "handlerUserId": "handler",
            "requestedDueDate": self.due,
            "lines": [
                {
                    "itemId": str(self.item.pk),
                    "itemName": self.item.name,
                    "unit": "件",
                    "quantity": "10",
                }
            ],
        }
        result.update(overrides)
        return result

    def demand(self, **overrides):
        return self.api(
            "post", "demands", self.demand_payload(**overrides), status=201
        )["item"]

    def task(self, task_id):
        return self.api("get", f"tasks/{task_id}")["item"]

    def approved_task(self):
        doc = self.demand()
        task = self.task(doc["taskIds"][0])
        payload = {
            "expectedVersion": task["version"],
            "sourceSignature": task["sourceSignature"],
            "decision": "approve",
            "assignments": [
                {"productId": p["id"], "purchaserUserId": "buyer"}
                for p in task["products"]
            ],
        }
        return self.api("post", f"tasks/{task['id']}/review", payload)["item"]

    def received_task(self):
        task = self.approved_task()
        return self.api(
            "post",
            f"tasks/{task['id']}/receive",
            {
                "expectedVersion": task["version"],
                "sourceSignature": task["sourceSignature"],
                "confirmedDeliveryDate": self.due,
            },
            user="buyer",
        )["item"]

    def legacy_stock_registration(self, task, quantity='8', *, completed=False, note='', split_key=''):
        """Persist an old local-only record without bypassing today's public API."""
        from ..tasks.models import TaskPreparationRegistration, TaskNodeRecord
        node = TaskNodeRecord.objects.create(ledger_id=task['ledgerId'], task_id=task['id'],
            node_id='purchase', kind='preparation', created_by_user_id='buyer')
        row = TaskPreparationRegistration.objects.create(ledger_id=task['ledgerId'], task_id=task['id'],
            task_product_id=task['products'][0]['id'], split_key=split_key, action='stock', quantity=quantity,
            registered_date=self.due, handler_user_id='buyer', note=note, details={'completed': completed},
            node_record=node, created_by_user_id='buyer')
        node.result_object = {'registrationId': str(row.pk)}
        node.save(update_fields=['result_object'])
        return row

    def purchase_payload(self, **overrides):
        result = {
            "ledgerId": str(self.ledger.pk),
            "kind": "purchase",
            "purpose": "independent",
            "supplierProfileId": str(self.profile.pk),
            "buyerUserId": "buyer",
            "approverUserId": "manager",
            "requiredDate": self.due,
            "header": {"settlementTerms": "到货后付款"},
            "lines": [
                {
                    "itemId": str(self.item.pk),
                    "itemName": self.item.name,
                    "unit": "件",
                    "quantity": "10",
                    "unitPrice": "12.3456",
                }
            ],
        }
        result.update(overrides)
        return result

    def purchase(self):
        return self.api(
            "post", "purchases", self.purchase_payload(), user="buyer", status=201
        )["item"]

    def generated(self, order=None):
        order = order or self.purchase()
        return self.api(
            "post",
            f"purchases/{order['id']}/generate-contract",
            {"expectedVersion": order["version"]},
            user="buyer",
        )["item"]

    def submitted(self, order=None):
        order = self.generated(order)
        return self.api(
            "post",
            f"purchases/{order['id']}/submit",
            {
                "expectedVersion": order["version"],
                "contractId": order["generatedContractId"],
            },
            user="buyer",
        )["item"]

    def ordered(self):
        order = self.submitted()
        order = self.api(
            "post",
            f"purchases/{order['id']}/review",
            {
                "expectedVersion": order["version"],
                "contractId": order["generatedContractId"],
                "decision": "approve",
            },
        )["item"]
        return self.api(
            "post",
            f"purchases/{order['id']}/order",
            {
                "expectedVersion": order["version"],
                "contractId": order["generatedContractId"],
            },
            user="buyer",
        )["item"]

    def prepare_permission_migration_baseline(self):
        # Historical schema tests create business grants after database setup.
        # Capture that fixture as the deployment baseline before reversing the
        # unrelated, guarded permission conversion migration.
        from importlib import import_module
        from types import SimpleNamespace
        from django.apps import apps
        from django.db import connection
        # These schema-reversal fixtures represent the old deployment, which
        # predates supervisor grants. Real permission rollback stays guarded.
        BusinessRoleRule.objects.filter(role="supervisor").delete()
        conversion = import_module("procurement_management_api.migrations.0069_merge_business_roles")
        conversion.forwards(apps, SimpleNamespace(connection=connection))

    def ctx(self, user="manager", actor=None):
        from ..access.queries import AccessContext, roles_for

        deps, employees, revision = organization()
        return AccessContext(
            user,
            actor or user,
            bool(actor and actor != user),
            False,
            roles_for(user, deps, employees),
            deps,
            employees,
            revision,
        )

    def warehouse(
        self,
        order,
        *,
        revision=1,
        received="10",
        abnormal="4",
        qualified="6",
        as_of=None,
        apply=True,
    ):
        from ..shared.imports import import_snapshots

        row = {
            "kind": "warehouse",
            "key": order["lines"][0]["id"],
            "revision": revision,
            "payload": {
                "ledgerId": str(self.ledger.pk),
                "orderLineId": order["lines"][0]["id"],
                "sourceApp": "warehouse-management",
                "externalId": "receipt-1",
                "receivedQuantity": received,
                "inspectedQuantity": received,
                "qualifiedQuantity": qualified,
                "abnormalQuantity": abnormal,
                "status": "partial",
                "asOf": (as_of or timezone.now()).isoformat(),
            },
        }
        import_snapshots(self.ctx(), [row], apply=apply)
        return row


class ProcurementTests(ProcurementMixin, TestCase):
    pass
