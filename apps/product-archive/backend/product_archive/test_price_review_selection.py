import json
from unittest.mock import patch
from django.test import TestCase
from . import views, price_workflow as workflow
from .models import ProductArchivePriceModification as Draft, ProductArchivePriceSubmission as Submission, ProductArchivePriceNotification as Notice, ProductArchivePriceRelease as Release
from . import test_price_stage_catalog as catalog_tests
from .test_price_releases import PriceReleaseFixture


class PriceReviewSelectionTests(PriceReleaseFixture, TestCase):
    catalog = catalog_tests.PriceStageCatalogTests.catalog
    edit = catalog_tests.PriceStageCatalogTests.edit

    def test_saved_changes_and_notes_are_not_selected_until_explicit_include(self):
        self.save(self.first, a1Approved=2600)
        self.assertEqual(self.submission_payload()['items'], [])
        for stage in ('validation', 'approval'):
            self.assertEqual(self.edit(self.catalog(stage)[1], {}, remark='本阶段交接说明').status_code, 200)
            self.assertEqual(workflow.queue_items(self.request(), stage), [])
            self.include(self.second, stage)
            self.assertEqual(len(workflow.queue_items(self.request(), stage)), 1)
            row = Submission.objects.get(product=self.second, stage=stage)
            self.assertEqual(self.selection(self.second, stage, 'exclude').status_code, 200)
            row.refresh_from_db()
            self.assertEqual(row.remarks[stage]['text'], '本阶段交接说明')
            self.assertEqual(workflow.queue_items(self.request(), stage), [])
        self.assertFalse(Notice.objects.exists())

    def test_unchanged_products_flow_through_all_three_stages_without_empty_price_versions(self):
        original = self.first.payload.copy()
        self.include(self.first)
        self.assertEqual(len(self.submission_payload()['items']), 1)
        self.submit(advance=False)
        self.assertTrue(Submission.objects.get(stage='validation').review_ready)
        self.assertFalse(Draft.objects.get().review_ready)
        self.advance()
        self.assertTrue(Submission.objects.get(stage='approval').review_ready)
        self.assertEqual(self.publish().status_code, 200)
        self.first.refresh_from_db()
        self.assertEqual(self.first.payload, original)
        self.assertFalse(Release.objects.exists())
        self.assertFalse(Submission.objects.exists())

    def test_merge_received_and_self_added_exclude_edit_and_forward_only_summary(self):
        third = self.product('主动加入产品')
        self.save_and_include(self.first, a1Approved=2600)
        self.save_and_include(self.second, a1Approved=2700)
        self.submit(advance=False)
        self.assertEqual(self.selection(self.second, 'validation', 'exclude').status_code, 200)
        self.edit(self.catalog('validation', products=[third])[0], {'bomPrice': 1100}, remark='补充的新项目')
        self.assertEqual(len(workflow.queue_items(self.request(), 'validation')), 1)
        self.include(third, 'validation')
        self.edit(self.catalog('validation')[0], {'a1Approved': 2650}, remark='已核对')
        self.advance()
        self.assertEqual({i['productId'] for i in self.pending()}, {self.first.pk, third.pk})
        excluded = Submission.objects.get(product=self.second, stage='validation')
        self.assertFalse(excluded.review_ready)
        self.assertEqual(excluded.price_info, {'a1Approved': '2700.00'})
        self.assertEqual(self.publish().status_code, 200)
        self.first.refresh_from_db(); self.second.refresh_from_db(); third.refresh_from_db()
        self.assertEqual(self.first.payload['priceInfo']['a1Approved'], '2650.00')
        self.assertEqual(self.second.payload['priceInfo']['a1Approved'], 2500)
        self.assertEqual(third.payload['priceInfo']['bomPrice'], '1100.00')
        self.include(self.second, 'validation')
        self.assertEqual(len(workflow.queue_items(self.request(), 'validation')), 1)

    def test_revision_permissions_and_atomic_audit_protect_selection(self):
        self.assertEqual(self.selection(self.first, 'validation', user='EDITOR').status_code, 403)
        self.assertEqual(self.selection(self.first, user='OUTSIDER').status_code, 403)
        self.assertEqual(self.selection(self.first, revision='old').status_code, 409)
        self.assertEqual(self.selection(self.first, productRevision='old').status_code, 409)
        for stage in ('modification', 'validation', 'approval'):
            with patch.object(views, 'record_archive_mutation', side_effect=RuntimeError('audit failed')), self.assertRaises(RuntimeError):
                self.selection(self.first, stage)
        self.assertFalse(Draft.objects.exists()); self.assertFalse(Submission.objects.exists())
        self.save(self.first, a1Approved=2600)
        self.editor.field_permissions['priceInfo.a1Approved'] = 'readonly'; self.editor.save()
        self.assertEqual(self.selection(self.first, user='EDITOR').status_code, 403)
        self.include(self.first)
        revision = views.item_revision(Draft.objects.get())
        self.include(self.first)
        self.assertEqual(views.item_revision(Draft.objects.get()), revision)
        self.assertEqual(self.selection(self.first, action='exclude', revision='old').status_code, 409)

    def test_stale_prices_block_include_but_can_be_excluded_without_rebasing(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.first.payload['priceInfo']['bomPrice'] = 1100; self.first.save()
        self.assertEqual(self.selection(self.first).status_code, 409)
        old_base = Draft.objects.get().base_revision
        self.assertEqual(self.selection(self.first, action='exclude').status_code, 200)
        draft = Draft.objects.get()
        self.assertEqual(draft.base_revision, old_base)
        self.assertEqual(draft.price_info, {'a1Approved': '2600.00'})

    def test_reincluded_published_product_starts_empty_and_exclusion_invalidates_batch(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit(); self.assertEqual(self.publish().status_code, 200)
        self.include(self.first)
        self.assertEqual(Draft.objects.get().price_info, {})
        old = self.submission_payload()
        self.selection(self.first, action='exclude')
        from .price_submissions import price_submission_list
        self.assertEqual(price_submission_list(self.request('post', old)).status_code, 409)
        self.assertFalse(Submission.objects.exists())

    def test_selection_endpoint_requires_login(self):
        from django.test import Client
        response = Client().post(f'/api/product-archive/price-workflow/review/{self.first.pk}/', data=json.dumps({'stage': 'validation', 'revision': '', 'productRevision': views.item_revision(self.first)}), content_type='application/json')
        self.assertEqual(response.status_code, 401)

    def test_migration_preserves_received_rows_and_leaves_direct_work_unselected(self):
        import importlib
        from django.apps import apps
        from types import SimpleNamespace
        self.save(self.first, a1Approved=2600)
        incoming = Submission.objects.create(product=self.first, stage="validation", source="upstream", price_info={"a1Approved": "2600.00"}, remarks={"modification": {"text": "原交接备注"}})
        own = Submission.objects.create(product=self.second, stage="approval", source="direct", price_info={"bomPrice": "1100.00"}, remarks={"approval": {"text": "自己暂存"}})
        migration = importlib.import_module("product_archive.migrations.0084_price_review_selection")
        migration.preserve_received_submissions(apps, SimpleNamespace(connection=SimpleNamespace(alias="default")))
        incoming.refresh_from_db(); own.refresh_from_db()
        self.assertTrue(incoming.review_ready)
        self.assertFalse(own.review_ready)
        self.assertFalse(Draft.objects.get().review_ready)
        self.assertEqual(incoming.remarks['modification']['text'], '原交接备注')
        self.assertEqual(own.price_info, {'bomPrice': '1100.00'})

    def test_first_stage_cannot_select_if_receiving_work_has_inaccessible_fields(self):
        self.save(self.first, a1Approved=2600)
        self.edit(self.catalog('validation')[0], {'bomPrice': 1100})
        self.editor.field_permissions['priceInfo.bomPrice'] = 'hidden'; self.editor.save()
        self.assertEqual(self.selection(self.first, user='EDITOR').status_code, 403)
        self.assertFalse(Draft.objects.get().review_ready)
