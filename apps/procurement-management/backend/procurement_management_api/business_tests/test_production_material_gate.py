from decimal import Decimal
from uuid import uuid4

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_production_feeding as feeding_fixtures
from ..bom.models import BomRunLine
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..workshops.models import WorkshopTask
from ..workshops.feeding_models import ProductionFeedingPublication


class ProductionMaterialGateTests(WorkshopFixtures, ProcurementTests):
    issue_body = feeding_fixtures.ProductionFeedingTests.issue_body
    material = feeding_fixtures.ProductionFeedingTests.material

    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def inputs(self, quantity='8', held=None):
        order, product = self.source()
        selection = self.material(order, product, quantity)
        line = BomRunLine.objects.get(pk=selection['runLineId'])
        line.parent_line = order.disposition.bom_run_line
        line.save()
        owner = WarehouseReservationOwner.objects.get(pk=selection['ownerId'])
        owner.facts.update(allocations=[{'kind': 'outbound', 'companyId': '1',
            'itemId': str(line.item_id), 'heldQuantity': quantity if held is None else held}])
        owner.save()
        return order, selection, owner

    def test_missing_bom_blocks_issue_without_creating_execution(self):
        order, _ = self.source()
        run = order.disposition.bom_run_line.run
        run.missing_bom = True
        run.save(update_fields=['missing_bom'])
        result = self.issue_via_sheet(order.pk, self.issue_body(order), status=409)
        self.assertEqual(result['code'], 'PRODUCTION_MATERIALS_NOT_READY')
        self.assertFalse(WorkshopTask.objects.exists())
        order.refresh_from_db()
        self.assertEqual(order.status, 'draft')

    def test_shortage_is_pending_demand_and_does_not_block_issue(self):
        order,selection,_=self.inputs(held='3')
        self.issue_via_sheet(order.pk,self.issue_body(order,feedingPlan=[selection]))
        from ..workshops.arrival_refresh import tick
        from ..workshops.arrival_models import ProductionArrival
        tick(limit=50)
        self.assertEqual(ProductionArrival.objects.get().state,'waiting')
        self.assertEqual(WorkshopTask.objects.get().feeding_lines.get().quantity,8)

    def test_complete_reserved_inputs_still_require_explicit_feeding_assignment(self):
        order, _, _ = self.inputs()
        result = self.issue_via_sheet(order.pk, self.issue_body(order), status=409)
        self.assertEqual(result['code'], 'PRODUCTION_FEEDING_INCOMPLETE')
        self.assertFalse(WorkshopTask.objects.exists())

    def test_ready_inputs_allow_issue_and_replay_but_not_reporting_before_actual_issue(self):
        order, selection, owner = self.inputs()
        data = self.issue_body(order, feedingPlan=[selection])
        first = self.issue_via_sheet(order.pk, data)['item']
        owner.status = 'cancelled'
        owner.save()
        self.assertEqual(self.issue_via_sheet(order.pk, data)['item'], first)
        task = WorkshopTask.objects.get(pk=first['taskIds'][0])
        self.assertEqual(task.feeding_lines.get().quantity, Decimal(8))
        result = self.api('post', f'workshops/tasks/{task.pk}/reports',
            self.cmd(task, operationIndex=0, quantity='1', workerUserId='production'), status=409)
        self.assertEqual(result['code'], 'MATERIAL_NOT_READY')

    def test_transfer_in_transit_and_cancelled_holds_do_not_count(self):
        for mode in ('transfer', 'cancelled', 'wrong-company'):
            with self.subTest(mode=mode):
                order, selection, owner = self.inputs()
                if mode == 'transfer':
                    owner.facts['allocations'][0]['kind'] = 'transfer'
                    owner.facts['inTransitQuantity'] = '8'
                elif mode == 'cancelled':
                    owner.facts['cancelRequested'] = True
                else:
                    owner.facts['allocations'][0]['companyId'] = 'another-company'
                owner.save()
                self.issue_via_sheet(order.pk,
                    self.issue_body(order, feedingPlan=[selection]))
        self.assertEqual(WorkshopTask.objects.count(),3)

    def test_partial_assignment_cannot_omit_other_required_materials(self):
        order, selection, _ = self.inputs()
        run = order.disposition.bom_run_line.run
        BomRunLine.objects.create(ledger=self.ledger, run=run, parent_line=order.disposition.bom_run_line,
            line_no=3, source_level_path='1.2', item=self.item, item_code=self.item.code,
            item_name='另一材料', unit='件', quantity='4', source_type='buy',
            suggested_action='purchase', created_by_user_id='manager')
        self.issue_via_sheet(order.pk,
            self.issue_body(order, feedingPlan=[selection]), status=409)
        self.assertFalse(WorkshopTask.objects.exists())

    def test_extra_production_scales_required_inputs(self):
        order, selection, owner = self.inputs()
        order.lines.update(quantity=15)
        selection['totalQuantity'] = '12'
        self.issue_via_sheet(order.pk,self.issue_body(order,feedingPlan=[selection]))
        self.assertEqual(WorkshopTask.objects.get().feeding_lines.get().quantity,Decimal(12))

    def test_source_detail_explains_exact_material_shortage(self):
        order, selection, _ = self.inputs(held='3')
        detail = self.api('get', f'production-tasks/{order.pk}')['item']
        state = detail['materialAvailability']
        self.assertTrue(state['canIssue'])
        self.assertEqual(Decimal(state['materials'][0]['shortageQuantity']), Decimal(8))
        self.assertEqual(detail['feedingCandidates'][0]['runLineId'], selection['runLineId'])
