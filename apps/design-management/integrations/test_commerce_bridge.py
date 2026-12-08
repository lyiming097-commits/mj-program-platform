"""Run against the Commerce test database, loading the unapplied adapter in memory."""
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch
from django.test import TestCase, RequestFactory
from production_order_new_api.domain.sales_records import SalesOrderRecord, SalesOrderLine

spec = importlib.util.spec_from_file_location('production_order_new_api.api.design_candidate', Path(__file__).with_name('commerce_design.py'))
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class CommerceDesignTests(TestCase):
    def setUp(self):
        self.order = SalesOrderRecord.objects.create(order_no='ISOLATED-DESIGN', project_name='测试项目', business_user_id='business', owner_user_id='sales')
        self.line = SalesOrderLine.objects.create(order=self.order, crm_product_line_id='stable-line', product_name='定制产品', customization_type='custom', quantity='132.000', other_note='设计要求')
        SalesOrderLine.objects.create(order=self.order, crm_product_line_id='standard', product_name='标准产品', customization_type='standard', quantity='1')
        self.permissions = patch('production_order_new_api.services.order_stage_access.stage_access', return_value=('business', {'handler'}))
        self.permissions.start();self.addCleanup(self.permissions.stop)
        self.can_edit = patch('production_order_new_api.api.sales_records._can_edit_order', return_value=True)
        self.can_edit.start();self.addCleanup(self.can_edit.stop)

    def request(self, payload=None):
        req=RequestFactory().post('/design-tasks', json.dumps(payload or {'revision':self.order.updated_at.isoformat()}), content_type='application/json')
        req.auth_user_id='business';req.auth_actor_user_id='actor';req.auth_user_name='商务'
        return req

    @patch.object(bridge, 'peer', return_value={'ok':True,'items':[]})
    def test_sender_uses_saved_custom_products_and_effective_actor(self, peer):
        req=self.request({'revision':self.order.updated_at.isoformat(), 'items':[{'productName':'forged'}], 'userId':'forged'})
        result=bridge.design_bridge(req,self.order.pk)
        self.assertEqual(result.status_code,200)
        payload=peer.call_args.args[0]
        self.assertEqual(payload['userId'],'business')
        self.assertEqual(payload['actorId'],'actor')
        self.assertEqual(len(payload['items']),1)
        self.assertEqual(payload['items'][0]['lineId'],'stable-line')
        self.assertEqual(payload['items'][0]['quantity'],'132.000')
        self.assertEqual(payload['items'][0]['requirements'],'设计要求')
        self.order.refresh_from_db()
        self.assertEqual(self.order.execution_history,[])

    @patch.object(bridge, 'peer')
    def test_stale_and_closed_order_never_send(self, peer):
        self.assertEqual(bridge.design_bridge(self.request({'revision':'old'}), self.order.pk).status_code,409)
        self.order.lifecycle='cancelled';self.order.save()
        self.assertEqual(bridge.design_bridge(self.request(),self.order.pk).status_code,409)
        peer.assert_not_called()

    @patch.object(bridge, 'peer')
    def test_unauthorized_order_never_sends(self, peer):
        with patch('production_order_new_api.services.order_stage_access.stage_access',return_value=('other',set())):
            self.assertEqual(bridge.design_bridge(self.request(),self.order.pk).status_code,403)
        peer.assert_not_called()
