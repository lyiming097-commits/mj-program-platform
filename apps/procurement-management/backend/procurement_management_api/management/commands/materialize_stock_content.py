"""Rollback bridge: stop workers, disable reuse, materialize readable generations."""
import json
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction, connection
from procurement_management_api.inventory.stock_content import reuse_enabled
from procurement_management_api.inventory.stock_models import WarehouseStockSnapshot, WarehouseStockRow, WarehouseStockPosition, WarehouseStockRefresh
from procurement_management_api.inventory.stock_retention import publication_lock, readable


def copy_positions(positions):
    WarehouseStockPosition.objects.bulk_create(positions, batch_size=500)
    fields = ('row_id', 'fact_id', 'company_id', 'qualified', 'occupied', 'pending', 'allocatable', 'payload')
    saved = {p.pk: p for p in WarehouseStockPosition.objects.filter(pk__in=[p.pk for p in positions])}
    if any(p.pk not in saved or any(getattr(p, f) != getattr(saved[p.pk], f) for f in fields) for p in positions):
        raise CommandError('物化位置及事实身份校验失败')
    return len(positions)


def materialize(snapshot_id):
    with transaction.atomic():
        publication_lock()
        snapshot = WarehouseStockSnapshot.objects.select_for_update().get(pk=snapshot_id)
        if not snapshot.content_owner_id:
            return 0
        root = snapshot.content_owner
        if root.content_owner_id:
            raise CommandError('内容归属存在引用链，拒绝物化')
        if not readable(snapshot):
            WarehouseStockRefresh.objects.filter(snapshot_id=snapshot.pk).update(snapshot=None)
            WarehouseStockSnapshot.objects.filter(pk=snapshot.pk)._raw_delete(connection.alias)
            return 0
        written = positions_written = 0
        source = WarehouseStockRow.objects.filter(snapshot=root).order_by('pk')
        # The transaction makes interrupted materialization fully resumable.
        last = None
        while True:
            batch = list((source.filter(pk__gt=last) if last else source)[:500])
            if not batch:
                break
            clones = [WarehouseStockRow(snapshot=snapshot, **{f.attname: getattr(row, f.attname) for f in WarehouseStockRow._meta.fields if f.name not in ('id','snapshot','created_at','updated_at')}) for row in batch]
            WarehouseStockRow.objects.bulk_create(clones, batch_size=500)
            mapping = {row.pk: clone.pk for row, clone in zip(batch, clones)}
            positions = []
            for pos in WarehouseStockPosition.objects.filter(row_id__in=mapping).iterator(chunk_size=500):
                positions.append(WarehouseStockPosition(row_id=mapping[pos.row_id], **{f.attname: getattr(pos, f.attname) for f in WarehouseStockPosition._meta.fields if f.name not in ('id','row','created_at','updated_at')}))
                if len(positions) == 500:
                    positions_written += copy_positions(positions); positions = []
            if positions:
                positions_written += copy_positions(positions)
            # Verify immutable display values and fact identities before clearing ownership.
            copied = {row.material_id: row for row in WarehouseStockRow.objects.filter(pk__in=[r.pk for r in clones])}
            fields = ('code','name','model','unit','status','safety','qualified','occupied','pending','allocatable','payload')
            if any(any(getattr(row, f) != getattr(copied[row.material_id], f) for f in fields) for row in batch):
                raise CommandError('物化明细校验失败')
            written += len(batch); last = batch[-1].pk
        expected_positions = WarehouseStockPosition.objects.filter(row__snapshot=root).count()
        if written != snapshot.material_count or positions_written != expected_positions:
            raise CommandError('物化数量校验失败')
        snapshot.content_owner = None
        snapshot.save(update_fields=['content_owner'])
        return written


class Command(BaseCommand):
    help = '预检/物化仍可读的库存引用代际，清除过期引用；回退旧镜像前运行。'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        ids = list(WarehouseStockSnapshot.objects.filter(content_owner__isnull=False).values_list('pk', flat=True))
        report = {'references': len(ids), 'applied': options['apply'], 'rowsWritten': 0}
        if options['apply']:
            if reuse_enabled():
                raise CommandError('先停止库存 worker，并设置 PROCUREMENT_STOCK_CONTENT_REUSE=0 后执行')
            for pk in ids:
                report['rowsWritten'] += materialize(pk)
            report['remainingReferences'] = WarehouseStockSnapshot.objects.filter(content_owner__isnull=False).count()
            if report['remainingReferences']:
                raise CommandError('物化期间出现新引用，请确认 worker 已停用复用')
        self.stdout.write(json.dumps(report, ensure_ascii=False))
