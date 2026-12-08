"""Service-only transport; warehouse owns all stock writes."""
from ...warehouse_sync.reservations.client import ReservationClient


class FinishedInboundClient(ReservationClient):
    resource = 'finished-inbounds'

    def options(self, ledger_id):
        return self.request(self.resource, params={'ledgerId': str(ledger_id)})['item']

    def create(self, payload):
        return self.request(self.resource, data=payload)['item']

    def status(self, payload):
        return self.request(self.resource, params={key: payload[key]
            for key in ('ledgerId', 'companyId', 'registrationId')})['item']


class AssemblyCompletionInboundClient(FinishedInboundClient):
    resource = 'assembly-completion-inbounds'
