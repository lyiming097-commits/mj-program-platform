import hashlib
import json
import re
from pathlib import Path

from django.db import migrations, models
from pypinyin import Style, lazy_pinyin

REVISION = "iso3166-1-20261117"
FINGERPRINT = "9fa04ba09f378b4c34583903851af8fec0aad52d3fcc842f717370eaf282dfab"


def seed(apps, schema_editor):
    raw = (Path(__file__).resolve().parents[1] / "data" / "countries-20261117.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != FINGERPRINT:
        raise RuntimeError("Country directory seed fingerprint mismatch")
    items = json.loads(raw)
    if len(items) != 245 or len({row["code"] for row in items}) != 245:
        raise RuntimeError("Country directory seed count mismatch")
    for row in items:
        if row["code"] in {"CN", "HK", "MO", "TW"}:
            raise RuntimeError("Domestic regions cannot enter overseas directory")
        row["pinyin"] = re.sub(r"[^a-z0-9]", "", "".join(lazy_pinyin(row["name"])).lower())
        row["pinyinInitials"] = re.sub(r"[^a-z0-9]", "", "".join(lazy_pinyin(row["name"], style=Style.FIRST_LETTER)).lower())
    items.sort(key=lambda row: (row["pinyin"], row["code"]))
    apps.get_model("identity_api", "CountryDirectory").objects.using(schema_editor.connection.alias).create(
        revision=REVISION, source="ISO 3166-1 / CLDR zh-Hans 2026-11-17",
        source_fingerprint=FINGERPRINT, country_count=len(items), items=items, is_current=True,
    )


class Migration(migrations.Migration):
    dependencies = [("identity_api", "0030_notification_recipient_levels")]
    operations = [
        migrations.CreateModel(name="CountryDirectory", fields=[
            ("revision", models.CharField(max_length=64, primary_key=True, serialize=False)),
            ("source", models.CharField(max_length=128)),
            ("source_fingerprint", models.CharField(max_length=64)),
            ("country_count", models.PositiveIntegerField()),
            ("items", models.JSONField(default=list)),
            ("is_current", models.BooleanField(default=False)),
            ("imported_at", models.DateTimeField(auto_now_add=True)),
        ], options={"db_table": "platform_country_directories", "constraints": [
            models.UniqueConstraint(fields=("is_current",), condition=models.Q(is_current=True),
                                    name="one_current_country_directory"),
        ]}),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
