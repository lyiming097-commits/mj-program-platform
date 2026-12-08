import copy
import tempfile
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from .anomaly_review_carryover import ACTION, PLAN_KIND, carry_over_reviews, fingerprint, snapshot
from .models import AuditLog, Opportunity, Solution, SolutionAnomalyReview, SolutionItem
from .solution_anomalies import content_revision, review_history, review_is_effective
from .views_internal import _crm_amount_output, _current_solution_amount_breakdowns


class AnomalyReviewCarryoverTests(TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.project=Opportunity.objects.create(name='订单',source_opportunity_id='crm',order_type='产品销售')
        self.source=Solution.objects.create(opportunity=self.project,name='订单',version_no=1,review_status='approved')
        self.old_item=SolutionItem.objects.create(solution=self.source,quantity=1,a1_unit_price=50,actual_factory_unit_price=100,snapshot_json={'name':'产品'})
        self.review=SolutionAnomalyReview.objects.create(solution=self.source,content_revision=content_revision(self.source),reason='已核实正常',reviewer_user_id='original',reviewer_name='原审核人',actor_user_id='actor',actor_name='原操作者',source_service='maijie-mall',anomaly_snapshot=[{'itemId':self.old_item.pk}],invalidated_at=timezone.now())
        self.review.role_notes={role: {'content':'已核实正常','userId':'original','userName':'原审核人','writtenAt':self.review.reviewed_at.isoformat()} for role in ('sales_manager','sales_supervisor','business','finance')}
        self.review.save(update_fields=['role_notes'])
        self.target=Solution.objects.create(opportunity=self.project,name='订单',version_no=2,repository_id=self.source.repository_id,base_version=self.source,is_current=True,review_status='approved')
        self.new_item=SolutionItem.objects.create(solution=self.target,quantity=1,a1_unit_price=60,actual_factory_unit_price=100,snapshot_json={'name':'产品'},lineage_key=self.old_item.lineage_key)
        self.old_item.refresh_from_db()
        self.new_item.refresh_from_db()
        self.plan=self.make_plan()

    def make_plan(self):
        self.source.refresh_from_db();self.target.refresh_from_db();self.review.refresh_from_db()
        operation={'source_review_id':self.review.pk,'source_solution_id':self.source.pk,'target_solution_id':self.target.pk,'repository_id':str(self.target.repository_id),'opportunity_id':self.project.pk,'crm_id':'crm','expected_source_review_fingerprint':fingerprint(snapshot(self.review)),'expected_source_content_revision':content_revision(self.source),'expected_target_content_revision':content_revision(self.target)}
        operation['operation_key']=fingerprint(operation)
        return {'kind':PLAN_KIND,'authorization_note':'按原业务数据校正，承接原审核','operations':[operation]}

    def apply(self):return carry_over_reviews(self.plan,apply=True,backup_dir=self.directory.name)

    def test_inherits_original_identity_and_time_without_touching_business_or_history(self):
        old_review=snapshot(self.review);old_source=snapshot(self.source);old_target=snapshot(self.target);old_item=snapshot(self.new_item)
        result=self.apply()
        new=SolutionAnomalyReview.objects.get(solution=self.target)
        self.assertEqual(new.reason,self.review.reason)
        self.assertEqual(new.role_notes,self.review.role_notes)
        self.assertEqual(new.reviewed_at,self.review.reviewed_at)
        self.assertEqual(new.reviewer_user_id,'original')
        self.assertEqual(new.actor_user_id,'actor')
        self.assertEqual(new.content_revision,content_revision(self.target))
        self.assertIsNone(new.anomaly_snapshot[0]['itemId'])
        self.assertEqual(new.anomaly_snapshot[0]['productName'],'整单 A1 综合毛利')
        self.review.refresh_from_db();self.source.refresh_from_db();self.target.refresh_from_db();self.new_item.refresh_from_db()
        self.assertEqual(snapshot(self.review),old_review)
        self.assertEqual(snapshot(self.source),old_source)
        self.assertEqual(snapshot(self.target),old_target)
        self.assertEqual(snapshot(self.new_item),old_item)
        self.assertTrue(review_is_effective(self.target))
        data=_crm_amount_output('crm',[self.project],_current_solution_amount_breakdowns([self.project.pk]))
        self.assertFalse(data['hasPricingAnomaly'])
        self.assertEqual(data['pricingAnomalyReviews'][0]['status'],'confirmed_normal')
        self.assertEqual(data['expectedOrderTotal'],100)
        self.assertEqual(data['a1Total'],60)
        self.assertEqual(review_history(self.target)[0]['label'],'数据校正承接原审核')
        self.assertEqual(result['created'],1)
        self.assertEqual(self.apply()['created'],0)
        self.assertEqual(SolutionAnomalyReview.objects.count(),2)
        self.assertEqual(AuditLog.objects.filter(action=ACTION).count(),1)

    def test_revoked_approval_stays_revoked_on_new_version(self):
        self.review.revoked_at=timezone.now();self.review.save()
        self.plan=self.make_plan();self.apply()
        self.target.refresh_from_db()
        new=SolutionAnomalyReview.objects.get(solution=self.target)
        self.assertEqual(new.revoked_at,self.review.revoked_at)
        self.assertFalse(review_is_effective(self.target))

    def test_partial_notes_stay_pending_after_carryover(self):
        self.review.role_notes = {'finance': self.review.role_notes['finance']}
        self.review.save(update_fields=['role_notes'])
        self.plan = self.make_plan()
        result = self.apply()
        self.target.refresh_from_db()
        inherited = SolutionAnomalyReview.objects.get(solution=self.target)
        self.assertEqual(inherited.role_notes, self.review.role_notes)
        self.assertEqual(result['results'][0]['state'], 'pending')
        self.assertFalse(review_is_effective(self.target))
        data = _crm_amount_output('crm', [self.project], _current_solution_amount_breakdowns([self.project.pk]))
        self.assertTrue(data['hasPricingAnomaly'])
        self.assertEqual(data['pricingAnomalyReviews'][0]['status'], 'pending')

    def test_carryover_retains_all_role_explanations_without_reconfirmation(self):
        self.review.historical_role_notes = {
            'finance': {**self.review.role_notes['finance'], 'contentRevision': 'a' * 64},
        }
        self.review.role_notes = {'business': self.review.role_notes['business']}
        self.review.save(update_fields=['role_notes', 'historical_role_notes'])
        self.plan = self.make_plan()
        self.apply()
        inherited = SolutionAnomalyReview.objects.get(solution=self.target)
        self.assertEqual(inherited.historical_role_notes, self.review.historical_role_notes)
        self.assertEqual(set(inherited.role_notes), {'business', 'finance'})
        self.target.refresh_from_db()
        self.assertFalse(review_is_effective(self.target))
        audit = AuditLog.objects.get(action=ACTION)
        self.assertEqual(set(audit.after_json['completedRoles']), {'business', 'finance'})
        self.assertEqual(audit.after_json['historicalRoleNotes'], {})

    def test_new_manual_review_is_never_overwritten(self):
        SolutionAnomalyReview.objects.create(solution=self.target,content_revision=content_revision(self.target),reason='后来人工修改',reviewer_user_id='new',reviewer_name='新审核人')
        with self.assertRaisesRegex(ValueError,'已有人工审核'):self.apply()
        self.assertEqual(SolutionAnomalyReview.objects.get(solution=self.target).reason,'后来人工修改')

    def test_concurrent_price_change_blocks_whole_plan(self):
        self.new_item.a1_unit_price=Decimal('99');self.new_item.save()
        with self.assertRaisesRegex(ValueError,'内容已变化'):self.apply()
        self.assertFalse(SolutionAnomalyReview.objects.filter(solution=self.target).exists())

    def test_source_review_change_blocks_whole_plan(self):
        self.review.reason='新说明';self.review.save()
        with self.assertRaisesRegex(ValueError,'原审核记录已变化'):self.apply()

    def test_unrelated_repository_and_non_ancestor_are_rejected(self):
        self.target.base_version=None;self.target.save();self.plan=self.make_plan()
        with self.assertRaisesRegex(ValueError,'来源版本'):self.apply()

    def test_preview_does_not_write(self):
        carry_over_reviews(self.plan,backup_dir=self.directory.name)
        self.assertEqual(SolutionAnomalyReview.objects.count(),1)
        self.assertFalse(AuditLog.objects.exists())

    def test_explicit_correction_can_keep_later_public_fees(self):
        self.source.auxiliary_fees={'mode':'manual','items':[{'name':'运费','amount':100}]}
        self.source.save();self.plan=self.make_plan();self.apply()
        self.source.refresh_from_db()
        self.assertEqual(self.source.auxiliary_fees['items'][0]['amount'],100)
        self.target.refresh_from_db();self.assertTrue(review_is_effective(self.target))
