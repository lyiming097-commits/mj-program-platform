"""Run inside either backend: python /tmp/consolidation_snapshot.py > snapshot.json.

Read-only, repeatable-read snapshot. Never exports framework/session tables.
The output contains personal/business data: keep it in a private backup directory.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")
import django
django.setup()
from django.apps import apps
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from datetime import date, datetime, time


class SnapshotEncoder(DjangoJSONEncoder):
    def default(self, value):
        if isinstance(value, (date, datetime, time)):
            return value.isoformat()
        return super().default(value)


def digest_file(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot():
    label = "after_sales_2_api" if apps.is_installed("after_sales_2_api") else "after_sales_api"
    result = {"format": 1, "source": label, "tables": {}, "files": {}}
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        for model in apps.get_app_config(label).get_models():
            table = model._meta.db_table
            if table.startswith("consolidation_"):
                continue
            fields = list(model._meta.concrete_fields)
            high_water = 0
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_get_serial_sequence(%s, %s)", [table, "id"])
                    sequence = cursor.fetchone()[0]
                    if sequence:
                        cursor.execute("SELECT last_value FROM " + ".".join(connection.ops.quote_name(x) for x in sequence.split(".")))
                        high_water = cursor.fetchone()[0]
            result["tables"][table] = {
                "high_water_id": high_water,
                "fields": {f.attname: {
                    "type": f.get_internal_type(),
                    "relation": f.related_model._meta.db_table if f.is_relation else None,
                } for f in fields},
                "rows": list(model.objects.order_by("pk").values(*[f.attname for f in fields])),
            }
        for item in result["tables"]["private_attachments"]["rows"]:
            name = item["file"]
            path = (Path(settings.MEDIA_ROOT) / name).resolve()
            if not path.is_relative_to(Path(settings.MEDIA_ROOT).resolve()):
                raise RuntimeError("Attachment path escapes MEDIA_ROOT")
            result["files"][name] = {"size": path.stat().st_size, "sha256": digest_file(path)}
            if path.stat().st_size != item["size"]:
                raise RuntimeError("Attachment size mismatch: " + name)
    return result


if __name__ == "__main__":
    json.dump(snapshot(), sys.stdout, cls=SnapshotEncoder, ensure_ascii=False, sort_keys=True)
