"""Project performance accounting and task collaboration, isolated from service billing."""
from django.db import models
from .models import AuditedModel


class PresalesAreaPerformance(AuditedModel):
    """Current area rules; every edit is recorded in the project event ledger."""
    project = models.OneToOneField('ServiceProject', on_delete=models.PROTECT, related_name='area_performance')
    difficulty_name = models.CharField(max_length=100, blank=True)
    difficulty_coefficient = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    stage_name = models.CharField(max_length=100, blank=True)
    stage_coefficient = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    result_name = models.CharField(max_length=100, blank=True)
    result_coefficient = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    spatial_coefficient = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    roles = models.JSONField(default=dict, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = 'presales_area_performance'
        constraints = [models.CheckConstraint(
            condition=models.Q(**{f'{field}__isnull': True}) | models.Q(**{f'{field}__gte': 0}),
            name=f'pap_{field.split("_")[0]}_nonnegative',
        ) for field in ('difficulty_coefficient', 'stage_coefficient', 'result_coefficient', 'spatial_coefficient')]


class PresalesAccounting(AuditedModel):
    project = models.OneToOneField('ServiceProject', on_delete=models.PROTECT, related_name='presales_accounting')
    design_fee = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    gross_profit = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    owners = models.JSONField(default=dict, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = 'presales_accounting'
        constraints = [models.CheckConstraint(condition=models.Q(design_fee__isnull=True) | models.Q(design_fee__gte=0), name='pa_design_fee_nonnegative')]


class PresalesValueConfirmation(AuditedModel):
    project = models.ForeignKey('ServiceProject', on_delete=models.PROTECT, related_name='value_confirmations')
    item_key = models.CharField(max_length=8)
    basis = models.DecimalField(max_digits=16, decimal_places=2)
    percent = models.PositiveSmallIntegerField()
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    owner_user_id = models.CharField(max_length=64)
    owner_name = models.CharField(max_length=128)
    confirmed_date = models.DateField()
    request_key = models.CharField(max_length=36)
    operator_snapshot = models.JSONField(default=dict, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.CharField(max_length=64, blank=True)
    revoked_actor_id = models.CharField(max_length=64, blank=True)
    revoke_reason = models.TextField(blank=True)
    revoke_request_key = models.CharField(max_length=36, blank=True)
    revoke_operator_snapshot = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'presales_value_confirmations'
        ordering = ['-confirmed_date', '-id']
        constraints = [
            models.UniqueConstraint(fields=['project', 'item_key'], condition=models.Q(revoked_at__isnull=True), name='pvc_one_active_item'),
            models.UniqueConstraint(fields=['project', 'created_by', 'request_key'], name='pvc_idempotency'),
        ]
        indexes = [models.Index(fields=['confirmed_date', 'owner_user_id'], name='pvc_date_owner')]


class PresalesTaskComment(AuditedModel):
    task = models.ForeignKey('PresalesTask', on_delete=models.PROTECT, related_name='comments')
    author_name = models.CharField(max_length=128)
    text = models.TextField()
    kind = models.CharField(max_length=16, default='reply')
    request_key = models.CharField(max_length=36)

    class Meta:
        db_table = 'presales_task_comments'
        ordering = ['-created_at', '-id']
        constraints = [models.UniqueConstraint(fields=['task', 'created_by', 'request_key'], name='ptc_idempotency')]


class PresalesTaskDraft(AuditedModel):
    task = models.ForeignKey('PresalesTask', on_delete=models.PROTECT, related_name='personal_drafts')
    user_id = models.CharField(max_length=64)
    text = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = 'presales_task_drafts'
        constraints = [models.UniqueConstraint(fields=['task', 'user_id'], name='ptd_task_user')]
