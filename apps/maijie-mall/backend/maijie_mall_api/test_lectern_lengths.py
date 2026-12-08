import json
from copy import deepcopy
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from ._test_draft_client import with_current_draft_revision
from .api_utils import ApiError
from .lectern_lengths import UNSUPPORTED_MESSAGE, validate_lectern_lengths
from .models import (AppUser, CartItem, Category, Opportunity, Product, Solution, SolutionItem,
                     SolutionTemplate, SolutionTemplateWorkingDraft, SolutionWorkingDraft)
from .product_source import ProductSourceError
from .views_catalog import cart_items
from .views_sales import _create_solution_version, solution_items, solution_working_draft
from .views_templates import solution_template_working_draft, solution_templates


class LecternLengthTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = AppUser.objects.create(auth_user_id='lectern-test', name='长度测试')
        series = Category.objects.create(name='讲台系列产品')
        category = Category.objects.create(name='乐享款', parent=series)
        self.product = Product.objects.create(
            name='讲台1200', category=category, status='active', product_archive_id=901,
            guide_price=100, commodity_info={'id': 81, 'commodityValues': {'length': '1200'}},
        )
        self.second = Product.objects.create(
            name='讲台1400', category=category, status='active', product_archive_id=902,
            guide_price=200, commodity_info={'id': 81, 'commodityValues': {'length': '1400'}},
        )
        self.opportunity = Opportunity.objects.create(name='长度项目', owner=self.user, order_type='产品销售')
        self.solution = Solution.objects.create(opportunity=self.opportunity, name='长度方案', created_by=self.user, review_status='draft')
        self.template = SolutionTemplate.objects.create(name='长度模板', owner=self.user, scope='personal', business_type='product', payload={'items': []})
        self.detail = {'commodityFields': [{'key': 'length', 'label': '长度', 'options': [
            {'key': key, 'label': key + 'mm'} for key in ('1200', '1400', '1600')
        ]}]}
        patcher = patch('maijie_mall_api.lectern_lengths.request_product_detail', return_value=self.detail)
        self.archive = patcher.start()
        self.addCleanup(patcher.stop)

    def row(self, length='1600', *, product=None, identity='row-1', custom=False):
        product = product or self.product
        snapshot = {'option_selection': [{'key': 'length', 'label': '长度', 'selected': length}], 'name': '选配讲台'}
        if custom:
            snapshot.update(custom_option_product=True, custom_option_source_product_id=product.pk)
        return {'id': identity, 'product_id': None if custom else product.pk, 'quantity': 1, 'unit_price': 100, 'snapshot_json': snapshot}

    def request(self, method, path, payload):
        payload = with_current_draft_revision(payload, path, self.user.auth_user_id)
        request = getattr(self.factory, method)(path, data=json.dumps(payload), content_type='application/json')
        request.auth_user_id = self.user.auth_user_id
        request.auth_user_name = self.user.name
        request.auth_can_use_system_admin = True
        request.auth_actor_user_id = ''
        request.auth_actor_name = ''
        request.auth_is_proxy = False
        return request

    def assert_rejected(self, response, status=422, code='LECTERN_LENGTH_UNSUPPORTED'):
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(json.loads(response.content)['code'], code)

    def test_supported_lengths_and_other_attributes_do_not_restrict_each_other(self):
        rows = [self.row('1200'), self.row('1400')]
        rows[0]['snapshot_json']['option_selection'].append({'key': 'color', 'label': '颜色', 'selected': 'unmatched'})
        validate_lectern_lengths(rows)
        self.assertEqual(self.archive.call_count, 1)

    def test_missing_length_and_custom_snapshot_rejected(self):
        for custom in (False, True):
            with self.subTest(custom=custom), self.assertRaises(ApiError) as error:
                validate_lectern_lengths([self.row(custom=custom)])
            self.assertEqual(error.exception.code, 'LECTERN_LENGTH_UNSUPPORTED')
            self.assertEqual(error.exception.message, UNSUPPORTED_MESSAGE)

    def test_other_category_and_manual_rows_do_not_fetch_archive(self):
        other = Product.objects.create(name='其他系列', category=Category.objects.create(name='板书系列产品'), commodity_info=self.product.commodity_info)
        validate_lectern_lengths([self.row(product=other), {'product_id': self.product.pk, 'snapshot_json': {'name': '手工录入'}}])
        self.archive.assert_not_called()

    def test_incomplete_mapping_is_retryable_but_positive_match_still_works(self):
        self.second.commodity_info = {'id': 81, 'commodityValues': {}}
        self.second.save()
        validate_lectern_lengths([self.row('1200')])
        with self.assertRaises(ApiError) as error:
            validate_lectern_lengths([self.row()])
        self.assertEqual(error.exception.code, 'LECTERN_LENGTH_UNAVAILABLE')

    def test_archive_outage_returns_retryable_error(self):
        self.archive.side_effect = ProductSourceError('test outage')
        response = cart_items(self.request('post', '/cart-items', self.row('1200')))
        self.assert_rejected(response, 503, 'LECTERN_LENGTH_UNAVAILABLE')
        self.assertFalse(CartItem.objects.exists())

    def test_deleted_lectern_source_cannot_create_new_custom_selection(self):
        self.product.is_deleted = True
        self.product.save()
        with self.assertRaises(ApiError) as error:
            validate_lectern_lengths([self.row('1200', custom=True)])
        self.assertEqual(error.exception.code, 'LECTERN_LENGTH_UNAVAILABLE')

    def test_other_series_custom_cart_and_solution_remain_allowed(self):
        other = Product.objects.create(name='其他系列', status='active', category=Category.objects.create(name='板书系列产品'))
        row = self.row(product=other, custom=True)
        response = cart_items(self.request('post', '/cart-items', {**row, 'product_id': other.pk}))
        self.assertEqual(response.status_code, 201, response.content)
        response = solution_items(self.request('post', '/solution-items', {**row, 'solution_id': self.solution.pk}))
        self.assertEqual(response.status_code, 201, response.content)
        self.archive.assert_not_called()

    def test_persisted_identity_preserves_history_without_archive_access(self):
        previous = self.row()
        changed = deepcopy(previous)
        changed.update(quantity=3, unit_price=99, remark='备注', sort_order=5)
        changed['snapshot_json']['option_selection'].append({'key': 'accessory', 'selected': 'new'})
        validate_lectern_lengths([changed], [previous])
        self.archive.assert_not_called()
        changed['id'] = 'forged-new-row'
        with self.assertRaises(ApiError):
            validate_lectern_lengths([changed], [previous])

    def test_changed_length_cannot_use_history_exemption_or_spoof_label(self):
        previous = self.row('1200')
        changed = self.row()
        changed['snapshot_json']['option_selection'][0]['label'] = '颜色'
        with self.assertRaises(ApiError):
            validate_lectern_lengths([changed], [previous])

    def test_cart_post_put_and_unmodified_history(self):
        self.assert_rejected(cart_items(self.request('post', '/cart-items', self.row())))
        self.assertFalse(CartItem.objects.exists())
        response = cart_items(self.request('post', '/cart-items', self.row('1200')))
        self.assertEqual(response.status_code, 201, response.content)
        item = CartItem.objects.get()
        response = cart_items(self.request('put', f'/cart-items/{item.pk}', {'quantity': 8, 'snapshot_json': self.row()['snapshot_json']}), item.pk)
        self.assert_rejected(response)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 1)
        item.snapshot_json = self.row()['snapshot_json']
        item.save()
        self.archive.reset_mock()
        response = cart_items(self.request('put', f'/cart-items/{item.pk}', {'quantity': 2, 'snapshot_json': item.snapshot_json}), item.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.archive.assert_not_called()

    def test_solution_item_post_and_put(self):
        self.assert_rejected(solution_items(self.request('post', '/solution-items', {**self.row(custom=True), 'solution_id': self.solution.pk})))
        self.assertFalse(self.solution.items.exists())
        response = solution_items(self.request('post', '/solution-items', {**self.row('1200'), 'solution_id': self.solution.pk}))
        self.assertEqual(response.status_code, 201, response.content)
        item = self.solution.items.get()
        self.assert_rejected(solution_items(self.request('put', f'/solution-items/{item.pk}', {'snapshot_json': self.row()['snapshot_json']}), item.pk))
        item.refresh_from_db()
        self.assertEqual(item.snapshot_json['option_selection'][0]['selected'], '1200')

    def test_solution_draft_rejects_new_but_preserves_old_without_partial_save(self):
        path = f'/solutions/{self.solution.pk}/working-draft'
        self.assert_rejected(solution_working_draft(self.request('put', path, {'items': [self.row()]}), self.solution.pk))
        self.assertFalse(SolutionWorkingDraft.objects.exists())
        draft = SolutionWorkingDraft.objects.create(solution=self.solution, user=self.user, payload={'items': [self.row()]})
        row = self.row(); row['quantity'] = 5
        response = solution_working_draft(self.request('put', path, {'items': [row]}), self.solution.pk)
        self.assertEqual(response.status_code, 200, response.content)
        draft.refresh_from_db()
        self.assertEqual(draft.payload['items'][0]['quantity'], 5)

    def test_new_version_rejects_invalid_without_creating_version(self):
        before = Solution.objects.count()
        with self.assertRaises(ApiError) as error:
            _create_solution_version(self.request('post', '/versions', {}), self.solution,
                                     {'items': [self.row()], 'change_description': '验证'}, self.user)
        self.assertEqual(error.exception.code, 'LECTERN_LENGTH_UNSUPPORTED')
        self.assertEqual(Solution.objects.count(), before)

    def test_new_version_preserves_server_saved_legacy_row(self):
        item = SolutionItem.objects.create(solution=self.solution, product=self.product, snapshot_json=self.row()['snapshot_json'], quantity=1)
        row = {**self.row(identity=item.pk), 'lineage_key': str(item.lineage_key)}
        version = _create_solution_version(self.request('post', '/versions', {}), self.solution,
                                           {'items': [row], 'change_description': '仅保存历史'}, self.user)
        self.assertEqual(version.items.count(), 1)
        self.archive.assert_not_called()

    def test_template_draft_and_formal_save_validate_new_rows(self):
        path = f'/solution-templates/{self.template.pk}/working-draft'
        self.assert_rejected(solution_template_working_draft(self.request('put', path, {'items': [self.row()]}), self.template.pk))
        self.assertFalse(SolutionTemplateWorkingDraft.objects.exists())
        path = f'/solution-templates/{self.template.pk}'
        self.assert_rejected(solution_templates(self.request('put', path, {'payload': {'items': [self.row()]}}), self.template.pk))
        self.template.refresh_from_db()
        self.assertEqual(self.template.payload, {'items': []})

    def test_template_legacy_row_and_valid_draft_to_save(self):
        self.template.payload = {'items': [self.row()]}; self.template.save()
        path = f'/solution-templates/{self.template.pk}/working-draft'
        row = self.row(); row['quantity'] = 3
        response = solution_template_working_draft(self.request('put', path, {'items': [row]}), self.template.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.archive.assert_not_called()
        path = f'/solution-templates/{self.template.pk}'
        response = solution_templates(self.request('put', path, {'payload': {'items': [self.row('1400')]}}), self.template.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.template.refresh_from_db()
        self.assertEqual(self.template.payload['items'][0]['snapshot_json']['option_selection'][0]['selected'], '1400')

    def test_batch_checks_share_member_query_and_archive_result(self):
        with self.assertNumQueries(2):
            validate_lectern_lengths([self.row('1200', identity=f'row-{n}') for n in range(100)])
        self.assertEqual(self.archive.call_count, 1)
