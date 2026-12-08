"""Removed merge routes and compatibility for already merged purchase history."""
from uuid import uuid4
from django.db import connection
from django.test import Client
from ..purchases.models import PurchaseOrder, PurchaseAllocation
from ..purchases.merge_models import PurchaseMergeCommand, PurchaseMergeSource
from ..purchases.queries import purchase_detail
from ..tasks.models import TaskPreparationRegistration
from .base import ProcurementTests, PREFIX


def historical_purchase(test, orders):
    """Load a two-source historical fact into an isolated test DB; no merge API."""
    assert len(orders) == 2
    sources = [PurchaseOrder.objects.get(pk=row['id']) for row in orders]
    snapshots = [purchase_detail(source, test.ctx('buyer')) for source in sources]
    first = sources[0]
    target = PurchaseOrder.objects.create(
        ledger=first.ledger, number='HIST-' + uuid4().hex,
        kind=first.kind, purpose=first.purpose, supplier_profile=first.supplier_profile,
        buyer_user_id=first.buyer_user_id, approver_user_id=first.approver_user_id,
        required_date=first.required_date, header=first.header,
        material_purchasing_snapshot=first.material_purchasing_snapshot,
        created_by_user_id='buyer',
    )
    command = PurchaseMergeCommand.objects.create(
        ledger=first.ledger, operation_id=uuid4(), signature='historical-test-fixture',
        created_by_user_id='buyer',
    )
    line_no = 0
    for source, snapshot in zip(sources, snapshots):
        link = PurchaseMergeSource.objects.create(
            ledger=first.ledger, command=command, source=source, target=target,
            snapshot=snapshot, created_by_user_id='buyer',
        )
        link.tasks.set(source.allocations.values_list('task_id', flat=True))
        for line in source.lines.order_by('line_no'):
            line_no += 1
            line.order, line.line_no = target, line_no
            line.save(update_fields=['order', 'line_no'])
            line.allocations.update(order=target)
        source.status = 'merged'
        source.save(update_fields=['status'])
    line_ids = set(map(str, target.lines.values_list('id', flat=True)))
    for row in TaskPreparationRegistration.objects.filter(task_product_id__in=target.allocations.values('task_product_id')):
        for ref in row.execution_refs:
            if ref.get('type') == 'purchase' and ref.get('lineId') in line_ids:
                ref.update(id=str(target.pk), number=target.number)
        row.save(update_fields=['execution_refs'])
    return purchase_detail(PurchaseOrder.objects.get(pk=target.pk), test.ctx('buyer'))


class HistoricalPurchaseTests(ProcurementTests):
    def test_removed_routes_return_404_without_changing_purchases(self):
        self.create_order(); self.create_order()
        baseline = list(PurchaseOrder.objects.values_list('id', 'status', 'row_version'))
        with self.settings(MIDDLEWARE=[]):
            client = Client()
            for path in ('merge-candidates', 'merge-preview', 'merge'):
                for method in ('get', 'post'):
                    with self.subTest(path=path, method=method):
                        response = getattr(client, method)(PREFIX + 'purchases/' + path,
                            data='{}' if method == 'post' else None, content_type='application/json')
                        self.assertEqual(response.status_code, 404)
        self.assertEqual(list(PurchaseOrder.objects.values_list('id', 'status', 'row_version')), baseline)
        self.assertFalse(PurchaseMergeCommand.objects.exists())
        self.assertFalse(PurchaseMergeSource.objects.exists())

    def test_historical_snapshots_contracts_and_lines_are_still_readable(self):
        first, second = self.generated(), self.create_order()
        target = historical_purchase(self, [first, second])
        original = self.api('get', f"purchases/{first['id']}", user='buyer')['item']
        self.assertEqual(original['status'], 'merged')
        self.assertEqual(original['lines'], first['lines'])
        self.assertEqual(original['contracts'], first['contracts'])
        self.assertEqual(original['mergedInto']['id'], target['id'])
        self.assertEqual({row['id'] for row in target['lines']}, {first['lines'][0]['id'], second['lines'][0]['id']})
        self.assertEqual({row['id'] for row in target['mergeSources']}, {first['id'], second['id']})

    def create_order(self, **overrides):
        # Historical outsourcing facts predate the current register-then-make API.
        kind = overrides.pop('kind', 'purchase')
        order = self.api("post", "purchases", self.purchase_payload(**overrides), user="buyer", status=201)["item"]
        if kind != 'purchase':
            PurchaseOrder.objects.filter(pk=order['id']).update(kind=kind)
            order = self.api('get', f"purchases/{order['id']}", user='buyer')['item']
        return order

    def test_historical_outsource_missing_line_dates_and_source_guards(self):
        first = self.submitted(self.create_order(kind="outsource"))
        first = self.api("post", f"purchases/{first['id']}/review", {
            "expectedVersion": first['version'], "contractId": first['generatedContractId'],
            "decision": "return", "note": "补全加工条款"})['item']
        second = self.create_order(kind="outsource", requiredDate=None)
        target = historical_purchase(self, [first, second])
        self.assertEqual(target['kind'], 'outsource')
        empty = next(line for line in target['lines'] if line['id']==second['lines'][0]['id'])
        self.assertIsNone(empty['requiredDate'])
        payload = self.purchase_payload(kind='outsource', expectedVersion=target['version'], lines=[{
            'id': line['id'], 'itemId': line['itemId'], 'itemName': line['itemName'], 'unit': line['unit'],
            'quantity': line['quantity'], 'unitPrice': '20', 'requestedDueDate': line['requiredDate'],
        } for line in target['lines']])
        saved=self.api('put', f"purchases/{target['id']}", payload, user='buyer')['item']
        self.assertEqual({row['id'] for row in saved['lines']},{row['id'] for row in target['lines']})
        self.assertIsNone(next(row for row in saved['lines'] if row['id']==empty['id'])['requiredDate'])
        self.api('put', f"purchases/{target['id']}", {**payload,'expectedVersion':saved['version'],'lines':payload['lines'][:1]},user='buyer',status=409)
        self.api('post', f"purchases/{target['id']}/allocations", {'expectedVersion':saved['version'],'items':[]},user='buyer',status=409)

    def test_sources_excluded_from_financial_and_supplier_statistics(self):
        first, second=self.generated(),self.generated()
        target=historical_purchase(self, [first, second])
        from ..settlement.services import settlement_orders
        from ..supplier_relations.queries import order_queryset, contract_total
        rows=list(order_queryset(self.ctx('buyer')))
        self.assertEqual([str(row.pk) for row in rows],[target['id']])
        self.assertEqual(settlement_orders(self.ctx('finance')).count(),1)
        self.assertEqual(str(contract_total(rows[0])), '246.92')

    def test_postgresql_merge_provenance_constraints(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL composite constraints')
        from django.db import IntegrityError, transaction
        from ..tasks.models import ProcurementTask
        first, second=self.create_order(),self.create_order()
        historical_purchase(self, [first, second])
        link=PurchaseMergeSource.objects.first()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PurchaseMergeSource.objects.filter(pk=link.pk).update(snapshot={})
        foreign=ProcurementTask.objects.create(ledger=self.other,number='FOREIGN-MERGE',title='other',created_by_user_id='test')
        with self.assertRaises(IntegrityError), transaction.atomic():
            link.tasks.add(foreign)
        # The composite FK is independent of the snapshot immutability guard.
        with self.assertRaises(IntegrityError), transaction.atomic():
            command=PurchaseMergeCommand.objects.create(ledger=self.other,operation_id=uuid4(),signature='test',created_by_user_id='test')
            third=self.create_order()
            PurchaseMergeSource.objects.create(ledger=self.ledger,command=command,source_id=third['id'],target=link.target,snapshot={},created_by_user_id='test')
            with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')

    def test_history_and_successor_permissions_are_checked_independently(self):
        from ..tasks.models import ProcurementTask, TaskPreparationRegistration
        orders = []
        for handler in ('handler', ''):
            task = self.received_task()
            ProcurementTask.objects.filter(pk=task['id']).update(handler_user_id=handler)
            order = self.create_order(purpose='task')
            order = self.api('post', f"purchases/{order['id']}/allocations", {
                'expectedVersion': order['version'], 'items': [{
                    'orderLineId': order['lines'][0]['id'], 'taskId': task['id'],
                    'taskProductId': task['products'][0]['id'], 'quantity': '10',
                }],
            }, user='buyer')['item']
            TaskPreparationRegistration.objects.create(
                ledger=self.ledger, task_id=task['id'], task_product_id=task['products'][0]['id'],
                action='finished', quantity=10, registered_date=self.due,
                handler_user_id='buyer', created_by_user_id='buyer',
                execution_refs=[{'type': 'purchase', 'id': order['id'], 'lineId': order['lines'][0]['id']}],
            )
            orders.append(order)
        target = historical_purchase(self, orders)
        history = self.api('get', f"purchases/{orders[0]['id']}", user='handler')['item']
        self.assertEqual(history['status'], 'merged')
        self.assertIsNotNone(history['mergedInto'])
        self.api('get', f"purchases/{target['id']}", user='handler')
        self.api('get', f"purchases/{orders[1]['id']}", user='handler')
        successor = self.api('get', f"purchases/{target['id']}")['item']
        self.assertEqual(len(successor['lines']), 2)
        self.assertEqual({row['id'] for row in successor['mergeSources']}, {row['id'] for row in orders})
