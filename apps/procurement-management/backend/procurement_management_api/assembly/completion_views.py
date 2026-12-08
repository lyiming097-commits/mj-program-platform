from rest_framework.views import APIView

from ..access.queries import context
from ..shared.serializers import CommandSerializer
from ..shared.views import item_response, validated
from .completion_inbounds import options, retry


class CompletionInboundOptions(APIView):
    def get(self, request, pk):
        return item_response(options(context(request), pk))


class RetryCompletionInbound(APIView):
    def post(self, request, pk, record_id):
        return item_response(retry(context(request), pk, record_id, validated(CommandSerializer, request)))
