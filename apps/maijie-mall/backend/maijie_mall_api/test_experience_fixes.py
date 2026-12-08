"""Authorization, stale drafts and quote integrity through the actual HTTP stack."""
import io
import json
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from openpyxl import load_workbook

from .models import AppUser, Category, Opportunity, Product, Role, Solution, SolutionItem, SolutionWorkingDraft


@override_settings(ALLOWED_HOSTS=['testserver'])
class ExperienceFixTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.users = {}
        for name in ('alice', 'bob', 'outsider', 'viewer'):
            user = AppUser.objects.create(auth_user_id='experience-' + name, name=name)
            if name != 'viewer':
                user.roles.add(Role.objects.get(code='salesperson'))
            self.users[name] = user
        self.project = Opportunity.objects.create(name='Private project', owner=self.users['alice'],
            created_by=self.users['alice'], participants=[self.users['bob'].auth_user_id], order_type='产品销售')
        self.solution = Solution.objects.create(opportunity=self.project, name='Quote', version_no=1,
            review_status='approved', is_current=True, created_by=self.users['alice'])
        category = Category.objects.create(name='Equipment')
        self.product = Product.objects.create(name='Device', full_name='Device', category=category,
            status='active', guide_price=100, a1_price=60, salesperson_price=100, dealer_price=100)
        self.item = SolutionItem.objects.create(solution=self.solution, product=self.product, quantity=1,
            unit_price=100, a1_unit_price=60, actual_factory_unit_price=100, dealer_unit_price=100,
            bid_unit_price=100, subtotal=100, snapshot_json={'name':'Device'})
        for target, value in [('maijie_mall_api.views_sales.sync_crm_opportunities', []),
                              ('maijie_mall_api.views_catalog.sync_product_catalog', False)]:
            mock = patch(target, return_value=value); mock.start(); self.addCleanup(mock.stop)

    def request(self, method, path, data=None, user='alice'):
        identity = {'userId':self.users[user].auth_user_id, 'name':user, 'canUseSystemAdmin':False}
        with patch('platform_auth.middleware.introspect_auth_token', return_value=identity):
            kwargs = {'HTTP_AUTHORIZATION':'Bearer synthetic-test-token', 'HTTP_ORIGIN':'http://testserver'}
            if method == 'get':
                return self.client.get('/api/maijie-mall'+path, data or {}, **kwargs)
            return getattr(self.client, method)('/api/maijie-mall'+path,
                data=json.dumps(data or {}), content_type='application/json', **kwargs)

    def value(self, response, status=200):
        self.assertEqual(response.status_code, status, response.content[:400])
        return response.json()['data']

    def payload(self, quantity=1):
        return {'name':'Quote', 'items':[{'product_id':self.product.pk, 'quantity':quantity,
            'unit_price':100, 'a1_unit_price':60, 'actual_factory_unit_price':100,
            'dealer_unit_price':100, 'bid_unit_price':100, 'snapshot_json':{'name':'Device'}}]}

    @property
    def draft_path(self):
        return f'/solutions/{self.solution.pk}/working-draft'

    def test_anonymous_and_permissionless_users_cannot_read_or_add_cart(self):
        self.assertEqual(self.client.get('/api/maijie-mall/products').status_code, 401)
        identity = self.value(self.request('get', '/auth/me', user='viewer'))
        self.assertEqual(identity['permissions'], [])
        for path in ('/products', f'/products/{self.product.pk}', '/categories', '/cart-items'):
            self.assertEqual(self.request('get', path, user='viewer').status_code, 403, path)
        self.assertEqual(self.request('post', '/cart-items', {'product_id':self.product.pk}, user='viewer').status_code, 403)
        self.value(self.request('get', f'/products/{self.product.pk}'))

    def test_hidden_project_rejected_by_both_creation_paths_without_snapshot(self):
        hidden = Opportunity.objects.create(name='Hidden', customer_name='Private customer',
            owner=self.users['alice'], created_by=self.users['alice'], order_type='产品销售')
        template = self.value(self.request('post', '/solution-templates',
            {'name':'Own template', 'business_type':'product'}, user='outsider'), 201)
        before = Solution.objects.count()
        for path in ('/solutions', f'/solution-templates/{template["id"]}/instantiate'):
            response = self.request('post', path, {'opportunity_id':hidden.pk}, user='outsider')
            self.assertEqual(response.status_code, 404)
            self.assertNotIn('Private customer', response.content.decode())
        self.assertEqual(Solution.objects.count(), before)
        allowed = self.value(self.request('post', '/solutions', {'opportunity_id':hidden.pk}), 201)
        self.assertEqual(allowed['opportunity_id'], hidden.pk)

    def test_crm_authorized_nonowner_remains_allowed(self):
        project = Opportunity.objects.create(name='CRM project', source_opportunity_id='crm-visible',
            owner=self.users['alice'], order_type='产品销售')
        with patch('maijie_mall_api.views_sales.sync_crm_opportunities', return_value=[project.pk]):
            self.value(self.request('post', '/solutions', {'opportunity_id':project.pk}, user='bob'), 201)

    def test_crm_outage_only_allows_locally_authorized_projects(self):
        from .crm_source import CrmSourceError
        project = Opportunity.objects.create(name='Offline project', source_opportunity_id='crm-offline',
            owner=self.users['alice'], created_by=self.users['alice'], order_type='产品销售')
        with patch('maijie_mall_api.views_sales.sync_crm_opportunities', side_effect=CrmSourceError('offline')):
            self.assertEqual(self.request('post', '/solutions', {'opportunity_id':project.pk}, user='outsider').status_code, 404)
            self.value(self.request('post', '/solutions', {'opportunity_id':project.pk}), 201)

    def test_old_tab_cannot_overwrite_draft_and_conflict_preserves_new_content(self):
        first = self.value(self.request('put', self.draft_path, {**self.payload(5), '_draft_revision':'0'}))
        self.assertTrue(first['revision'])
        for revision in ('0', None):
            stale = self.request('put', self.draft_path, {**self.payload(1), '_draft_revision':revision})
            self.assertEqual(stale.status_code, 409)
            self.assertEqual(stale.json()['code'], 'WORKING_DRAFT_CONFLICT')
        stored = self.value(self.request('get', self.draft_path))
        self.assertEqual(stored['payload']['items'][0]['quantity'], 5)
        self.value(self.request('put', self.draft_path, {**self.payload(7), '_draft_revision':stored['revision']}))
        self.assertIsNone(self.value(self.request('get', self.draft_path, user='bob')))

    def test_stale_delete_cannot_remove_newer_drafts(self):
        first = self.value(self.request('put', self.draft_path, self.payload(5)))
        self.assertEqual(self.request('delete', self.draft_path, {'_draft_revision':'0'}).status_code, 409)
        self.assertEqual(self.value(self.request('get', self.draft_path))['payload']['items'][0]['quantity'], 5)
        self.value(self.request('delete', self.draft_path, {'_draft_revision':first['revision']}))
        template = self.value(self.request('post', '/solution-templates', {'name':'Template', 'business_type':'product'}), 201)
        path = f'/solution-templates/{template["id"]}/working-draft'
        initial = self.value(self.request('get', path))
        current = self.value(self.request('put', path, {**self.payload(5), '_draft_revision':initial['revision']}))
        self.assertEqual(self.request('delete', path, {'_draft_revision':initial['revision']}).status_code, 409)
        self.value(self.request('delete', path, {'_draft_revision':current['revision']}))

    def test_stale_version_save_and_export_do_not_publish_other_tab_content(self):
        first = self.value(self.request('put', self.draft_path, self.payload(2)))
        latest = self.value(self.request('put', self.draft_path, {**self.payload(3), '_draft_revision':first['revision']}))
        response = self.request('post', f'/solutions/{self.solution.pk}/versions',
            {**self.payload(2), 'change_description':'Old tab', '_draft_revision':first['revision']})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(Solution.objects.count(), 1)
        params = {'sections':'products', 'use_working_draft':'1', '_draft_revision':first['revision']}
        self.assertEqual(self.request('get', f'/exports/solutions/{self.solution.pk}', params).status_code, 409)
        params['_draft_revision'] = latest['revision']
        response = self.request('get', f'/exports/solutions/{self.solution.pk}', params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(load_workbook(io.BytesIO(response.content)).active['D3'].value, 3)

    def test_fractional_quantities_survive_cart_draft_version_and_excel(self):
        for quantity in (.001, .5, 1.25):
            with self.subTest(quantity=quantity):
                self.request('delete', '/cart-items')
                cart = self.value(self.request('post', '/cart-items',
                    {'product_id':self.product.pk, 'quantity':quantity, 'unit_price':100}), 201)
                self.assertEqual(cart['quantity'], quantity)
                draft = self.value(self.request('put', self.draft_path, self.payload(quantity)))
                version = self.value(self.request('post', f'/solutions/{self.solution.pk}/versions',
                    {**self.payload(quantity), '_draft_revision':draft['revision'], 'change_description':'Quantity boundary'}), 201)
                self.assertEqual(version['items'][0]['quantity'], quantity)
                exported = self.request('get', f'/exports/solutions/{version["id"]}', {'sections':'products'})
                self.assertEqual(exported.status_code, 200)
                self.assertEqual(load_workbook(io.BytesIO(exported.content)).active['D3'].value, quantity)

    def test_zero_price_is_preserved_and_inactive_add_is_rejected(self):
        cart = self.value(self.request('post', '/cart-items', {'product_id':self.product.pk, 'unit_price':0}), 201)
        self.assertEqual(cart['unit_price'], 0)
        self.assertEqual(cart['subtotal'], 0)
        self.value(self.request('put', '/cart-items/'+str(cart['id']), {'unit_price':100}))
        cart = self.value(self.request('put', '/cart-items/'+str(cart['id']), {'unit_price':0}))
        self.assertEqual(cart['unit_price'], 0)
        self.product.status = 'inactive'; self.product.save()
        self.assertEqual(self.request('post', '/cart-items', {'product_id':self.product.pk}).status_code, 409)

    def test_template_drafts_and_saved_template_reject_stale_tabs(self):
        template = self.value(self.request('post', '/solution-templates', {'name':'Template', 'business_type':'product'}), 201)
        path = f'/solution-templates/{template["id"]}'
        initial = self.value(self.request('get', path+'/working-draft'))
        first = self.value(self.request('put', path+'/working-draft', {**self.payload(5), '_draft_revision':initial['revision']}))
        self.assertEqual(self.request('put', path+'/working-draft', {**self.payload(1), '_draft_revision':initial['revision']}).status_code, 409)
        self.assertEqual(self.request('put', path, {'name':'Stale', 'payload':self.payload(1), '_draft_revision':initial['revision']}).status_code, 409)
        self.value(self.request('put', path, {'name':'Saved', 'payload':self.payload(5), '_draft_revision':first['revision']}))
        self.assertEqual(self.request('put', path+'/working-draft', {**self.payload(1), '_draft_revision':initial['revision']}).status_code, 409)

    def test_pending_custom_price_is_marked_in_export(self):
        self.item.snapshot_json = {'name':'Custom device', 'custom_option_product':True, 'price_status':'pending'}
        self.item.save()
        response = self.request('get', f'/exports/solutions/{self.solution.pk}', {'sections':'products'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('待核价', load_workbook(io.BytesIO(response.content)).active['B3'].value)
