"""Explicit local reset and owned-record cleanup; no cross-database access."""

import hashlib
import json
from django.apps import apps
from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection, transaction

KEEP = {
    "warehousecompany",
    "apppermissionrule",
    "appconfigurationrevision",
    "warehouseuserpreference",
    "barcoderule",
    "materialcategory",
    "warehouse",
    "warehouselocation",
    "warehouseparameter",
    "inventoryqueryfield",
    "movementlistfield",
    "dashboardwidget",
    "procurementconnection",
}
CLEAR = {
    "catalogmaterialbinding",
    "catalogsyncstate",
    "procurementfinishedinbound",
    "procurementproductionbinding",
    "reservationrequisitionbinding",
    "barcodelabel",
    "barcodelabelwarehousescope",
    "material",
    "materialcompanyprofile",
    "materialtreerelation",
    "productiontask",
    "productionoutputline",
    "productionfeedingline",
    "purchaseorder",
    "purchaseorderline",
    "purchaseorderwarehousescope",
    "salesrequest",
    "salesrequestline",
    "salesrequestapproval",
    "outsourcedorder",
    "outsourcedorderline",
    "outsourcedfeedingline",
    "salesdeliverypush",
    "salesdeliverypushline",
    "inventoryadjustment",
    "inventoryadjustmentline",
    "inventorylot",
    "inventorybalance",
    "initialstockimport",
    "initialstockimportrow",
    "inventoryledgerentry",
    "stockreservationcommand",
    "stockreservation",
    "stockreservationallocation",
    "stockreservationevent",
    "inventorycount",
    "inventorycountline",
    "inventorycountevent",
    "inboundorder",
    "inboundorderline",
    "inboundputawayassignment",
    "inboundorderevent",
    "outboundorder",
    "outboundorderline",
    "outboundorderevent",
    "productionrequisition",
    "productionrequisitionline",
    "productionrequisitionevent",
    "transferorder",
    "transferorderline",
    "transferorderevent",
    "purchasereturn",
    "purchasereturnline",
    "purchasereturnevent",
    "procurementmaterialbinding",
    "procurementsourcebinding",
    "procurementoutbox",
    "procurementreadfact",
    "procurementreadsnapshot",
    "procurementinventorysnapshot",
    "procurementreadsnapshotrow",
    "procurementinventorysnapshotrow",
}


def models():
    rows = [
        m
        for m in apps.get_models(include_auto_created=True)
        if m._meta.app_label.startswith("warehouse_")
        and m._meta.managed
        and not m._meta.proxy
    ]
    unknown = {m._meta.model_name for m in rows} - KEEP - CLEAR
    if unknown:
        raise CommandError("未声明清理策略的模型：" + ",".join(sorted(unknown)))
    return rows


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()


def retained():
    result = {}
    for model in models():
        if model._meta.model_name not in KEEP:
            continue
        result[model._meta.db_table] = {}
        for row in model.objects.order_by("pk").values():
            if model._meta.model_name == "procurementconnection":
                for field in (
                    "checkpoint",
                    "window_since",
                    "window_until",
                    "cursor",
                    "last_full_at",
                    "last_success_at",
                    "last_error",
                    "lease_owner",
                    "lease_until",
                    "retry_requested",
                    "window_full",
                    "updated_at",
                ):
                    row.pop(field, None)
            result[model._meta.db_table][str(row[model._meta.pk.attname])] = digest(row)
    return result


def records():
    return {
        m._meta.db_table: [
            str(pk) for pk in m.objects.order_by("pk").values_list("pk", flat=True)
        ]
        for m in models()
        if m._meta.model_name in CLEAR
    }


def preview():
    require_local()
    rows = {
        m._meta.db_table: list(m.objects.order_by("pk").values())
        for m in models()
        if m._meta.model_name in CLEAR
    }
    result = {
        "deleteCounts": {k: len(v) for k, v in rows.items()},
        "preserved": retained(),
    }
    result["planHash"] = digest({"records": rows, "preserved": result["preserved"]})
    return result


def require_local():
    if not settings.DEBUG or connection.vendor != "postgresql":
        raise CommandError("清理仅允许 DEBUG PostgreSQL 开发环境")


@transaction.atomic
def reset(expected):
    require_local()
    rows = models()
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = '5s'")
        cursor.execute(
            "LOCK TABLE "
            + ",".join(quote(m._meta.db_table) for m in rows)
            + " IN EXCLUSIVE MODE"
        )
        report = preview()
        if expected != report["planHash"]:
            raise CommandError("清理预览已变化，拒绝执行")
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        # No CASCADE, no sequence restart: an undeclared FK must fail the transaction.
        cursor.execute(
            "TRUNCATE TABLE "
            + ",".join(
                quote(m._meta.db_table) for m in rows if m._meta.model_name in CLEAR
            )
        )
        cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    return report


@transaction.atomic
def cleanup(owned):
    require_local()
    all_models = {m._meta.db_table: m for m in models()}
    if any(
        table not in all_models or all_models[table]._meta.model_name not in CLEAR
        for table in owned
    ):
        raise CommandError("清理包含未授权的表")
    # Never follow references into records created manually after initialization.
    for table, ids in owned.items():
        model = all_models[table]
        for rel in model._meta.related_objects:
            if (
                rel.related_model.objects.filter(**{rel.field.attname + "__in": ids})
                .exclude(pk__in=owned.get(rel.related_model._meta.db_table, []))
                .exists()
            ):
                raise CommandError("联调记录被其他记录引用，拒绝清理：" + table)
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute("SET CONSTRAINTS ALL DEFERRED")
        for table, ids in owned.items():
            all_models[table].objects.filter(pk__in=ids)._raw_delete(
                using=connection.alias
            )
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        # Restore the platform's initially-deferred constraint policy for callers.
        cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    return {"deleted": {k: len(v) for k, v in owned.items()}}
