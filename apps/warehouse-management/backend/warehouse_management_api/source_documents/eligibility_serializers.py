"""Computed source eligibility; never stored or inferred from display labels."""
from decimal import Decimal
from rest_framework import serializers

from ..platform_api.serializers import RecordSerializer
from .eligibility import source_issue
from .selectors.admission import source_directions, with_admission_facts


class SourceListSerializer(serializers.ListSerializer):
    def to_representation(self,data):
        from ..integrations.procurement.representations import prefetch_collaboration
        rows=list(data.all() if hasattr(data,'all') else data)
        return super().to_representation(prefetch_collaboration(rows))


class WarehouseSourceSerializer(RecordSerializer):
    def to_representation(self, instance):
        result = super().to_representation(instance)
        facts = instance
        if not hasattr(facts, '_warehouse_admitted'):
            facts = with_admission_facts(type(instance).objects.all()).get(pk=instance.pk)
        eligibility = {}
        request = self.context.get('request')
        scope = ((request.query_params.get('companyId') if request.method == 'GET' else request.data.get('companyId'))
                 if request else str(instance.company_id))
        for direction in source_directions(type(instance)):
            issue = source_issue(facts, direction)
            visible = bool(facts._warehouse_admitted or getattr(facts, '_warehouse_history_'+direction, False))
            if not issue and instance.company.status != '启用':
                issue = ('COMPANY_DISABLED', '公司已停用，不能办理业务')
            if not issue:
                if instance._meta.model_name == 'salesrequest':
                    has_work = facts._warehouse_pending_push
                else:
                    rows = result.get('feedingLines' if direction == 'outbound' else 'lines', [])
                    has_work = any(Decimal(row.get('progress', {}).get('remaining', '0')) > 0 for row in rows)
                if not has_work:
                    issue = ('QUOTA_EXHAUSTED', '来源可登记额度已用完；已有记录仍可查看并按状态办理')
            if scope in (None, '', 'all'):
                issue = ('COMPANY_REQUIRED', '全部公司仅供查看，请先选择具体公司再办理')
            elif str(scope) != str(instance.company_id):
                issue = ('COMPANY_MISMATCH', '来源不属于当前公司，请切换公司后办理')
            eligibility[direction] = {
                'visible': visible, 'canWork': not issue,
                'reasonCode': issue[0] if issue else '', 'disabledReason': issue[1] if issue else '',
            }
        result['warehouseEligibility'] = eligibility
        direction = request.query_params.get('direction') if request else None
        selected = eligibility.get(direction) or next(iter(eligibility.values()), {})
        result.update({key: selected.get(key, False if key == 'canWork' else '')
                       for key in ('canWork', 'disabledReason', 'reasonCode')})
        result['revision'] = str(instance.revision)
        return result
