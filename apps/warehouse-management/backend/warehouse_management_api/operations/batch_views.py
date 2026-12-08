from rest_framework.decorators import action
from ..platform_api.actor import actor_from_request
from ..application.batch_inbound.registration import create_receipts
from ..application.batch_inbound.processing import process_receipts
from .batch_commands import BatchCreateInput, BatchArrivalInput, BatchPutawayInput, BatchPostInput


class InboundBatchActions:
    @action(detail=False, methods=['post'], url_path='batch-create')
    def batch_create(self, request):
        return self.command_response(create_receipts(self.validate_input(BatchCreateInput), actor=actor_from_request(request)))

    def process_batch(self, request, schema, stage):
        return self.command_response(process_receipts(stage, self.validate_input(schema), actor=actor_from_request(request)))

    @action(detail=False, methods=['post'], url_path='batch-verify-arrival')
    def batch_verify_arrival(self, request):
        return self.process_batch(request, BatchArrivalInput, 'verify-arrival')

    @action(detail=False, methods=['post'], url_path='batch-putaway')
    def batch_putaway(self, request):
        return self.process_batch(request, BatchPutawayInput, 'putaway')

    @action(detail=False, methods=['post'], url_path='batch-post')
    def batch_post(self, request):
        return self.process_batch(request, BatchPostInput, 'post')
