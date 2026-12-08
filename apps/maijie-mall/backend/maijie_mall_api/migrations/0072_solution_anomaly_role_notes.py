from django.db import migrations, models


def migrate_notes_and_permissions(apps, schema_editor):
    Review = apps.get_model('maijie_mall_api', 'SolutionAnomalyReview')
    Permission = apps.get_model('maijie_mall_api', 'Permission')
    Role = apps.get_model('maijie_mall_api', 'Role')
    for review in Review.objects.all().iterator(chunk_size=200):
        if not review.role_notes and review.reason.strip():
            Review.objects.filter(pk=review.pk).update(role_notes={'finance': {
                'content': review.reason.strip(), 'userId': review.reviewer_user_id,
                'userName': review.reviewer_name, 'writtenAt': review.reviewed_at.isoformat(),
            }})
    permissions = []
    for order, (code, name) in enumerate((
        ('sales_manager', '销售经理'), ('sales_supervisor', '销售主管'),
        ('business', '商务'), ('finance', '财务'),
    ), 22):
        permission, _ = Permission.objects.update_or_create(code=f'solution.anomaly.note.{code}', defaults={
            'name': f'异常说明（{name}）', 'type': 'action', 'resource': 'solution',
            'action': f'anomaly_note_{code}', 'sort_order': order,
            'description': f'查看方案异常，填写和修改{name}栏说明。',
        })
        permissions.append(permission)
        role, _ = Role.objects.get_or_create(code=f'anomaly_{code}', defaults={
            'name': f'异常说明－{name}', 'status': 'active', 'description': permission.description,
        })
        role.permissions.add(permission, *Permission.objects.filter(code__in=['mall.menu', 'opportunity.menu']))
    for role in Role.objects.filter(
        models.Q(permissions__code__in=['solution.anomaly.review', 'solution.anomaly.review.edit'])
        | models.Q(code__in=['admin', 'anomaly_reviewer']),
    ).distinct():
        role.permissions.add(*permissions)


class Migration(migrations.Migration):
    dependencies = [('maijie_mall_api', '0071_solution_template_variant_group_name')]
    operations = [
        migrations.AddField(model_name='solutionanomalyreview', name='role_notes', field=models.JSONField(blank=True, default=dict)),
        migrations.RunPython(migrate_notes_and_permissions, migrations.RunPython.noop),
    ]
