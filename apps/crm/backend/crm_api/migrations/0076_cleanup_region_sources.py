import json
import os
from pathlib import Path

from django.conf import settings
from django.db import migrations, models


def archive_legacy_regions(apps, schema_editor):
    rows = list(apps.get_model('crm_api', 'CrmRegion').objects.using(schema_editor.connection.alias).values())
    if not rows:
        return
    directory = Path(settings.BASE_DIR) / 'files' / 'admin-repairs'
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / 'legacy-crm-regions-0076.json'
    # Refuse to overwrite an earlier archive. A repeated run may follow a
    # rolled-back migration, so only accept the exact same exported records.
    data = json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str, indent=2)
    if path.exists():
        if path.read_text(encoding='utf-8') != data:
            raise RuntimeError('旧区域备份已存在且内容不同，请核对后再迁移')
        return
    with path.open('x', encoding='utf-8') as stream:
        os.chmod(path, 0o600)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


class Migration(migrations.Migration):
    dependencies = [('crm_api', '0075_platform_region_references')]
    operations = [
        migrations.AddField(model_name='crmprocurementannouncement', name='region_resolution',
                            field=models.JSONField(blank=True, default=dict)),
        migrations.AddField(model_name='crmprocurementannouncementarchive', name='region_resolution',
                            field=models.JSONField(blank=True, default=dict)),
        migrations.RunPython(archive_legacy_regions, migrations.RunPython.noop),
        migrations.DeleteModel(name='CrmRegion'),
    ]
