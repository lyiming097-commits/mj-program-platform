"""Adapt domain action availability to scoped HTTP records."""
from ..application.workflow import workflow_actions, workflow_disabled_reason
from ..platform_api.serializers import RecordSerializer


class WorkflowRecordSerializer(RecordSerializer):
    def to_representation(self, instance):
        result = super().to_representation(instance)
        from ..inventory.reservations.readiness import document_facts
        result.update(document_facts(instance))
        from .finance_reads import document_finance
        result.update(document_finance(instance))
        request = self.context.get("request")
        scope = (request.query_params.get("companyId") if request.method == "GET"
                 else request.data.get("companyId")) if request else str(instance.company_id)
        scoped = scope not in (None, '', 'all') and str(scope) == str(instance.company_id)
        if instance._meta.model_name == 'transferorder':
            from .transfer_scope import action_reason
            actions = workflow_actions(instance)
            reason = action_reason(instance, scope, actions[0] if actions else None)
            result['availableActions'] = actions if not reason else []
            result['disabledReason'] = reason or workflow_disabled_reason(instance)
            from ..application.document_printing import print_summary
            result.update(print_summary(instance))
            return result
        result["availableActions"] = workflow_actions(instance) if scoped else []
        reason = ('全部公司仅供查看，请先选择具体公司再办理' if scope in (None, '', 'all')
                  else '单据不属于当前公司，请切换公司后办理' if not scoped
                  else workflow_disabled_reason(instance))
        result['disabledReason'] = reason
        if instance._meta.model_name == 'inboundorder' and reason:
            result['actionDisabledReasons'] = {action: reason for action in ('verify-arrival', 'putaway', 'post')}
        from ..application.document_printing import PRINTABLE, print_summary
        if instance._meta.model_name in PRINTABLE:
            result.update(print_summary(instance))
        return result
