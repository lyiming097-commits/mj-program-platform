"""Reserved adapter ingress. Installation deliberately does not enable writers."""
from rest_framework import serializers as s
from rest_framework.views import APIView
from django.http import Http404
from .access.queries import context
from .integrations import unavailable
from .shared.serializers import StrictSerializer,Quantity
from .shared.views import validated


class SourceEnvelope(StrictSerializer):
    operationId=s.UUIDField()
    sourceApp=s.CharField(max_length=100)
    externalId=s.CharField(max_length=160)
    sourceRevision=s.IntegerField(min_value=1)
    ledgerId=s.UUIDField()
    sourceSignature=s.CharField(max_length=128)
    payload=s.JSONField()


class ReceiptEnvelope(SourceEnvelope):
    receivedQuantity=Quantity(min_value=0)
    inspectedQuantity=Quantity(min_value=0)
    qualifiedQuantity=Quantity(min_value=0)

    def validate(self,data):
        if data['qualifiedQuantity']>data['inspectedQuantity'] or data['inspectedQuantity']>data['receivedQuantity']:
            raise s.ValidationError('回执数量必须满足合格 ≤ 检验 ≤ 收货')
        return data


class AdapterIngress(APIView):
    def post(self,request,kind):
        context(request)
        if kind not in {'sources','receipts'}:
            raise Http404
        validated(ReceiptEnvelope if kind=='receipts' else SourceEnvelope,request)
        unavailable()
