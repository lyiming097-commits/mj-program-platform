from rest_framework import serializers

from ..inventory.commands import BalanceQuerySerializer
from ..operations.serializers import InboundOrderSerializer, OutboundOrderSerializer


class OverviewQuerySerializer(BalanceQuerySerializer):
    section = serializers.ChoiceField(choices=['occupancy','activities','pending'], required=False)
    kind = serializers.ChoiceField(choices=['inbound','outbound','alerts'], required=False)

    def validate(self, attrs):
        if attrs.get('section') == 'pending':
            if 'kind' not in attrs:
                raise serializers.ValidationError({'kind': '请选择待处理工作类型'})
            if set(attrs) - {'section', 'kind', 'companyId', 'warehouseId', 'page', 'pageSize'}:
                raise serializers.ValidationError('待处理工作查询包含不支持的条件')
        elif 'kind' in attrs:
            raise serializers.ValidationError({'kind': '工作类型仅用于待处理工作查询'})
        return attrs


def pending_rows(kind, rows, context=None):
    if rows and isinstance(rows[0], dict):
        from ..operations.models import InboundOrder, OutboundOrder, TransferOrder
        from ..operations.serializers import TransferOrderSerializer
        from ..operations.read_models import prefetch_workflow_rows
        by_key = {}
        for resource, model, serializer in [('inbound', InboundOrder, InboundOrderSerializer),
                ('outbound', OutboundOrder, OutboundOrderSerializer), ('transfers', TransferOrder, TransferOrderSerializer)]:
            ids = [row['id'] for row in rows if row['resource'] == resource]
            if not ids:continue
            records = prefetch_workflow_rows(model.objects.filter(pk__in=ids))
            for row in serializer(records, many=True, context=context or {}).data:
                by_key[(resource, int(row['id']))] = {**row, 'resource': resource, 'recordKey': f'{resource}:{row["id"]}'}
        return [by_key[(row['resource'], row['id'])] for row in rows]
    if kind == 'alerts':
        from ..inventory.selectors.balances import balance_row
        items = [balance_row(row) for row in rows]
        resource = 'balances'
    else:
        serializer = InboundOrderSerializer if kind == 'inbound' else OutboundOrderSerializer
        items = serializer(rows, many=True, context=context or {}).data
        resource = kind
    return [{**row, 'resource': resource, 'recordKey': f"{resource}:{row['id']}"} for row in items]


class UnitQuantitySerializer(serializers.Serializer):
    unit = serializers.CharField()
    quantity = serializers.CharField()


class OverviewMetricsSerializer(serializers.Serializer):
    stockValue = serializers.CharField()
    todayInboundByUnit = UnitQuantitySerializer(many=True)
    todayOutboundByUnit = UnitQuantitySerializer(many=True)
    agingRisk = serializers.IntegerField()


class OverviewTrendSerializer(serializers.Serializer):
    date = serializers.CharField()
    label = serializers.CharField()
    inbound = serializers.IntegerField()
    outbound = serializers.IntegerField()


class OverviewResponseSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    businessDate = serializers.CharField()
    metrics = OverviewMetricsSerializer()
    trend = OverviewTrendSerializer(many=True)
    pendingInbound = serializers.SerializerMethodField()
    pendingOutbound = serializers.SerializerMethodField()
    alerts = serializers.ListField(child=serializers.DictField())

    def get_pendingInbound(self, obj):
        return pending_rows('inbound', obj['pendingInbound'], self.context)

    def get_pendingOutbound(self, obj):
        return pending_rows('outbound', obj['pendingOutbound'], self.context)
