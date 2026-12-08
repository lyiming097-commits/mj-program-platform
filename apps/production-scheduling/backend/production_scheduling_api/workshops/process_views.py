"""Global material routing settings use the procurement settings access policy."""
from django.db import transaction
from django.db.models import Q
from rest_framework import serializers as s
from rest_framework.views import APIView
from ..settings_access import _access
from ..access.queries import require_admin
from ..catalogs.models import Item
from ..shared.errors import require
from ..shared.serializers import StrictSerializer, Quantity, record
from ..shared.services import check_version, touch
from ..shared.views import item_response, page_response, validated
from ..audit.services import log
from .process_models import MaterialProcessRoute, MaterialProcessStep
from .process_catalog import options, validate_codes
from .foundation import configuration_lock, require_workshops
from .process_objects import process_catalog_items


class StepInput(StrictSerializer):
    processCode = s.CharField(max_length=32)
    timedWorkHours = Quantity(min_value='0.000001', allow_null=True, required=False, default=None)
    pieceWorkHours = Quantity(min_value='0.000001', allow_null=True, required=False, default=None)


class FeedingRuleInput(StrictSerializer):
    materialCode = s.CharField(max_length=128)
    materialUnit = s.CharField(max_length=32)
    routePosition = s.IntegerField(min_value=0, max_value=63)


class RouteInput(StrictSerializer):
    expectedVersion = s.IntegerField(min_value=0)
    unit = s.CharField(max_length=32)
    enabled = s.BooleanField(default=True)
    steps = StepInput(many=True, allow_empty=False, max_length=64)
    feedingRules = FeedingRuleInput(many=True, required=False, max_length=1000)

    def validate(self, data):
        rules = data.get("feedingRules", [])
        require(len({(x["materialCode"], x["materialUnit"]) for x in rules}) == len(rules), "领料默认物料重复")
        require(all(x["routePosition"] < len(data["steps"]) for x in rules), "领料工序位置无效")
        return data


def route_payload(item):
    route = MaterialProcessRoute.objects.filter(item=item).prefetch_related('steps').first()
    return {'itemId': str(item.pk), 'itemCode': item.code, 'itemName': item.name, 'unit': item.unit,
        'version': str(route.row_version) if route else '0', 'enabled': route.enabled if route else True,
        'configuredUnit': route.unit if route else item.unit, 'unitMismatch': bool(route and route.unit != item.unit),
        'steps': [record(x) for x in route.steps.all()] if route else [],
        'feedingRules': [{'materialCode':r.material_code,'materialUnit':r.material_unit,'routePosition':r.route_position} for r in route.feeding_rules.all()] if route else [],
        'processes': options(include=[x.process_code for x in route.steps.all()] if route else [])}


class ProcessRoutes(APIView):
    def get(self, request):
        require_admin(request)
        _access(request)
        query = process_catalog_items().filter(process_eligible=True).order_by('code', 'unit', 'id')
        term = request.query_params.get('q', '').strip()
        if term:
            query = query.filter(Q(code__icontains=term) | Q(name__icontains=term))
        if request.query_params.get('itemId'):
            query = query.filter(pk=request.query_params['itemId'])
        return page_response(request, query, lambda x: {'id': str(x.pk), 'code': x.code, 'name': x.name, 'unit': x.unit})


class ProcessRoute(APIView):
    def get(self, request, item_id):
        require_admin(request)
        _access(request)
        item = Item.objects.filter(pk=item_id, enabled=True).first()
        require(item, '物料不存在或已停用', status=404)
        return item_response(route_payload(item))

    @configuration_lock()
    def put(self, request, item_id):
        ctx, _ = _access(request, write=True)
        data = validated(RouteInput, request)
        require_workshops()
        validate_codes([step['processCode'] for step in data['steps']])
        # The catalog row also serializes the first save, before a route exists.
        item = Item.objects.select_for_update().filter(pk=item_id, enabled=True).first()
        require(item, '物料不存在或已停用', status=404)
        require(data['unit'] == item.unit, '工艺单位必须与物料基本单位一致', code='PROCESS_UNIT_MISMATCH')
        route = MaterialProcessRoute.objects.filter(item=item).first()
        if route:
            check_version(route, data['expectedVersion'])
        else:
            require(data['expectedVersion'] == 0, '工艺配置版本已变化，请重新加载', code='VERSION_CONFLICT', status=409)
            route = MaterialProcessRoute.objects.create(item=item, unit=item.unit, created_by_user_id=ctx.user_id)
        before = route_payload(item)
        route.enabled = data['enabled']
        route.unit = item.unit
        route.steps.all().delete()
        for position, step in enumerate(data['steps']):
            MaterialProcessStep.objects.create(route=route, position=position, process_code=step['processCode'],
                timed_work_hours=step['timedWorkHours'], piece_work_hours=step['pieceWorkHours'], created_by_user_id=ctx.user_id)
        from ..production_bridge.models import ProductionMaterialFeedingRule
        if "feedingRules" in data:
            route.feeding_rules.all().delete()
            ProductionMaterialFeedingRule.objects.bulk_create([ProductionMaterialFeedingRule(route=route, material_code=r["materialCode"], material_unit=r["materialUnit"], route_position=r["routePosition"], created_by_user_id=ctx.user_id) for r in data["feedingRules"]])
        else:
            require(not route.feeding_rules.filter(route_position__gte=len(data["steps"])).exists(), "现有领料默认工序已删除，请一并调整领料规则")
        touch(route, ctx)
        log(ctx, route, 'save_process_route', {'before': before, 'after': route_payload(item)})
        return item_response(route_payload(item))
