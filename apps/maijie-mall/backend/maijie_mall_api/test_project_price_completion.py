import json
from decimal import Decimal
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from .models import AppUser, AuditLog, FallbackMaterialPrice, FallbackPriceBatch, Opportunity, Role, Solution, SolutionItem
from .price_lookup import SOURCE_KEY
from .product_source import ProductSourceError
from .test_price_lookup import archive_response
from .views_project_products import project_product_item


class ProjectPriceCompletionTests(TestCase):
    def setUp(self):
        self.user = AppUser.objects.create(auth_user_id='price-completion-user', name='补价测试')
        self.user.roles.add(Role.objects.get(code='salesperson'))
        self.opportunity = Opportunity.objects.create(name='补价测试项目', owner=self.user, order_type='产品销售')
        self.solution = Solution.objects.create(name='测试方案', opportunity=self.opportunity, version_no=1,
                                               is_current=True, review_status='approved', created_by=self.user)
        self.item = SolutionItem.objects.create(solution=self.solution, quantity=2,
            snapshot_json={'name': '测试产品', 'kingdee_code': '001.02', 'import_source': 'excel'},
            a1_unit_price=None, a0_unit_price=0, bom_unit_price=None, actual_factory_unit_price=100)
        self.lookup = patch('maijie_mall_api.price_lookup.lookup_prices', return_value={'001.02': {
            'status': 'fallback', 'prices': {'a1_price': Decimal('12.35'), 'a0_price': Decimal('99'), 'bom_price': None},
            'conflicts': [], 'source': {'type': 'fallback_library', 'kingdee_code': '001.02',
                                     'batch_id': 1, 'source_file': '测试.xlsx', 'source_sha256': 'a' * 64, 'rows': [2]},
        }})
        self.lookup_mock = self.lookup.start(); self.addCleanup(self.lookup.stop)

    def call(self, *, payload=None, lookup=False, admin=True, expected=200, item=None):
        item = item or self.item
        factory = RequestFactory(); path = f'/api/maijie-mall/project-products/items/{item.pk}'
        request = factory.patch(path, json.dumps(payload), content_type='application/json') if payload is not None else factory.get(path, {'lookup_prices': '1'} if lookup else {})
        request.auth_user_id = self.user.auth_user_id; request.auth_user_name = self.user.name
        request.auth_can_use_system_admin = admin
        with patch('maijie_mall_api.views_statistics.sync_crm_opportunities', return_value=(None, False)):
            response = project_product_item(request, item.pk)
        self.assertEqual(response.status_code, expected, response.content)
        return json.loads(response.content).get('data', json.loads(response.content))

    def test_preview_never_writes_save_preserves_zero_and_records_provenance(self):
        preview = self.call(lookup=True)
        completion = preview['price_completion']
        self.assertEqual(completion['changes'], {'a1_unit_price': '12.35'})
        self.item.refresh_from_db(); self.assertIsNone(self.item.a1_unit_price)
        saved = self.call(payload={'revision': preview['revision'], 'changes': completion['changes'], 'price_lookup_token': completion['token']})
        self.item.refresh_from_db()
        self.assertEqual(self.item.a1_unit_price, Decimal('12.35')); self.assertEqual(self.item.a0_unit_price, 0)
        self.assertIsNone(self.item.bom_unit_price)
        self.assertEqual(saved['price_sources']['a1_unit_price'], '兜底库')
        self.assertEqual(self.item.snapshot_json[SOURCE_KEY]['a1_unit_price']['rows'], [2])
        self.assertEqual(AuditLog.objects.filter(action='complete_project_product_row').count(), 1)
        self.assertEqual(self.call(lookup=True)['price_completion']['changes'], {})

    def test_regular_user_only_receives_and_saves_permitted_prices(self):
        self.lookup_mock.return_value['001.02']['prices'].update(a0_price=Decimal('71'), bom_price=Decimal('72'))
        preview = self.call(lookup=True, admin=False)
        self.assertNotIn('a0_unit_price', json.dumps(preview))
        self.assertNotIn('bom_unit_price', json.dumps(preview))
        from django.core import signing
        token = signing.loads(preview['price_completion']['token'], salt='mall.price-completion')
        self.assertEqual(set(token['changes']), {'a1_unit_price'})
        self.assertNotIn('a1_unit_price', preview['editable_fields'])
        self.call(payload={'revision': preview['revision'], 'changes': {'a1_unit_price': '1'},
                           'price_lookup_token': preview['price_completion']['token']}, admin=False, expected=403)
        self.call(payload={'revision': preview['revision'], 'changes': {'a1_unit_price': '12.35'}}, admin=False, expected=403)
        self.call(payload={'revision': preview['revision'], 'changes': {'bom_unit_price': '72'}}, admin=False, expected=403)
        self.call(payload={'revision': preview['revision'], 'changes': preview['price_completion']['changes'],
                           'price_lookup_token': preview['price_completion']['token']}, admin=False)

    @patch('maijie_mall_api.price_lookup._request_json')
    def test_real_fallback_bom_preview_save_provenance_and_existing_price_preservation(self, request):
        self.lookup.stop()
        request.side_effect = lambda _path, data: archive_response(data['kingdeeCodes'])
        batch = FallbackPriceBatch.objects.create(source_file='测试.xlsx', source_sha256='b' * 64,
            sheet_name='备用库物料', source_row_count=1, is_active=True)
        material = FallbackMaterialPrice.objects.create(batch=batch, kingdee_code='001.02', source_rows=[2],
            prices={'a1_price': '12.35', 'a0_price': '99', 'tax_cost': '5.763'})
        preview = self.call(lookup=True)
        completion = preview['price_completion']
        self.assertEqual(completion['changes'], {'a1_unit_price': '12.35', 'bom_unit_price': '5.76'})
        self.item.refresh_from_db()
        self.assertIsNone(self.item.bom_unit_price)
        ordinary = self.call(lookup=True, admin=False)
        self.assertNotIn('bom_unit_price', json.dumps(ordinary))
        saved = self.call(payload={'revision': preview['revision'], 'changes': completion['changes'],
                                   'price_lookup_token': completion['token']})
        self.item.refresh_from_db()
        self.assertEqual(self.item.bom_unit_price, Decimal('5.76'))
        self.assertEqual(saved['price_sources']['bom_unit_price'], '兜底库')
        self.assertEqual(self.item.snapshot_json[SOURCE_KEY]['bom_unit_price']['material_id'], material.pk)
        audit = AuditLog.objects.get(action='complete_project_product_row')
        self.assertEqual(audit.after_json['bom_unit_price'], '5.76')
        for existing in (Decimal('0'), Decimal('5.77')):
            with self.subTest(existing_bom=existing):
                self.item.bom_unit_price = existing
                self.item.save(update_fields=['bom_unit_price'])
                self.assertEqual(self.call(lookup=True)['price_completion']['changes'], {})
                self.item.refresh_from_db()
                self.assertEqual(self.item.bom_unit_price, existing)
        material.conflicts = {'tax_cost': [{'row': 2, 'value': '5.763'}, {'row': 3, 'value': '6'}]}
        material.save(update_fields=['conflicts'])
        self.item.bom_unit_price = None
        self.item.save(update_fields=['bom_unit_price'])
        conflict = self.call(lookup=True)['price_completion']
        self.assertEqual(conflict['changes'], {})
        self.assertEqual(conflict['conflicts'], ['bom_price'])
        self.assertEqual(self.call(lookup=True, admin=False)['price_completion']['conflicts'], [])

    def test_manual_adjustment_is_not_labeled_as_lookup_and_stale_token_rejected(self):
        preview = self.call(lookup=True); completion = preview['price_completion']
        result = self.call(payload={'revision': preview['revision'], 'changes': {'a1_unit_price': '20'}, 'price_lookup_token': completion['token']})
        self.assertEqual(result['price_sources']['a1_unit_price'], '方案填写')
        self.call(payload={'revision': result['revision'], 'changes': {'bom_unit_price': '1'},
                           'price_lookup_token': completion['token']}, expected=409)
        self.item.refresh_from_db(); self.assertIsNone(self.item.bom_unit_price)

    def test_no_code_miss_upstream_failure_and_review_lock(self):
        self.item.snapshot_json = {'name': '无代码'}; self.item.save()
        self.assertEqual(self.call(lookup=True)['price_completion']['status'], 'no_code')
        self.lookup_mock.assert_not_called()
        self.item.snapshot_json = {'name': '测试', 'kingdee_code': '001.02'}; self.item.save()
        self.lookup_mock.side_effect = ProductSourceError('上游失败')
        self.call(lookup=True, expected=502)
        self.item.refresh_from_db(); self.assertIsNone(self.item.a1_unit_price)
        self.solution.review_status = 'pending'; self.solution.save()
        self.call(lookup=True, expected=409)

    def test_lookup_cannot_access_other_users_project(self):
        other = AppUser.objects.create(auth_user_id='other-price-user', name='其他人')
        self.opportunity.owner = other; self.opportunity.source_opportunity_id = 'hidden-crm'; self.opportunity.save()
        self.call(lookup=True, admin=False, expected=404)
        self.lookup_mock.assert_not_called()
