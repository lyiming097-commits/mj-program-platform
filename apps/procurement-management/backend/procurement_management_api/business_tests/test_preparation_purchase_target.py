"""Contract references must identify a BOM position, even for repeated materials."""
from .base import ProcurementTests
from .test_parts_planning import PartsPlanningFixtures
from ..purchases.models import PurchaseOrderLine


class PreparationPurchaseTargetTests(PartsPlanningFixtures, ProcurementTests):
    def test_repeated_material_references_identify_each_bom_line(self):
        self.tree.append({**self.tree[0], 'id': 9002})
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run)
        result = self.save(task, run, data=data)['item']
        references = result['executionRefs']
        self.assertEqual(len(references), 2)
        self.assertEqual({row['runLineId'] for row in references}, {row['id'] for row in run['lines']})
        for reference in references:
            line = PurchaseOrderLine.objects.select_related('disposition', 'order').get(pk=reference['lineId'])
            self.assertEqual(reference['id'], str(line.order_id))
            self.assertEqual(reference['runLineId'], str(line.disposition.bom_run_line_id))
            self.assertEqual(line.order.status, 'draft')
        self.assertEqual(self.save(task, run, data=data)['item'], result, '幂等重试保留相同的明细对应关系')
