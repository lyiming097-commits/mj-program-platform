from decimal import Decimal
from uuid import uuid4
from django.utils import timezone
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_assembly as assembly_fixtures
from ..bom.models import BomRun, BomRunLine
from ..bom.disposition_services import disposition_source
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..workshops.models import WorkshopTask
from ..workshops.feeding_models import ProductionFeedingPlan, ProductionFeedingTaskLine, ProductionFeedingPublication
from ..workshops.feeding_feed import payload
from ..workshops.feeding_services import candidates


class ProductionFeedingTests(WorkshopFixtures, ProcurementTests):
    draft = assembly_fixtures.AssemblyTests.draft

    def issue_body(self, order, codes=('sheet_cut',), **kwargs):
        from ..workshops.process_routes import issue_context
        context = issue_context(order)
        return self.cmd(order, routeSignature=context['routeSignature'], routes=[{
            'lineId':str(line.pk), 'steps':[{'processCode':code} for code in codes]}
            for line in order.lines.all()], **kwargs)

    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def material(self, order, product, quantity='8'):
        run = order.disposition.bom_run_line.run
        line = BomRunLine.objects.create(ledger=self.ledger, run=run, parent_line=order.disposition.bom_run_line,
            line_no=2, source_level_path='2',
            item=self.item, item_code=self.item.code, item_name=self.item.name, unit='件', quantity=quantity,
            source_type='purchase', suggested_action='reserve', created_by_user_id='manager')
        owner = WarehouseReservationOwner.objects.create(ledger=self.ledger, task=product.task, product=product,
            owner_key='bom:'+disposition_source(line), source_signature=run.source_signature,
            status='active', facts={'companyId':'1', 'reservedQuantity':quantity, 'consumedQuantity':'0',
                'allocations':[{'kind':'outbound', 'companyId':'1', 'itemId':str(line.item_id), 'heldQuantity':quantity}]}, created_by_user_id='manager')
        return {'ownerId':str(owner.pk), 'runLineId':str(line.pk), 'sourceSignature':run.source_signature,
            'workshopCode':'sheet', 'totalQuantity':quantity}

    def test_processing_selects_actual_consumption_workshop_and_replay(self):
        order, product = self.source()
        selection = self.material(order, product)
        body = self.issue_body(order, ('sheet_cut', 'wood'), feedingPlan=[selection])
        first = self.issue_via_sheet(order.pk, body)['item']
        self.assertEqual(first, self.issue_via_sheet(order.pk, body)['item'])
        self.assertEqual(ProductionFeedingTaskLine.objects.count(), 1)
        publication = ProductionFeedingPublication.objects.get()
        source = payload(publication)
        self.assertEqual(publication.task.workshop.code, 'sheet')
        self.assertEqual(source['feedingLines'][0]['quantity'], '8.000000')
        self.assertEqual(source['qualifiedQuantity'], '0')
        self.assertFalse(publication.task.warehouse_requests.exists())

    def test_assembly_batches_prorate_with_six_decimal_tail(self):
        order, product = self.source()
        selection = self.material(order, product, '0.000001')
        run = order.disposition.bom_run_line.run
        run.product_quantity = 3
        run.save()
        order.lines.update(completed_quantity=10)
        from ..bom.models import MaterialDisposition
        material = BomRunLine.objects.get(pk=selection['runLineId'])
        material.parent_line = None
        material.save()
        MaterialDisposition.objects.create(ledger=self.ledger, source_key=disposition_source(material),
            bom_run_line=material, action='reserve', quantity=material.quantity, created_by_user_id='manager')
        selection['workshopCode'] = 'assembly'
        quantities = []
        for _ in range(3):
            sheet = self.draft(product, '1')
            row = dict(selection, targetId=sheet['lines'][0]['id'])
            self.api('post', f"assembly/sheets/{sheet['id']}/dispatch", {
                'operationId':str(uuid4()), 'expectedVersion':sheet['version'], 'routeSignature':sheet['routeSignature'], 'feedingPlan':[row]})
            task = WorkshopTask.objects.get(assembly_line__sheet_id=sheet['id'])
            quantities.append(task.feeding_lines.get().quantity)
            if quantities[-1] == 0:
                from ..workshops.material_readiness import readiness
                self.assertEqual(Decimal(readiness(task)['readyQuantity']), task.quantity)
        self.assertEqual(quantities, [Decimal('0'), Decimal('0'), Decimal('0.000001')])
        self.assertEqual(ProductionFeedingPublication.objects.count(), 1)

    def test_existing_task_can_confirm_and_stale_or_foreign_material_is_rejected(self):
        order, product = self.source()
        selection = self.material(order, product)
        from .legacy_workshops import historical_order
        issued = historical_order(order, product, ['sheet'])
        task = WorkshopTask.objects.get(pk=issued['taskIds'][0])
        body = self.cmd(task, feedingPlan=[selection])
        self.api('post', f'workshops/tasks/{task.pk}/feeding-plan', body, user='outsider', status=403)
        self.api('post', f'workshops/tasks/{task.pk}/feeding-plan', {**body, 'feedingPlan':[{**selection,'sourceSignature':'stale'}]}, status=409)
        self.api('post', f'workshops/tasks/{task.pk}/feeding-plan', body)
        self.assertEqual(ProductionFeedingPlan.objects.count(), 1)
        task.refresh_from_db()
        self.api('post', f'workshops/tasks/{task.pk}/feeding-plan', self.cmd(task, feedingPlan=[{**selection,'totalQuantity':'9'}]), status=409)

    def test_repeated_workshop_requires_explicit_segment(self):
        order, product = self.source()
        selection = self.material(order, product)
        body = self.issue_body(order, ('sheet_cut', 'wood', 'sheet_weld'), feedingPlan=[selection])
        self.issue_via_sheet(order.pk, body, status=400)
        self.assertFalse(WorkshopTask.objects.exists())
        result = self.issue_via_sheet(order.pk, {
            **body, 'operationId':str(uuid4()), 'feedingPlan':[{**selection, 'routeSegment':2}]})['item']
        line = ProductionFeedingTaskLine.objects.get()
        self.assertEqual(line.task.route_segment, 2)
        self.assertIn(str(line.task_id), result['taskIds'])
        self.assertEqual(line.plan.production_scope, 'production:'+str(line.task.production_line_id)+':segment:2')

    def recalculate(self, order, *, confirmed=False, split_key=None):
        basis = order.disposition.bom_run_line.run
        return BomRun.objects.create(ledger=self.ledger, task_product=basis.task_product,
            split_key=basis.split_key if split_key is None else split_key,
            run_no=basis.task_product.bom_runs.order_by('-run_no').first().run_no + 1,
            source_signature='recalculated-' + uuid4().hex, product_quantity=basis.product_quantity,
            source_product_archive_id=basis.source_product_archive_id, source_product_code=basis.source_product_code,
            source_bom_revision=basis.source_bom_revision, bom_source_snapshot=basis.bom_source_snapshot,
            confirmed_at=timezone.now() if confirmed else None, created_by_user_id='manager')

    def test_unconfirmed_recalculation_keeps_confirmed_material_issuable(self):
        order, product = self.source()
        selection = self.material(order, product)
        pending = self.recalculate(order)
        rows = candidates(product)
        self.assertEqual([row['runLineId'] for row in rows], [selection['runLineId']])
        result = self.issue_via_sheet(order.pk,
            self.issue_body(order, feedingPlan=[selection]))['item']
        feeding = ProductionFeedingTaskLine.objects.get()
        self.assertIn(str(feeding.task_id), result['taskIds'])
        self.assertEqual(str(feeding.plan.bom_line_id), selection['runLineId'])
        self.assertEqual(feeding.quantity, Decimal('8'))
        pending.refresh_from_db()
        self.assertIsNone(pending.confirmed_at)

    def test_unconfirmed_recalculation_allows_existing_task_feeding_confirmation(self):
        order, product = self.source()
        selection = self.material(order, product)
        from .legacy_workshops import historical_order
        issued = historical_order(order, product, ['sheet'])
        task = WorkshopTask.objects.get(pk=issued['taskIds'][0])
        self.recalculate(order)
        detail = self.api('get', f'workshops/tasks/{task.pk}')['item']
        self.assertEqual(detail['feedingCandidates'][0]['runLineId'], selection['runLineId'])
        self.api('post', f'workshops/tasks/{task.pk}/feeding-plan', self.cmd(task, feedingPlan=[selection]))
        self.assertEqual(ProductionFeedingTaskLine.objects.get().quantity, Decimal('8'))

    def test_unconfirmed_recalculation_allows_assembly_dispatch(self):
        order, product = self.source()
        selection = self.material(order, product)
        selection['workshopCode'] = 'assembly'
        order.lines.update(completed_quantity=10)
        from ..bom.models import MaterialDisposition
        material = BomRunLine.objects.get(pk=selection['runLineId'])
        material.parent_line = None
        material.save()
        MaterialDisposition.objects.create(ledger=self.ledger, source_key=disposition_source(material),
            bom_run_line=material, action='reserve', quantity=material.quantity, created_by_user_id='manager')
        sheet = self.draft(product, '1')
        self.recalculate(order)
        self.api('post', f"assembly/sheets/{sheet['id']}/dispatch", {
            'operationId':str(uuid4()), 'expectedVersion':sheet['version'],
            'routeSignature':sheet['routeSignature'],
            'feedingPlan':[{**selection, 'targetId':sheet['lines'][0]['id']}]})
        self.assertEqual(ProductionFeedingTaskLine.objects.get().quantity, Decimal('0.8'))

    def test_newly_confirmed_run_rejects_old_selection_and_uses_new_candidates(self):
        order, product = self.source()
        selection = self.material(order, product)
        latest = self.recalculate(order, confirmed=True)
        response = self.issue_via_sheet(order.pk,
            self.issue_body(order, feedingPlan=[selection]), status=409)
        self.assertIn('已确认', response['error'])
        self.assertFalse(WorkshopTask.objects.exists())
        self.assertFalse(ProductionFeedingPlan.objects.exists())
        self.assertFalse(ProductionFeedingPublication.objects.exists())
        order.refresh_from_db()
        self.assertEqual(order.status, 'draft')
        refreshed = BomRunLine.objects.get(pk=selection['runLineId'])
        refreshed.pk, refreshed.run = None, latest
        refreshed.save()
        source = order.disposition.bom_run_line
        source.pk, source.run = None, latest
        source.save()
        refreshed.parent_line = source
        refreshed.save()
        WarehouseReservationOwner.objects.filter(pk=selection['ownerId']).update(source_signature=latest.source_signature)
        row = candidates(product)[0]
        self.assertEqual(row['runLineId'], str(refreshed.pk))
        refreshed_selection = {key:row[key] for key in ('ownerId', 'runLineId', 'sourceSignature')}
        self.issue_via_sheet(order.pk,
            self.issue_body(order, feedingPlan=[{**refreshed_selection, 'workshopCode':'sheet', 'totalQuantity':'8'}]))
        self.assertEqual(ProductionFeedingPlan.objects.get().bom_line_id, refreshed.pk)

    def test_confirmed_run_of_another_split_does_not_replace_current_basis(self):
        order, product = self.source()
        selection = self.material(order, product)
        self.recalculate(order, confirmed=True, split_key='other-split')
        self.issue_via_sheet(order.pk,
            self.issue_body(order, feedingPlan=[selection]))
        self.assertEqual(str(ProductionFeedingPlan.objects.get().bom_line_id), selection['runLineId'])

    def test_unconfirmed_material_cannot_be_used_without_confirmed_basis(self):
        order, product = self.source()
        selection = self.material(order, product)
        basis = order.disposition.bom_run_line.run
        basis.confirmed_at = None
        basis.save(update_fields=['confirmed_at'])
        self.assertEqual(candidates(product), [])
        self.issue_via_sheet(order.pk,
            self.issue_body(order, feedingPlan=[selection]), status=409)
        self.assertFalse(WorkshopTask.objects.exists())

    def test_assembly_detail_keeps_bom_materials_without_current_reservations_visible(self):
        order, product = self.source()
        selection = self.material(order, product)
        material = BomRunLine.objects.get(pk=selection['runLineId'])
        material.parent_line = None
        material.save(update_fields=['parent_line'])
        run = order.disposition.bom_run_line.run
        parent = run.lines.get(line_no=1)
        missing = BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=3,
            parent_line=parent, source_level_path='1.1', item_code='UNMATCHED', item_name='未匹配材料',
            unit='件', quantity='3', source_type='purchase', created_by_user_id='manager')
        stale = BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=4,
            source_level_path='4', item=self.item, item_code=self.item.code, item_name='来源变化材料',
            unit='件', quantity='4', source_type='purchase', created_by_user_id='manager')
        owner = WarehouseReservationOwner.objects.create(ledger=self.ledger, task=product.task, product=product,
            owner_key='bom:'+disposition_source(stale), source_signature='old-source', status='active',
            facts={'companyId':'1', 'reservedQuantity':'4'}, created_by_user_id='manager')
        sheet = self.draft(product, '1')
        detail = self.api('get', f"assembly/sheets/{sheet['id']}")['item']
        materials = detail.get('feedingMaterials', [])
        self.assertEqual(len(materials), run.lines.count(), '装配下发必须完整显示已确认 BOM，不能只显示有预留的两类材料')
        rows = {row['runLineId']:row for row in materials}
        self.assertEqual(rows[selection['runLineId']]['assignmentBlockedReason'], '')
        self.assertIn('未预留', rows[str(parent.pk)]['assignmentBlockedReason'])
        self.assertIn('未匹配', rows[str(missing.pk)]['assignmentBlockedReason'])
        self.assertEqual(rows[str(missing.pk)]['parentRunLineId'], str(parent.pk))
        self.assertIn('来源已变化', rows[str(stale.pk)]['assignmentBlockedReason'])
        self.assertIsNone(rows[str(stale.pk)]['ownerId'])
        self.assertEqual(rows[str(stale.pk)]['availableQuantity'], '0')
        self.assertEqual([row['runLineId'] for row in detail['feedingCandidates']], [selection['runLineId']])
        owner.refresh_from_db()
        self.assertEqual(owner.source_signature, 'old-source', '读取清单不能改写历史预留')

    def test_assembly_materials_keep_reserved_child_inputs_read_only(self):
        from ..catalogs.models import Item
        order, product = self.source()
        selection = self.material(order, product)
        parent = order.disposition.bom_run_line
        parent.item = Item.objects.create(code='COMPONENT', name='自制组件', unit='件',
            created_by_user_id='manager')
        parent.item_code = parent.item.code
        parent.save(update_fields=['item', 'item_code'])
        material = BomRunLine.objects.get(pk=selection['runLineId'])
        material.parent_line = parent
        material.save(update_fields=['parent_line'])
        sheet = self.draft(product, '1')
        detail = self.api('get', f"assembly/sheets/{sheet['id']}")['item']
        row = next(row for row in detail['feedingMaterials'] if row['runLineId'] == selection['runLineId'])
        self.assertFalse(row['directForAssembly'])
        self.assertIn('前道加工材料', row['assignmentBlockedReason'])
        self.assertEqual(Decimal(row['availableQuantity']), 0)
        self.assertEqual(row['ownerId'], selection['ownerId'])
        self.assertEqual(detail['feedingCandidates'], [])
        self.assertFalse(ProductionFeedingPlan.objects.exists())

    def test_assembly_materials_explain_inactive_reservation_and_missing_company(self):
        order, product = self.source()
        selection = self.material(order, product)
        sheet = self.draft(product, '1')
        owner = WarehouseReservationOwner.objects.get(pk=selection['ownerId'])
        for status, facts, reason in [('pending', {'companyId':'1'}, '未生效'), ('active', {}, '公司归属')]:
            with self.subTest(status=status):
                owner.status, owner.facts = status, facts
                owner.save(update_fields=['status', 'facts'])
                detail = self.api('get', f"assembly/sheets/{sheet['id']}")['item']
                row = next(row for row in detail['feedingMaterials'] if row['runLineId'] == selection['runLineId'])
                self.assertIn(reason, row['assignmentBlockedReason'])
                self.assertEqual(Decimal(row['availableQuantity']), 0)
