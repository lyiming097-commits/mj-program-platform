from uuid import UUID
from rest_framework.views import APIView
from rest_framework.response import Response
from ....application.errors import DomainError
from ..read_api.auth import authorize
from ..read_api.reservations import identity
from .services import options, lookup, create


class FinishedInbounds(APIView):
    authentication_classes = []
    permission_classes = []
    assembly = False

    def get(self, request):
        authorize(request)
        try:
            ledger = UUID(str(request.query_params.get('ledgerId')))
            registration = request.query_params.get('registrationId')
            result = lookup(ledger, UUID(registration), request.query_params.get('companyId')) if registration else options(ledger)
        except (ValueError, TypeError):
            raise DomainError('账套或登记 ID 无效', code='INVALID_ID') from None
        return Response({'ok': True, 'item': result})

    def post(self, request):
        authorize(request)
        return Response({'ok': True, 'item': create(dict(request.data), actor=identity(request.data, request), assembly=self.assembly)})


class AssemblyCompletionInbounds(FinishedInbounds):
    assembly = True
