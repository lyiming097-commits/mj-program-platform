"""Versioned, repeatable historical cutover. No implicit dispatch of drafts."""
from collections import Counter
from django.db import transaction
from ..catalogs.models import Ledger
from ..production.models import ProductionOrder
from ..workshops.models import WorkshopTask
from ..workshops.production_sheets.models import ProductionTaskSheet
from ..shared.errors import require
from ..shared.services import signature, touch
from ..shared.serializers import wire
from ..audit.services import log
from .models import LegacyProductionGrant
from .services import dispatch


def inventory():
    tasks=[]
    for task in WorkshopTask.objects.filter(external_batch_id=None).exclude(status='cancelled').order_by('pk'):
        reasons=[]
        if task.completed_quantity or task.handed_quantity or task.reports.exists() or task.handoffs.exists(): reasons.append('执行事实')
        if task.warehouse_requests.exists(): reasons.append('仓储引用')
        if task.feeding_lines.exists(): reasons.append('领料引用需在线逐条核对')
        if task.assembly_line_id: reasons.append('历史装配来源需逐条核对')
        sheets=list(ProductionTaskSheet.objects.filter(lines__production_line_id=task.production_line_id).distinct().values_list('pk',flat=True)) if task.production_line_id else []
        if len(sheets)!=1: reasons.append('任务单归属不唯一')
        tasks.append(wire({'id':task.pk,'ledgerId':task.ledger_id,'version':task.row_version,
            'productionLineId':task.production_line_id,'assemblyLineId':task.assembly_line_id,
            'quantity':task.quantity,'status':task.status,'sheetId':sheets[0] if len(sheets)==1 else None,
            'references':{'reports':list(task.reports.values('id','row_version')),
                'handoffs':list(task.handoffs.values('id','row_version')),
                'warehouse':list(task.warehouse_requests.values('id','row_version')),
                'feeding':list(task.feeding_lines.values('id','row_version'))},
            'reasons':reasons,'action':'legacy' if reasons else 'takeover'}))
    # One sheet is frozen atomically; a historical exception cannot be expanded.
    blocked={row['sheetId'] for row in tasks if row['reasons']}
    for row in tasks:
        if row['sheetId'] in blocked:
            row['action']='legacy'
            if not row['reasons']:row['reasons']=['同单包含须逐条核对的历史执行']
    sheet_ids={row['sheetId'] for row in tasks if row['sheetId']}
    sheets=[]
    for sheet in ProductionTaskSheet.objects.filter(pk__in=sheet_ids).order_by('pk'):
        sheets.append(wire({'sheet':dict(ProductionTaskSheet.objects.filter(pk=sheet.pk).values().get()),
            'lines':list(sheet.lines.order_by('pk').values()),
            'sources':list(ProductionOrder.objects.filter(lines__document_lines__sheet=sheet).distinct().order_by('pk').values())}))
    result={'schema':1,'sheets':sheets,'counts':{'drafts':ProductionOrder.objects.filter(status='draft').count(),
        'taskSheets':ProductionTaskSheet.objects.count(),'localExecutions':len(tasks)},'tasks':tasks}
    return {**result,'signature':signature(result)}


@transaction.atomic
def apply(ctx,manifest):
    require(manifest.get('schema')==1,'接管清单版本无效')
    require(manifest.get('signature')==signature({k:v for k,v in manifest.items() if k!='signature'}),'接管清单签名无效')
    # Audit records are the durable receipt even when the fixed list is empty.
    from ..audit.models import BusinessAction
    if BusinessAction.objects.filter(action='task_sheet_takeover',detail__manifestSignature=manifest['signature']).exists():
        return {'status':'already-applied','signature':manifest['signature']}
    list(Ledger.objects.select_for_update().filter(pk__in=[row['ledgerId'] for row in manifest['tasks']]).order_by('pk'))
    require(inventory()==manifest,'来源、版本或引用发生变化，请重新生成接管清单',code='TAKEOVER_MANIFEST_CHANGED',status=409)
    by_sheet={}
    for row in manifest['tasks']:
        task=WorkshopTask.objects.select_for_update().get(pk=row['id'])
        if row['action']=='legacy':
            LegacyProductionGrant.objects.get_or_create(task=task,defaults={'ledger_id':task.ledger_id,
                'manifest_signature':manifest['signature'],'created_by_user_id':ctx.user_id})
        else:by_sheet.setdefault(row['sheetId'],[]).append(task)
    result=[]
    from uuid import uuid5,UUID
    for ident,tasks in by_sheet.items():
        sheet=ProductionTaskSheet.objects.select_for_update().get(pk=ident)
        for task in tasks:
            task.status='cancelled';touch(task,ctx)
        for order in ProductionOrder.objects.filter(lines__workshop_tasks__pk__in=[t.pk for t in tasks]).distinct():
            require(not order.lines.filter(workshop_tasks__status__in=('pending','scheduled','running','done','handed_off')).exists(), '同来源仍有执行任务',status=409)
            order.status='draft';order.progress_authority='external';touch(order,ctx)
        line_ids=list(sheet.lines.filter(production_line_id__in=[task.production_line_id for task in tasks]).values_list('pk',flat=True))
        result.append(dispatch(ctx,'production',sheet,{'operationId':uuid5(UUID(sheet.pk.hex),'takeover:'+manifest['signature']),
            'expectedVersion':sheet.row_version,'lineIds':line_ids}))
    # Scope the audit receipt to an existing ledger without inventing business rows.
    ledger=Ledger.objects.order_by('pk').first()
    require(ledger,'账套目录为空，无法记录接管审计',status=409)
    log(ctx,ledger,'task_sheet_takeover',{'manifestSignature':manifest['signature'],'tasks':manifest['tasks']})
    return {'status':'applied','signature':manifest['signature'],'dispatchedSheets':result,
            'legacyTasks':sum(row['action']=='legacy' for row in manifest['tasks'])}
