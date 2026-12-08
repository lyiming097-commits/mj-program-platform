from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from ...platform_api.serializers import RecordSerializer, StrictSerializer, StringIdField, IsoDateTimeField
from ..base_views import MasterDataViewSet
from .models import MaterialCategory
from .tree import ancestors, catalog, effective


class CategorySerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    parentId = StringIdField(source='parent_id', read_only=True)
    sortOrder = serializers.IntegerField(source='sort_order', read_only=True)
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = MaterialCategory
        fields = ('id', 'parentId', 'code', 'name', 'status', 'sortOrder', 'version')

    def to_representation(self, instance):
        result = super().to_representation(instance)
        if 'categoryCatalog' not in self.context:
            self.context['categoryCatalog'] = catalog()
        nodes = self.context['categoryCatalog']
        path = ancestors(instance, nodes)
        result.update(depth=len(path), path=' / '.join(node.name for node in path), effectiveActive=effective(instance, nodes))
        return result


class MaterialCategoryViewSet(MasterDataViewSet):
    permission_classes = [IsAuthenticated]
    queryset = MaterialCategory.objects.filter(code__startswith='PA.')
    serializer_class = CategorySerializer
    http_method_names = ['get','head','options']
    invalid_method_errors = {}

    def get_queryset(self):
        # Show only current source paths, retaining unused historical nodes/counters in storage.
        from ..models import Material
        nodes = {row['id']:row['parent_id'] for row in super().get_queryset().values('id','parent_id')}
        selected = set(Material.objects.exclude(category_node_id=None).values_list('category_node_id',flat=True)) & nodes.keys()
        pending=list(selected)
        while pending:
            parent=nodes.get(pending.pop())
            if parent in nodes and parent not in selected:
                selected.add(parent);pending.append(parent)
        return super().get_queryset().filter(pk__in=selected)
