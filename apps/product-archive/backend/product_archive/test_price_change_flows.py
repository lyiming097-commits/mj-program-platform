import json
from copy import deepcopy
from unittest.mock import patch
from django.test import TestCase, Client

from . import price_change_flows as api, views
from .models import (ProductArchivePriceChangeSettings as Settings, ProductArchivePriceChangeFlow as Flow,
                     ProductArchivePriceChangePublication as Publication,
                     ProductArchivePriceChangeApproval as Approval, ProductArchiveProduct as Product,
                     ProductArchivePriceRelease as Release, ProductArchiveHistory as History,
                     ProductArchiveFieldPermissionGroup as Group, ProductArchiveCategoryTree as Categories)
from .price_workflow_scopes import person_scopes
from .test_support import AdminRequestFactory, set_business_identity


class PriceChangeFlowTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        Categories.objects.create(key='default', items=[{'id': 'D', 'name': '自制设备', 'children': []}])
        self.people = [{'userId': uid, 'name': uid, 'departmentIds': ['DEPT']} for uid in ['OWNER', 'FIRST', 'SECOND', 'OTHER']]
        self.org = patch.object(views, 'get_auth_organization_snapshot', side_effect=lambda: ([{'id': 'DEPT', 'name': '研发'}], deepcopy(self.people), 7))
        self.org.start(); self.addCleanup(self.org.stop)
        self.group = Group.objects.create(name='价格流程人员', scopes={'employees': [{'id': row['userId']} for row in self.people], 'managedDomains': [{'id': 'D', 'name': '自制设备'}]}, field_permissions={f'priceInfo.{key}': 'edit' for key in api.FIELDS})
        self.scopes = {key: person_scopes([{'id': uid, 'name': uid}]) for key, uid in [('initiation', 'OWNER'), ('first', 'FIRST'), ('second', 'SECOND')]}
        self.config = Settings.objects.create(pk=1, scopes=self.scopes)
        self.products = [Product.objects.create(name=f'产品{n}', product_domain='自制设备', model=f'M{n}', payload={'priceInfo': {'bomPrice': 1000, 'a1Approved': 2500, 'costDescription': '旧说明'}, 'unrelated': '保留'}) for n in range(2)]

    def request(self, method='get', data=None, user='OWNER'):
        req = self.factory.get('/', data or {}) if method == 'get' else getattr(self.factory, method)('/', json.dumps(data), content_type='application/json')
        return req if user == 'ADMIN' else set_business_identity(req, user)

    def decoded(self, response, status=200):
        self.assertEqual(response.status_code, status, response.content)
        return json.loads(response.content)

    def items(self, amount=1200):
        for product in self.products:
            product.refresh_from_db()
        return [{'productId': product.pk, 'productRevision': views.item_revision(product), 'priceInfo': {'bomPrice': amount, 'costDescription': '新说明'}} for product in self.products]

    def create(self, user='OWNER', amount=1200):
        return self.decoded(api.flows(self.request('post', {'title': '批量价格调整', 'reason': '材料成本变化', 'products': self.items(amount)}, user)), 201)['flow']

    def action(self, flow, action, user='OWNER', status=200, **extra):
        result = self.decoded(api.action(self.request('post', {'revision': flow['revision'], 'action': action, **({'settingsRevision': self.config.revision} if action == 'submit' else {}), **extra}, user), flow['id']), status)
        return result.get('flow', result)

    def approval_items(self, flow):
        return [{'productId': item['productId'], 'productRevision': item['productRevision'], 'priceInfo': {},
                 'remark': item['remark'], 'a0Remark': item['a0Remark']} for item in flow['products']]

    def test_each_approver_can_adjust_saved_prices_and_publish_the_final_proposal(self):
        flow = self.action(self.create(), 'submit')
        original = deepcopy(Flow.objects.get(pk=flow['id']).products)
        entries = self.approval_items(flow)
        entries[0].update(priceInfo={'bomPrice': 1400, 'a0Factor': 0.5, 'bomLink': 'https://example.com/bom'}, a0Remark='A0核定依据')
        flow = self.action(flow, 'approve', 'FIRST', products=entries)
        self.assertEqual(flow['status'], 'second')
        self.assertEqual(flow['products'][0]['after']['bomPrice'], '1400.00')
        self.assertEqual(flow['products'][0]['after']['costDescription'], '新说明', 'omitted proposal changes must survive the patch')
        self.assertEqual(flow['products'][0]['a0Remark'], 'A0核定依据')
        self.assertEqual(flow['products'][1]['after']['bomPrice'], '1200.00')
        self.assertEqual([p.payload['priceInfo']['bomPrice'] for p in Product.objects.all()], [1000, 1000])
        saved = Flow.objects.get(pk=flow['id'])
        self.assertEqual([item['before'] for item in saved.products], [item['before'] for item in original])
        first_event = next(event for event in saved.events if event['action'] == '价格审核调整产品内容')
        self.assertEqual(first_event['userId'], 'FIRST')
        self.assertEqual(first_event['productChanges'][0]['priceInfo']['bomPrice'], {'before': '1200.00', 'after': '1400.00'})
        entries = self.approval_items(flow)
        # Restoring an earlier proposed value requires an explicit baseline value.
        entries[0]['priceInfo'] = {'bomPrice': 1000, 'a1Approved': 3000, 'costDescription': '发布前核对'}
        flow = self.action(flow, 'approve', 'SECOND', products=entries)
        self.assertEqual(flow['status'], 'published')
        first = Product.objects.get(pk=self.products[0].pk)
        self.assertEqual(first.payload['priceInfo']['bomPrice'], 1000)
        self.assertEqual(first.payload['priceInfo']['a0Factor'], '0.50')
        self.assertEqual(first.payload['priceInfo']['a1Approved'], '3000.00')
        self.assertEqual(first.payload['priceInfo']['costDescription'], '发布前核对')
        self.assertEqual(first.payload['priceInfo']['bomLink'], 'https://example.com/bom')
        self.assertEqual(views.product_to_dict(first)['priceInfo']['a0Auto'], 2000)
        self.assertNotIn('a0Auto', first.payload['priceInfo'])
        self.assertNotIn('bomPrice', flow['products'][0]['changedKeys'])
        self.assertEqual(flow['products'][0]['a0Remark'], 'A0核定依据')
        self.assertTrue(any(event['action'] == '价格发布调整产品内容' and event['userId'] == 'SECOND' for event in flow['events']))
        release = Release.objects.get()
        self.assertEqual(release.products[0]['after']['a1Approved'], '3000.00')
        self.assertNotIn('a0Remark', release.products[0])

    def test_approval_edits_require_current_snapshot_approver_and_do_not_grant_draft_editing(self):
        flow = self.action(self.create(), 'submit')
        entries = self.approval_items(flow); entries[0]['priceInfo']['bomPrice'] = 1600
        for user, expected in [('OWNER', 403), ('SECOND', 403), ('ADMIN', 403), ('OTHER', 404)]:
            with self.subTest(user=user):
                self.action(flow, 'approve', user, expected, products=entries)
        for user in ['OWNER', 'FIRST', 'SECOND']:
            detail = self.decoded(api.detail(self.request(user=user), flow['id']))['flow']
            self.assertFalse(detail['canEdit'])
            self.assertEqual(detail['canEditApproval'], user == 'FIRST')
        self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': entries}, 'FIRST'), flow['id']), 403)
        proxy = self.request('post', {'revision': flow['revision'], 'action': 'approve', 'products': entries}, 'OWNER')
        proxy.auth_is_proxy = True; proxy.auth_actor_user_id = 'FIRST'
        self.decoded(api.action(proxy, flow['id']), 403)
        self.config.scopes['first'] = person_scopes([{'id': 'OTHER'}]); self.config.save()
        self.action(flow, 'approve', 'OTHER', 404, products=entries)
        flow = self.action(flow, 'approve', 'FIRST', products=entries)
        self.assertFalse(flow['canEditApproval'], 'the previous approver loses editing as soon as the stage advances')
        self.assertTrue(self.decoded(api.detail(self.request(user='SECOND'), flow['id']))['flow']['canEditApproval'])
        self.action(flow, 'approve', 'FIRST', 403, products=entries)

    def test_approval_edits_protect_membership_readonly_fields_and_previous_stage_notes(self):
        items = self.items(); items[0]['remark'] = 'BOM原始依据'
        flow = self.decoded(api.flows(self.request('post', {'products': items})), 201)['flow']
        flow = self.action(flow, 'submit')
        entries = self.approval_items(flow)
        original = Flow.objects.get(pk=flow['id'])
        invalid = [None, [], entries[:1], [entries[0], entries[0]], [{**entries[0], 'productId': True}, entries[1]],
                   [{**entries[0], 'productId': 9999999}, entries[1]], [{**entries[0], 'name': '不能更改'}, entries[1]],
                   [{**entries[0], 'priceInfo': {'a0Auto': 9999}}, entries[1]],
                   [{**entries[0], 'priceInfo': {'bomPrice': 'NaN'}}, entries[1]]]
        for products in invalid:
            with self.subTest(products=products):
                self.action(flow, 'approve', 'FIRST', 400, products=products)
                self.assertEqual(Flow.objects.get(pk=flow['id']).products, original.products)
        # Even an approver holding both roles cannot rewrite the completed BOM note.
        self.config.scopes['initiation'] = person_scopes([{'id': 'FIRST'}]); self.config.save()
        changed = deepcopy(entries); changed[0]['remark'] = '篡改前级备注'
        self.action(flow, 'approve', 'FIRST', 403, products=changed)
        for permission in ['readonly', 'hidden']:
            self.group.field_permissions['priceInfo.a1Approved'] = permission; self.group.save()
            changed = deepcopy(entries); changed[0]['priceInfo']['a1Approved'] = 3000
            self.action(flow, 'approve', 'FIRST', 403, products=changed)
        self.group.field_permissions['priceInfo.a1Approved'] = 'edit'; self.group.save()
        entries[0]['a0Remark'] = 'A0原始依据'
        flow = self.action(flow, 'approve', 'FIRST', products=entries)
        entries = self.approval_items(flow)
        for key in ['remark', 'a0Remark']:
            changed = deepcopy(entries); changed[0][key] = '价格发布不能重写任何前级备注'
            self.action(flow, 'approve', 'SECOND', 403, products=changed)
        self.assertEqual(Flow.objects.get(pk=flow['id']).products[0]['a0Remark'], 'A0原始依据')

    def test_approval_edits_reject_other_actions_and_stale_flow_product_or_source_revisions(self):
        flow = self.action(self.create(), 'submit')
        entries = self.approval_items(flow); entries[0]['priceInfo']['bomPrice'] = 1600
        original = Flow.objects.get(pk=flow['id'])
        for action, user in [('submit', 'OWNER'), ('withdraw', 'OWNER'), ('reject', 'FIRST')]:
            self.action(flow, action, user, 400, products=entries, comment='不能旁路保存')
        self.action(flow, 'approve', 'FIRST', 400, products=entries, a0Remarks=[])
        self.action({**flow, 'revision': flow['revision'] - 1}, 'approve', 'FIRST', 409, products=entries)
        changed = deepcopy(entries); changed[0]['productRevision'] = 'old'
        self.action(flow, 'approve', 'FIRST', 409, products=changed)
        changed = deepcopy(entries); changed[0]['confirmSourceChange'] = True
        self.action(flow, 'approve', 'FIRST', 409, products=changed)
        self.products[1].payload['priceInfo']['bomPrice'] = 1600; self.products[1].save()
        self.action(flow, 'approve', 'FIRST', 409, products=entries)
        saved = Flow.objects.get(pk=flow['id'])
        self.assertEqual((saved.products, saved.events, saved.revision, saved.status),
                         (original.products, original.events, original.revision, original.status))
        self.assertIsNone(Approval.objects.get(flow_id=flow['id'], stage='first').approved_at)
        self.assertFalse(Release.objects.exists())

    def test_approval_price_edits_and_audits_roll_back_when_publication_fails(self):
        flow = self.action(self.action(self.create(), 'submit'), 'approve', 'FIRST')
        entries = self.approval_items(flow); entries[0]['priceInfo']['bomPrice'] = 1700
        original = Flow.objects.get(pk=flow['id'])
        with patch.object(views, 'record_archive_mutation', side_effect=RuntimeError('audit down')):
            with self.assertRaises(RuntimeError):
                self.action(flow, 'approve', 'SECOND', products=entries)
        saved = Flow.objects.get(pk=flow['id'])
        self.assertEqual((saved.products, saved.events, saved.revision, saved.status),
                         (original.products, original.events, original.revision, original.status))
        self.assertEqual([p.payload['priceInfo']['bomPrice'] for p in Product.objects.all()], [1000, 1000])
        self.assertIsNone(Approval.objects.get(flow_id=flow['id'], stage='second').approved_at)
        self.assertFalse(Release.objects.exists())
        self.assertFalse(History.objects.filter(action='价格发布调整产品内容').exists())

    def test_approval_audit_hides_restricted_prices_without_erasing_stored_evidence(self):
        flow = self.action(self.create(), 'submit')
        entries = self.approval_items(flow)
        entries[0]['priceInfo'] = {'bomPrice': 1700, 'a0Factor': 0.5, 'bomLink': 'https://example.com/restricted-bom'}
        flow = self.action(flow, 'approve', 'FIRST', products=entries)
        saved = Flow.objects.get(pk=flow['id'])
        original_events = deepcopy(saved.events)
        self.group.field_permissions.update({'priceInfo.bomPrice': 'hidden', 'priceInfo.bomLink': 'hidden',
                                             'priceInfo.a0Factor': 'readonly'})
        self.group.save()
        response = self.decoded(api.detail(self.request(user='OWNER'), flow['id']))['flow']
        audit = next(event for event in response['events'] if event['action'] == '价格审核调整产品内容')
        self.assertEqual(audit['productChanges'][0]['priceInfo'], {'a0Factor': {'before': '', 'after': '0.50'}})
        self.assertEqual(audit['userId'], 'FIRST')
        self.assertNotIn('bomPrice', response['products'][0]['after'])
        self.assertNotIn('bomLink', response['products'][0]['after'])
        saved.refresh_from_db()
        self.assertEqual(saved.events, original_events)
        stored = next(event for event in saved.events if event['action'] == '价格审核调整产品内容')['productChanges'][0]['priceInfo']
        self.assertEqual(stored['bomPrice'], {'before': '1200.00', 'after': '1700.00'})
        self.assertEqual(stored['bomLink']['after'], 'https://example.com/restricted-bom')

    def test_approval_audit_keeps_original_domain_permissions_after_return_and_product_domain_transfer(self):
        categories = Categories.objects.get(key='default')
        categories.items.append({'id': 'PARTNER', 'name': '合作设备', 'children': []})
        categories.save()
        Group.objects.create(name='合作设备权限',
                             scopes={'employees': [{'id': row['userId']} for row in self.people],
                                     'managedDomains': [{'id': 'PARTNER', 'name': '合作设备'}]},
                             field_permissions={f'priceInfo.{key}': 'edit' for key in api.FIELDS})
        flow = self.decoded(api.flows(self.request('post', {'products': self.items()[:1]})), 201)['flow']
        flow = self.action(flow, 'submit')
        entries = self.approval_items(flow); entries[0]['priceInfo'] = {'bomPrice': 1700, 'a0Factor': 0.5}
        flow = self.action(flow, 'approve', 'FIRST', products=entries)
        flow = self.action(flow, 'reject', 'SECOND', comment='改域后重新核定')
        product = self.products[0]; product.product_domain = '合作设备'; product.save()
        entries = self.items(1800)[:1]; entries[0]['confirmSourceChange'] = True
        flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': entries}), flow['id']))['flow']
        self.assertEqual(Flow.objects.get(pk=flow['id']).products[0]['productDomain'], '合作设备')
        self.group.field_permissions['priceInfo.bomPrice'] = 'hidden'; self.group.save()
        response = self.decoded(api.detail(self.request(), flow['id']))['flow']
        self.assertEqual(response['products'][0]['after']['bomPrice'], '1800.00')
        audit = next(event for event in response['events'] if event['action'] == '价格审核调整产品内容')['productChanges'][0]
        self.assertEqual(audit['productDomain'], '自制设备')
        self.assertNotIn('bomPrice', audit['priceInfo'])
        self.assertIn('a0Factor', audit['priceInfo'])
        # The current flow remains accessible through its new domain, but that
        # must not grant access to any prices in the historical domain audit.
        self.group.scopes['employees'] = [{'id': 'OTHER'}]; self.group.save()
        response = self.decoded(api.detail(self.request(), flow['id']))['flow']
        self.assertEqual(response['products'][0]['after']['bomPrice'], '1800.00')
        audit = next(event for event in response['events'] if event['action'] == '价格审核调整产品内容')['productChanges'][0]
        self.assertEqual(audit['priceInfo'], {})
        stored = next(event for event in Flow.objects.get(pk=flow['id']).events
                      if event['action'] == '价格审核调整产品内容')['productChanges'][0]
        self.assertEqual(stored['productDomain'], '自制设备')
        self.assertEqual(stored['priceInfo']['bomPrice']['after'], '1700.00')

    def test_two_products_publish_only_after_both_approvals(self):
        flow = self.create()
        self.assertEqual(flow['productCount'], 2)
        flow = self.action(flow, 'submit')
        self.assertEqual(flow['status'], 'first')
        self.action(flow, 'approve', 'SECOND', 403)
        flow = self.action(flow, 'approve', 'FIRST')
        self.assertEqual(flow['status'], 'second')
        self.assertEqual([p.payload['priceInfo']['bomPrice'] for p in Product.objects.all()], [1000, 1000])
        flow = self.action(flow, 'approve', 'SECOND')
        self.assertEqual(flow['status'], 'published')
        self.assertEqual([p.payload['priceInfo']['bomPrice'] for p in Product.objects.all()], ['1200.00', '1200.00'])
        self.assertEqual([p.payload['unrelated'] for p in Product.objects.all()], ['保留', '保留'])
        self.assertEqual(Release.objects.count(), 1)
        self.assertTrue(History.objects.filter(action='价格变更流程发布').exists())
        self.action(flow, 'approve', 'SECOND', 403)
        self.assertEqual(Release.objects.count(), 1)

    def test_initiator_permissions_single_approvers_and_later_stage_entry(self):
        payload = {'title': '不允许', 'reason': '', 'products': self.items()}
        self.decoded(api.flows(self.request('post', payload, 'OTHER')), 403)
        for user in ('FIRST', 'SECOND'):
            flow = self.action(self.create(user), 'submit', user)
            self.assertEqual(flow['status'], 'second')
            self.assertEqual(flow['approvals'][0]['skipped'], user == 'SECOND')
            self.assertEqual(bool(flow['approvals'][0]['approvedAt']), user == 'FIRST')
            self.assertFalse(Release.objects.exists())
        flow = self.action(flow, 'approve', 'SECOND')
        self.assertEqual(flow['status'], 'published')
        self.assertTrue(any('跳过价格审核' in event['action'] for event in flow['events']))
        invalid = deepcopy(self.scopes); invalid['first']['employees'].append({'id': 'OTHER'})
        self.decoded(api.settings(self.request('put', {'revision': 1, 'orgRevision': 7, 'scopes': invalid}, 'ADMIN')), 400)
        self.assertEqual(Settings.objects.get().revision, 1)

    def test_review_identity_submission_records_approval_without_publishing(self):
        before = {product.pk: deepcopy(product.payload) for product in self.products}
        flow = self.decoded(api.flows(self.request('post', {'entryStage': 'first', 'products': self.items(1450)}, 'FIRST')), 201)['flow']
        flow = self.action(flow, 'submit', 'FIRST', comment='审核价格确认')
        saved = Flow.objects.get(pk=flow['id'])
        first = Approval.objects.get(flow=saved, round=1, stage='first')
        second = Approval.objects.get(flow=saved, round=1, stage='second')
        self.assertEqual(saved.status, 'second')
        self.assertEqual(first.user_id, 'FIRST')
        self.assertEqual(first.approved_at, saved.submitted_at)
        self.assertEqual(first.comment, '审核价格确认')
        self.assertFalse(first.skipped)
        self.assertIsNone(second.approved_at)
        self.assertFalse(second.skipped)
        self.assertIsNone(saved.published_at)
        self.assertEqual({product.pk: product.payload for product in Product.objects.all()}, before)
        self.assertFalse(Release.objects.exists())
        self.assertTrue(History.objects.filter(action='以价格审核身份发起，完成价格审核，进入价格发布').exists())
        self.assertEqual(flow['events'][-1]['userId'], 'FIRST')
        self.assertEqual(flow['events'][-1]['entryStage'], 'first')
        self.action(flow, 'approve', 'FIRST', status=403)
        published = self.action(flow, 'approve', 'SECOND')
        self.assertEqual(published['status'], 'published')

    def test_review_identity_submit_audit_failure_rolls_back_approval_and_stage(self):
        flow = self.create('FIRST')
        original = deepcopy(Flow.objects.get(pk=flow['id']).__dict__)
        with patch.object(views, 'record_archive_history', side_effect=RuntimeError('audit down')):
            with self.assertRaises(RuntimeError):
                self.action(flow, 'submit', 'FIRST')
        saved = Flow.objects.get(pk=flow['id'])
        for key in ('status', 'round', 'revision', 'events', 'submitted_at'):
            self.assertEqual(getattr(saved, key), original[key])
        self.assertFalse(Approval.objects.filter(flow=saved).exists())
        self.assertFalse(Release.objects.exists())

    def test_settings_revisions_snapshots_and_effective_proxy_identity(self):
        flow = self.action(self.create(), 'submit')
        changed = deepcopy(self.scopes); changed['first'] = person_scopes([{'id': 'OTHER'}])
        data = {'revision': 1, 'orgRevision': 7, 'scopes': changed}
        self.decoded(api.settings(self.request('put', data, 'OWNER')), 403)
        self.decoded(api.settings(self.request('put', {**data, 'orgRevision': 6}, 'ADMIN')), 409)
        self.decoded(api.settings(self.request('put', data, 'ADMIN')))
        self.decoded(api.settings(self.request('put', data, 'ADMIN')), 409)
        self.action(flow, 'approve', 'OTHER', 404)
        request = self.request('post', {'revision': flow['revision'], 'action': 'approve'}, 'OTHER')
        request.auth_is_proxy = True; request.auth_actor_user_id = 'FIRST'
        self.decoded(api.action(request, flow['id']), 404)
        self.assertEqual(self.action(flow, 'approve', 'FIRST')['status'], 'second')

    def test_reject_and_withdraw_preserve_products_and_restart_approvals(self):
        flow = self.action(self.create(), 'submit')
        self.action(flow, 'reject', 'FIRST', 400)
        flow = self.action(flow, 'reject', 'FIRST', comment='请补充成本依据')
        self.assertEqual(flow['status'], 'rejected')
        self.assertEqual(flow['products'][0]['after']['bomPrice'], '1200.00')
        flow = self.action(flow, 'submit')
        self.assertEqual(flow['round'], 2)
        flow = self.action(flow, 'approve', 'FIRST')
        flow = self.action(flow, 'withdraw')
        self.assertEqual(flow['status'], 'withdrawn')
        flow = self.action(flow, 'submit')
        self.assertEqual(flow['status'], 'first')
        self.assertEqual(Approval.objects.filter(flow_id=flow['id']).count(), 6)
        self.assertFalse(Release.objects.exists())

    def test_conflicting_product_blocks_entire_batch_and_keeps_last_approval_pending(self):
        flow = self.action(self.action(self.create(), 'submit'), 'approve', 'FIRST')
        product = self.products[1]; product.payload['priceInfo']['bomPrice'] = 1600; product.save()
        self.action(flow, 'approve', 'SECOND', 409)
        self.products[0].refresh_from_db(); self.assertEqual(self.products[0].payload['priceInfo']['bomPrice'], 1000)
        self.assertFalse(Release.objects.exists())
        self.assertIsNone(Approval.objects.get(flow_id=flow['id'], stage='second').approved_at)
        self.assertEqual(Flow.objects.get(pk=flow['id']).status, 'second')

    def test_publish_audit_failure_rolls_back_every_product_and_decision(self):
        flow = self.action(self.action(self.create(), 'submit'), 'approve', 'FIRST')
        with patch.object(views, 'record_archive_mutation', side_effect=RuntimeError('audit down')):
            with self.assertRaises(RuntimeError):
                self.action(flow, 'approve', 'SECOND')
        self.assertFalse(Release.objects.exists())
        self.assertEqual([p.payload['priceInfo']['bomPrice'] for p in Product.objects.all()], [1000, 1000])
        self.assertIsNone(Approval.objects.get(flow_id=flow['id'], stage='second').approved_at)

    def test_two_flows_do_not_share_selection_or_publish_each_others_changes(self):
        first, second = self.create(amount=1200), self.create(amount=1500)
        first = self.action(self.action(self.action(first, 'submit'), 'approve', 'FIRST'), 'approve', 'SECOND')
        self.assertEqual(first['status'], 'published')
        self.action(second, 'submit', status=409)
        self.assertEqual(Flow.objects.get(pk=second['id']).products[0]['after']['bomPrice'], '1500.00')

    def test_atomic_save_and_conflict_rebase_requires_explicit_review(self):
        flow = self.create()
        self.products[0].payload['priceInfo']['bomPrice'] = 1300; self.products[0].save()
        data = {'revision': flow['revision'], 'title': flow['title'], 'reason': '', 'products': self.items(1400)}
        self.decoded(api.detail(self.request('patch', data), flow['id']), 409)
        data['products'][0]['confirmSourceChange'] = True
        flow = self.decoded(api.detail(self.request('patch', data), flow['id']))['flow']
        self.assertEqual(flow['products'][0]['before']['bomPrice'], 1300)
        self.assertEqual(flow['products'][0]['after']['bomPrice'], '1400.00')
        self.decoded(api.detail(self.request('patch', data), flow['id']), 409)
        data.update(revision=flow['revision']); data['products'][1]['priceInfo']['name'] = 'bad'
        self.decoded(api.detail(self.request('patch', data), flow['id']), 400)
        self.assertEqual(Flow.objects.get(pk=flow['id']).revision, flow['revision'])

    def test_visibility_field_rights_and_formal_metadata_edits(self):
        flow = self.create()
        self.decoded(api.detail(self.request(user='OTHER'), flow['id']), 404)
        self.assertEqual(self.decoded(api.flows(self.request(user='OTHER')))['items'], [])
        self.products[0].name = '资料修改'; self.products[0].save()
        flow = self.action(flow, 'submit')
        self.group.field_permissions['priceInfo.bomPrice'] = 'readonly'; self.group.save()
        self.action(flow, 'approve', 'FIRST', 403)
        self.assertEqual(Flow.objects.get(pk=flow['id']).status, 'first')

    def test_routes_require_login_and_invalid_numbers_do_not_create_flows(self):
        for url in ['/api/product-archive/price-change-settings/', '/api/product-archive/price-change-flows/']:
            self.assertIn(Client().get(url).status_code, [401, 403])
        items = self.items(); items[0]['priceInfo']['bomPrice'] = 'NaN'
        self.decoded(api.flows(self.request('post', {'title': '无效价格', 'reason': '', 'products': items})), 400)
        self.assertFalse(Flow.objects.exists())

    def test_pending_scope_tracks_current_stage_and_round_and_excludes_skips(self):
        def pending(user):
            return [row['id'] for row in self.decoded(api.flows(self.request(data={'scope': 'pending'}, user=user)))['items']]

        # This test isolates participant/stage scope. Duplicate products are now
        # deliberately consolidated and have dedicated product-queue coverage.
        all_products = self.products
        self.products = all_products[:1]
        ordinary = self.action(self.create(), 'submit')
        self.products = all_products[1:]
        later = self.action(self.create('SECOND'), 'submit', 'SECOND')
        self.products = all_products
        self.assertEqual(pending('FIRST'), [ordinary['id']])
        self.assertEqual(pending('SECOND'), [later['id']])
        ordinary = self.action(ordinary, 'approve', 'FIRST')
        self.assertEqual(pending('FIRST'), [])
        self.assertEqual(set(pending('SECOND')), {ordinary['id'], later['id']})
        ordinary = self.action(ordinary, 'reject', 'SECOND', comment='补充说明')
        ordinary = self.action(ordinary, 'submit')
        self.assertEqual(pending('FIRST'), [ordinary['id']])
        self.assertEqual(pending('SECOND'), [later['id']])

    def test_department_initiators_follow_live_membership_and_exclusions(self):
        scopes = deepcopy(self.scopes)
        scopes['initiation'] = {'departments': [{'id': 'DEPT', 'includeSubDepartments': True}],
                                'employees': [{'id': 'OTHER'}], 'excludedEmployees': [{'id': 'OTHER'}]}
        self.decoded(api.settings(self.request('put', {'revision': 1, 'orgRevision': 7, 'scopes': scopes}, 'ADMIN')))
        self.assertTrue(self.decoded(api.settings(self.request()))['canCreate'])
        self.assertFalse(self.decoded(api.settings(self.request(user='OTHER')))['canCreate'])
        self.assertFalse(self.decoded(api.settings(self.request(user='ADMIN')))['canCreate'])
        self.people[0]['departmentIds'] = []
        self.assertFalse(self.decoded(api.settings(self.request()))['canCreate'])
        self.assertTrue(self.decoded(api.settings(self.request(user='FIRST')))['canCreate'])

    def test_invalid_approvers_and_revoked_initiation_do_not_submit_saved_draft(self):
        flow = self.create()
        self.config.scopes['first'] = person_scopes([{'id': 'FIRST'}, {'id': 'OTHER'}])
        self.config.save()
        self.action(flow, 'submit', status=409)
        self.config.scopes['first'] = person_scopes([{'id': 'MISSING'}])
        self.config.save()
        self.action(flow, 'submit', status=409)
        self.config.scopes['initiation'] = person_scopes()
        self.config.save()
        self.action(flow, 'submit', status=403)
        self.assertEqual(Flow.objects.get(pk=flow['id']).status, 'draft')
        self.assertFalse(Approval.objects.exists())

    def test_hidden_fields_and_lost_edit_rights_allow_return_without_exposing_prices(self):
        flow = self.action(self.create(), 'submit')
        self.group.field_permissions['priceInfo.bomPrice'] = 'hidden'
        self.group.save()
        response = self.decoded(api.detail(self.request(user='FIRST'), flow['id']))['flow']
        self.assertFalse(response['canApprove'])
        self.assertTrue(response['canReject'])
        for product in response['products']:
            for side in ['before', 'after', 'current']:
                self.assertNotIn('bomPrice', product[side])
            self.assertNotIn('bomPrice', product['changedKeys'])
        flow = self.action(flow, 'reject', 'FIRST', comment='无权核对价格，请调整权限后重新提交')
        self.assertEqual(flow['status'], 'rejected')

    def test_visible_calculated_prices_survive_hidden_sources_without_changing_snapshots(self):
        for key in ['a0Auto', 'a1Auto', 'salespersonAuto', 'dealerAuto', 'budgetAuto', 'marketAuto']:
            self.group.field_permissions[f'priceInfo.{key}'] = 'readonly'
        self.group.save()
        product = self.products[0]
        product.payload['priceInfo'].update(a0Factor=1, a1Factor=0.5, salespersonFactor=0.5,
                                            dealerFactor=0.5, budgetFactor=0.5, marketFactor=0.5)
        product.save()
        flow = self.create()
        stored = deepcopy(Flow.objects.get(pk=flow['id']).products)
        self.group.field_permissions.update({'priceInfo.bomPrice': 'hidden', 'priceInfo.salespersonFactor': 'hidden'})
        self.group.save()
        product.payload['priceInfo']['bomPrice'] = 1600
        product.save()
        item = self.decoded(api.detail(self.request(), flow['id']))['flow']['products'][0]
        self.assertTrue(item['sourceChanged'])
        for side, a0, a1 in [('before', 1000, 2000), ('after', 1200, 2400), ('current', 1600, 3200)]:
            self.assertNotIn('bomPrice', item[side])
            self.assertNotIn('salespersonFactor', item[side])
            self.assertEqual(item[side]['a0Auto'], a0)
            self.assertEqual(item[side]['a1Auto'], a1)
            self.assertEqual(item[side]['marketAuto'], 40000)
        self.assertEqual(Flow.objects.get(pk=flow['id']).products, stored)
        for saved in stored:
            self.assertNotIn('a0Auto', saved['before'])
            self.assertNotIn('a0Auto', saved['after'])
            self.assertNotIn('a0Auto', saved['changedKeys'])

    def test_hidden_bom_and_a0_do_not_remove_authorized_derived_a1(self):
        self.group.field_permissions.update({'priceInfo.a0Auto': 'hidden', 'priceInfo.a1Auto': 'readonly'})
        self.group.save()
        product = self.products[0]
        product.payload['priceInfo'].update(bomPrice=1000, a0Factor=0.5, a1Factor=0.5)
        product.save()
        flow = self.create()
        product.payload['priceInfo']['bomPrice'] = 2200
        product.save()
        self.group.field_permissions['priceInfo.bomPrice'] = 'hidden'; self.group.save()
        item = self.decoded(api.detail(self.request(), flow['id']))['flow']['products'][0]
        for side, expected in [('before', 4000), ('after', 4800), ('current', 8800)]:
            self.assertNotIn('a0Auto', item[side])
            self.assertNotIn('a0Base', item[side])
            self.assertNotIn('bomPrice', item[side])
            self.assertEqual(item[side]['a1Auto'], expected)

    def test_cleared_price_sources_return_blank_derived_values(self):
        for key in ['a0Auto', 'a1Auto', 'salespersonAuto', 'dealerAuto', 'budgetAuto', 'marketAuto']:
            self.group.field_permissions[f'priceInfo.{key}'] = 'readonly'
        self.group.save()
        product = self.products[0]
        product.payload['priceInfo'].update(a0Factor=1, a1Factor=0.5, salespersonFactor=0.5,
                                            dealerFactor=0.5, budgetFactor=0.5, marketFactor=0.5)
        product.save()
        entry = {'productId': product.pk, 'productRevision': views.item_revision(product),
                 'priceInfo': {'bomPrice': '', 'a1Approved': ''}}
        flow = self.decoded(api.flows(self.request('post', {'products': [entry]})), 201)['flow']
        prices = flow['products'][0]
        self.assertEqual(prices['before']['a1Auto'], 2000)
        self.assertEqual(prices['before']['marketAuto'], 40000)
        for key in ['a0Auto', 'a1Auto', 'salespersonAuto', 'dealerAuto', 'budgetAuto', 'marketAuto']:
            self.assertEqual(prices['after'][key], '')
        product.refresh_from_db()
        self.assertEqual(product.payload['priceInfo']['bomPrice'], 1000)
        self.assertEqual(product.payload['priceInfo']['a1Approved'], 2500)

    def test_invalid_action_shape_and_conflicting_approval_revision_are_rejected(self):
        flow = self.action(self.create(), 'submit')
        for action in [[], {}, True, None]:
            self.decoded(api.action(self.request('post', {'revision': flow['revision'], 'action': action}, 'FIRST'), flow['id']), 400)
        updated = self.action(flow, 'approve', 'FIRST')
        self.action(flow, 'approve', 'FIRST', 409)
        self.assertEqual(Flow.objects.get(pk=flow['id']).revision, updated['revision'])
        self.assertFalse(Release.objects.exists())

    def test_products_only_draft_saves_and_submits_and_legacy_notes_are_preserved(self):
        self.group.field_permissions['name'] = 'readonly'
        self.group.save()
        flow = self.decoded(api.flows(self.request('post', {'products': self.items()})), 201)['flow']
        self.assertEqual(flow['title'], '')
        self.assertEqual(flow['reason'], '')
        self.assertEqual(flow['productSummary'], '产品0、产品1')
        flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': self.items(1300)}), flow['id']))['flow']
        flow = self.action(flow, 'submit')
        self.assertEqual(flow['status'], 'first')
        legacy = self.create()
        updated = self.decoded(api.detail(self.request('patch', {'revision': legacy['revision'], 'products': self.items(1400)}), legacy['id']))['flow']
        self.assertEqual(updated['title'], legacy['title'])
        self.assertEqual(updated['reason'], legacy['reason'])

    def test_summary_and_search_use_only_visible_product_identity(self):
        self.group.field_permissions['name'] = 'readonly'
        self.group.save()
        flow = self.decoded(api.flows(self.request('post', {'products': self.items()})), 201)['flow']
        self.assertEqual(self.decoded(api.flows(self.request(data={'search': '产品1'})))['total'], 1)
        self.assertEqual(self.decoded(api.flows(self.request(data={'search': flow['number']})))['total'], 1)
        self.group.field_permissions['name'] = 'hidden'
        self.group.save()
        hidden = self.decoded(api.detail(self.request(), flow['id']))['flow']
        self.assertEqual(hidden['productSummary'], '、'.join(f'产品 #{product.pk}' for product in self.products))
        self.assertEqual(self.decoded(api.flows(self.request(data={'search': '产品1'})))['total'], 0)

    def test_images_are_current_permission_filtered_display_data_only(self):
        self.group.field_permissions['imageData'] = 'readonly'
        self.group.save()
        product = self.products[0]
        product.payload.update(imageData='https://example.com/product.png', imageTone='#abcdef')
        product.save()
        flow = self.decoded(api.flows(self.request('post', {'products': self.items()})), 201)['flow']
        image = flow['products'][0]
        self.assertEqual(image['imageThumb'], f'/api/product-archive/products/{product.pk}/image/?slot=cover&variant=thumbnail')
        self.assertEqual(image['imageTone'], '#abcdef')
        self.assertNotIn('imageData', image)
        self.assertNotIn('imageThumb', Flow.objects.get(pk=flow['id']).products[0])
        items = self.items(); items[0]['imageThumb'] = 'https://example.com/untrusted.png'
        self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items}), flow['id']), 400)
        self.group.field_permissions['imageData'] = 'hidden'
        self.group.save()
        image = self.decoded(api.detail(self.request(), flow['id']))['flow']['products'][0]
        self.assertNotIn('imageThumb', image)
        self.assertNotIn('imageTone', image)

    def test_shared_roles_offer_explicit_entry_choices_and_persist_draft_selection(self):
        self.config.scopes = {stage: person_scopes([{'id': 'OWNER'}]) for stage in api.CONFIG_STAGES}
        self.config.save()
        settings = self.decoded(api.settings(self.request()))
        self.assertEqual(settings['availableEntryStages'], ['initiation', 'first', 'second'])
        self.assertEqual(settings['defaultEntryStage'], 'second')
        for stage in api.CONFIG_STAGES:
            with self.subTest(stage=stage):
                flow = self.decoded(api.flows(self.request('post', {'products': self.items(), 'entryStage': stage})), 201)['flow']
                self.assertEqual(flow['entryStage'], stage)
                self.assertTrue(flow['entryStageExplicit'])
                self.assertEqual(Flow.objects.get(pk=flow['id']).entry_stage, stage)
                flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': self.items(1300)}), flow['id']))['flow']
                self.assertEqual(flow['entryStage'], stage)
                flow = self.action(flow, 'submit')
                self.assertEqual(flow['status'], 'first' if stage == 'initiation' else 'second')
                self.assertEqual(flow['approvals'][0]['skipped'], stage == 'second')
                self.assertEqual(bool(flow['approvals'][0]['approvedAt']), stage == 'first')
                self.assertFalse(flow['approvals'][1]['approvedAt'])
                self.assertEqual(flow['events'][-1]['entryStage'], stage)
                self.assertFalse(Release.objects.exists())

    def test_entry_stage_selection_forbids_unauthorized_roles_and_invalid_shapes(self):
        for user, expected in [('OWNER', ['initiation']), ('FIRST', ['first']), ('SECOND', ['second']), ('OTHER', []), ('ADMIN', [])]:
            self.assertEqual(self.decoded(api.settings(self.request(user=user)))['availableEntryStages'], expected)
        payload = {'products': self.items(), 'entryStage': 'second'}
        self.decoded(api.flows(self.request('post', payload)), 403)
        proxy = self.request('post', payload)
        proxy.auth_actor_user_id, proxy.auth_is_proxy = 'SECOND', True
        self.decoded(api.flows(proxy), 403)
        flow = self.create()
        self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], **payload}), flow['id']), 403)
        self.action(flow, 'submit', status=403, entryStage='second')
        for invalid in ['', None, [], {}, True, 'published']:
            with self.subTest(value=invalid):
                self.decoded(api.flows(self.request('post', {**payload, 'entryStage': invalid})), 400)
                self.action(flow, 'submit', status=400, entryStage=invalid)
        self.assertEqual(Flow.objects.get(pk=flow['id']).entry_stage, '')
        self.assertFalse(Approval.objects.exists())

    def test_selected_role_is_not_silently_promoted_when_configuration_changes(self):
        flow = self.decoded(api.flows(self.request('post', {'products': self.items(), 'entryStage': 'initiation'})), 201)['flow']
        changed = deepcopy(self.scopes)
        changed['second'] = person_scopes([{'id': 'OWNER'}])
        self.decoded(api.settings(self.request('put', {'revision': 1, 'orgRevision': 7, 'scopes': changed}, 'ADMIN')))
        self.action(flow, 'submit', status=409)
        self.config.refresh_from_db()
        flow = self.action(flow, 'submit')
        self.assertEqual(flow['status'], 'first')
        self.assertEqual(flow['entryStage'], 'initiation')
        self.assertFalse(flow['approvals'][0]['skipped'])

    def test_revoked_selected_role_requires_explicit_reselection_and_stale_revision_cannot_change_it(self):
        flow = self.decoded(api.flows(self.request('post', {'products': self.items(), 'entryStage': 'initiation'})), 201)['flow']
        changed = deepcopy(self.scopes)
        changed['initiation'] = person_scopes()
        changed['second'] = person_scopes([{'id': 'OWNER'}])
        self.decoded(api.settings(self.request('put', {'revision': 1, 'orgRevision': 7, 'scopes': changed}, 'ADMIN')))
        self.config.refresh_from_db()
        self.action(flow, 'submit', status=403)
        self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': self.items()}), flow['id']), 403)
        self.assertEqual(Flow.objects.get(pk=flow['id']).entry_stage, 'initiation')
        updated = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': self.items(), 'entryStage': 'second'}), flow['id']))['flow']
        self.action(flow, 'submit', status=409, entryStage='second')
        updated = self.action(updated, 'submit')
        self.assertEqual(updated['status'], 'second')
        self.assertEqual(updated['entryStage'], 'second')

    def test_withdrawal_and_resubmission_keep_choice_until_explicitly_changed(self):
        self.config.scopes = {stage: person_scopes([{'id': 'OWNER'}]) for stage in api.CONFIG_STAGES}
        self.config.save()
        flow = self.decoded(api.flows(self.request('post', {'products': self.items(), 'entryStage': 'first'})), 201)['flow']
        flow = self.action(flow, 'submit')
        self.action(flow, 'approve', status=400, entryStage='second')
        flow = self.action(flow, 'withdraw')
        self.assertEqual(flow['entryStage'], 'first')
        flow = self.action(flow, 'submit')
        self.assertEqual(flow['status'], 'second')
        flow = self.action(flow, 'reject', comment='重新核对')
        flow = self.action(flow, 'submit', entryStage='second')
        self.assertEqual(flow['status'], 'second')
        self.assertEqual(flow['round'], 3)
        self.assertEqual([event['entryStage'] for event in flow['events'] if 'entryStage' in event], ['first', 'first', 'second'])
        self.assertEqual(Approval.objects.filter(flow_id=flow['id']).count(), 6)
        self.assertFalse(Release.objects.exists())

    def test_legacy_unspecified_role_keeps_automatic_highest_role_and_submitted_snapshot(self):
        flow = self.create()
        self.assertEqual(flow['entryStage'], '')
        self.assertFalse(flow['entryStageExplicit'])
        self.config.scopes['second'] = person_scopes([{'id': 'OWNER'}])
        self.config.save()
        flow = self.action(flow, 'submit')
        self.assertEqual(flow['entryStage'], 'second')
        self.assertEqual(flow['status'], 'second')
        self.assertFalse(flow['entryStageExplicit'])
        self.assertEqual(Flow.objects.get(pk=flow['id']).entry_stage, '')
        self.config.scopes['second'] = person_scopes([{'id': 'SECOND'}])
        self.config.save()
        detail = self.decoded(api.detail(self.request(), flow['id']))['flow']
        self.assertEqual(detail['entryStage'], 'second')
        self.assertEqual(detail['approvals'][1]['userId'], 'OWNER')

    def test_product_remarks_survive_saving_approvals_and_publication_without_changing_formal_notes(self):
        items = self.items()
        for index, item in enumerate(items):
            item['priceInfo'] = {'bomPrice': 1200}
            item['remark'] = f'产品{index}本次流程的备注\n请核对附件'
        flow = self.decoded(api.flows(self.request('post', {'products': items})), 201)['flow']
        expected = [item['remark'] for item in items]
        self.assertEqual([item['remark'] for item in flow['products']], expected)
        for item in items:
            item.pop('remark')
        flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items}), flow['id']))['flow']
        self.assertEqual([item['remark'] for item in flow['products']], expected, 'old clients must not erase stored remarks')
        flow = self.action(flow, 'submit')
        self.assertEqual([item['remark'] for item in flow['products']], expected)
        flow = self.action(flow, 'approve', 'FIRST')
        self.assertEqual([item['remark'] for item in flow['products']], expected)
        flow = self.action(flow, 'approve', 'SECOND')
        saved = Flow.objects.get(pk=flow['id'])
        self.assertEqual([item['remark'] for item in saved.products], expected)
        reloaded = self.decoded(api.detail(self.request(), flow['id']))['flow']
        self.assertEqual([item['remark'] for item in reloaded['products']], expected)
        for item in saved.products:
            self.assertEqual(item['changedKeys'], ['bomPrice'])
            self.assertNotIn('remark', item['before'])
            self.assertNotIn('remark', item['after'])
        for release in Release.objects.all():
            self.assertTrue(all('remark' not in item for item in release.products))
        for product in Product.objects.all():
            self.assertEqual(product.payload['priceInfo']['costDescription'], '旧说明')
            self.assertNotIn('remark', product.payload)
            self.assertNotIn('remark', product.payload['priceInfo'])

    def test_remarks_can_be_cleared_but_do_not_count_as_a_price_change(self):
        items = self.items()
        for item in items:
            item['priceInfo'] = {}
            item['remark'] = '仅备注'
        flow = self.decoded(api.flows(self.request('post', {'products': items})), 201)['flow']
        self.assertTrue(all(not item['changedKeys'] for item in flow['products']))
        items[0]['remark'] = ''
        flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items}), flow['id']))['flow']
        self.assertEqual([item['remark'] for item in flow['products']], ['', '仅备注'])
        self.assertFalse(Release.objects.exists())
        saved = Flow.objects.get(pk=flow['id'])
        for item in saved.products:
            item.pop('remark')
        saved.save()
        legacy = self.decoded(api.detail(self.request(), flow['id']))['flow']
        self.assertEqual([item['remark'] for item in legacy['products']], ['', ''])

    def test_selected_products_can_submit_with_or_without_only_remarks(self):
        before = {product.pk: deepcopy(product.payload) for product in self.products}
        items = self.items()
        for item in items:
            item['priceInfo'] = {}
        items[0]['remark'] = '仅核对并备注'
        flow = self.decoded(api.flows(self.request('post', {'entryStage': 'initiation', 'products': items})), 201)['flow']
        flow = self.action(flow, 'submit')
        self.assertEqual(flow['status'], 'first')
        self.assertEqual([item['changedKeys'] for item in flow['products']], [[], []])
        self.assertEqual([item['remark'] for item in flow['products']], ['仅核对并备注', ''])
        flow = self.action(flow, 'approve', 'FIRST')
        self.assertEqual(flow['status'], 'second')
        self.assertFalse(Publication.objects.exists())
        flow = self.action(flow, 'approve', 'SECOND')
        self.assertEqual(flow['status'], 'published')
        self.assertEqual({product.pk: product.payload for product in Product.objects.all()}, before)
        self.assertFalse(Release.objects.exists())
        self.assertEqual(Publication.objects.count(), len(self.products))

    def test_submit_rejects_an_empty_legacy_draft(self):
        self.decoded(api.flows(self.request('post', {'products': []})), 400)
        draft = Flow.objects.create(initiator_id='OWNER', products=[])
        error = self.action({'id': draft.pk, 'revision': draft.revision}, 'submit', status=400)
        self.assertEqual(error['error'], '请至少选择一个产品后提交')
        draft.refresh_from_db()
        self.assertEqual(draft.status, 'draft')
        self.assertFalse(Approval.objects.filter(flow=draft).exists())

    def test_remark_validation_and_permissions_preserve_entire_batch_on_failure(self):
        flow = self.create()
        for invalid in [None, True, 123, {}, [], '长' * 2001, '无效\x00内容']:
            with self.subTest(remark=invalid):
                items = self.items(); items[0]['remark'] = '第一条也不能部分写入'; items[1]['remark'] = invalid
                self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items}), flow['id']), 400)
                self.assertEqual(Flow.objects.get(pk=flow['id']).revision, flow['revision'])
        items = self.items(); items[0]['remark'] = '长' * 2000
        self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items}, 'OTHER'), flow['id']), 404)
        flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items}), flow['id']))['flow']
        self.assertEqual(len(flow['products'][0]['remark']), 2000)
        flow = self.action(flow, 'submit')
        self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items}), flow['id']), 403)
        flow = self.action(flow, 'reject', 'FIRST', comment='请补充价格依据')
        self.assertEqual(len(flow['products'][0]['remark']), 2000)
        flow = self.action(flow, 'submit')
        self.assertEqual(len(flow['products'][0]['remark']), 2000)
        self.group.field_permissions['priceInfo.bomPrice'] = 'readonly'; self.group.save()
        self.action(flow, 'approve', 'FIRST', 403)

    def test_draft_stage_notes_are_separate_and_survive_role_switches(self):
        self.config.scopes = {stage: person_scopes([{'id': 'OWNER'}]) for stage in api.CONFIG_STAGES}
        self.config.save()
        items = self.items(); items[0]['remark'] = 'BOM核定依据'
        flow = self.decoded(api.flows(self.request('post', {'products': items, 'entryStage': 'initiation'})), 201)['flow']
        self.assertEqual(flow['products'][0]['a0Remark'], '')
        items[0]['a0Remark'] = 'A0价格依据'
        data = {'revision': flow['revision'], 'products': items, 'entryStage': 'first'}
        flow = self.decoded(api.detail(self.request('patch', data), flow['id']))['flow']
        self.assertEqual((flow['products'][0]['remark'], flow['products'][0]['a0Remark']), ('BOM核定依据', 'A0价格依据'))
        flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': self.items(), 'entryStage': 'second'}), flow['id']))['flow']
        self.assertEqual((flow['products'][0]['remark'], flow['products'][0]['a0Remark']), ('BOM核定依据', 'A0价格依据'))
        # Read-only notes may round-trip unchanged, including with old clients.
        flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items}), flow['id']))['flow']
        # Switching the selected stage must not lose unsaved notes entered under
        # another role that this same initiator still holds.
        for stage in api.CONFIG_STAGES:
            items[0].update(remark=f'BOM新依据-{stage}', a0Remark=f'A0新依据-{stage}')
            flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items, 'entryStage': stage}), flow['id']))['flow']
            self.assertEqual((flow['products'][0]['remark'], flow['products'][0]['a0Remark']), (items[0]['remark'], items[0]['a0Remark']))
        self.config.scopes['initiation'] = person_scopes([{'id': 'OTHER'}])
        self.config.scopes['first'] = person_scopes([{'id': 'FIRST'}])
        self.config.save()
        # Existing values still round-trip after losing the earlier roles.
        flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items}), flow['id']))['flow']
        for forbidden in ['remark', 'a0Remark']:
            with self.subTest(forbidden=forbidden):
                changed = deepcopy(items); changed[0][forbidden] = ''
                self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': changed}), flow['id']), 403)
                saved = Flow.objects.get(pk=flow['id'])
                self.assertEqual(saved.revision, flow['revision'])
                self.assertEqual((saved.products[0]['remark'], saved.products[0]['a0Remark']), (items[0]['remark'], items[0]['a0Remark']))

    def test_legacy_draft_notes_follow_all_current_roles_without_reassigning_existing_notes(self):
        for user, field in [('OWNER', 'remark'), ('FIRST', 'a0Remark')]:
            items = self.items(); items[0][field] = '当前阶段备注'
            flow = self.decoded(api.flows(self.request('post', {'products': items}, user)), 201)['flow']
            self.assertEqual(flow['products'][0][field], '当前阶段备注')
            self.assertEqual(Flow.objects.get(pk=flow['id']).entry_stage, '')
        for user, field in [('OWNER', 'a0Remark'), ('FIRST', 'remark'), ('SECOND', 'remark'), ('SECOND', 'a0Remark')]:
            items = self.items(); items[0][field] = '不能代写其他阶段'
            self.decoded(api.flows(self.request('post', {'products': items}, user)), 403)
        self.config.scopes['first'] = person_scopes([{'id': 'OWNER'}])
        self.config.save()
        items = self.items(); items[0]['remark'] = '默认从A0发起也保留有权填写的BOM备注'
        items[0]['a0Remark'] = '兼任人的A0备注'
        self.decoded(api.flows(self.request('post', {'products': items})), 201)
        legacy = Flow.objects.get(pk=flow['id'])
        for item in legacy.products:
            item.pop('a0Remark', None)
        legacy.save()
        self.assertEqual([item['a0Remark'] for item in self.decoded(api.detail(self.request(user='FIRST'), legacy.pk))['flow']['products']], ['', ''])

    def test_a0_approval_keeps_bom_note_and_publishes_neither_stage_note(self):
        items = self.items()
        for index, item in enumerate(items):
            item['remark'] = f'BOM依据{index}'
        flow = self.decoded(api.flows(self.request('post', {'products': items})), 201)['flow']
        flow = self.action(flow, 'submit')
        notes = [{'productId': item['productId'], 'remark': f'A0依据{index}'} for index, item in enumerate(items)]
        flow = self.action(flow, 'approve', 'FIRST', a0Remarks=notes)
        self.assertEqual(flow['status'], 'second')
        self.assertEqual([item['remark'] for item in flow['products']], ['BOM依据0', 'BOM依据1'])
        self.assertEqual([item['a0Remark'] for item in flow['products']], ['A0依据0', 'A0依据1'])
        self.assertEqual([p.payload['priceInfo']['bomPrice'] for p in Product.objects.all()], [1000, 1000])
        note_event = next(event for event in flow['events'] if event['action'] == '更新A0备注')
        self.assertEqual(note_event['userId'], 'FIRST')
        self.assertEqual(note_event['round'], 1)
        self.assertEqual(note_event['a0Remarks'], [{'productId': item['productId'], 'before': '', 'after': f'A0依据{index}'} for index, item in enumerate(items)])
        self.assertTrue(History.objects.filter(action='更新A0备注').exists())
        flow = self.action(flow, 'approve', 'SECOND')
        final = self.decoded(api.detail(self.request(user='SECOND'), flow['id']))['flow']
        self.assertEqual([item['a0Remark'] for item in final['products']], ['A0依据0', 'A0依据1'])
        for item in Flow.objects.get(pk=flow['id']).products:
            for key in ['remark', 'a0Remark']:
                self.assertNotIn(key, item['before'])
                self.assertNotIn(key, item['after'])
                self.assertNotIn(key, item['changedKeys'])
        for release in Release.objects.all():
            self.assertTrue(all('remark' not in item and 'a0Remark' not in item for item in release.products))
        for product in Product.objects.all():
            for key in ['remark', 'a0Remark']:
                self.assertNotIn(key, product.payload)
                self.assertNotIn(key, product.payload['priceInfo'])

    def test_a0_note_can_accompany_rejection_without_price_edit_rights_and_survives_resubmission(self):
        flow = self.action(self.create(), 'submit')
        self.group.field_permissions['priceInfo.bomPrice'] = 'hidden'; self.group.save()
        detail = self.decoded(api.detail(self.request(user='FIRST'), flow['id']))['flow']
        self.assertFalse(detail['canApprove']); self.assertTrue(detail['canReject'])
        flow = self.action(flow, 'reject', 'FIRST', comment='退回核对依据',
                           a0Remarks=[{'productId': self.products[0].pk, 'remark': 'A0还需核对'}])
        self.assertEqual(flow['status'], 'rejected')
        self.assertEqual([item['a0Remark'] for item in flow['products']], ['A0还需核对', ''])
        self.group.field_permissions['priceInfo.bomPrice'] = 'edit'; self.group.save()
        items = self.items(); items[0]['remark'] = '已补充BOM核定'
        flow = self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': items}), flow['id']))['flow']
        self.assertEqual(flow['products'][0]['a0Remark'], 'A0还需核对')
        flow = self.action(flow, 'submit')
        flow = self.action(flow, 'approve', 'FIRST', a0Remarks=[{'productId': self.products[0].pk, 'remark': ''}])
        self.assertEqual(flow['products'][0]['a0Remark'], '')
        self.assertEqual(flow['products'][0]['remark'], '已补充BOM核定')
        self.assertEqual([event for event in flow['events'] if event['action'] == '更新A0备注'][-1]['a0Remarks'][0]['before'], 'A0还需核对')

    def test_a0_note_patch_rejects_malformed_batches_without_partial_writes(self):
        flow = self.action(self.create(), 'submit')
        first, second = [product.pk for product in self.products]
        valid = {'productId': first, 'remark': '第一条也不能部分保存'}
        invalid_batches = [None, True, {}, 'text', [None], [valid] * 201, [valid, valid],
                           [{'productId': True, 'remark': ''}], [{'productId': str(first), 'remark': ''}],
                           [{'productId': 99999999, 'remark': ''}], [{'productId': first}],
                           [{**valid, 'priceInfo': {'bomPrice': 9999}}], [{**valid, 'a0Remark': '旁路字段'}]]
        invalid_batches.extend([[valid, {'productId': second, 'remark': value}]
                                for value in [None, True, 123, {}, [], '长' * 2001, '无效\x00内容']])
        previous = Flow.objects.get(pk=flow['id'])
        for notes in invalid_batches:
            with self.subTest(notes=notes):
                self.action(flow, 'approve', 'FIRST', 400, a0Remarks=notes)
                saved = Flow.objects.get(pk=flow['id'])
                self.assertEqual(saved.products, previous.products)
                self.assertEqual(saved.events, previous.events)
                self.assertEqual(saved.revision, previous.revision)
                self.assertIsNone(Approval.objects.get(flow_id=flow['id'], stage='first').approved_at)
        self.assertFalse(History.objects.filter(action='更新A0备注').exists())
        flow = self.action(flow, 'approve', 'FIRST', a0Remarks=[{'productId': first, 'remark': '长' * 2000}])
        self.assertEqual(len(flow['products'][0]['a0Remark']), 2000)
        self.assertEqual(flow['products'][1]['a0Remark'], '')

    def test_a0_note_patch_requires_active_snapshot_approver_and_appropriate_action(self):
        flow = self.create()
        notes = [{'productId': self.products[0].pk, 'remark': 'A0确认记录'}]
        self.action(flow, 'submit', status=400, a0Remarks=notes)
        flow = self.action(flow, 'submit')
        for user, expected in [('OWNER', 403), ('SECOND', 403), ('OTHER', 404), ('ADMIN', 403)]:
            self.action(flow, 'approve', user, expected, a0Remarks=notes)
        self.action(flow, 'withdraw', status=400, a0Remarks=notes)
        self.action(flow, 'reject', 'FIRST', 400, a0Remarks=notes)
        self.config.scopes['first'] = person_scopes([{'id': 'OTHER'}]); self.config.save()
        self.action(flow, 'approve', 'OTHER', 404, a0Remarks=notes)
        flow = self.action(flow, 'approve', 'FIRST', a0Remarks=notes)
        self.action(flow, 'approve', 'FIRST', 403, a0Remarks=notes)
        self.action(flow, 'approve', 'SECOND', 403, a0Remarks=[])
        self.action(flow, 'reject', 'SECOND', 403, comment='不能改前级备注', a0Remarks=notes)
        saved = Flow.objects.get(pk=flow['id'])
        self.assertEqual(saved.status, 'second')
        self.assertEqual(saved.products[0]['a0Remark'], 'A0确认记录')

    def test_a0_notes_roll_back_with_stale_revision_price_conflict_or_audit_failure(self):
        flow = self.action(self.create(), 'submit')
        original = Flow.objects.get(pk=flow['id'])
        notes = [{'productId': self.products[0].pk, 'remark': '不可单独落库'}]
        self.action({**flow, 'revision': flow['revision'] - 1}, 'approve', 'FIRST', 409, a0Remarks=notes)
        self.products[1].payload['priceInfo']['bomPrice'] = 1600; self.products[1].save()
        self.action(flow, 'approve', 'FIRST', 409, a0Remarks=notes)
        self.assertEqual(Flow.objects.get(pk=flow['id']).products, original.products)
        self.assertFalse(History.objects.filter(action='更新A0备注').exists())
        self.products[1].payload['priceInfo']['bomPrice'] = 1000; self.products[1].save()
        with patch.object(views, 'record_archive_history', side_effect=RuntimeError('audit down')):
            with self.assertRaises(RuntimeError):
                self.action(flow, 'reject', 'FIRST', comment='退回也不能部分保存', a0Remarks=notes)
        saved = Flow.objects.get(pk=flow['id'])
        self.assertEqual(saved.products, original.products)
        self.assertEqual(saved.events, original.events)
        self.assertEqual(saved.revision, original.revision)
        self.assertEqual(saved.status, 'first')
        self.assertIsNone(Approval.objects.get(flow_id=flow['id'], stage='first').approved_at)

    def test_a0_draft_validation_and_note_only_submission(self):
        items = self.items()
        for item in items:
            item['priceInfo'] = {}
            item['a0Remark'] = '只有A0备注'
        flow = self.decoded(api.flows(self.request('post', {'products': items}, 'FIRST')), 201)['flow']
        for invalid in [None, True, 123, {}, [], '长' * 2001, '无效\x00内容']:
            with self.subTest(remark=invalid):
                changed = deepcopy(items); changed[0]['a0Remark'] = '不能部分保存'; changed[1]['a0Remark'] = invalid
                self.decoded(api.detail(self.request('patch', {'revision': flow['revision'], 'products': changed}, 'FIRST'), flow['id']), 400)
                self.assertEqual(Flow.objects.get(pk=flow['id']).products[0]['a0Remark'], '只有A0备注')
        self.assertFalse(Approval.objects.exists())
        flow = self.action(flow, 'submit', 'FIRST')
        self.assertEqual(flow['status'], 'second')
        self.assertTrue(flow['approvals'][0]['approvedAt'])
        self.assertFalse(flow['approvals'][0]['skipped'])
        self.assertEqual([item['changedKeys'] for item in flow['products']], [[], []])
        self.assertEqual([item['a0Remark'] for item in flow['products']], ['只有A0备注', '只有A0备注'])
        self.assertFalse(Release.objects.exists())
        self.assertFalse(Publication.objects.exists())

    def cooperative_price_fixture(self):
        categories = Categories.objects.get(key='default')
        categories.items = [{'id': 'D', 'name': '合作设备', 'children': []}]
        categories.save()
        self.group.scopes['managedDomains'] = [{'id': 'D', 'name': '合作设备'}]
        self.group.field_permissions.update({'priceInfo.a0Auto': 'readonly', 'priceInfo.a1Auto': 'readonly'})
        self.group.save()
        for product in self.products:
            product.product_domain = '合作设备'
            product.payload['priceInfo'].update(bomPrice='18250.00', a0Factor=1, a1Factor=0.93)
            product.save()

    def test_cooperative_flow_calculation_matches_final_publication_and_filters_hidden_sources(self):
        self.cooperative_price_fixture()
        items = self.items(1234.56)
        for item in items:
            item['priceInfo']['a0Factor'] = 1
        flow = self.decoded(api.flows(self.request('post', {'products': items})), 201)['flow']
        self.assertEqual(flow['products'][0]['before']['a0Auto'], 18250)
        self.assertEqual(flow['products'][0]['after']['a0Auto'], 1234.56)
        self.assertEqual(flow['products'][0]['after']['a1Auto'], 1400)
        self.assertEqual(flow['products'][0]['before']['a0Factor'], 1)
        self.assertEqual(views.product_to_dict(self.products[0])['priceInfo']['a0Auto'], 18250)
        stored = deepcopy(Flow.objects.get(pk=flow['id']).products)
        self.group.field_permissions.update({'priceInfo.bomPrice': 'hidden', 'priceInfo.a0Factor': 'hidden'})
        self.group.save()
        hidden = self.decoded(api.detail(self.request(), flow['id']))['flow']['products'][0]
        for side, expected in [('before', 18250), ('after', 1234.56), ('current', 18250)]:
            self.assertNotIn('bomPrice', hidden[side])
            self.assertNotIn('a0Factor', hidden[side])
            self.assertEqual(hidden[side]['a0Auto'], expected)
        self.group.field_permissions['priceInfo.a0Auto'] = 'hidden'; self.group.save()
        hidden = self.decoded(api.detail(self.request(), flow['id']))['flow']['products'][0]
        self.assertNotIn('a0Auto', hidden['after'])
        self.assertNotIn('a0Base', hidden['after'])
        self.assertEqual(hidden['after']['a1Auto'], 1400)
        self.assertEqual(Flow.objects.get(pk=flow['id']).products, stored)
        self.group.field_permissions.update({'priceInfo.bomPrice': 'edit', 'priceInfo.a0Factor': 'edit', 'priceInfo.a0Auto': 'readonly'})
        self.group.save()
        flow = self.action(flow, 'submit')
        flow = self.action(flow, 'approve', 'FIRST')
        self.assertEqual(flow['products'][0]['after']['a0Auto'], 1234.56)
        self.assertEqual(views.product_list_to_dict(Product.objects.get(pk=self.products[0].pk))['priceInfo']['a0Auto'], 18250)
        flow = self.action(flow, 'approve', 'SECOND')
        for product in Product.objects.all():
            for serialize in [views.product_to_dict, views.product_list_to_dict]:
                prices = serialize(product)['priceInfo']
                self.assertEqual(prices['a0Auto'], 1234.56)
                self.assertEqual(prices['a1Auto'], 1400)
            self.assertNotIn('a0Base', product.payload['priceInfo'])
            self.assertNotIn('a0Auto', product.payload['priceInfo'])
        for saved in Release.objects.get().products:
            self.assertNotIn('a0Base', saved['before'])
            self.assertNotIn('a0Base', saved['after'])
            self.assertEqual(saved['before']['bomPrice'], '18250.00')
            self.assertEqual(saved['after']['bomPrice'], '1234.56')
            self.assertEqual(saved['after']['a0Factor'], 1)
            self.assertNotIn('a0Auto', saved['after'])
        self.assertEqual(flow['products'][0]['after']['a0Auto'], 1234.56)

    def test_cooperative_flow_does_not_silently_replace_an_existing_coefficient(self):
        self.cooperative_price_fixture()
        for product in self.products:
            product.payload['priceInfo']['a0Factor'] = 0.6
            product.save()
        flow = self.create(amount=1234.56)
        for item in flow['products']:
            self.assertEqual(item['after']['a0Factor'], 0.6)
            self.assertNotIn('a0Factor', item['changedKeys'])
            self.assertEqual(item['after']['a0Auto'], 2100)

    def test_legacy_flow_and_release_snapshots_are_translated_without_rewriting_history(self):
        from .price_releases import price_release_detail
        self.cooperative_price_fixture()
        flow = self.create(amount=18250)
        saved = Flow.objects.get(pk=flow['id'])
        for item in saved.products:
            for side in ('before', 'after'):
                item[side].update(bomPrice='', a0Base='18250.00', a0Factor=0.6)
        saved.save()
        original = deepcopy(saved.products)
        release = Release.objects.create(product_domain='合作设备', published_by='SECOND', products=original)
        detail = self.decoded(api.detail(self.request(), flow['id']))['flow']['products'][0]
        history = self.decoded(price_release_detail(self.request(), release.pk))['release']['products'][0]
        for item in (detail, history):
            for side in ('before', 'after'):
                self.assertNotIn('a0Base', item[side])
                self.assertEqual(item[side]['bomPrice'], '18250.00')
                self.assertEqual(item[side]['a0Factor'], 1)
                self.assertEqual(item[side]['a0Auto'], 18250)
                self.assertEqual(item[side]['a1Auto'], 20000)
        self.group.field_permissions.update({'priceInfo.bomPrice': 'hidden', 'priceInfo.a0Factor': 'hidden',
                                             'priceInfo.a0Auto': 'hidden'})
        self.group.save()
        for response in (api.detail(self.request(), flow['id']), price_release_detail(self.request(), release.pk)):
            result = self.decoded(response)
            item = result.get('flow', result.get('release'))['products'][0]
            for side in ('before', 'after'):
                self.assertNotIn('a0Base', item[side])
                self.assertNotIn('bomPrice', item[side])
                self.assertNotIn('a0Factor', item[side])
                self.assertNotIn('a0Auto', item[side])
                self.assertEqual(item[side]['a1Auto'], 20000)
        saved.refresh_from_db(); release.refresh_from_db()
        self.assertEqual(saved.products, original)
        self.assertEqual(release.products, original)

    def test_publishing_legacy_snapshot_cleans_new_release_and_live_payload_only(self):
        self.cooperative_price_fixture()
        flow = self.create(amount=1234.56)
        saved = Flow.objects.get(pk=flow['id'])
        for item in saved.products:
            item['before'].update(bomPrice='', a0Base='18250.00', a0Factor=0.6)
            item['after']['a0Base'] = '18250.00'
        saved.save()
        original = deepcopy(saved.products)
        for product in self.products:
            product.payload['priceInfo']['a0Base'] = '18250.00'
            product.save()
        flow = self.action(self.action(self.action(flow, 'submit'), 'approve', 'FIRST'), 'approve', 'SECOND')
        self.assertEqual(flow['status'], 'published')
        for product in Product.objects.all():
            self.assertNotIn('a0Base', product.payload['priceInfo'])
            self.assertEqual(views.product_to_dict(product)['priceInfo']['a0Auto'], 1234.56)
        for item in Release.objects.get().products:
            self.assertNotIn('a0Base', item['before'])
            self.assertNotIn('a0Base', item['after'])
            self.assertEqual(item['before']['bomPrice'], '18250.00')
            self.assertEqual(item['before']['a0Factor'], 1)
        saved.refresh_from_db()
        self.assertEqual(saved.products, original)

    def test_retired_source_key_cannot_be_submitted_in_a_flow(self):
        items = self.items()
        items[0]['priceInfo']['a0Base'] = 100
        self.decoded(api.flows(self.request('post', {'products': items})), 400)
        self.assertFalse(Flow.objects.exists())
