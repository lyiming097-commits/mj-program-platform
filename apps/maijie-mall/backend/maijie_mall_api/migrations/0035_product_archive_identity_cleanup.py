from __future__ import annotations

import re

from django.db import migrations


LEGACY_INTERNAL_CODE = re.compile(r"^(?:SRC|PROD)-", re.IGNORECASE)


def _text(value):
    return str(value or "").strip()


def normalize_product_archive_identity(apps, schema_editor):
    Product = apps.get_model("maijie_mall_api", "Product")
    rows = list(Product.objects.order_by("id"))
    grouped = {}
    updates = []
    for row in rows:
        raw_archive_id = row.source_product_id
        archive_id = None
        if raw_archive_id is not None:
            archive_id = abs(int(raw_archive_id))
            if archive_id <= 0:
                archive_id = None
            else:
                grouped.setdefault(archive_id, []).append((row, int(raw_archive_id)))

        kingdee_code = _text(row.kingdee_code)
        legacy_code = _text(row.source_product_code)
        if not kingdee_code and legacy_code and not LEGACY_INTERNAL_CODE.match(legacy_code):
            kingdee_code = legacy_code[:128]
        row.source_product_id = archive_id
        row.kingdee_code = kingdee_code
        updates.append(row)

    # Older sync jobs could persist a negative archive id.  When both signs
    # exist for one id, keep the positive/canonical row and detach the other
    # row instead of aborting the whole deployment on the unique constraint.
    winners = {}
    for archive_id, candidates in grouped.items():
        winner = min(
            candidates,
            key=lambda item: (
                0 if item[1] > 0 else 1,
                -(item[0].source_updated_at.timestamp() if item[0].source_updated_at else 0),
                item[0].pk,
            ),
        )[0]
        winners[archive_id] = winner.pk

    for row in updates:
        archive_id = row.source_product_id
        if archive_id is not None and winners.get(archive_id) != row.pk:
            row.source_product_id = None

    for row in updates:
        row.save(update_fields=["source_product_id", "kingdee_code"])


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0034_solution_auxiliary_fees"),
    ]

    operations = [
        migrations.RunPython(normalize_product_archive_identity, migrations.RunPython.noop),
        migrations.RenameField(
            model_name="product",
            old_name="source_product_id",
            new_name="product_archive_id",
        ),
        migrations.RenameField(
            model_name="product",
            old_name="source_updated_at",
            new_name="archive_updated_at",
        ),
        migrations.RenameField(
            model_name="product",
            old_name="source_synced_at",
            new_name="archive_synced_at",
        ),
        migrations.RemoveField(
            model_name="product",
            name="source_product_code",
        ),
        migrations.RenameField(
            model_name="product",
            old_name="discount_source_product",
            new_name="discount_origin_product",
        ),
    ]
