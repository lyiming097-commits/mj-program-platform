from django.db import migrations, models
import django.db.models.deletion


def migrate_files(apps, schema_editor):
    Link = apps.get_model('dev_management_api', 'DevelopmentMaterialAttachment')
    Workspace = apps.get_model('dev_management_api', 'DevelopmentMaterialWorkspace')
    AuditLog = apps.get_model('dev_management_api', 'AuditLog')
    used = {}
    for link in Link.objects.select_related('folder', 'attachment').order_by('id').iterator():
        folder = link.folder
        identity = folder.product_archive_id if folder.product_source == 'archive' else folder.custom_product_id
        workspace, _ = Workspace.objects.get_or_create(product_key=f'{folder.product_source}:{identity}')
        names = used.setdefault(folder.pk, set())
        original = link.attachment.original_name
        # Names remain recoverable via attachment.original_name; suffixes are stable by link ID order.
        name, number = original, 1
        while name in names:
            stem, dot, ext = original.rpartition('.')
            suffix = f' ({number})'
            name = (stem[:255-len(suffix)-len(ext)-1] + suffix + '.' + ext) if dot and stem else original[:255-len(suffix)] + suffix
            number += 1
        names.add(name)
        Link.objects.filter(pk=link.pk).update(
            workspace_id=workspace.pk, name=name,
            updated_at=link.attachment.uploaded_at,
            updated_by_user_id=link.attachment.uploaded_by_user_id,
        )
        # Keep an explicit, persistent association/name map without changing historical audits.
        AuditLog.objects.create(
            object_type='development_material_file', object_id=str(workspace.pk),
            action='update', summary='开发资料文件记录迁移 0083',
            actor_name_snapshot='数据库迁移', detail_version=1,
            request_id='migration:0083_development_material_file_manager',
            before_values={'fileId': link.pk, 'attachmentId': link.attachment_id, 'originalName': original},
            after_values={'fileId': link.pk, 'attachmentId': link.attachment_id, 'workspaceId': workspace.pk,
                          'productKey': workspace.product_key, 'folderId': folder.pk, 'name': name},
        )


class Migration(migrations.Migration):
    dependencies = [('dev_management_api', '0082_development_materials')]
    operations = [
        migrations.RemoveConstraint(model_name='developmentmaterialattachment', name='uniq_dev_material_attachment'),
        migrations.AddField(model_name='developmentmaterialattachment', name='workspace', field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='files', to='dev_management_api.developmentmaterialworkspace')),
        migrations.AddField(model_name='developmentmaterialattachment', name='name', field=models.CharField(default='', max_length=255), preserve_default=False),
        migrations.AddField(model_name='developmentmaterialattachment', name='updated_at', field=models.DateTimeField(auto_now=True)),
        migrations.AddField(model_name='developmentmaterialattachment', name='updated_by_user_id', field=models.CharField(blank=True, default='', max_length=64)),
        migrations.RunPython(migrate_files, migrations.RunPython.noop),
        migrations.AlterField(model_name='developmentmaterialattachment', name='workspace', field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='files', to='dev_management_api.developmentmaterialworkspace')),
        migrations.AlterField(model_name='developmentmaterialattachment', name='folder', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='attachment_links', to='dev_management_api.developmentmaterialfolder')),
        migrations.AddConstraint(model_name='developmentmaterialattachment', constraint=models.UniqueConstraint(condition=models.Q(folder__isnull=True), fields=('workspace', 'name'), name='uniq_dev_material_root_file')),
        migrations.AddConstraint(model_name='developmentmaterialattachment', constraint=models.UniqueConstraint(condition=models.Q(folder__isnull=False), fields=('folder', 'name'), name='uniq_dev_material_file_name')),
        migrations.CreateModel(name='DevelopmentMaterialOperation', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('operation_id', models.CharField(max_length=80)), ('actor_id', models.CharField(max_length=64)),
            ('fingerprint', models.CharField(max_length=64)), ('result', models.JSONField(default=dict)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('workspace', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='operations', to='dev_management_api.developmentmaterialworkspace')),
        ], options={'db_table': 'dev_development_material_operations', 'constraints': [models.UniqueConstraint(fields=('workspace', 'operation_id'), name='uniq_dev_material_operation')]}),
    ]
