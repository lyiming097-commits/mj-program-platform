"""Incremental BOM confirmation keeps unchanged, formally held material usable."""
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_production_feeding as feeding
from . import test_assembly as assembly
from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..bom.disposition_services import disposition_source
from ..inventory.models import WarehouseInventoryFact
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..workshops.feeding_services import candidates
from ..workshops.feeding_models import ProductionFeedingPlan
from ..workshops.issue_materials import availability, held_capacity


class BomReservationBasisTests(WorkshopFixtures, ProcurementTests):
    issue_body = feeding.ProductionFeedingTests.issue_body
    material = feeding.ProductionFeedingTests.material
    draft = assembly.AssemblyTests.draft

    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def inputs(self):
        order, product = self.source()
        selection = self.material(order, product)
        owner = WarehouseReservationOwner.objects.get(pk=selection['ownerId'])
        return order, product, owner

    def reconfirm(self, order):
        previous = order.disposition.bom_run_line.run
        latest = BomRun.objects.create(ledger=self.ledger, task_product=previous.task_product,
            run_no=previous.task_product.bom_runs.order_by('-run_no').first().run_no + 1,
            source_signature=uuid4().hex,
            product_quantity=previous.product_quantity, confirmed_at=timezone.now(),
            created_by_user_id='manager')
        copies = {}
        for row in previous.lines.order_by('line_no'):
            values = {field.attname: getattr(row, field.attname) for field in row._meta.concrete_fields
                if field.name not in {'id', 'created_at', 'updated_at', 'row_version'}}
            values.update(run_id=latest.pk, parent_line_id=None)
            copies[row.pk] = BomRunLine.objects.create(**values)
        for row in previous.lines.all():
            if row.parent_line_id:
                copies[row.pk].parent_line = copies[row.parent_line_id]
                copies[row.pk].save(update_fields=['parent_line'])
        return latest

    def assembly_inputs(self):
        order, product, owner = self.inputs()
        material = order.disposition.bom_run_line.run.lines.get(line_no=2)
        material.parent_line = None
        material.save(update_fields=['parent_line'])
        MaterialDisposition.objects.create(ledger=self.ledger, source_key=disposition_source(material),
            bom_run_line=material, action='reserve', quantity='8', created_by_user_id='manager')
        order.lines.update(completed_quantity=10)
        return order, product, owner

    def dispatch_assembly(self, sheet):
        row = sheet['feedingCandidates'][0]
        return self.api('post', f"assembly/sheets/{sheet['id']}/dispatch", {
            'operationId': str(uuid4()), 'expectedVersion': sheet['version'],
            'routeSignature': sheet['routeSignature'], 'feedingPlan': [
                {key: row[key] for key in ('ownerId', 'runLineId', 'sourceSignature', 'targetId')}
                | {'workshopCode': 'assembly', 'totalQuantity': '8'}]})['item']

    def test_unchanged_held_input_remains_issuable_after_incremental_confirmation(self):
        order, product, owner = self.inputs()
        latest = self.reconfirm(order)
        state = availability(order)
        self.assertTrue(state['canIssue'], state['reasons'])
        row = candidates(product)[0]
        self.assertEqual(row['sourceSignature'], owner.source_signature)
        self.assertEqual(row['runLineId'], str(latest.lines.get(line_no=2).pk))
        result = self.issue_via_sheet(order.pk, self.issue_body(order,
            feedingPlan=[{key: row[key] for key in ('ownerId', 'runLineId', 'sourceSignature')}
                | {'workshopCode': 'sheet', 'totalQuantity': '8'}]))['item']
        plan = ProductionFeedingPlan.objects.get()
        self.assertEqual(plan.bom_line.run_id, latest.pk)
        self.assertEqual(plan.source_signature, owner.source_signature)
        self.assertEqual(plan.material_quantity, Decimal(8))
        self.assertTrue(result['taskIds'])

    def test_assembly_recognizes_old_hold_without_reporting_a_false_shortage(self):
        order, product, owner = self.assembly_inputs()
        self.reconfirm(order)
        sheet = self.draft(product, '1')
        self.assertTrue(sheet['materialAvailability']['canIssue'], sheet['materialAvailability'])
        display = next(row for row in sheet['feedingMaterials'] if row['itemCode'] == self.item.code
            and row['directForAssembly'] and row['ownerId'])
        self.assertEqual(display['assignmentBlockedReason'], '')
        self.assertEqual(display['sourceSignature'], owner.source_signature)
        self.dispatch_assembly(sheet)

    def test_reconfirmation_preserves_frozen_assembly_plan_for_next_batch(self):
        order, product, owner = self.assembly_inputs()
        self.dispatch_assembly(self.draft(product, '1'))
        plan = ProductionFeedingPlan.objects.get()
        original_line = plan.bom_line_id
        self.reconfirm(order)
        self.dispatch_assembly(self.draft(product, '1'))
        plan.refresh_from_db()
        self.assertEqual(ProductionFeedingPlan.objects.count(), 1)
        self.assertEqual(plan.bom_line_id, original_line, '已下发的材料归属保留原始冻结快照')
        self.assertEqual(plan.source_signature, owner.source_signature)
        self.assertEqual(list(plan.task_lines.values_list('quantity', flat=True)), [Decimal('.8'), Decimal('.8')])

    def test_changed_material_or_parent_basis_still_requires_reconfirmation(self):
        for change in ('quantity', 'parent', 'supply', 'product_quantity', 'unknown_signature'):
            with self.subTest(change=change):
                order, product, owner = self.inputs()
                latest = self.reconfirm(order)
                line = latest.lines.select_related('run').get(line_no=2)
                if change == 'quantity':
                    line.quantity = Decimal(9)
                    line.save(update_fields=['quantity'])
                elif change == 'parent':
                    latest.lines.filter(line_no=1).update(source_level_path='other-parent')
                elif change == 'supply':
                    latest.lines.filter(line_no=1).update(source_type='outsource')
                elif change == 'product_quantity':
                    latest.product_quantity = Decimal(20)
                    latest.save(update_fields=['product_quantity'])
                    line.run = latest
                else:
                    owner.source_signature = 'unknown'
                    owner.save(update_fields=['source_signature'])
                self.assertEqual(held_capacity(owner, line, latest.source_signature), 0)
                self.assertFalse(availability(order)['canIssue'])
                self.assertEqual(candidates(product), [])

    def test_parts_preview_allows_self_made_items_without_raw_inputs(self):
        order, _ = self.source()
        result = self.api('get', f'bom-runs/{order.disposition.bom_run_line.run_id}')['item']
        self.assertEqual(result['warnings'], [])
        self.assertFalse(any(row['purchaseMaterial'] for row in result['lines']))

    def test_missing_bom_snapshot_keeps_its_warning(self):
        order, _ = self.source()
        run = order.disposition.bom_run_line.run
        run.missing_bom = True
        run.save(update_fields=['missing_bom'])
        result = self.api('get', f'bom-runs/{run.pk}')['item']
        self.assertEqual(result['warnings'], ['产品档案 BOM 快照缺失，请核对来源'])

    def test_whole_purchase_and_outsourcing_do_not_require_internal_raw_bom(self):
        order, _ = self.source()
        parent = order.disposition.bom_run_line
        BomRunLine.objects.create(ledger=self.ledger, run=parent.run, parent_line=parent,
            line_no=2, item=self.item, item_name='整件供货内部结构', unit='件', quantity='10',
            source_type='make', source_level_path='1.1', created_by_user_id='manager')
        for supply in ('buy', 'outsource'):
            with self.subTest(supply=supply):
                parent.source_type = supply
                parent.save(update_fields=['source_type'])
                result = self.api('get', f'bom-runs/{parent.run_id}')['item']
                self.assertEqual(result['warnings'], [])

    def test_warehouse_material_id_resolves_real_hold_without_local_item_id(self):
        order, _, owner = self.inputs()
        line = order.disposition.bom_run_line.run.lines.select_related('run').get(line_no=2)
        WarehouseInventoryFact.objects.create(company_external_id='1', warehouse_external_id='WH-1',
            material_external_id='WAREHOUSE-RAW', company_name='测试公司', warehouse_name='测试仓库',
            item=self.item, item_code=self.item.code, item_name=self.item.name, unit='件',
            qualified_on_hand='8', available_quantity='0', business_reserved_quantity='8',
            as_of=timezone.now(), created_by_user_id='manager')
        owner.facts['allocations'] = [{'kind': 'outbound', 'companyId': '1', 'warehouseId': 'WH-1',
            'materialId': 'WAREHOUSE-RAW', 'unit': '件', 'heldQuantity': '8'}]
        owner.save(update_fields=['facts'])
        self.assertTrue(availability(order)['canIssue'],
            '真实仓储分配只带 materialId；不能因没有采购本地 itemId 将有效预留读成零')
        for invalid in ({'materialId': 'OTHER', 'itemId': str(self.item.pk)}, {'unit': '台'}):
            with self.subTest(invalid=invalid):
                original = owner.facts['allocations'][0].copy()
                owner.facts['allocations'][0].update(invalid)
                owner.save(update_fields=['facts'])
                self.assertEqual(held_capacity(owner, line, line.run.source_signature), 0)
                owner.facts['allocations'][0] = original
