"""Authenticated procurement commands; no remote IO inside stock transactions."""
from uuid import UUID
from rest_framework.views import APIView
from rest_framework.response import Response

from ....application.actor import Actor
from ....application.errors import DomainError
from ....inventory.reservations.commands import (prepare_reservations, confirm_reservations,
    cancel_prepared_reservations, cancel_reservations)
from ....inventory.reservations.representations import command_status, reservation_data
from ....inventory.reservations.models import StockReservation
from .auth import authorize
from ....inventory.reservations.cutover import prepare_group, settle_group


def identity(data, request):
    values = data.get('operator', {})
    keys = ('userId', 'name', 'actorUserId', 'actorName')
    if not isinstance(values, dict) or any(not isinstance(values.get(key), str) or not values[key].strip()
            or len(values[key]) > (128 if key in ('name', 'actorName') else 64) for key in keys):
        raise DomainError('必须携带采购已授权的有效用户与实际操作人', code='INVALID_OPERATOR')
    return Actor(*(values[key] for key in keys), request.headers.get('X-Request-Id', ''))


def scope(data):
    try:
        ledger = UUID(str(data.get('ledgerId', '')))
        company = int(data.get('companyId', ''))
        if company <= 0:
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        raise DomainError('预留操作必须选择具体账套及公司', code='COMPANY_REQUIRED') from None
    return ledger, company


def require_scope(result, company):
    if str(result.get('companyId')) != str(company) or any(str(row['companyId']) != str(company) for row in result['owners']):
        raise DomainError('预留命令与公司不一致', code='COMPANY_MISMATCH', status_code=403)


class ReservationCommands(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        authorize(request)
        ledger, company = scope(request.query_params)
        result = command_status(request.query_params.get('key'), ledger)
        require_scope(result, company)
        return Response({'ok': True, 'item': result})

    def post(self, request):
        authorize(request)
        ledger, company = scope(request.data)
        actor = identity(request.data, request)
        action = request.data.get('action')
        payload = {key: value for key, value in request.data.items() if key not in ('action', 'operator')}
        if action in ('prepare', 'cancel'):
            result = (prepare_reservations if action == 'prepare' else cancel_reservations)(payload, actor=actor)
        elif action == 'prepare-cutover':
            result = prepare_group(payload, actor=actor)
        elif action in ('confirm-cutover', 'cancel-cutover'):
            require_scope(command_status(payload.get('key'), ledger), company)
            result = settle_group(payload.get('key'), ledger_id=ledger, actor=actor, confirm=action=='confirm-cutover')
        elif action in ('confirm', 'cancel-prepared'):
            prior = command_status(payload.get('key'), ledger)
            require_scope(prior, company)
            result = (confirm_reservations if action == 'confirm' else cancel_prepared_reservations)(
                payload.get('key'), ledger_id=ledger, actor=actor)
        else:
            raise DomainError('预留命令操作无效', code='INVALID_OPERATION')
        return Response({'ok': True, 'item': result})


class ReservationFacts(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        authorize(request)
        ledger, company = scope(request.query_params)
        owner = request.query_params.get('ownerKey')
        task = request.query_params.get('taskId')
        if not owner and not task:
            raise DomainError('请指定稳定预留依据或任务ID', code='INVALID_QUERY')
        query = StockReservation.objects.filter(ledger_id=ledger, company_id=company)
        if owner:
            query = query.filter(owner_key=owner)
        if task:
            try:
                query = query.filter(task_id=UUID(task))
            except ValueError:
                raise DomainError('任务ID无效', code='INVALID_ID') from None
        return Response({'ok': True, 'items': [reservation_data(row) for row in query.order_by('owner_key', '-revision')[:2000]]})
