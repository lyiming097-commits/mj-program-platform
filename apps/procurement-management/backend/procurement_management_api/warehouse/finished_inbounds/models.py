"""Durable intent: a preparation or assembly completion owns one warehouse draft."""
from django.db import models
from ...shared.models import LedgerRecord, ref


class FinishedInboundDispatch(LedgerRecord):
    registration = models.OneToOneField('procurement_management_api.TaskPreparationRegistration',
                                       null=True, on_delete=models.PROTECT, related_name='finished_inbound_dispatch')
    assembly_completion = models.OneToOneField('procurement_management_api.TaskNodeRecord',
        null=True, on_delete=models.PROTECT, related_name='assembly_inbound_dispatch')
    assembly_target = ref('AssemblyTarget', null=True, related_name='inbound_dispatches')
    task = ref('ProcurementTask', related_name='finished_inbound_dispatches')
    operation_id = models.UUIDField(unique=True)
    request_signature = models.CharField(max_length=64)
    payload = models.JSONField()
    status = models.CharField(max_length=16, default='queued')
    error = models.TextField(blank=True)
    result = models.JSONField(default=dict)
    attempts = models.PositiveIntegerField(default=0)
    lease_token = models.CharField(max_length=32, blank=True)
    lease_until = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'finished_inbound_dispatches'
        constraints = LedgerRecord.Meta.constraints + [models.CheckConstraint(condition=(
            models.Q(registration__isnull=False, assembly_completion__isnull=True, assembly_target__isnull=True)
            | models.Q(registration__isnull=True, assembly_completion__isnull=False, assembly_target__isnull=False)),
            name='finished_inbound_one_origin')]

    @property
    def source_id(self):
        return self.registration_id or self.assembly_completion_id

    @property
    def task_product(self):
        return self.registration.task_product if self.registration_id else self.assembly_target.task_product
