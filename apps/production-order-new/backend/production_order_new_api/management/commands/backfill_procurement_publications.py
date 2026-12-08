"""Review/freeze effectively confirmed, never-published commercial orders."""
import json
from pathlib import Path
from uuid import UUID, uuid5
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from ...domain.sales_records import SalesOrderRecord
from ...procurement_bridge.automatic import enabled, fingerprint, enqueue, bootstrap
from ...procurement_bridge.models import ProcurementPublicationJob as Job
from ...procurement_bridge.protocol import digest, BridgeError
from ...services.order_stage_restart import stage_events


def candidates():
    return SalesOrderRecord.objects.filter(deleted_at__isnull=True,archived_at__isnull=True,
        split_locked_at__isnull=False,procurement_releases__isnull=True).exclude(lifecycle__in=('cancelled','completed')).order_by('id')


def frozen(order):
    event=stage_events(order)[0].get('split',{})
    user=str(event.get('effectiveUserId') or order.split_locked_by_id or '')
    actual=str(event.get('actorId') or order.split_locked_by_id or user)
    from ...procurement_bridge.preparation import source_rows
    try: count=len(source_rows(order))
    except BridgeError: count=None
    return {'orderId':str(order.pk),'orderNumber':order.business_no,'sourceSignature':fingerprint(order),
        'updatedAt':order.updated_at.isoformat(),'lineCount':count,
        'operator':{'userId':user,'actorUserId':actual,'isProxy':user!=actual}}


class Command(BaseCommand):
    help='确认拆单历史补发；默认只读，apply 须提供冻结摘要和操作 UUID'
    def add_arguments(self,parser):
        parser.add_argument('--apply',action='store_true')
        parser.add_argument('--manifest',type=Path)
        parser.add_argument('--expected-digest')
        parser.add_argument('--operation-id')
    def handle(self,*args,**options):
        orders=[row for row in candidates() if enabled(row)]
        manifest=[frozen(order) for order in orders]
        signature=digest(manifest)
        if options['apply']:
            if not options['manifest']: raise CommandError('--apply 须提供已核对的 --manifest JSON 清单')
            try:
                incoming=json.loads(options['manifest'].read_text())
                keys=('orderId','orderNumber','sourceSignature','updatedAt','lineCount','operator')
                manifest=[{k:row[k] for k in keys} for row in incoming['items']]
                signature=digest(manifest)
                if len({row['orderId'] for row in manifest})!=len(manifest):raise ValueError('重复订单')
            except (OSError,ValueError,KeyError,TypeError) as exc:raise CommandError('冻结清单格式无效') from exc
            try: operation=UUID(options['operation_id'])
            except (ValueError,TypeError,AttributeError): raise CommandError('--apply 须提供 operation-id UUID')
            if options['expected_digest']!=signature: raise CommandError('冻结清单摘要已变化；请重新核对，不执行补发')
            queued=[]
            with transaction.atomic():
                for original in sorted(manifest,key=lambda row:row['orderId']):
                    order=SalesOrderRecord.objects.select_for_update().filter(pk=original['orderId']).first()
                    if order is None:raise CommandError('冻结订单已不存在；本批不执行补发')
                    ident=uuid5(operation,original['orderId'])
                    existing=Job.objects.filter(pk=ident,order=order).first()
                    if existing:
                        if existing.command_signature!=signature:raise CommandError('相同操作号对应不同清单')
                        queued.append(str(existing.pk)); continue
                    if not enabled(order) or order.procurement_releases.exists() or frozen(order)!=original:
                        raise CommandError('冻结范围已变化；本批不执行补发')
                    latest=Job.objects.filter(order=order).order_by('-generation').first()
                    if latest:
                        queued.append(str(latest.pk)); continue
                    job=enqueue(order,original['operator'],reason='backfill',job_id=ident)
                    job.command_signature=signature;job.save(update_fields=['command_signature'])
                    queued.append(str(ident))
            self.stdout.write(json.dumps({'applied':True,'digest':signature,'orderCount':len(manifest),'jobIds':queued},ensure_ascii=False))
            return
        items=[]
        for order,row in zip(orders,manifest):
            try:
                prepared,issues=bootstrap(order)
                state='waiting_data' if issues else 'ready' if any(r['requiresProcurement'] for r in prepared['lines']) else 'not_required'
            except Exception as exc:
                state='waiting_data';issues=[{'message':str(exc),'field':'source'}]
            items.append({**row,'state':state,'issues':issues})
        self.stdout.write(json.dumps({'applied':False,'digest':signature,'orderCount':len(items),
            'lineCount':sum(row['lineCount'] or 0 for row in items),'items':items},ensure_ascii=False))
