"""Product archive reading remains independent of retired manufacturing settings."""
from django.utils import timezone
from .base import ProcurementTests
from .process_fixtures import ProcessFixtures
from ..assembly.models import AssemblyTarget
from ..material_sync.models import MaterialSyncBinding
from ..workshops.process_routes import assembly_route, resolve_route


class LocalProcessSourceTests(ProcessFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_processes()
        self.archive = {'unit': self.item.unit, 'workshopProcess': ['钣金激光'],
            'timedWorkHours': '7', 'pieceWorkHours': '9', 'processHours': {'assembly': '13'}}
        MaterialSyncBinding.objects.create(source_material_id=101, item=self.item,
            observed_revision=timezone.now(), status='ready', source_snapshot=self.archive)

    def test_archive_manufacturing_fields_do_not_supply_procurement_configuration(self):
        route = resolve_route(self.item, self.item.unit, self.archive,
            [{'processCode': 'sheet_cut'}])
        self.assertTrue(route['canIssue'])
        self.assertIsNone(route['steps'][0]['unitHours'])
        self.assertNotIn('pieceWorkHours', route['source'])

    def test_assembly_keeps_identity_validation_without_configured_hours(self):
        _, product = self.source()
        target = AssemblyTarget.objects.create(ledger=self.ledger, task_product=product,
            name=self.item.name, item_code=self.item.code, unit=self.item.unit, required_quantity=10,
            source_snapshot=self.archive, created_by_user_id='manager')
        route = assembly_route(target)
        self.assertEqual(route['steps'][0]['processCode'], 'assembly')
        self.assertIsNone(route['steps'][0]['unitHours'])
        self.item.unit = '套'
        self.item.save()
        target.refresh_from_db()
        self.assertFalse(assembly_route(target)['canIssue'])

    def test_product_catalog_remains_readable_and_no_process_directory_is_loaded(self):
        result = self.api('get', 'settings/global')
        item = next(row for row in result['catalog']['items'] if row['id'] == str(self.item.pk))
        self.assertEqual(item['code'], self.item.code)
        self.assertNotIn('processEligible', item)
        self.assertIn('products', result['catalog'])
        self.assertIn('assignmentCategoryNodes', result['catalog'])
