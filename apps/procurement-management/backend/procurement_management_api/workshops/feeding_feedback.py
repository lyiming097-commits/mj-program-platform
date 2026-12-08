from django.db import transaction
from ..catalogs.models import Ledger
from ..shared.errors import require
from ..shared.services import touch
from ..warehouse_sync.handlers import inbox, remember
from .feeding_models import ProductionFeedingPublication
from .production_feedback import ACTOR


@transaction.atomic
def receive(message):
    payload = message.get('payload')
    require(isinstance(payload, dict) and message.get('key') == str(payload.get('taskId')), '领料回执身份无效')
    ledger = Ledger.objects.select_for_update().filter(pk=payload.get('ledgerId'), enabled=True).first()
    require(ledger, '回执账套无效', status=409)
    row = ProductionFeedingPublication.objects.select_for_update().filter(task_id=payload.get('taskId'), ledger=ledger).first()
    require(row and row.company_id == str(payload.get('companyId')), '领料回执公司或来源不一致', status=409)
    replay = inbox(message)
    if replay:
        return {'result':replay}
    require(payload.get('status') in ('ready', 'blocked'), '领料回执状态无效')
    if str(payload.get('feedingRevision')) == str(row.row_version):
        # Acknowledgements do not change the published business revision.
        row.status, row.error = payload['status'], str(payload.get('error', ''))[:2000]
        row.save(update_fields=['status', 'error', 'updated_at'])
    remember(message, ledger.pk, 'feeding_task', row.task_id)
    return {'result':'applied'}
