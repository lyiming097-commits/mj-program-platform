"""Full import rehearsal; hard guard against using any production database."""
import argparse
import csv
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")
import django
django.setup()

from django.apps import apps
from django.db import connection, transaction
from procurement_management_api.access.queries import AccessContext
from procurement_management_api.catalogs.models import Supplier, Item
from procurement_management_api.shared.errors import DomainError
from procurement_management_api.shared.services import signature, touch
from procurement_management_api.supplier_relations.supply_imports import apply_import, projection, undo_import
from procurement_management_api.supplier_relations.supply_models import SupplierSupply, SupplierSupplyCommand


def fingerprint():
    excluded = {"supplier_supplies", "supplier_supply_commands", "business_actions", "warehouse_stock_rows", "warehouse_sync_pages"}
    result = {}
    for model in apps.get_app_config("procurement_management_api").get_models():
        table = model._meta.db_table
        if table not in excluded:
            result[table] = signature(list(model.objects.order_by("pk").values()))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    assert connection.vendor == "postgresql" and connection.settings_dict["NAME"] == "procurement_materials_rehearsal", "只能使用专用隔离演练数据库"
    backup = Path(__file__).resolve().parents[4] / "backups"
    assert args.output_dir.resolve().is_relative_to(backup.resolve()), "证据只允许写入备份盘"
    manifest = json.loads(args.manifest.read_text())
    actor = "022828331918845033"
    # Explicit fixture authority on an isolated production clone. The real command
    # obtains a fresh Auth snapshot and verifies the existing administrator grant.
    ctx = AccessContext(actor, actor, False, False, frozenset({"admin"}), [], [], 0)
    assert SupplierSupply.objects.count() == 0
    protected = fingerprint()
    with transaction.atomic():
        plan = projection(ctx, manifest)
        assert plan["statistics"] == {"sourceRows": 2606, "relations": 1816, "suppliers": 309,
                                      "referencePriceReady": 1804, "referencePriceConflict": 12, "zeroReferencePrice": 24,
                                      "linked": 769, "pending": 1047}, plan["statistics"]
        result = apply_import(ctx, manifest, plan["projectionDigest"])
        assert result == apply_import(ctx, manifest, "replay")
        assert SupplierSupply.objects.count() == 1816
        assert SupplierSupply.objects.filter(is_preferred=True).count() == 0
        assert fingerprint() == protected
        conflict = {**manifest, "fileDigest": "b" * 64}
        try:
            with transaction.atomic():
                projection(ctx, conflict)
        except DomainError as error:
            assert error.status == 409
        else:
            raise AssertionError("同一来源关系的其他批次必须整批拒绝")
        changed = SupplierSupply.objects.filter(item__isnull=True).first()
        changed.note = "隔离模拟后续维护"; touch(changed, ctx)
        undone = undo_import(ctx, result["batchId"])
        assert len(undone["removedIds"]) == 1815 and len(undone["preserved"]) == 1
        assert SupplierSupply.objects.get().pk == changed.pk
        assert undo_import(ctx, result["batchId"]) == undone
        assert fingerprint() == protected
        transaction.set_rollback(True)
    assert SupplierSupply.objects.count() == 0 and SupplierSupplyCommand.objects.count() == 0
    assert fingerprint() == protected
    with transaction.atomic():
        try:
            with patch("procurement_management_api.supplier_relations.supply_imports.log", side_effect=RuntimeError("isolated forced failure")):
                apply_import(ctx, manifest, plan["projectionDigest"])
        except RuntimeError as error:
            assert str(error) == "isolated forced failure"
        else:
            raise AssertionError("强制失败必须触发整批回滚")
    assert SupplierSupply.objects.count() == 0 and SupplierSupplyCommand.objects.count() == 0
    assert fingerprint() == protected
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "supplier-material-mapping.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n")
    with (args.output_dir / "供应商物料关联映射.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        columns = ["id", "supplierId", "supplierCode", "supplierName", "code", "unit", "kind", "itemId", "referencePrice", "referencePriceDate", "sourceLines"]
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore"); writer.writeheader()
        writer.writerows({**mapping, "sourceLines": ",".join(map(str,mapping["sourceLines"]))} for mapping in plan["mappings"])
    evidence = {"statistics": plan["statistics"], "manifestDigest": plan["manifestDigest"], "projectionDigest": plan["projectionDigest"],
                "fullImport": True, "replay": True, "duplicateConflictRejected": True, "undoPreservesSubsequentChanges": True,
                "forcedFailureRollback": True, "protectedTableCount": len(protected), "protectedTablesUnchanged": True,
                "allRehearsalWritesRolledBack": True, "remainingSupplies": SupplierSupply.objects.count()}
    (args.output_dir / "rehearsal-result.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
