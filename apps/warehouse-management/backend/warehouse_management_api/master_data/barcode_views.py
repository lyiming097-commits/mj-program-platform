from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from ..platform_api.serializers import StrictSerializer, StringIdField
from ..platform_api.actor import actor_from_request
from .views import BarcodeLabelViewSet as LabelResourceViewSet
from .serializers import BarcodeLabelSerializer
from .barcodes_service import generate_label, record_print, resolve_barcode


class ScanQuerySerializer(StrictSerializer):
    code = serializers.CharField(required=False, allow_blank=True)
    companyId = StringIdField(required=False)


class PrintInputSerializer(ScanQuerySerializer):
    barcodeType = serializers.CharField(required=False, allow_blank=True)
    targetSnapshot = serializers.CharField(required=False, allow_blank=True)
    scene = serializers.CharField(required=False, allow_blank=True)


class GenerateInputSerializer(StrictSerializer):
    companyId = StringIdField(required=False)
    barcodeType = serializers.CharField(required=False)
    targetType = serializers.CharField(required=False)
    targetId = StringIdField(required=False)


class ScanView(APIView):
    def get(self, request):
        serializer = ScanQuerySerializer(data=dict(request.query_params.items()))
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        return Response({'ok': True, 'item': resolve_barcode(values.get('code'), values.get('companyId'))})


class BarcodeLabelViewSet(LabelResourceViewSet):
    @action(detail=False, methods=['post'], permission_classes=[IsAuthenticated])
    def printed(self, request):
        row = record_print(self.validate_input(PrintInputSerializer), actor=actor_from_request(request))
        return Response({'ok': True, 'item': BarcodeLabelSerializer(row).data})

    @action(detail=False, methods=['post'], permission_classes=[IsAuthenticated])
    def generate(self, request):
        data = self.validate_input(GenerateInputSerializer)
        row = generate_label(data.get('barcodeType'), data.get('targetType'), data.get('targetId'),
                             company_id=data.get('companyId'), actor=actor_from_request(request))
        return Response({'ok': True, 'item': BarcodeLabelSerializer(row).data})
