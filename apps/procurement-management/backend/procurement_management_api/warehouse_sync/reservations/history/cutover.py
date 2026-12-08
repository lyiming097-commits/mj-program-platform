"""Durable historical switch. No remote call runs under procurement write locks."""
from django.db import transaction
from django.utils import timezone
from ....catalogs.models import Ledger
from ....shared.errors import require
from ....shared.services import signature
from ..models import WarehouseReservationHistory, WarehouseReservationCommand, ACTIVE
from ..client import ReservationClient
from .. import state
from .audit import audit
from .collect import collect
from .payload import payload_for
from ..rejections import prepare_rejected


def start(ctx, key, ledger_ids, audit_signature, *, client=None):
    ctx.require_business()
    require(isinstance(ledger_ids, (list, tuple)) and ledger_ids
        and len(set(map(str, ledger_ids))) == len(ledger_ids), '请选择不重复的具体账套', code='INVALID_LEDGER_SCOPE', status=400)
    ledger_ids = sorted(map(str, ledger_ids))
    digest = signature({'ledgers': ledger_ids, 'auditSignature': audit_signature, 'user': ctx.user_id, 'actor': ctx.actor_user_id})
    previous = WarehouseReservationCommand.objects.filter(pk=key).first()
    if previous:
        require(previous.operation == 'historical-cutover' and previous.signature == digest, '切换令牌已用于不同内容', code='IDEMPOTENCY_CONFLICT', status=409)
        return resume(key, client=client)
    report = audit(ledger_ids)
    require(report['canCutover'], f"历史核对存在 {len(report['conflicts'])} 项冲突，整批切换已阻断，请先查看只读核对报告", code='HISTORY_CONFLICT', status=409)
    require(report['auditSignature'] == audit_signature, '核对结果已变化，请重新核对，不会自动选取任务优先级', code='HISTORY_CHANGED', status=409)
    payload = payload_for(report, key)
    with transaction.atomic():
        ledgers = list(Ledger.objects.select_for_update().filter(pk__in=ledger_ids).order_by('pk'))
        require(len(ledgers) == len(ledger_ids), '账套不存在', status=404)
        require(not WarehouseReservationCommand.objects.filter(ledger_id__in=ledger_ids, status__in=ACTIVE).exists(), '存在未完成预留命令，请先恢复', code='WAREHOUSE_RESERVATION_BUSY', status=409)
        plans, _ = collect(ledger_ids)
        require(signature(plans) == signature(report['plans']), '历史计划已变化，请重新核对', code='HISTORY_CHANGED', status=409)
        for ledger in ledgers:
            history, _ = WarehouseReservationHistory.objects.get_or_create(ledger=ledger, defaults={'created_by_user_id': ctx.user_id})
            require(not history.activated_at and not history.cutover_key, '历史计划已核对完成或正在恢复，请勿重复提交', code='CUTOVER_BUSY', status=409)
            history.cutover_key = key
            history.save(update_fields=['cutover_key','updated_at'])
        WarehouseReservationCommand.objects.create(id=key, ledger_id=payload['ledgerId'], signature=digest,
            operation='historical-cutover', operation_data={'ledgerIds':ledger_ids, 'auditSignature':audit_signature, 'plans':report['plans']},
            payload=payload, operator=state.operator_for(ctx), created_by_user_id=ctx.user_id)
    return resume(key, client=client)


@transaction.atomic
def finish(row, result, *, confirmed, rejected=False, error=''):
    state.locked(row)
    ids = row.operation_data['ledgerIds']
    list(Ledger.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
    histories = list(WarehouseReservationHistory.objects.select_for_update().filter(ledger_id__in=ids))
    require(len(histories) == len(ids) and all(str(history.cutover_key) == str(row.pk) for history in histories), '切换冻结范围已变化，禁止宣告完成', code='CUTOVER_SCOPE_CHANGED', status=409)
    for history in histories:
        history.cutover_key = None
        if confirmed:
            history.audit_signature = row.operation_data['auditSignature']
            history.activated_at = timezone.now()
        history.save()
    status = 'failed' if rejected else 'confirmed' if confirmed else 'cancelled'
    return state.representation(state.save_step(row, status, result=result, error=error, finish=True))


def resume(key, *, client=None):
    client = client or ReservationClient()
    row = state.claim(key)
    if row is None:
        return state.representation(WarehouseReservationCommand.objects.get(pk=key))
    require(row.operation == 'historical-cutover', '不是历史切换命令', status=400)
    try:
        if row.status == 'preparing':
            result = client.command('prepare-cutover', row.payload, row.operator)
            require(result['status'] == 'prepared', '仓储历史准备未完成', status=409)
            state.save_step(row, 'prepared', result=result)
        if row.status == 'prepared':
            try:
                with transaction.atomic():
                    state.locked(row)
                    list(Ledger.objects.select_for_update().filter(pk__in=row.operation_data['ledgerIds']).order_by('pk'))
                    plans, _ = collect(row.operation_data['ledgerIds'])
                    require(signature(plans) == signature(row.operation_data['plans']), '冻结期间历史来源已变化，须补偿后重新核对', code='HISTORY_CHANGED', status=409)
                    state.save_step(row, 'staged', result=row.remote_result)
            except Exception as error:
                state.save_step(row, 'compensating', error=str(error))
        if row.status == 'compensating':
            result = client.command('cancel-cutover', row.payload, row.operator)
            require(result['status'] == 'cancelled', '仓储历史补偿尚未确认', status=409)
            return finish(row, result, confirmed=False)
        if row.status in ('staged','confirming','blocked'):
            result = client.command('confirm-cutover', row.payload, row.operator)
            require(result['status'] == 'confirmed', '仓储历史确认尚未完成', status=409)
            return finish(row, result, confirmed=True)
    except Exception as error:
        if row.status == 'preparing' and prepare_rejected(error):
            return finish(row, {}, confirmed=False, rejected=True, error=str(error))
        # Keep the freeze and original key on any unknown remote result.
        return state.representation(state.save_step(row, row.status, error=str(error), finish=True))
    return state.representation(row)
