"""Default is a full transactional dry run. Apply only with both applications frozen."""
import json
import os
import shutil
from datetime import date, datetime, time
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from ...consolidation import Conflict, TABLE_ORDER, digest, plan
from ...consolidation_models import ConsolidationRun, ConsolidationMapping, ConsolidationArchive


class Encoder(DjangoJSONEncoder):
    def default(self, value):
        return value.isoformat() if isinstance(value, (date, datetime, time)) else super().default(value)


def current_snapshot(models):
    tables = {}
    for name, model in models.items():
        fields = model._meta.concrete_fields
        high_water = 0
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_get_serial_sequence(%s, %s)', [name, 'id'])
                sequence = cursor.fetchone()[0]
                if sequence:
                    cursor.execute('SELECT last_value FROM ' + '.'.join(connection.ops.quote_name(x) for x in sequence.split('.')))
                    high_water = cursor.fetchone()[0]
        tables[name] = {'high_water_id': high_water, 'fields': {f.attname: {'type': f.get_internal_type(),
                         'relation': f.related_model._meta.db_table if f.is_relation else None} for f in fields},
                        'rows': list(model.objects.order_by('pk').values(*[f.attname for f in fields]))}
    return json.loads(json.dumps({'format': 1, 'source': 'after_sales_2_api', 'tables': tables}, cls=Encoder))


def verify_files(source, source_media=None):
    import hashlib
    names = {r['file']: r for r in source['tables']['private_attachments']['rows']}
    if set(names) != set(source['files']):
        raise Conflict('Attachment file inventory mismatch')
    root = Path(settings.MEDIA_ROOT).resolve()
    for name, item in source['files'].items():
        relative = Path(name)
        if relative.is_absolute() or '..' in relative.parts or '\\' in name:
            raise Conflict('Unsafe attachment path')
        destination = (root / 'legacy-after-sales' / relative).resolve()
        if root not in destination.parents:
            raise Conflict('Attachment escapes destination root')
        if source_media:
            origin = (Path(source_media).resolve() / relative).resolve()
            if Path(source_media).resolve() not in origin.parents:
                raise Conflict('Attachment escapes source root')
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.exists():
                temporary = destination.with_name(destination.name + '.copying')
                shutil.copyfile(origin, temporary)
                os.chmod(temporary, 0o640)
                os.replace(temporary, destination)
        h = hashlib.sha256()
        with destination.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(chunk)
        if destination.stat().st_size != item['size'] or item['size'] != names[name]['size'] or h.hexdigest() != item['sha256']:
            raise Conflict('Attachment SHA-256/size mismatch: ' + name)


def upsert(model, rows):
    """Explicit fields retain audit dates; no save hooks or external calls."""
    if not rows:
        return
    fields = list(model._meta.concrete_fields)
    objects = []
    for row in rows:
        objects.append(model(**{f.attname: f.to_python(row[f.attname]) if not f.is_relation else row[f.attname] for f in fields}))
    # bulk_create invokes auto_now fields: use parameterized SQL to retain timestamps.
    quote = connection.ops.quote_name
    columns = ','.join(quote(f.column) for f in fields)
    updates = ','.join('%s=EXCLUDED.%s' % (quote(f.column), quote(f.column)) for f in fields if not f.primary_key)
    sql = 'INSERT INTO %s (%s) VALUES (%s) ON CONFLICT (id) DO UPDATE SET %s' % (
        quote(model._meta.db_table), columns, ','.join(['%s'] * len(fields)), updates)
    with connection.cursor() as cursor:
        for offset in range(0, len(objects), 500):
            cursor.executemany(sql, [[f.get_db_prep_value(getattr(o, f.attname), connection) for f in fields] for o in objects[offset:offset+500]])


class Command(BaseCommand):
    help = 'Check/import an immutable legacy snapshot; default rolls back every database change.'

    def add_arguments(self, parser):
        parser.add_argument('--snapshot', required=True)
        parser.add_argument('--seed-baseline', required=True)
        parser.add_argument('--report-dir', required=True)
        parser.add_argument('--source-media', help='Optional pre-copy source; destination files are always verified')
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--files-only', action='store_true', help='Stage and verify private files without opening a database transaction')
        parser.add_argument('--freeze-token', help='Must match CONSOLIDATION_FREEZE_TOKEN in offline migration container')
        parser.add_argument('--fail-after-table', help='Failure injection for isolated rollback drills')

    def handle(self, *args, **options):
        report_dir = Path(options['report_dir']); report_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        report = {'status': 'failed', 'applied': False}
        try:
            if options['files_only']:
                if options['apply'] or options['fail_after_table']:
                    raise Conflict('File staging cannot be combined with database import')
                source = json.loads(Path(options['snapshot']).read_text())
                verify_files(source, options['source_media'])
                (report_dir/'report.json').write_text(json.dumps({'status':'passed','files':len(source['files']),'database_touched':False}))
                self.stdout.write('Private files staged and verified; database untouched')
                return
            if connection.vendor != 'postgresql':
                raise Conflict('PostgreSQL is required; SQLite cannot prove deferred constraints')
            if options['apply'] and (not options['freeze_token'] or options['freeze_token'] != os.getenv('CONSOLIDATION_FREEZE_TOKEN')):
                raise Conflict('Apply requires an explicit offline freeze token')
            if options['fail_after_table'] and os.getenv('CONSOLIDATION_ALLOW_FAILURE_INJECTION') != '1':
                raise Conflict('Failure injection is isolated-environment only')
            source = json.loads(Path(options['snapshot']).read_text())
            baseline = json.loads(Path(options['seed_baseline']).read_text())
            verify_files(source, options['source_media'])
            models = {m._meta.db_table: m for m in apps.get_app_config('after_sales_2_api').get_models() if not m._meta.db_table.startswith('consolidation_')}
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '10s'")
                    cursor.execute("SET LOCAL statement_timeout = '120s'")
                    cursor.execute('SELECT pg_advisory_xact_lock(723911092)')
                    cursor.execute('LOCK TABLE ' + ','.join(connection.ops.quote_name(n) for n in models) + ' IN EXCLUSIVE MODE')
                    cursor.execute('SET CONSTRAINTS ALL DEFERRED')
                target = current_snapshot(models)
                writes, archive, mappings, report = plan(source, target, baseline, list(ConsolidationMapping.objects.values()))
                # Archive before deleting. Raw SQL never follows ORM cascade into unrelated records.
                run, _ = ConsolidationRun.objects.get_or_create(source_digest=report['source_digest'], defaults={'report': report})
                ConsolidationArchive.objects.bulk_create([ConsolidationArchive(source_table=n, source_id=r['id'], row=r, run=run) for n,r in archive])
                with connection.cursor() as cursor:
                    for n in models:
                        ids = [r['id'] for name,r in archive if name == n]
                        if ids:
                            cursor.execute('DELETE FROM ' + connection.ops.quote_name(n) + ' WHERE id = ANY(%s)', [ids])
                for name in TABLE_ORDER:
                    upsert(models[name], writes[name])
                    if options['fail_after_table'] == name:
                        raise Conflict('Injected failure after ' + name)
                ConsolidationMapping.objects.bulk_create([ConsolidationMapping(**r, run=run) for r in mappings],
                    update_conflicts=True, unique_fields=['source_app','source_table','source_id'],
                    update_fields=['target_id','source_hash','target_hash','source_row','run'], batch_size=500)
                with connection.cursor() as cursor:
                    cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
                after = current_snapshot(models)
                for name in models:
                    if len(after['tables'][name]['rows']) != report['target_after'][name]:
                        raise Conflict('Post-import count mismatch: ' + name)
                # Full projection checks prove every field, JSON rewrite and immutable snapshot.
                actual = {n: {r['id']:r for r in t['rows']} for n,t in after['tables'].items()}
                for item in mappings:
                    if digest(actual[item['source_table']][item['target_id']]) != item['target_hash']:
                        raise Conflict('Post-import row mismatch: ' + item['source_table'])
                if options['apply']:
                    with connection.cursor() as cursor:
                        for name in models:
                            highest = max([target['tables'][name].get('high_water_id',0)] + list(actual[name]))
                            cursor.execute('SELECT pg_get_serial_sequence(%s,%s)',[name,'id'])
                            sequence = cursor.fetchone()[0]
                            if sequence and highest:
                                cursor.execute('SELECT setval(%s,%s,true)',[sequence,highest])
                else:
                    transaction.set_rollback(True)
            report.update(status='passed', applied=options['apply'])
            (report_dir/'mapping.json').write_text(json.dumps([{k:v for k,v in r.items() if k != 'source_row'} for r in mappings], ensure_ascii=False))
        except Exception as exc:
            report.update(status='failed', applied=False, error=str(exc))
            (report_dir/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
            raise CommandError(str(exc)) from exc
        (report_dir/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
        self.stdout.write(json.dumps({'status':report['status'], 'applied':report['applied'], 'target_after':report['target_after']}))
