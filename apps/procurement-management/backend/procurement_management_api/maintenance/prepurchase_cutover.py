"""Scoped production cutover. No reset guard, TRUNCATE or disabled integrity triggers.

Only the immutable, reviewed manifest can be applied. Remote reservation release is
performed through the existing authenticated cancellation API before a new manifest.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from uuid import uuid4

from django.apps import apps
from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.utils import timezone

from ..attachments.models import Attachment, AttachmentLink
from ..audit.models import BusinessAction
from ..shared.serializers import wire

BUSINESS = set('''demanddocument demandline demandsubmission procurementtask tasksource taskproduct
 taskproductsource intakereview taskassignment sourcechangerequest tasknodeoperation tasknoderecord
 taskarchive taskflowstate tasktechnicalstate taskpreparationregistration taskflowcommand bomrun
 bomrunline materialdisposition prepurchase purchasemakingcommand purchaseorder purchaseorderline
 purchaseallocation purchasecontractversion purchasereview arrivalfollowup returnrequest returnresolution
 suppliercontractcommand purchasemergecommand purchasemergesource purchasemergesource_tasks
 inventoryreservation inventorytransferrequest stockconfirmation productionorder productionline
 warehousefeedback warehousepublication warehousedispatchcommand warehousemessage finishedinbounddispatch
 warehousereservationowner warehousereservationcommand workshoptask productionallocation productionreport
 productionhandoff warehousecollaboration productiontasksheet productiontasksheetline
 workshopexecutionstep productionfeedingplan productionfeedingtaskline productionfeedingpublication
 assemblytarget assemblysheet assemblysheetline settlementpolicy purchaseexpense expenseallocation
 inputinvoice invoiceallocation invoicereview paymentbatch paymentdraft paymentrequest paymentrequestline
 paymentinvoiceusage paymenttransaction paymenttransactionline payableadjustment supplierrefund
 settlementcommand supplieragreement agreementreceipt supplierrelationcommand remindertask remindercommand
 apsplan apsplanitem apstaskpolicy apsdailyload apsexception apscommand'''.split())
# Workshop command results are immutable audit history, with no business-object FK.
KEEP = set('''apppermissionrule appconfigurationrevision ledger supplier supplierledgerprofile productseries
 catalogproduct item businessrolerule warehouseinventoryfact warehousematerialthreshold inventorysnapshot
 inventorypolicy warehousestocksnapshot warehousestockrow warehousestockposition warehousestockrefresh
 warehousestockstate warehousesyncbinding warehousesyncrun warehousesyncpage warehousereservationhistory
 businessaction workshopcommand progressview userworkspacepreference materialsyncstate materialsyncbinding
 workshop workshopresource workshopoperation suppliersettlementdefault
 supplierimportbatch supplierimportprofile supplierimportrecord supplierimportprofilechange suppliersupply
 suppliersupplycommand globalprocurementsettings productsyncstate productsyncbinding apsresource
 apscalendarday apstransfer apsmutex'''.split())
PARTIAL = {'attachment', 'attachmentlink', 'warehouseobjectbinding', 'warehouseexternalfact', 'procurementnodeplan', 'importedsnapshot'}
UUID = 'b6a8a116-d267-4755-b300-758729d7750b'


def digest(value):
    return hashlib.sha256(json.dumps(value, default=str, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def model_map():
    models = {m._meta.model_name: m for m in apps.get_app_config('procurement_management_api').get_models(include_auto_created=True) if m._meta.managed}
    unknown = set(models)-BUSINESS-KEEP-PARTIAL
    # Parentheses are explicit: the complete policy must match the actual schema.
    missing = (BUSINESS|KEEP|PARTIAL)-set(models)
    if unknown or missing:
        raise CommandError(f'清理策略与模型不一致：新增 {sorted(unknown)}；缺失 {sorted(missing)}')
    return models


def validate_destination(path):
    path = Path(path).resolve()
    root = Path('/usr/local/mj_program_platform/backups').resolve()
    if not path.is_relative_to(root):
        raise CommandError('清理清单和附件归档只能写入平台 backups 新盘目录')
    mount = json.loads(subprocess.check_output(['findmnt', '-J', '-T', str(root), '-o', 'SOURCE,FSTYPE,UUID'], text=True))['filesystems'][0]
    if mount.get('source', '').split('[')[0] != '/dev/sda' or mount.get('fstype') != 'xfs' or mount.get('uuid') != UUID:
        raise CommandError('指定 /dev/sda XFS 备份盘未正确挂载，拒绝写入')
    return path


def selected(models):
    result = {name: models[name].objects.all() for name in BUSINESS}
    object_ids = {str(pk) for query in result.values() if query.model._meta.pk.get_internal_type() == 'UUIDField' for pk in query.values_list('pk', flat=True)}
    result['attachmentlink'] = AttachmentLink.objects.filter(object_id__in=object_ids)
    attachments = set(result['attachmentlink'].values_list('attachment_id', flat=True))
    for name, field in [('purchaseorder', 'supplier_contract_original_id'), ('purchasecontractversion', 'original_attachment_id')]:
        attachments.update(result[name].exclude(**{field: None}).values_list(field, flat=True))
    shared = AttachmentLink.objects.filter(attachment_id__in=attachments).exclude(object_id__in=object_ids).values_list('attachment_id', flat=True)
    result['attachment'] = Attachment.objects.filter(pk__in=attachments).exclude(pk__in=shared)
    for name in ('warehouseobjectbinding', 'warehouseexternalfact'):
        result[name] = models[name].objects.filter(target_id__in=object_ids)
    result['procurementnodeplan'] = models['procurementnodeplan'].objects.filter(object_id__in=object_ids)
    # These envelopes describe the business documents being removed. Catalog and
    # inventory envelopes remain authoritative and must retain their identity.
    result['importedsnapshot'] = models['importedsnapshot'].objects.filter(kind__in=('sales', 'production', 'warehouse'))
    return result


def row_manifest(query):
    return [{'id': str(row[query.model._meta.pk.attname]), 'version': str(row.get('row_version', '')),
        'sha256': digest(row)} for row in query.order_by('pk').values().iterator(chunk_size=500)]


def retained_manifest(query):
    if connection.vendor != 'postgresql':
        rows = row_manifest(query)
        return {'count': len(rows), 'sha256': digest(rows)}
    # Hash every stored field inside the same database snapshot. Only the final
    # count and digest cross the connection, including for large stock history.
    from django.core.exceptions import EmptyResultSet
    try:
        sql, params = query.order_by().values().query.sql_with_params()
    except EmptyResultSet:
        return {'count': 0, 'sha256': hashlib.sha256(b'').hexdigest()}
    key = connection.ops.quote_name(query.model._meta.pk.column)
    with connection.cursor() as cursor:
        cursor.execute(f"""
            WITH frozen_hashes AS MATERIALIZED (
                SELECT frozen_row.{key} AS row_key,
                    encode(sha256(convert_to(to_jsonb(frozen_row)::text, 'UTF8')), 'hex') AS row_digest
                FROM ({sql}) AS frozen_row
            )
            SELECT count(*), encode(sha256(convert_to(COALESCE(string_agg(
                row_digest, '' ORDER BY row_key), ''), 'UTF8')), 'hex')
            FROM frozen_hashes
        """, params)
        count, checksum = cursor.fetchone()
    return {'count': count, 'sha256': checksum}


def blockers(models):
    result = []
    for row in models['warehousereservationowner'].objects.all():
        facts = row.facts
        from decimal import Decimal
        held = Decimal(str(facts.get('requestedQuantity', 0)))-Decimal(str(facts.get('releasedQuantity', 0)))-Decimal(str(facts.get('consumedQuantity', 0)))
        consumed = Decimal(str(facts.get('consumedQuantity', 0)))
        if row.status not in ('cancelled', 'released') and (held > 0 or row.status not in ('active', 'confirmed')):
            result.append({'kind': 'reservation', 'id': str(row.pk), 'taskId': str(row.task_id), 'ownerKey': row.owner_key,
                'message': '须通过原预留取消接口确认释放；未知结果不视为释放', 'payload': {'ledgerId': str(row.ledger_id),
                'companyId': str(facts.get('companyId', '')), 'owners': [{'ownerKey': row.owner_key, 'version': str(row.remote_version)}]}})
        if consumed > 0:
            result.append({'kind': 'consumed_inventory', 'id': str(row.pk), 'message': '已有实物领用，须核对并通过原业务接口处理，禁止本地抹除'})
    for row in models['warehousereservationcommand'].objects.exclude(status__in=('confirmed', 'cancelled', 'failed')).values('id', 'status'):
        result.append({'kind': 'pending_remote_command', **wire(row)})
    for name in ('warehousepublication', 'finishedinbounddispatch', 'productionfeedingpublication'):
        for pk in models[name].objects.values_list('pk', flat=True):
            result.append({'kind': 'external_publication', 'model': name, 'id': str(pk), 'message': '已有外部发布，须核对外部引用并通过原业务接口撤回后重新生成清单'})
    # An unpublished local draft has no external revision. Even revision zero
    # is an external fact and must retain the external-reference protection.
    for row in models['productionorder'].objects.filter(external_revision__isnull=False).values_list('pk', flat=True):
        result.append({'kind': 'external_production', 'id': str(row)})
    return result


def snapshot():
    models = model_map()
    choices = selected(models)
    tables = {name: {'table': models[name]._meta.db_table, 'records': row_manifest(query)} for name, query in sorted(choices.items())}
    kept = {}
    for name, model in sorted(models.items()):
        query = model.objects.all()
        if name in choices:
            query = query.exclude(pk__in=choices[name].values('pk'))
        kept[name] = retained_manifest(query)
    value = {'schema': 2, 'app': 'procurement-management',
        'retainedDigest': 'postgres-row-sha256-v1' if connection.vendor == 'postgresql' else 'python-row-sha256-v1',
        'tables': tables, 'retained': kept, 'blockers': blockers(models)}
    value['sha256'] = digest(value)
    return value


def archive_attachments(directory, manifest):
    archive = directory/'attachments'
    archive.mkdir(exist_ok=True)
    records = []
    ids = [row['id'] for row in manifest['tables']['attachment']['records']]
    media = Path(settings.MEDIA_ROOT).resolve()
    for row in Attachment.objects.filter(pk__in=ids):
        source = (media/row.storage_key).resolve()
        if not source.is_relative_to(media) or not source.is_file():
            raise CommandError(f'业务附件不可读取：{row.pk}')
        target = archive/str(row.pk)
        shutil.copyfile(source, target)
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual != row.sha256 or target.stat().st_size != row.size:
            raise CommandError(f'业务附件校验失败：{row.pk}')
        records.append({'id': str(row.pk), 'storageKey': row.storage_key, 'sha256': actual, 'size': row.size})
    (directory/'attachments.json').write_text(json.dumps(records, ensure_ascii=False, indent=2))
    return records


def prepare(directory):
    directory = validate_destination(directory)
    directory.mkdir(parents=True, exist_ok=False)
    with transaction.atomic():
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        manifest = snapshot()
        archive_attachments(directory, manifest)
    (directory/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest


def apply(directory, expected_digest, operator):
    directory = validate_destination(directory)
    manifest = json.loads((directory/'manifest.json').read_text())
    original = {key: value for key, value in manifest.items() if key != 'sha256'}
    if digest(original) != expected_digest or manifest['sha256'] != expected_digest:
        raise CommandError('清单摘要不一致，拒绝清理')
    if manifest['blockers']:
        raise CommandError('清单含库存占用或外部引用阻塞，请通过原业务接口处理并重新生成清单')
    if connection.vendor != 'postgresql':
        raise CommandError('正式切换必须使用 PostgreSQL')
    if not operator:
        raise CommandError('须提供本次维护的实际操作人 userId')
    models = model_map()
    attachments = json.loads((directory/'attachments.json').read_text())
    for row in attachments:
        if hashlib.sha256((directory/'attachments'/row['id']).read_bytes()).hexdigest() != row['sha256']:
            raise CommandError('附件归档不完整，拒绝清理')
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute('SET LOCAL lock_timeout = \'10s\'')
        # In one fixed order, also lock retained tables while comparing the frozen baseline.
        for table in sorted(model._meta.db_table for model in models.values()):
            cursor.execute(f'LOCK TABLE {connection.ops.quote_name(table)} IN SHARE ROW EXCLUSIVE MODE')
        current = snapshot()
        if current['sha256'] != expected_digest:
            raise CommandError('版本、记录或保留目录已变化，请重新生成最终清单；未删除任何数据')
        cursor.execute('SET CONSTRAINTS ALL DEFERRED')
        counts = {}
        for name, table in manifest['tables'].items():
            ids = [row['id'] for row in table['records']]
            counts[name] = len(ids)
            for offset in range(0, len(ids), 500):
                model = models[name]
                values = [model._meta.pk.to_python(value) for value in ids[offset:offset+500]]
                marks = ','.join(['%s']*len(values))
                cursor.execute(f'DELETE FROM {connection.ops.quote_name(model._meta.db_table)} WHERE {connection.ops.quote_name(model._meta.pk.column)} IN ({marks})', values)
        cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        after = snapshot()
        # Preserve every pre-existing audit and master row byte for byte.
        if after['retained'] != manifest['retained'] or any(table['records'] for table in after['tables'].values()):
            raise CommandError('清理后校验不一致，事务回滚')
        BusinessAction.objects.create(object_type='prepurchase-cutover', object_id=uuid4(), action='business_test_cleanup',
            effective_user_id=operator, actor_user_id=operator, created_by_user_id=operator,
            detail={'manifestSha256': expected_digest, 'counts': counts, 'directory': str(directory)})
    result = {'completedAt': timezone.now().isoformat(), 'manifestSha256': expected_digest, 'counts': counts}
    (directory/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    # Original files stay archived and on disk; separate retention housekeeping may remove them later.
    return result
