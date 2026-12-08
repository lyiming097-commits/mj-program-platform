from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import serializers
from .access.queries import context
from .catalogs.models import Item
from .models import UserPreferences
from .shared.serializers import record, StrictSerializer
from .shared.errors import require
from .shared.views import validated, item_response, page_response
from .audit.services import log
from .workspace import workspace


class Bootstrap(APIView):
    def get(self, request):
        ctx = context(request)
        preferences, _ = UserPreferences.objects.get_or_create(user_id=ctx.user_id)
        scope = workspace()
        return Response({'ok': True, 'session': {
            'userId': ctx.user_id, 'name': getattr(request._request, 'auth_user_name', ''),
            'actorUserId': ctx.actor_user_id, 'actorName': getattr(request._request, 'auth_actor_name', ''),
            'isProxying': ctx.is_proxy, 'canUseSystemAdmin': True, 'canManageApp': True,
        }, 'access': {'roles': sorted(ctx.roles), 'userId': ctx.user_id, 'orgRevision': ctx.org_revision},
            'workspace': {'id': str(scope.pk), 'name': '生产排程'},
            'ledgers': [record(scope)],  # Transitional wire compatibility, never a selector.
            'preferences': {'value': preferences.value, 'revision': str(preferences.revision)},
            'integrations': {'taskSource': True, 'warehouse': True, 'protocol':'procurement-production-v1'}})


class PreferenceInput(StrictSerializer):
    expectedVersion = serializers.IntegerField(min_value=1)
    defaultLedgerId = serializers.CharField(max_length=64, allow_blank=True, required=False)


class Preferences(APIView):
    @transaction.atomic
    def put(self, request):
        ctx, data = context(request), validated(PreferenceInput, request)
        row, _ = UserPreferences.objects.get_or_create(user_id=ctx.user_id)
        row = UserPreferences.objects.select_for_update().get(pk=row.pk)
        require(str(row.revision) == str(data['expectedVersion']), '偏好已变化，请刷新后重试', code='VERSION_CONFLICT', status=409)
        # Old clients may still send this preference. It no longer selects data.
        row.value = {key: value for key, value in row.value.items() if key != 'defaultLedgerId'}
        row.revision += 1
        row.save()
        return item_response({'value': row.value, 'revision': str(row.revision)})


class Ledgers(APIView):
    def get(self, request, pk=None):
        context(request)
        require(False, '生产排程已统一管理，不再维护账套', code='LEDGER_PARTITION_RETIRED', status=410)

    @transaction.atomic
    def post(self, request, pk=None):
        context(request)
        require(False, '生产排程已统一管理，不再维护账套', code='LEDGER_PARTITION_RETIRED', status=410)


class People(APIView):
    def get(self, request):
        ctx = context(request)
        return Response({'ok': True, 'employees': ctx.employees, 'departments': ctx.departments, 'orgRevision': ctx.org_revision})


class ItemInput(StrictSerializer):
    code = serializers.CharField(max_length=128)
    name = serializers.CharField(max_length=255)
    unit = serializers.CharField(max_length=32)
    model = serializers.CharField(max_length=500, allow_blank=True, default='')
    defaultSupply = serializers.ChoiceField(choices=['make', 'buy', 'outsource', 'pending'], default='make')


class Items(APIView):
    def get(self, request):
        context(request)
        query = Item.objects.filter(enabled=True).order_by('code', 'unit', 'id')
        if request.query_params.get('q'):
            from django.db.models import Q
            term = request.query_params['q']
            query = query.filter(Q(code__icontains=term) | Q(name__icontains=term))
        return page_response(request, query)

    @transaction.atomic
    def post(self, request):
        ctx, data = context(request), validated(ItemInput, request)
        from .process_materials.sync import _state
        _state()
        item = Item.objects.create(code=data['code'], name=data['name'], unit=data['unit'], model=data['model'],
            default_supply=data['defaultSupply'], kind='material', created_by_user_id=ctx.user_id)
        log(ctx, item, 'item.save')
        return item_response(record(item), status=201)
