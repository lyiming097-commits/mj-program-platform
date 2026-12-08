"""Independent products, duplicate proposals and publication ordering."""
from copy import deepcopy
import importlib
from types import SimpleNamespace
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from . import price_change_flows as flows, price_change_products as api, views
from .models import (ProductArchivePriceChangeProduct as Proposal,
                     ProductArchivePriceChangePublication as Publication,
                     ProductArchivePriceChangeFlow as Flow,
                     ProductArchivePriceChangeApproval as Approval,
                     ProductArchivePriceRelease as Release,
                     ProductArchiveProduct as Product)
from . import test_price_change_flows as legacy_tests
from .price_workflow_scopes import person_scopes


class PriceChangeProductTests(TestCase):
    setUp = legacy_tests.PriceChangeFlowTests.setUp
    request = legacy_tests.PriceChangeFlowTests.request
    decoded = legacy_tests.PriceChangeFlowTests.decoded
    items = legacy_tests.PriceChangeFlowTests.items
    create = legacy_tests.PriceChangeFlowTests.create
    action = legacy_tests.PriceChangeFlowTests.action

    def queue(self, stage, user='OWNER', **params):
        return self.decoded(api.products(self.request(data={'stage': stage, **params}, user=user)))

    def detail(self, pk, user='OWNER', status=200):
        return self.decoded(api.detail(self.request(user=user), pk), status).get('item')

    def act(self, row, action, user='OWNER', status=200, **extra):
        result = self.decoded(api.action(self.request('post', {'revision': row['revision'], 'action': action,
                             **({'settingsRevision': self.config.revision} if action == 'submit' else {}), **extra}, user), row['id']), status)
        return result.get('item', result)

    def patch(self, row, **values):
        item = row['products'][0]
        return {'productId': item['productId'], 'productRevision': item['productRevision'], 'priceInfo': values,
                'remark': item.get('remark', ''), 'a0Remark': item.get('a0Remark', '')}

    def single(self, product, amount=1200, user='OWNER', entry_stage='initiation'):
        product.refresh_from_db()
        flow = self.decoded(flows.flows(self.request('post', {'entryStage': entry_stage, 'products': [{
            'productId': product.pk, 'productRevision': views.item_revision(product), 'priceInfo': {'bomPrice': amount}}]}, user)), 201)['flow']
        return flow

    def submitted_single(self, product, amount=1200, user='OWNER', entry_stage='initiation'):
        flow = self.action(self.single(product, amount, user, entry_stage), 'submit', user)
        pk = Proposal.objects.get(flow_id=flow['id']).pk
        return self.detail(pk, user)

    def test_a_batch_becomes_two_independent_product_rows(self):
        flow = self.action(self.create(), 'submit')
        rows = self.queue('first', 'FIRST')['items']
        self.assertEqual(len(rows), 2)
        chosen = next(r for r in rows if r['products'][0]['productId'] == self.products[0].pk)
        moved = self.act(chosen, 'approve', 'FIRST', product=self.patch(chosen, bomPrice=1400))
        self.assertEqual(moved['status'], 'second')
        self.assertEqual(len(self.queue('first', 'FIRST')['items']), 1)
        second = self.queue('second', 'SECOND')['items'][0]
        result = self.act(second, 'approve', 'SECOND')
        self.assertEqual(result['status'], 'published')
        self.products[0].refresh_from_db(); self.products[1].refresh_from_db()
        self.assertEqual(self.products[0].payload['priceInfo']['bomPrice'], '1400.00')
        self.assertEqual(self.products[1].payload['priceInfo']['bomPrice'], 1000)
        self.assertEqual(Proposal.objects.get(flow_id=flow['id'], product_id=self.products[1].pk).status, 'first')
        fresh_flow = self.decoded(flows.detail(self.request(user='FIRST'), flow['id']))['flow']
        self.assertFalse(fresh_flow['canApprove'])
        self.action(fresh_flow, 'approve', 'FIRST', status=409)

    def test_newer_proposal_is_consolidated_and_does_not_resurface_when_it_moves(self):
        old = self.action(self.create(), 'submit')
        newest = self.submitted_single(self.products[0], 1500)
        rows = self.queue('first', 'FIRST')['items']
        self.assertEqual({r['products'][0]['productId'] for r in rows}, {p.pk for p in self.products})
        self.assertEqual(next(r for r in rows if r['products'][0]['productId'] == self.products[0].pk)['id'], newest['id'])
        old_line = Proposal.objects.get(flow_id=old['id'], product_id=self.products[0].pk)
        self.assertEqual(old_line.merged_into_id, newest['id'])
        old_detail = self.detail(old_line.pk, 'FIRST')
        self.assertFalse(old_detail['canApprove'])
        self.act(old_detail, 'approve', 'FIRST', status=409)
        newest = self.act(newest, 'approve', 'FIRST')
        self.assertEqual([r['products'][0]['productId'] for r in self.queue('first', 'FIRST')['items']], [self.products[1].pk])
        newest = self.act(newest, 'approve', 'SECOND')
        old_line.refresh_from_db()
        self.assertEqual((old_line.status, old_line.superseded_by_id), ('superseded', newest['id']))
        self.assertEqual(Proposal.objects.get(flow_id=old['id'], product_id=self.products[1].pk).status, 'first')
        self.assertIn('superseded', {s['status'] for s in newest['sources']})

    def test_reject_and_withdraw_never_resurrect_merged_versions(self):
        old = self.submitted_single(self.products[0])
        newest = self.submitted_single(self.products[0], 1500)
        newest = self.act(newest, 'reject', 'FIRST', comment='核对成本')
        self.assertEqual(self.queue('first', 'FIRST')['items'], [])
        self.assertFalse(self.detail(old['id'], 'FIRST')['canApprove'])
        newest = self.act(newest, 'submit')
        newest = self.act(newest, 'withdraw')
        self.assertEqual(self.queue('first', 'FIRST')['items'], [])
        self.assertFalse(self.detail(old['id'], 'FIRST')['canApprove'])

    def test_approver_can_save_price_patches_without_passing_and_notes_are_stage_owned(self):
        row = self.submitted_single(self.products[0])
        payload = self.patch(row, bomPrice=1600); payload['a0Remark'] = 'A0核定依据'
        row = self.act(row, 'save', 'FIRST', product=payload)
        self.assertEqual(row['status'], 'first')
        self.assertEqual(row['products'][0]['after']['bomPrice'], '1600.00')
        self.products[0].refresh_from_db(); self.assertEqual(self.products[0].payload['priceInfo']['bomPrice'], 1000)
        row = self.act(row, 'approve', 'FIRST', product=self.patch(row, costDescription='最终成本'))
        self.assertEqual(row['products'][0]['after']['bomPrice'], '1600.00')
        payload = self.patch(row); payload['a0Remark'] = '篡改前序'
        self.act(row, 'save', 'SECOND', status=403, product=payload)
        row = self.act(row, 'approve', 'SECOND')
        self.assertEqual(row['products'][0]['a0Remark'], 'A0核定依据')
        self.assertEqual(row['products'][0]['after']['costDescription'], '最终成本')

    def test_unchanged_publication_still_retires_earlier_versions(self):
        old = self.submitted_single(self.products[0])
        newer = self.submitted_single(self.products[0], 1600)
        newer = self.act(newer, 'approve', 'FIRST')
        newer = self.act(newer, 'approve', 'SECOND', product=self.patch(newer, bomPrice=1000))
        self.assertEqual(newer['products'][0]['changedKeys'], [])
        self.assertEqual(Publication.objects.filter(product_id=self.products[0].pk).count(), 1)
        self.assertFalse(Release.objects.exists())
        obsolete = self.detail(old['id'])
        self.assertEqual(obsolete['status'], 'superseded')
        self.assertFalse(obsolete['products'][0]['sourceChanged'], 'superseded proposals are immutable historical comparisons')
        self.act(self.detail(old['id'], 'FIRST'), 'approve', 'FIRST', status=409)

    def test_selected_row_can_submit_unchanged_or_with_only_a_remark(self):
        for product, remark in zip(self.products, ('', '仅补充申请备注')):
            with self.subTest(remark=remark):
                before = deepcopy(product.payload)
                flow = self.single(product, 1000)
                row = self.detail(Proposal.objects.get(flow_id=flow['id']).pk)
                entry = self.patch(row)
                entry['remark'] = remark
                row = self.act(row, 'submit', product=entry)
                self.assertEqual(row['status'], 'first')
                self.assertEqual(row['products'][0]['changedKeys'], [])
                self.assertEqual(row['products'][0]['remark'], remark)
                row = self.act(row, 'approve', 'FIRST')
                self.assertEqual(row['status'], 'second')
                self.assertFalse(Publication.objects.filter(product_id=product.pk).exists())
                row = self.act(row, 'approve', 'SECOND')
                self.assertEqual(row['status'], 'published')
                self.assertEqual(row['products'][0]['remark'], remark)
                product.refresh_from_db()
                self.assertEqual(product.payload, before)
                self.assertFalse(Release.objects.exists())
                self.assertEqual(Publication.objects.filter(product_id=product.pk).count(), 1)

    def test_source_epoch_catches_aba_and_newer_unpublished_version_cannot_bypass(self):
        # An application started after an older one reached price publication.
        early = self.submitted_single(self.products[0], 1300)
        early = self.act(early, 'approve', 'FIRST')
        later = self.submitted_single(self.products[0], 1700)
        early = self.act(early, 'approve', 'SECOND')
        self.assertEqual(self.detail(later['id'])['status'], 'first', 'newer application remains for explicit review')
        self.products[0].refresh_from_db()
        self.products[0].payload['priceInfo']['bomPrice'] = 1000; self.products[0].save()
        self.assertTrue(self.detail(later['id'])['products'][0]['sourceChanged'])
        self.act(self.detail(later['id'], 'FIRST'), 'approve', 'FIRST', status=409)
        later = self.act(self.detail(later['id'], 'FIRST'), 'reject', 'FIRST', comment='重新核对正式版本')
        patch = self.patch(later); patch['confirmSourceChange'] = True
        later = self.act(later, 'save', product=patch)
        self.assertFalse(later['products'][0]['sourceChanged'])
        later = self.act(later, 'submit')
        later = self.act(later, 'approve', 'FIRST')
        self.assertEqual(later['status'], 'second')

    def test_old_created_draft_submitted_later_is_the_latest_application(self):
        draft = self.single(self.products[0], 1600)
        second = self.submitted_single(self.products[0], 1200)
        first = self.action(draft, 'submit')
        chosen = self.queue('first', 'FIRST')['items'][0]
        self.assertEqual(chosen['flowId'], first['id'])
        self.assertEqual(Proposal.objects.get(pk=second['id']).merged_into_id, chosen['id'])

    def test_acl_is_applied_after_latest_selection_and_does_not_fall_back_to_old_actor(self):
        old = self.submitted_single(self.products[0])
        self.config.scopes['first'] = person_scopes([{'id': 'OTHER'}]); self.config.save()
        newest = self.submitted_single(self.products[0], 1500)
        self.assertEqual(self.queue('first', 'FIRST')['items'], [])
        self.decoded(api.detail(self.request(user='FIRST'), newest['id']), 404)
        self.act(self.detail(old['id'], 'FIRST'), 'approve', 'FIRST', status=409)
        self.assertEqual(len(self.queue('first', 'OTHER')['items']), 1)
        visible_old = self.detail(old['id'], 'FIRST')
        self.assertEqual(len(visible_old['sources']), 1)
        self.assertIsNone(visible_old['sources'][0]['mergedIntoId'])

    def test_revision_permissions_membership_and_malformed_payloads_are_enforced(self):
        row = self.submitted_single(self.products[0])
        self.act({**row, 'revision': row['revision']-1}, 'save', 'FIRST', status=409, product=self.patch(row, bomPrice=1900))
        self.act(row, 'save', 'OWNER', status=403, product=self.patch(row, bomPrice=1900))
        self.act(row, 'approve', 'SECOND', status=403)
        self.act(row, {}, 'FIRST', status=400)
        payload = self.patch(row, a0Auto=999)
        self.act(row, 'save', 'FIRST', status=400, product=payload)
        payload = self.patch(row, bomPrice=1900); payload['productId'] = self.products[1].pk
        self.act(row, 'save', 'FIRST', status=400, product=payload)
        self.group.field_permissions['priceInfo.bomPrice'] = 'readonly'; self.group.save()
        self.act(row, 'save', 'FIRST', status=403, product=self.patch(row, bomPrice=1900))

    def test_reject_saves_only_a0_note_even_if_formal_source_changed(self):
        row = self.submitted_single(self.products[0])
        self.products[0].payload['priceInfo']['bomPrice'] = 1800; self.products[0].save()
        row = self.detail(row['id'], 'FIRST')
        payload = self.patch(row); payload['a0Remark'] = '正式成本需核对'
        row = self.act(row, 'reject', 'FIRST', product=payload, comment='退回')
        self.assertEqual(row['products'][0]['a0Remark'], '正式成本需核对')
        self.assertEqual(row['products'][0]['after']['bomPrice'], '1200.00')
        self.assertTrue(any(e.get('a0Remarks') for e in row['events']))

    def test_publish_failure_rolls_back_price_stage_ledger_and_sibling_retirement(self):
        old = self.submitted_single(self.products[0])
        row = self.submitted_single(self.products[0], 1700)
        row = self.act(row, 'approve', 'FIRST')
        saved = deepcopy(Proposal.objects.get(pk=row['id']).__dict__)
        with patch.object(views, 'record_archive_mutation', side_effect=RuntimeError('audit down')):
            with self.assertRaises(RuntimeError):
                self.act(row, 'approve', 'SECOND')
        after = Proposal.objects.get(pk=row['id'])
        self.assertEqual((after.status, after.revision, after.events), (saved['status'], saved['revision'], saved['events']))
        self.assertEqual(Proposal.objects.get(pk=old['id']).status, 'first')
        self.assertFalse(Publication.objects.exists())
        self.products[0].refresh_from_db(); self.assertEqual(self.products[0].payload['priceInfo']['bomPrice'], 1000)

    def test_line_rejection_then_resubmission_never_enables_legacy_batch_mutation(self):
        flow = self.action(self.create(), 'submit')
        rows = self.queue('first', 'FIRST')['items']
        rejected = self.act(rows[0], 'reject', 'FIRST', comment='补充')
        rejected = self.act(rejected, 'submit')
        fresh = self.decoded(flows.detail(self.request(), flow['id']))['flow']
        self.assertFalse(fresh['canApprove'])
        self.action(fresh, 'approve', 'FIRST', status=409)
        self.assertEqual(Proposal.objects.get(pk=rejected['id']).round, 2)

    def test_history_filters_still_have_one_row_per_product_and_all_sources(self):
        for amount in (1200, 1400):
            row = self.submitted_single(self.products[0], amount)
            row = self.act(row, 'approve', 'FIRST')
            self.act(row, 'approve', 'SECOND')
        rows = self.queue('second', 'SECOND', status='published')['items']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['versionCount'], 2)
        self.assertEqual(len(rows[0]['sources']), 2)

    def test_stage_entry_draft_legacy_empty_role_is_inferred_and_single_line_can_submit(self):
        flow = self.create(user='FIRST')
        row = self.queue('first', 'FIRST')['items'][0]
        self.assertTrue(row['canEdit'])
        self.assertEqual(row['entryStage'], 'first')
        row = self.act(row, 'save', 'FIRST', product=self.patch(row, bomPrice=1700))
        row = self.act(row, 'submit', 'FIRST')
        self.assertEqual(row['status'], 'second')
        self.assertEqual(row['entryStage'], 'first')
        self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1700.00')
        first = next(approval for approval in row['approvals'] if approval['stage'] == 'first')
        self.assertEqual(first['approvedAt'], row['submittedAt'])
        self.assertFalse(first['skipped'])

    def test_line_submission_uses_selected_identity_even_when_all_roles_are_shared(self):
        self.config.scopes = {stage: person_scopes([{'id': 'OWNER'}]) for stage in flows.CONFIG_STAGES}
        self.config.save()
        for entry_stage in flows.CONFIG_STAGES:
            with self.subTest(entry_stage=entry_stage):
                flow = self.single(self.products[0], 1400, entry_stage=entry_stage)
                row = self.detail(Proposal.objects.get(flow_id=flow['id']).pk)
                entry = self.patch(row, bomPrice=1500, a0Factor=0.5)
                if entry_stage == 'first':
                    entry['a0Remark'] = '提交时确认的审核依据'
                row = self.act(row, 'submit', comment='确认本次阶段价格', product=entry)
                self.assertEqual(row['status'], 'first' if entry_stage == 'initiation' else 'second')
                self.assertEqual(row['entryStage'], entry_stage)
                self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1500.00')
                self.assertEqual(row['products'][0]['stageInput']['a0Factor'], '0.50')
                first = next(approval for approval in row['approvals'] if approval['stage'] == 'first')
                second = next(approval for approval in row['approvals'] if approval['stage'] == 'second')
                self.assertEqual(first['skipped'], entry_stage == 'second')
                self.assertEqual(first['approvedAt'], row['submittedAt'] if entry_stage == 'first' else '')
                self.assertEqual(first['comment'], '确认本次阶段价格' if entry_stage == 'first' else '')
                self.assertFalse(second['approvedAt'])
                self.assertEqual(row['events'][-1]['entryStage'], entry_stage)
                if entry_stage == 'first':
                    self.assertIn('完成价格审核，进入价格发布', row['events'][-1]['action'])
                    self.assertEqual(row['products'][0]['a0Remark'], '提交时确认的审核依据')
                self.assertFalse(Release.objects.exists())
                self.assertFalse(Publication.objects.exists())
                self.assertEqual(Product.objects.get(pk=self.products[0].pk).payload['priceInfo']['bomPrice'], 1000)

    def test_review_identity_line_rejections_and_withdrawals_reconfirm_on_resubmission(self):
        flow = self.single(self.products[0], user='FIRST', entry_stage='first')
        row = self.detail(Proposal.objects.get(flow_id=flow['id']).pk, 'FIRST')
        row = self.act(row, 'submit', 'FIRST')
        first_round = deepcopy(row['approvals'])
        row = self.act(row, 'reject', 'SECOND', comment='请补充核对')
        self.assertEqual((row['status'], row['stage']), ('rejected', 'first'))
        self.assertEqual(row['approvals'], first_round)
        row = self.act(row, 'submit', 'FIRST', product=self.patch(row, bomPrice=1600))
        self.assertEqual((row['status'], row['round']), ('second', 2))
        self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1600.00')
        self.assertEqual(row['approvals'][0]['approvedAt'], row['submittedAt'])
        self.assertNotEqual(row['approvals'][0]['approvedAt'], first_round[0]['approvedAt'])
        row = self.act(row, 'withdraw', 'FIRST')
        self.assertEqual((row['status'], row['stage']), ('withdrawn', 'first'))
        row = self.act(row, 'submit', 'FIRST')
        self.assertEqual((row['status'], row['round']), ('second', 3))
        self.assertFalse(row['approvals'][0]['skipped'])
        self.assertFalse(Publication.objects.exists())

    def test_existing_review_identity_pending_first_is_preserved_until_explicit_transition(self):
        for transition in ('approve', 'reject', 'withdraw'):
            with self.subTest(transition=transition):
                flow = self.single(self.products[0], user='FIRST', entry_stage='first')
                saved = Flow.objects.get(pk=flow['id'])
                saved.status, saved.round, saved.submitted_at = 'first', 1, timezone.now()
                saved.approvers = {'first': [{'id': 'FIRST', 'name': 'FIRST'}], 'second': [{'id': 'SECOND', 'name': 'SECOND'}]}
                saved.events = [{'action': '以价格审核身份发起，提交价格审核', 'entryStage': 'first', 'round': 1}]
                saved.save()
                for stage, user in [('first', 'FIRST'), ('second', 'SECOND')]:
                    Approval.objects.create(flow=saved, round=1, stage=stage, user_id=user)
                api.sync_legacy(saved)
                proposal = Proposal.objects.get(flow=saved)
                original = deepcopy(proposal.__dict__)
                row = self.detail(proposal.pk, 'FIRST')
                self.assertEqual(row['status'], 'first')
                self.assertTrue(row['canApprove'])
                self.assertFalse(row['approvals'][0]['approvedAt'])
                proposal.refresh_from_db()
                for key in ('status', 'revision', 'snapshot', 'events', 'approvals'):
                    self.assertEqual(getattr(proposal, key), original[key])
                row = self.act(row, 'save', 'FIRST', product=self.patch(row, bomPrice=1550))
                self.assertEqual(row['status'], 'first')
                self.assertFalse(row['approvals'][0]['approvedAt'])
                row = self.act(row, transition, 'FIRST', comment='核对后处理')
                if transition != 'approve':
                    self.assertFalse(row['approvals'][0]['approvedAt'])
                    row = self.act(row, 'submit', 'FIRST')
                    self.assertEqual(row['round'], 2)
                self.assertEqual(row['status'], 'second')
                self.assertTrue(row['approvals'][0]['approvedAt'])
                self.assertFalse(row['approvals'][0]['skipped'])
                self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1550.00')
                self.assertFalse(Publication.objects.exists())

    def test_review_identity_line_submit_preserves_permission_revision_and_audit_guards(self):
        flow = self.single(self.products[0], user='FIRST', entry_stage='first')
        row = self.detail(Proposal.objects.get(flow_id=flow['id']).pk, 'FIRST')
        self.act(row, 'submit', 'FIRST', status=409, settingsRevision=self.config.revision-1)
        self.act({**row, 'revision': row['revision']-1}, 'submit', 'FIRST', status=409)
        original = deepcopy(Proposal.objects.get(pk=row['id']).__dict__)
        with patch.object(views, 'record_archive_history', side_effect=RuntimeError('audit down')):
            with self.assertRaises(RuntimeError):
                self.act(row, 'submit', 'FIRST')
        saved = Proposal.objects.get(pk=row['id'])
        for key in ('status', 'stage', 'round', 'revision', 'snapshot', 'events', 'approvals', 'submitted_at'):
            self.assertEqual(getattr(saved, key), original[key])
        self.config.scopes['first'] = person_scopes([{'id': 'OTHER'}])
        self.config.scopes['second'] = person_scopes([{'id': 'FIRST'}])
        self.config.save()
        self.act(row, 'submit', 'FIRST', status=403)
        self.assertFalse(Publication.objects.exists())

    def test_backfill_preserves_batches_and_infers_roles_rounds_and_publication_epochs(self):
        now = timezone.now()
        before, published_at, after = now - timedelta(hours=3), now - timedelta(hours=2), now - timedelta(hours=1)
        snapshot = lambda product, amount: {**flows._snapshot(product, {'bomPrice': amount}), 'sourceRevision': flows.source_revision(product), 'remark': 'BOM依据', 'a0Remark': 'A0依据'}

        def legacy(status, products, *, who='OWNER', entry='', created=before, updated=before, submitted=None, published=None, round=1):
            row = Flow.objects.create(title='', initiator_id=who, status=status, entry_stage=entry, round=round,
                                      products=products, approvers={'first': [{'id': 'FIRST', 'name': 'FIRST'}], 'second': [{'id': 'SECOND', 'name': 'SECOND'}]},
                                      submitted_at=submitted, published_at=published)
            Flow.objects.filter(pk=row.pk).update(created_at=created, updated_at=updated)
            return row

        pending = legacy('first', [snapshot(p, 1300) for p in self.products], submitted=before)
        publication = legacy('published', [snapshot(self.products[0], 1000)], created=published_at, updated=published_at,
                             submitted=published_at, published=published_at)
        rebased_draft = legacy('draft', [snapshot(self.products[0], 1700)], updated=after, round=0)
        rejected = legacy('rejected', [snapshot(self.products[0], 1500)], updated=after, submitted=before)
        rejected.events = [{'action': '发起价格变更', 'at': before.isoformat()}, {'action': '退回发起人', 'at': after.isoformat()}]
        rejected.save(update_fields=['events'])
        first_draft = legacy('draft', [snapshot(self.products[1], 1500)], who='FIRST', created=after, updated=after, round=0)
        withdrawn = legacy('withdrawn', [snapshot(self.products[1], 1600)], who='SECOND', created=after, updated=after, round=2)
        Approval.objects.create(flow=withdrawn, round=1, stage='first', user_id='FIRST', approved_at=before)
        Approval.objects.create(flow=withdrawn, round=2, stage='first', user_id='FIRST', skipped=True)
        Approval.objects.create(flow=withdrawn, round=2, stage='second', user_id='SECOND')
        original_batches = {f.pk: deepcopy(f.products) for f in Flow.objects.all()}
        original_prices = {p.pk: deepcopy(p.payload) for p in Product.objects.all()}
        migration = importlib.import_module('product_archive.migrations.0093_price_change_product_queue')
        historical_apps = MigrationExecutor(connection).loader.project_state([('product_archive', '0093_price_change_product_queue')]).apps
        migration.backfill(historical_apps, SimpleNamespace(connection=connection))
        old_a = Proposal.objects.get(flow=pending, product_id=self.products[0].pk)
        old_b = Proposal.objects.get(flow=pending, product_id=self.products[1].pk)
        self.assertEqual(old_a.status, 'superseded')
        self.assertEqual(old_b.status, 'first')
        self.assertIsNone(old_b.merged_into_id, 'a newer unsubmitted A0 draft must not merge a pending application')
        self.assertEqual(Proposal.objects.get(flow=first_draft).stage, 'first')
        last = Publication.objects.get(proposal__flow=publication)
        rebase = Proposal.objects.get(flow=rebased_draft)
        self.assertEqual((rebase.status, rebase.base_publication), ('draft', last.pk))
        self.assertEqual(Proposal.objects.get(flow=rejected).status, 'superseded', 'reject time is not an explicit source rebase')
        second = Proposal.objects.get(flow=withdrawn)
        self.assertEqual((second.stage, second.round), ('second', 2))
        self.assertEqual(len(second.approvals), 2)
        self.assertTrue(second.approvals[0]['skipped'])
        self.assertEqual({f.pk: f.products for f in Flow.objects.all()}, original_batches)
        self.assertEqual({p.pk: p.payload for p in Product.objects.all()}, original_prices)

    def test_legacy_draft_patch_requires_explicit_confirmation_after_unchanged_publication(self):
        early = self.submitted_single(self.products[0], 1300)
        early = self.act(early, 'approve', 'FIRST')
        later = self.single(self.products[0], 1800)
        early = self.act(early, 'approve', 'SECOND', product=self.patch(early, bomPrice=1000))
        latest_draft = self.decoded(flows.detail(self.request(), later['id']))['flow']
        self.assertTrue(latest_draft['products'][0]['sourceChanged'])
        item = latest_draft['products'][0]
        entry = {'productId': item['productId'], 'productRevision': item['productRevision'], 'priceInfo': {'bomPrice': 1800}}
        data = {'revision': latest_draft['revision'], 'products': [entry]}
        self.decoded(flows.detail(self.request('patch', data), later['id']), 409)
        malformed = {**data, 'products': [{**entry, 'productId': []}]}
        self.decoded(flows.detail(self.request('patch', malformed), later['id']), 400)
        entry['confirmSourceChange'] = True
        saved = self.decoded(flows.detail(self.request('patch', data), later['id']))['flow']
        self.assertFalse(saved['products'][0]['sourceChanged'])

    def test_publication_input_includes_first_approval_and_survives_saved_second_edits(self):
        row = self.submitted_single(self.products[0])
        row = self.act(row, 'approve', 'FIRST', product=self.patch(row, bomPrice=1400, a0Factor=0.5))
        baseline = deepcopy(row['products'][0]['stageInput'])
        self.assertEqual(baseline['bomPrice'], '1400.00')
        self.assertEqual(baseline['a0Factor'], '0.50')
        row = self.act(row, 'save', 'SECOND', product=self.patch(row, bomPrice=1900, a0Factor=0.8))
        row = self.detail(row['id'], 'SECOND')
        self.assertEqual(row['products'][0]['stageInput'], baseline)
        self.assertEqual(row['products'][0]['after']['bomPrice'], '1900.00')
        reset = {key: baseline[key] for key in flows.PRICE_KEYS if key in baseline}
        row = self.act(row, 'approve', 'SECOND', product=self.patch(row, **reset))
        self.assertEqual(row['status'], 'published')
        self.products[0].refresh_from_db()
        self.assertEqual(self.products[0].payload['priceInfo']['bomPrice'], '1400.00')
        self.assertEqual(self.products[0].payload['priceInfo']['a0Factor'], '0.50')
        self.assertNotIn('_stageInput', Release.objects.get().products[0])
        self.assertNotIn('_stageInput', row['products'][0])

    def test_direct_second_entry_and_resubmission_receive_new_baselines(self):
        row = self.submitted_single(self.products[0], 1500, 'SECOND', 'second')
        self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1500.00')
        row = self.act(row, 'save', 'SECOND', product=self.patch(row, bomPrice=1800))
        row = self.act(row, 'withdraw', 'SECOND')
        row = self.act(row, 'save', 'SECOND', product=self.patch(row, bomPrice=1700))
        self.assertNotIn('stageInput', row['products'][0])
        row = self.act(row, 'submit', 'SECOND')
        self.assertEqual(row['round'], 2)
        self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1700.00')
        row = self.act(row, 'save', 'SECOND', product=self.patch(row, bomPrice=2000))
        self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1700.00')

    def test_legacy_batch_transition_captures_final_first_stage_edits(self):
        flow = self.action(self.create(), 'submit')
        entries = legacy_tests.PriceChangeFlowTests.approval_items(self, flow)
        entries[0]['priceInfo'] = {'bomPrice': 1450}
        flow = self.action(flow, 'approve', 'FIRST', products=entries)
        proposal = Proposal.objects.get(flow_id=flow['id'], product_id=self.products[0].pk)
        row = self.detail(proposal.pk, 'SECOND')
        self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1450.00')
        # Legacy batch updates must preserve the existing entry snapshot too.
        batch = Flow.objects.get(pk=flow['id'])
        entries = legacy_tests.PriceChangeFlowTests.approval_items(self, flow)
        entries[0]['priceInfo'] = {'bomPrice': 1750}
        flows.update_approval_products(self.request(user='SECOND'), batch, entries)
        batch.save()
        api.sync_legacy(batch)
        row = self.detail(proposal.pk, 'SECOND')
        self.assertEqual(row['products'][0]['after']['bomPrice'], '1750.00')
        self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1450.00')

    def test_historical_baseline_reverses_only_matching_product_stage_and_round(self):
        row = self.submitted_single(self.products[0])
        row = self.act(row, 'approve', 'FIRST', product=self.patch(row, bomPrice=1400))
        row = self.act(row, 'save', 'SECOND', product=self.patch(row, bomPrice=1600, a1Approved=3000))
        row = self.act(row, 'save', 'SECOND', product=self.patch(row, bomPrice=1800))
        proposal = Proposal.objects.get(pk=row['id'])
        proposal.snapshot.pop('_stageInput')
        wrong_round = {'action': '价格发布调整产品内容', 'round': proposal.round-1,
                       'productChanges': [{'productId': proposal.product_id, 'priceInfo': {'bomPrice': {'before': 1, 'after': 2}}}]}
        wrong_product = {'action': '价格发布调整产品内容', 'round': proposal.round,
                         'productChanges': [{'productId': self.products[1].pk, 'priceInfo': {'bomPrice': {'before': 3, 'after': 4}}}]}
        proposal.events = [wrong_round, wrong_product, *proposal.events]
        proposal.save()
        before = deepcopy(proposal.snapshot)
        row = self.detail(proposal.pk, 'SECOND')
        self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1400.00')
        self.assertEqual(row['products'][0]['stageInput']['a1Approved'], 2500)
        proposal.refresh_from_db()
        self.assertEqual(proposal.snapshot, before, 'historical baseline reads must not mutate database')
        row = self.act(row, 'save', 'SECOND', product=self.patch(row, bomPrice=2000))
        self.assertEqual(row['products'][0]['stageInput']['bomPrice'], '1400.00')
        proposal.refresh_from_db()
        self.assertEqual(proposal.snapshot['_stageInput']['prices']['bomPrice'], '1400.00')

    def test_stage_input_obeys_field_visibility_and_cannot_be_injected(self):
        row = self.submitted_single(self.products[0])
        row = self.act(row, 'approve', 'FIRST')
        entry = {**self.patch(row, bomPrice=1800), 'stageInput': {'bomPrice': 1}}
        self.act(row, 'save', 'SECOND', status=400, product=entry)
        entry = {**self.patch(row, bomPrice=1800), '_stageInput': {'prices': {'bomPrice': 1}}}
        self.act(row, 'save', 'SECOND', status=400, product=entry)
        self.group.field_permissions['priceInfo.bomPrice'] = 'hidden'
        self.group.save()
        row = self.detail(row['id'], 'SECOND')
        for name in ('before', 'after', 'stageInput'):
            self.assertNotIn('bomPrice', row['products'][0][name])
        self.assertNotIn('_stageInput', row['products'][0])
        flow = self.decoded(flows.detail(self.request(user='SECOND'), row['flowId']))['flow']
        self.assertNotIn('_stageInput', flow['products'][0])
        self.assertNotIn('stageInput', flow['products'][0])

    def test_ignore_finishes_only_current_proposal_without_publishing_or_reviving(self):
        old = self.submitted_single(self.products[0])
        old = self.act(old, 'approve', 'FIRST')
        row = self.submitted_single(self.products[0], 1700)
        row = self.act(row, 'approve', 'FIRST')
        self.assertEqual(Proposal.objects.get(pk=old['id']).merged_into_id, row['id'])
        before = deepcopy(Product.objects.get(pk=self.products[0].pk).payload)
        row = self.act(row, 'ignore', 'SECOND', comment='保留当前正式价格')
        self.assertEqual((row['status'], row['queueStatus']), ('ignored', 'ignored'))
        self.assertFalse(any(row[key] for key in ('isCurrent', 'canEdit', 'canSubmit', 'canWithdraw', 'canApprove', 'canReject', 'canIgnore')))
        self.assertEqual(Product.objects.get(pk=self.products[0].pk).payload, before)
        self.assertFalse(Release.objects.exists())
        self.assertFalse(Publication.objects.exists())
        self.assertEqual(Flow.objects.get(pk=row['flowId']).status, 'ignored')
        self.assertEqual(self.queue('second', 'SECOND')['items'], [])
        self.assertEqual(self.queue('second', 'SECOND', status='ignored')['items'][0]['id'], row['id'])
        self.assertEqual(Proposal.objects.get(pk=old['id']).merged_into_id, row['id'])
        self.assertFalse(self.detail(old['id'], 'SECOND')['canApprove'])
        self.act(row, 'submit', status=409)
        second = next(a for a in row['approvals'] if a['stage'] == 'second')
        self.assertEqual(second['decision'], 'ignored')
        self.assertFalse(second['approvedAt'])
        self.assertTrue(any(e['action'] == '忽略价格修改' for e in row['events']))
        result = self.decoded(flows.flows(self.request(data={'status': 'ignored'}, user='SECOND')))
        self.assertEqual(result['items'][0]['id'], row['flowId'])

    def test_ignore_allows_changed_source_epoch_and_readonly_prices(self):
        row = self.submitted_single(self.products[0])
        row = self.act(row, 'approve', 'FIRST')
        self.products[0].payload['priceInfo']['bomPrice'] = 1800
        self.products[0].save()
        Publication.objects.create(product_id=self.products[0].pk, published_at=timezone.now())
        epoch = api.publication_epoch(self.products[0].pk)
        self.group.field_permissions['priceInfo.bomPrice'] = 'readonly'
        self.group.save()
        row = self.detail(row['id'], 'SECOND')
        self.assertTrue(row['products'][0]['sourceChanged'])
        self.assertFalse(row['canApprove'])
        self.assertTrue(row['canIgnore'])
        row = self.act(row, 'ignore', 'SECOND')
        self.assertFalse(row['products'][0]['sourceChanged'])
        self.products[0].refresh_from_db()
        self.assertEqual(self.products[0].payload['priceInfo']['bomPrice'], 1800)
        self.assertEqual(api.publication_epoch(self.products[0].pk), epoch)
        self.assertFalse(Release.objects.exists())

    def test_ignore_rejects_wrong_actor_stage_revision_and_any_product_payload(self):
        row = self.submitted_single(self.products[0])
        self.act(row, 'ignore', 'FIRST', status=403)
        row = self.act(row, 'approve', 'FIRST')
        self.act(row, 'ignore', 'FIRST', status=403)
        self.act(row, 'ignore', 'OWNER', status=403)
        self.act({**row, 'revision': row['revision']-1}, 'ignore', 'SECOND', status=409)
        for extra in ({'product': self.patch(row, bomPrice='1.234')}, {'product': None}, {'products': []}):
            self.act(row, 'ignore', 'SECOND', status=400, **extra)
        newer = self.submitted_single(self.products[0], 1700)
        self.act(newer, 'approve', 'FIRST')
        self.act(self.detail(row['id'], 'SECOND'), 'ignore', 'SECOND', status=409)

    def test_ignore_keeps_other_batch_rows_pending_and_all_ignored_batch_terminal(self):
        flow = self.action(self.create(), 'submit')
        flow = self.action(flow, 'approve', 'FIRST')
        rows = self.queue('second', 'SECOND')['items']
        self.act(rows[0], 'ignore', 'SECOND')
        self.assertEqual(Flow.objects.get(pk=flow['id']).status, 'second')
        self.assertEqual([r['id'] for r in self.queue('second', 'SECOND')['items']], [rows[1]['id']])
        self.act(rows[1], 'ignore', 'SECOND')
        self.assertEqual(Flow.objects.get(pk=flow['id']).status, 'ignored')
        self.assertFalse(Publication.objects.exists())
        self.assertFalse(Release.objects.exists())

    def test_ignore_audit_failure_rolls_back_terminal_state(self):
        row = self.submitted_single(self.products[0])
        row = self.act(row, 'approve', 'FIRST')
        saved = deepcopy(Proposal.objects.get(pk=row['id']).__dict__)
        with patch.object(views, 'record_archive_history', side_effect=RuntimeError('audit down')):
            with self.assertRaises(RuntimeError):
                self.act(row, 'ignore', 'SECOND')
        after = Proposal.objects.get(pk=row['id'])
        for name in ('status', 'revision', 'events', 'snapshot', 'approvals'):
            self.assertEqual(getattr(after, name), saved[name])
        self.assertEqual(Flow.objects.get(pk=row['flowId']).status, 'second')
