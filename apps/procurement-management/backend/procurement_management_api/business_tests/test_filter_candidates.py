from unittest.mock import patch
from django.test import TestCase
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from django.test import TransactionTestCase
from ..inventory.stock_query import read_stock
from ..inventory.stock_refresh import publish
from ..inventory.warehouse_summary import export_stock
from ..warehouse_sync.summary_reader import read_summary


class PersonFilterCandidates(ProcurementMixin, TestCase):
    def test_directory_search_preserves_name_values_history_and_scope(self):
        candidates=[{'buyer':f'历史人员{i:02}'} for i in range(55)]+[{'buyer':'buyer'}]
        from .base import organization
        departments,employees,revision=organization()
        for person in employees:
            if person['userId']=='buyer':person.update(pinyin='cai gou yuan',pinyinInitials='cgy')
        with patch('procurement_management_api.access.queries.get_auth_organization_snapshot',return_value=(departments,employees,revision)), patch('procurement_management_api.workbench.list_views.read',return_value=({},[],candidates)):
            def options(**params):return self.api('post','workbench/filter-options',{'field':'buyer',**params},user='buyer')
            self.assertEqual(options()['total'],56)
            self.assertEqual(len(options(optionPage=2)['items']),6)
            self.assertEqual(options(optionQuery='CGY')['items'],[{'value':'buyer','label':'buyer'}])
            self.assertEqual(options(optionQuery='cai-gou-yuan')['total'],1)
            self.assertEqual(options(optionQuery='历史人员54')['total'],1)
            self.assertEqual(options(optionQuery='outsider')['total'],0)
        self.api('post','workbench/filter-options',{'field':'buyer'},user='outsider',status=403)


class InventoryTextFilterTests(PartsPlanningFixtures,ProcurementMixin,TransactionTestCase):
    def test_visible_identity_text_and_planned_range_match_export_without_live_reads(self):
        self.remote.advance()
        publish(read_summary())
        self.warehouse_mock.reset_mock()
        for term in [self.item.code,self.item.name]:
            result=read_stock({'page':1,'filters':__import__('json').dumps({'code':term,'planned':{'min':'0','max':'0'}})})
            self.assertEqual(result['total'],1)
            content=''.join(export_stock({'filters':__import__('json').dumps({'code':term})}))
            self.assertIn(self.item.code,content)
        self.assertEqual(read_stock({'page':1,'filters':'{"planned":{"min":"1"}}'})['total'],0)
        self.assertEqual(read_stock({'page':1,'filters':'{"cycleUse":"—"}'})['total'],1)
        from ..inventory.models import InventoryPolicy
        policy=InventoryPolicy.objects.create(ledger=self.ledger,item=self.item,replenishment_days=7,
                                             daily_consumption=0,created_by_user_id='test')
        scoped={'ledgerId':str(self.ledger.pk),'filters':'{"cycleUse":"日均耗用未设置"}'}
        self.assertEqual(read_stock(scoped)['total'],1)
        self.assertIn(self.item.code,''.join(export_stock(scoped)))
        policy.daily_consumption='2.5'
        policy.save(update_fields=['daily_consumption'])
        self.assertEqual(read_stock(scoped)['total'],0)
        self.assertNotIn(self.item.code,''.join(export_stock(scoped)))
        self.assertEqual(read_stock({**scoped,'filters':'{"cycleUse":"日均 2.5"}'})['total'],1)
        self.warehouse_mock.assert_not_called()
