import shutil
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from django.core.management.base import CommandError
from django.core.management import call_command
import json
from django.test import TransactionTestCase
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..maintenance.prepurchase_cutover import prepare, apply, snapshot
from ..purchases.prepurchase_models import PrePurchase
from ..tasks.models import ProcurementTask
from ..catalogs.models import Item, Supplier, Ledger
from ..audit.models import BusinessAction


class CutoverTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.directory = Path('/usr/local/mj_program_platform/backups/apps/procurement-management/prepurchase-20261117/verification')/('cleanup-'+str(uuid4()))
        self.addCleanup(lambda: shutil.rmtree(self.directory, ignore_errors=True))
        self.task_row = self.received_task()
        self.save(self.task_row, self.preview(self.task_row))

    def test_command_refuses_missing_or_unverified_final_database_backup(self):
        manifest = prepare(self.directory)
        command = {'output': str(self.directory), 'apply_digest': manifest['sha256'],
            'operator': 'manager', 'writes_paused': True}
        with self.assertRaisesMessage(CommandError, '须提供本次最终数据库备份'):
            call_command('prepare_pre_purchase_cutover', **command)
        backup = self.directory/'database.dump'
        backup.write_bytes(b'unverified')
        evidence = self.directory/'backup-databases.json'
        evidence.write_text(json.dumps({'procurement-management': {'path': str(backup),
            'bytes': backup.stat().st_size, 'sha256': 'invalid', 'verified': False}}))
        with self.assertRaisesMessage(CommandError, '数据库备份不可读或摘要不一致'):
            call_command('prepare_pre_purchase_cutover', database_backup_evidence=str(evidence), **command)
        self.assertTrue(ProcurementTask.objects.exists())

    def test_manifest_and_cleanup_preserve_all_master_inventory_and_audit(self):
        from ..shared.snapshot_models import ImportedSnapshot
        for kind in ('sales','inventory'):
            ImportedSnapshot.objects.create(kind=kind, source_key='test', source_revision=1, content_signature='test', payload={}, created_by_user_id='test')
        manifest = prepare(self.directory)
        self.assertFalse(manifest['blockers'])
        counts = (Item.objects.count(), Supplier.objects.count(), Ledger.objects.count(), BusinessAction.objects.count())
        result = apply(self.directory, manifest['sha256'], 'manager')
        self.assertGreater(result['counts']['procurementtask'], 0)
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(PrePurchase.objects.exists())
        self.assertEqual((Item.objects.count(), Supplier.objects.count(), Ledger.objects.count()), counts[:3])
        self.assertEqual(BusinessAction.objects.count(), counts[3]+1)
        self.assertEqual(list(ImportedSnapshot.objects.values_list('kind',flat=True)), ['inventory'])

    def test_shared_attachment_is_retained_and_dedicated_attachment_archived(self):
        from tempfile import TemporaryDirectory
        from django.test import override_settings
        from ..attachments.models import Attachment, AttachmentLink
        from hashlib import sha256
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            rows=[]
            for name in ('dedicated','shared'):
                content=name.encode();Path(media,name).write_bytes(content)
                row=Attachment.objects.create(ledger=self.ledger, storage_key=name,filename=name,size=len(content),sha256=sha256(content).hexdigest(),created_by_user_id='test')
                AttachmentLink.objects.create(ledger=self.ledger,attachment=row,object_type='procurementtask',object_id=self.task_row['id'],created_by_user_id='test')
                rows.append(row)
            AttachmentLink.objects.create(ledger=self.ledger,attachment=rows[1],object_type='item',object_id=self.item.pk,created_by_user_id='test')
            manifest=prepare(self.directory)
            self.assertEqual([row['id'] for row in manifest['tables']['attachment']['records']],[str(rows[0].pk)])
            self.assertEqual((self.directory/'attachments'/str(rows[0].pk)).read_bytes(),b'dedicated')
            apply(self.directory,manifest['sha256'],'manager')
            self.assertEqual(list(Attachment.objects.values_list('pk',flat=True)),[rows[1].pk])
            self.assertEqual(AttachmentLink.objects.count(),1)

    def test_changed_version_blocks_without_any_partial_delete(self):
        manifest = prepare(self.directory)
        ProcurementTask.objects.filter(pk=self.task_row['id']).update(row_version=99)
        with self.assertRaisesMessage(CommandError, '版本、记录或保留目录已变化'):
            apply(self.directory, manifest['sha256'], 'manager')
        self.assertTrue(PrePurchase.objects.exists())
        self.assertTrue(ProcurementTask.objects.exists())

    def test_immutable_workshop_command_audit_is_retained_with_trigger_enabled(self):
        from django.db import IntegrityError, transaction
        from ..workshops.models import WorkshopCommand
        command = WorkshopCommand.objects.create(ledger=self.ledger, operation_id=uuid4(),
            signature='cutover-audit', result={'taskId': self.task_row['id']}, created_by_user_id='test')
        before = list(WorkshopCommand.objects.values())
        manifest = prepare(self.directory)
        self.assertNotIn('workshopcommand', manifest['tables'])
        self.assertEqual(manifest['retained']['workshopcommand']['count'], 1)
        apply(self.directory, manifest['sha256'], 'manager')
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertEqual(list(WorkshopCommand.objects.values()), before)
        with self.assertRaisesMessage(IntegrityError, 'immutable workshop history'):
            with transaction.atomic():
                WorkshopCommand.objects.filter(pk=command.pk).delete()

    def test_retained_digest_is_order_independent_and_covers_unversioned_fields(self):
        from ..maintenance.prepurchase_cutover import retained_manifest
        before = retained_manifest(Item.objects.all())
        self.assertEqual(before, retained_manifest(Item.objects.order_by('-pk')))
        manifest = prepare(self.directory)
        Item.objects.filter(pk=self.item.pk).update(brand='保留字段\u200b')
        after = retained_manifest(Item.objects.all())
        self.assertEqual(before['count'], after['count'])
        self.assertNotEqual(before['sha256'], after['sha256'])
        with self.assertRaisesMessage(CommandError, '版本、记录或保留目录已变化'):
            apply(self.directory, manifest['sha256'], 'manager')
        self.assertTrue(PrePurchase.objects.exists())
        self.assertTrue(ProcurementTask.objects.exists())

    def test_retained_json_and_empty_query_are_fully_hashed(self):
        from ..maintenance.prepurchase_cutover import retained_manifest
        from ..material_sync.models import MaterialSyncBinding
        from django.utils import timezone
        query = MaterialSyncBinding.objects.filter(pk=999999)
        empty = retained_manifest(MaterialSyncBinding.objects.none())
        self.assertEqual(empty, retained_manifest(query))
        MaterialSyncBinding.objects.create(pk=999999, observed_revision=timezone.now(),
            source_snapshot={'nested': {'quantity': '0', 'unit': ''}})
        before = retained_manifest(query)
        query.update(source_snapshot={'nested': {'unit': '', 'quantity': '0'}})
        self.assertEqual(before, retained_manifest(query))
        query.update(source_snapshot={'nested': {'quantity': '1', 'unit': ''}})
        after = retained_manifest(query)
        self.assertEqual(before['count'], after['count'])
        self.assertNotEqual(before['sha256'], after['sha256'])

    def test_failure_before_audit_rolls_back_all_business_deletion(self):
        manifest = prepare(self.directory)
        before = snapshot()
        with patch('procurement_management_api.maintenance.prepurchase_cutover.BusinessAction.objects.create', side_effect=RuntimeError('injected')):
            with self.assertRaises(RuntimeError):
                apply(self.directory, manifest['sha256'], 'manager')
        self.assertEqual(snapshot()['sha256'], before['sha256'])

    def test_external_reservation_must_be_released_by_business_api(self):
        from ..warehouse_sync.reservations.models import WarehouseReservationOwner
        row = PrePurchase.objects.get()
        WarehouseReservationOwner.objects.create(ledger=self.ledger, task=row.task, product=row.task_product,
            owner_key='test-held', status='active', source_signature='test', remote_version=1,
            facts={'requestedQuantity':'5','releasedQuantity':'0','consumedQuantity':'0','companyId':'17'}, created_by_user_id='test')
        manifest = prepare(self.directory)
        self.assertTrue(any(row['kind']=='reservation' for row in manifest['blockers']))
        with self.assertRaisesMessage(CommandError, '库存占用或外部引用'):
            apply(self.directory, manifest['sha256'], 'manager')
        self.assertTrue(ProcurementTask.objects.exists())

    def production_draft(self, revision=None):
        from ..production.models import ProductionOrder
        source = PrePurchase.objects.get()
        return ProductionOrder.objects.create(ledger=self.ledger, task=source.task,
            disposition=source.disposition, number='CUTOVER-DRAFT',
            external_revision=revision, created_by_user_id='test')

    def test_unpublished_production_draft_can_be_cleaned_up(self):
        from ..production.models import ProductionOrder
        self.production_draft()
        manifest = prepare(self.directory)
        self.assertFalse(manifest['blockers'])
        result = apply(self.directory, manifest['sha256'], 'manager')
        self.assertEqual(result['counts']['productionorder'], 1)
        self.assertFalse(ProductionOrder.objects.exists())

    def test_every_non_null_external_revision_blocks_without_partial_delete(self):
        production = self.production_draft()
        for revision in (0, 1):
            with self.subTest(revision=revision):
                production.external_revision = revision
                production.save(update_fields=['external_revision'])
                directory = self.directory / str(revision)
                manifest = prepare(directory)
                self.assertIn({'kind': 'external_production', 'id': str(production.pk)}, manifest['blockers'])
                with self.assertRaisesMessage(CommandError, '库存占用或外部引用'):
                    apply(directory, manifest['sha256'], 'manager')
                self.assertTrue(PrePurchase.objects.exists())
                self.assertTrue(ProcurementTask.objects.exists())
                self.assertTrue(type(production).objects.filter(pk=production.pk).exists())
