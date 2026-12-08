from django.db.models import Q, F, Value, CharField, BooleanField, Case, When, Exists, OuterRef
from django.db.models.functions import Cast, Concat, Coalesce
from ..catalogs.models import Item
from ..shared.errors import require
from ..workshops.process_models import MaterialProcessRoute, MaterialProcessStep, ProcessDefinition
from ..workshops.process_objects import process_catalog_items
from ..workshops.process_views import route_payload
from ..workshops.process_catalog import options
from .models import ProcessMaterial, ProcessMaterialSyncState as State, ProcessMaterialSyncRun as Run

FIELDS=('material_key','item_key','ui_code','ui_name','ui_specification','ui_source_unit','ui_local_unit',
        'ui_source','ui_status','ui_enabled','ui_reason','ui_version')


def _statuses(query, item_ref, review=False, enabled=None):
    routes=MaterialProcessRoute.objects.filter(item_id=OuterRef(item_ref))
    valid=routes.filter(enabled=True,steps__isnull=False)
    missing=MaterialProcessStep.objects.filter(route__item_id=OuterRef(item_ref),timed_work_hours__isnull=True,piece_work_hours__isnull=True)
    available=ProcessDefinition.objects.filter(enabled=True).values('code')
    invalid=MaterialProcessStep.objects.filter(route__item_id=OuterRef(item_ref)).exclude(process_code__in=available)
    query=query.annotate(has_route=Exists(valid), invalid_process=Exists(invalid), missing_hours=Exists(missing), disabled_route=Exists(routes.filter(enabled=False)))
    return query.annotate(ui_status=Case(
        When(needs_review=True,then=Value('review')) if review else When(pk__isnull=True,then=Value('review')),
        When(ui_local_unit='',then=Value('unit')),
        When(has_route=False,then=Value('route')),
        When(invalid_process=True,then=Value('route')),
        When(missing_hours=True,then=Value('hours')),
        default=Value('ready'),output_field=CharField()),
        ui_enabled=Case(When(disabled_route=True,then=Value(False)),default=enabled or F('enabled'),output_field=BooleanField()))


def listing(params):
    source=params.get('source',''); status=params.get('status',''); availability=params.get('availability','active')
    require(source in ('','archive','local') and status in ('','unit','route','hours','ready','review')
            and availability in ('active','inactive','all'), '工艺物料筛选无效')
    archive=ProcessMaterial.objects.annotate(
        material_key=Concat(Value('archive:'),Cast('source_id',CharField())),item_key=Cast('item_id',CharField()),
        ui_code=F('code'),ui_name=F('name'),ui_specification=F('specification'),ui_source_unit=F('source_unit'),
        ui_local_unit=Coalesce('item__unit',Value('')),ui_source=Value('archive',output_field=CharField()),
        ui_reason=F('review_reason'),ui_version=Cast('row_version',CharField()))
    archive=_statuses(archive,'item_id',True,Case(When(active=False,then=Value(False)),
        When(item__enabled=False,then=Value(False)),default=Value(True),output_field=BooleanField()))
    local=process_catalog_items().filter(process_eligible=True,process_material_sources__isnull=True).annotate(
        material_key=Concat(Value('item:'),Cast('id',CharField())),item_key=Cast('id',CharField()),
        ui_code=F('code'),ui_name=F('name'),ui_specification=F('model'),ui_source_unit=Value('',output_field=CharField()),
        ui_local_unit=F('unit'),ui_source=Value('local',output_field=CharField()),ui_reason=Value('',output_field=CharField()),
        ui_version=Cast('row_version',CharField()))
    local=_statuses(local,'pk')
    queries=[]
    for kind,query in [('archive',archive),('local',local)]:
        if source and source!=kind:
            continue
        term=params.get('q','').strip()[:255]
        if term:
            query=query.filter(Q(ui_code__icontains=term)|Q(ui_name__icontains=term)|Q(ui_specification__icontains=term))
        if status:
            query=query.filter(ui_status=status)
        if availability!='all':
            query=query.filter(ui_enabled=availability=='active')
        queries.append(query.order_by().values(*FIELDS))
    query=queries[0]
    if len(queries)>1:
        query=query.union(queries[1],all=True)
    return query.order_by('ui_code','material_key')


def serialize(row):
    return {'key':row['material_key'],'itemId':row['item_key'],'code':row['ui_code'],'name':row['ui_name'],
            'specification':row['ui_specification'],'sourceUnit':row['ui_source_unit'],'localUnit':row['ui_local_unit'],
            'source':row['ui_source'],'status':row['ui_status'],'enabled':row['ui_enabled'],
            'reviewReason':row['ui_reason'],'materialVersion':row['ui_version']}


def source_record(key, lock=False):
    require(key.startswith('archive:') and key[8:].isdigit() and len(key[8:])<=19
            and 0<int(key[8:])<2**63, '来源物料标识无效',status=404)
    query=ProcessMaterial.objects.select_related('item')
    if lock:
        query=query.select_for_update(of=('self',))
    obj=query.filter(source_id=int(key[8:])).first()
    require(obj,'来源物料不存在',status=404)
    return obj


def detail(key):
    if key.startswith('archive:'):
        obj=source_record(key)
        result={'key':key,'code':obj.code,'name':obj.name,'specification':obj.specification,
                'source':'archive','sourceUnit':obj.source_unit,'localUnit':obj.item.unit if obj.item_id else '',
                'materialVersion':str(obj.row_version),'active':obj.active,'reviewReason':obj.review_reason,
                'sourceUpdatedAt':obj.source_updated_at.isoformat()}
        item=obj.item
    else:
        from uuid import UUID
        try:
            ident=UUID(key.removeprefix('item:'))
        except ValueError:
            require(False,'工艺物料标识无效',status=404)
        item=Item.objects.filter(pk=ident).first()
        require(item,'工艺物料不存在',status=404)
        result={'key':key,'code':item.code,'name':item.name,'specification':item.model,'source':'local',
                'sourceUnit':'','localUnit':item.unit,'materialVersion':str(item.row_version),'active':item.enabled,'reviewReason':''}
    payload=route_payload(item) if item else {'itemId':None,'unit':'','version':'0','enabled':True,'steps':[],
                                          'feedingRules':[],'processes':options()}
    return {**payload,**result}


def run_payload(run):
    return {'id':str(run.pk),'mode':run.mode,'status':run.status,'readCount':run.read_count,'result':run.result,
            'error':run.error,'attempts':run.attempts,'createdAt':run.created_at.isoformat(),
            'completedAt':run.completed_at.isoformat() if run.completed_at else None}


def sync_status():
    state=State.objects.filter(pk='archive').first()
    return {'lastSuccessAt':state.last_success_at.isoformat() if state and state.last_success_at else None,
            'activeRunId':str(state.active_run_id) if state and state.active_run_id else None,
            'intervalSeconds':600,'runs':[run_payload(x) for x in Run.objects.order_by('-created_at')[:10]]}


def catalog_issue(item, code=None):
    """Never infer quantity conversions or apply an unconfirmed unit to new execution."""
    query=ProcessMaterial.objects.filter(active=True).filter(Q(code=code or item.code)|Q(item=item) if item else Q(code=code))
    if item and query.filter(item=item,needs_review=True).exists():
        return '来源编码或单位已变化，请进入工艺工时核对物料关联'
    if item and query.filter(item=item).exists():
        return ''
    if query.exists():
        return '请先在工艺工时确认本地单位及物料关联，且与任务单位一致'
    return ''
