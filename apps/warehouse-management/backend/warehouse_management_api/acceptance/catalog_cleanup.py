"""Explicit local removal of non-prototype company trees, preserving retained facts."""
import hashlib
import json

from django.apps import apps
from django.conf import settings
from django.db import connection, models, transaction

from ..application.errors import DomainError
from ..companies.integrity import balance_errors, relationship_errors
from ..companies.models import WarehouseCompany
from ..companies.scope import company_path
from ..master_data.models import Warehouse, WarehouseLocation
from .demo_catalog import demo_catalog_data


def _models():
    return sorted((model for model in apps.get_models()
                   if model._meta.app_label.startswith("warehouse_")
                   and model._meta.managed and not model._meta.proxy), key=lambda model: model._meta.db_table)


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def _audit():
    errors = relationship_errors(apps) + balance_errors(apps)
    if errors:
        raise DomainError("清理已停止：" + "；".join(errors), code="CATALOG_INTEGRITY")


def _master_updates(data):
    """Resolve stable natural keys first; never infer missing ownership or move stock."""
    specs = [
        (WarehouseCompany, data["companies"], lambda row: {"code": row["code"]}, {
            "name": "name", "short_name": "shortName", "status": "status",
        }),
        (Warehouse, data["warehouses"], lambda row: {
            "company__code": row["companyCode"], "code": row["code"],
        }, {"name": "name", "warehouse_type": "warehouseType", "location_description": "locationDescription",
            "capacity": "capacity", "manager_name": "managerName", "status": "status"}),
        (WarehouseLocation, data["locations"], lambda row: {
            "warehouse__company__code": row["companyCode"], "warehouse__code": row["warehouseCode"], "code": row["code"],
        }, {"zone": "zone", "category": "category", "carrier": "carrier", "allocation_strategy": "allocationStrategy",
            "smart_features": "smartFeatures", "picking_route": "pickingRoute", "capacity": "capacity",
            "occupied": "occupied", "status": "status"}),
    ]
    codes = [row["code"] for row in data["companies"]]
    updates, extras = [], {}
    for model, rows, lookup, mapping in specs:
        resolved = []
        for row in rows:
            instance = model.objects.filter(**lookup(row)).first()
            if instance is None:
                raise DomainError("请先初始化完整原型公司与仓库资料，再预览清理", code="CATALOG_INCOMPLETE")
            resolved.append(instance.pk)
            changes = {}
            for field, key in mapping.items():
                value = model._meta.get_field(field).to_python(row[key])
                if getattr(instance, field) != value:
                    changes[field] = value
            if changes:
                updates.append({"table": model._meta.db_table, "id": instance.pk, "fields": changes})
        path = company_path(model)
        company_ids = WarehouseCompany.objects.filter(code__in=codes).values_list("pk", flat=True)
        ids = list(model.objects.filter(**{path + "__in": company_ids}).exclude(pk__in=resolved)
                   .order_by("pk").values_list("pk", flat=True))
        if ids:
            extras[model._meta.db_table] = ids
    return updates, extras


def _plan():
    data = demo_catalog_data()
    old = list(WarehouseCompany.objects.exclude(code__in=[row["code"] for row in data["companies"]])
               .order_by("pk").values("id", "code", "name"))
    old_ids = [row["id"] for row in old]
    from ..inventory.reservations.models import StockReservation, StockReservationAllocation
    if (StockReservation.objects.filter(company_id__in=old_ids).exists()
            or StockReservationAllocation.objects.filter(balance__warehouse__company_id__in=old_ids).exists()):
        raise DomainError('待清理公司存在采购预留或领用追溯，禁止自动删除；请先人工核对', code='CATALOG_RESERVATIONS_PRESENT')
    targets = {}
    for model in _models():
        path = company_path(model)
        if path:
            query = model.objects.filter(**{path + "__in": old_ids})
        elif model._meta.model_name == "appconfigurationrevision":
            ids = [pk for pk, key in model.objects.values_list("pk", "key")
                   if len(key.split(":")) >= 3 and key.split(":")[0] == "configuration"
                   and key.split(":")[1] in {str(pk) for pk in old_ids}]
            query = model.objects.filter(pk__in=ids)
        elif model._meta.model_name == "apppermissionrule":
            continue
        elif model._meta.model_name in ('material', 'materialtreerelation', 'materialcategory', 'catalogmaterialbinding', 'catalogsyncstate'):
            continue  # Global catalog is never part of a company cleanup.
        elif model._meta.model_name in ('procurementinventorysnapshot', 'procurementinventorysnapshotrow', 'stockreservationcommand',
                'stockreservationallocation', 'stockreservationevent', 'reservationrequisitionbinding'):
            # Global read snapshots and durable command/event history are retained.
            # Company-linked reservations were checked above, never guessed/deleted.
            continue
        else:
            raise DomainError(f"未声明公司归属：{model._meta.label}，清理已停止", code="CATALOG_UNSCOPED")
        ids = list(query.order_by("pk").values_list("pk", flat=True))
        if ids:
            targets[model._meta.db_table] = ids
    updates, extras = _master_updates(data)
    for table, ids in extras.items():
        targets[table] = sorted(set(targets.get(table, []) + ids))
    # Extra prototype-company masters may be removed only if unused. Do not
    # follow such references into retained-company business history.
    for model in _models():
        for field in model._meta.fields:
            if isinstance(field, models.ForeignKey) and field.related_model._meta.db_table in extras:
                if model.objects.filter(**{field.name + "__in": extras[field.related_model._meta.db_table]}).exclude(
                    pk__in=targets.get(model._meta.db_table, [])
                ).exists():
                    raise DomainError(f"额外仓库或库位仍被 {model._meta.db_table}.{field.name} 引用，清理已停止",
                                      code="CATALOG_EXTRA_REFERENCED")
    report = {"preview": True, "prototypeCommit": data["prototypeCommit"], "companiesToDelete": old,
              "deleteCounts": {table: len(ids) for table, ids in targets.items()},
              "unusedExtraMasterIds": extras, "masterUpdates": updates}
    report["planHash"] = _hash({"report": report, "targets": targets})
    return report, targets


def _preserved_facts(targets):
    hashes = {}
    for model in _models():
        if model in (WarehouseCompany, Warehouse, WarehouseLocation):
            continue
        rows = list(model.objects.exclude(pk__in=targets.get(model._meta.db_table, []))
                    .order_by("pk").values(*[field.attname for field in model._meta.fields]))
        hashes[model._meta.db_table] = {"count": len(rows), "sha256": _hash(rows)}
    return hashes


def cleanup_demo_catalog(*, apply=False, expected_plan=None):
    if not settings.DEBUG or connection.vendor != "postgresql":
        raise DomainError("清理仅支持本地 DEBUG PostgreSQL 环境", code="LOCAL_ONLY")
    with transaction.atomic():
        if apply:
            # Block concurrent writers for the complete, brief reconciliation transaction.
            tables = ", ".join(connection.ops.quote_name(model._meta.db_table) for model in _models())
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '5s'")
                cursor.execute(f"LOCK TABLE {tables} IN EXCLUSIVE MODE")
        _audit()
        report, targets = _plan()
        if not apply:
            return report
        if not expected_plan or expected_plan != report["planHash"]:
            raise DomainError("清理范围已变化或缺少预览摘要，请重新预览", code="CATALOG_PLAN_CHANGED")
        preserved = _preserved_facts(targets)
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL DEFERRED")
            for model in _models():
                ids = targets.get(model._meta.db_table, [])
                for start in range(0, len(ids), 500):
                    batch = ids[start:start + 500]
                    placeholders = ", ".join(["%s"] * len(batch))
                    cursor.execute(f"DELETE FROM {connection.ops.quote_name(model._meta.db_table)} "
                                   f"WHERE {connection.ops.quote_name(model._meta.pk.column)} IN ({placeholders})", batch)
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        models = {model._meta.db_table: model for model in _models()}
        for update in report["masterUpdates"]:
            models[update["table"]].objects.filter(pk=update["id"]).update(**update["fields"])
        _audit()
        if preserved != _preserved_facts({}):
            raise DomainError("保留公司的业务数据摘要发生变化，整批已回滚", code="CATALOG_PRESERVATION")
        return {**report, "preview": False, "preservedTables": preserved,
                "relationshipErrors": 0, "balanceErrors": 0,
                "remaining": {"companies": WarehouseCompany.objects.count(),
                              "warehouses": Warehouse.objects.count(), "locations": WarehouseLocation.objects.count()}}
