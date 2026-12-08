"""Track and remove only the dedicated development ledger and its owned records."""
from pathlib import Path
from copy import deepcopy
from types import SimpleNamespace

from django.apps import apps
from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.models import Q

from ...attachments.models import Attachment
from ...attachments.storage import cleanup_files
from ...audit.services import log
from ...catalogs.models import Ledger
from ...models import AppConfigurationRevision
from ...settings.services import _lock_global
from ...settings.resolver import invalidate_read_cache
from ...shared.snapshot_models import ImportedSnapshot
from ..sample_categories import sample_category_id
from .common import DATASET, LEDGER_CODE, identity, require_development


def manifest():
    return ImportedSnapshot.objects.filter(kind="developmentDataset", source_key=DATASET).first()


def lock():
    AppConfigurationRevision.objects.get_or_create(key="snapshot-imports")
    AppConfigurationRevision.objects.select_for_update().get(key="snapshot-imports")


def owned():
    from ...supplier_relations.supply_models import SupplierSupply
    derived_supplies = SupplierSupply.objects.filter(supplier__created_by_user_id=DATASET,
        source__in=["order", "history"], updated_by_user_id="")
    derived_ids = list(derived_supplies.values_list("pk", flat=True))
    result = {}
    for model in apps.get_app_config("procurement_management_api").get_models():
        fields = {field.attname for field in model._meta.concrete_fields}
        query = Q(pk__in=[])
        if "ledger_id" in fields:
            query |= Q(ledger_id=identity("ledger"))
        if model is Ledger:
            query |= Q(pk=identity("ledger"), code=LEDGER_CODE, created_by_user_id=DATASET)
        if model._meta.model_name in {"supplier", "productseries", "businessrolerule", "item"}:
            query |= Q(created_by_user_id=DATASET)
        if model._meta.model_name in {"commercelinemapping", "commercedelivery", "commercereturn"}:
            query |= Q(source__ledger_id=identity("ledger"))
        if model._meta.model_name == "commercecommand":
            query |= Q(task__ledger_id=identity("ledger"))
        if model is SupplierSupply:
            query |= Q(pk__in=derived_ids)
        if model._meta.model_name == "businessaction":
            query |= Q(object_type="supplier_supply", object_id__in=derived_ids)
        if model is ImportedSnapshot:
            query |= Q(payload__ledgerId=str(identity("ledger"))) | Q(kind="developmentDataset", source_key=DATASET)
        ids = list(model.objects.filter(query).values_list("pk", flat=True))
        if ids:
            result[model] = ids
    return result


def check_references(rows):
    for parent, ids in rows.items():
        for relation in parent._meta.related_objects:
            child = relation.related_model
            if child.objects.filter(**{relation.field.attname + "__in": ids}).exclude(pk__in=rows.get(child, [])).exists():
                raise CommandError(f"联调资料已被非联调记录引用，未清理：{parent._meta.model_name} / {child._meta.model_name}")


@transaction.atomic
def cleanup(*, apply=False):
    require_development()
    lock()
    state = manifest()
    if not state:
        return {"dataset": DATASET, "applied": False, "records": 0}
    Ledger.objects.select_for_update().get(pk=identity("ledger"), code=LEDGER_CODE, created_by_user_id=DATASET)
    rows = owned()
    check_references(rows)
    report = {model._meta.model_name: len(ids) for model, ids in rows.items()}
    if not apply:
        return {"dataset": DATASET, "applied": False, "records": sum(report.values()), "counts": report}
    paths = [Path(settings.MEDIA_ROOT) / key for key in Attachment.objects.filter(ledger_id=identity("ledger")).values_list("storage_key", flat=True)]
    # Ordinary commands keep history append-only. A DEBUG-only, explicitly invoked
    # teardown locks these tables while deleting only the owned IDs. PostgreSQL
    # transactionally restores triggers if any delete/constraint check fails.
    immutable = {"production_reports", "production_handoffs", "workshop_commands"}
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        if connection.vendor == "postgresql":
            # A caller may have created the fixture earlier in this transaction.
            # Flush deferred FK events before changing table trigger metadata.
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute("SET CONSTRAINTS ALL DEFERRED")
            for model in rows:
                if model._meta.db_table in immutable:
                    cursor.execute(f"ALTER TABLE {quote(model._meta.db_table)} DISABLE TRIGGER pm_ws_immutable")
        for model, ids in rows.items():
            model.objects.filter(pk__in=ids)._raw_delete(using=connection.alias)
        if connection.vendor == "postgresql":
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            for model in rows:
                if model._meta.db_table in immutable:
                    cursor.execute(f"ALTER TABLE {quote(model._meta.db_table)} ENABLE TRIGGER pm_ws_immutable")
            cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    settings_row = _lock_global()
    if settings_row:
        before = deepcopy(settings_row.data)
        rules = settings_row.data.get("productRules", {}).get("categoryPurchasers", [])
        settings_row.data.setdefault("productRules", {})["categoryPurchasers"] = [
            row for row in rules if (row["level"], row["categoryId"]) != (3, sample_category_id(identity("series")))]
        settings_row.row_version += 1
        settings_row.save()
        invalidate_read_cache()
        actor = SimpleNamespace(user_id=DATASET, actor_user_id=DATASET, is_proxy=False)
        log(actor, settings_row, "development-dataset-cleanup", {
            "developmentDataset": DATASET, "before": before, "after": settings_row.data})
    revision, _ = AppConfigurationRevision.objects.get_or_create(key="business-roles")
    revision.revision += 1
    revision.save()
    transaction.on_commit(lambda: cleanup_files(paths))
    return {"dataset": DATASET, "applied": True, "records": sum(report.values()), "counts": report}
