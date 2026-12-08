"""Money snapshots, authorization and private task collaboration."""
import uuid
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.test import TestCase, RequestFactory, TransactionTestCase
from django.db import connection, connections, close_old_connections
from .tests import RequestMixin
from . import presales_accounting as finance, presales_collaboration as discussion, presales_tasks as tasks
from .models import (ServiceProject, PresalesAccounting, PresalesValueConfirmation, PresalesTask,
                     PresalesTaskDraft, PresalesTaskComment, AppPermissionRule, ProjectEvent)


def token():
    return str(uuid.uuid4())


class PlatformTests(RequestMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.project = ServiceProject.objects.create(code='PLATFORM', name='真实核算项目', service_type='presales', status='in_progress')
        self.other = ServiceProject.objects.create(code='OTHER', name='其他项目', service_type='presales', status='in_progress')
        self.task = PresalesTask.objects.create(code='PLATFORM-T', project=self.project, title='真实任务', status='in_progress',
            assignee_user_id='designer', assignee_name='设计人员', reviewer_user_id='reviewer', reviewer_name='审核人员')
        self.directory = patch.object(finance, 'get_auth_organization_snapshot', return_value=([], [
            {'userId': 'designer', 'name': '设计人员'}, {'userId': 'reviewer', 'name': '审核人员'}], 1))
        self.directory.start()
        self.addCleanup(self.directory.stop)

    def config(self, payload=None, **options):
        return finance.accounting(self.request('patch' if payload is not None else 'get', '/', payload, **options), self.project.pk)

    def prepare(self, design='100.05', gross='-200.25'):
        r = self.config({'expectedRevision': 0, 'designFee': design, 'grossProfit': gross,
            'owners': {key: 'designer' for key in finance.ITEM_MAP}}, proxy=True)
        self.assertEqual(r.status_code, 200, r.content)
        return self.data(r)['item']

    def confirm(self, revision, key='d1', request_key=None, **options):
        return finance.confirm(self.request('post', '/', {'expectedRevision': revision, 'itemKey': key,
            'confirmedDate': '2026-11-08', 'requestKey': request_key or token()}, **options), self.project.pk)

    def test_get_is_read_only_and_zero_is_not_missing(self):
        item = self.data(self.config())['item']
        self.assertIsNone(item['designFee'])
        self.assertEqual(item['revision'], 0)
        self.assertFalse(PresalesAccounting.objects.exists())
        self.prepare('0.00', '0.00')
        self.assertEqual(self.data(self.config())['item']['designFee'], '0.00')
        self.assertEqual(self.confirm(1).status_code, 201)
        self.assertEqual(PresalesValueConfirmation.objects.get().amount, Decimal('0'))

    def test_seven_percentages_round_once_and_keep_negative_gross(self):
        rev = self.prepare()['revision']
        for key, label, basis, pct in finance.ITEMS:
            r = self.confirm(rev, key)
            self.assertEqual(r.status_code, 201, r.content)
            result = self.data(r)
            expected = {'d1':'30.02','d2':'30.02','d3':'30.02','d4':'10.01','q1':'-4.01','q2':'-4.01','q3':'-12.02'}[key]
            self.assertEqual(result['confirmation']['amount'], expected)
            rev = result['item']['revision']
        report = self.data(finance.output_report(self.request('get','/',query={'year':2026})))
        self.assertEqual(report['summary']['totalValue'], '80.03')
        self.assertEqual(report['people'][0]['totalValue'], report['summary']['totalValue'])
        exported=finance.output_export(self.request('get','/',query={'year':2026})).content.decode('utf-8-sig')
        self.assertIn(',-4.01',exported)
        self.assertNotIn("'-4.01",exported)
        self.assertEqual(finance.csv_cell('=SUM(A1)'),"'=SUM(A1)")

    def test_idempotency_revoke_locks_and_history_snapshots(self):
        self.prepare()
        key = token()
        first = self.confirm(1, request_key=key, proxy=True)
        self.assertEqual(first.status_code,201,first.content)
        self.assertEqual(self.confirm(1, request_key=key).status_code,200)
        self.assertEqual(self.confirm(2, request_key=key, key='d2').status_code,409)
        self.assertEqual(self.confirm(2).status_code,409)
        self.assertEqual(self.config({'expectedRevision':2,'designFee':'200.00'}).status_code,409)
        self.assertEqual(self.config({'expectedRevision':2,'owners':{'d1':'reviewer'}}).status_code,409)
        record = self.data(first)['confirmation']
        self.assertEqual(self.config({'expectedRevision':2,'grossProfit':'30.00'}).status_code,200)
        payload={'expectedRevision':3,'reason':'原金额需要更正','requestKey':token()}
        revoke=lambda p:finance.revoke(self.request('post','/',p,proxy=True),self.project.pk,record['id'])
        self.assertEqual(revoke({**payload,'reason':''}).status_code,400)
        self.assertEqual(revoke(payload).status_code,200)
        self.assertEqual(revoke(payload).status_code,200)
        self.assertEqual(self.config({'expectedRevision':4,'designFee':'200.00','owners':{'d1':'reviewer'}}).status_code,200)
        self.assertEqual(self.confirm(5).status_code,201)
        old,new=PresalesValueConfirmation.objects.order_by('pk')
        self.assertEqual((old.basis,old.amount,old.owner_user_id),(Decimal('100.05'),Decimal('30.02'),'designer'))
        self.assertEqual((new.basis,new.amount,new.owner_user_id),(Decimal('200'),Decimal('60'),'reviewer'))
        self.assertEqual(old.revoked_actor_id,'actor-admin')
        self.assertEqual(old.revoke_operator_snapshot['actor_id'],'actor-admin')
        report=self.data(finance.output_report(self.request('get','/',query={'year':2026})))
        self.assertEqual(report['summary']['designValue'],'60.00')

    def test_invalid_amounts_people_and_revisions(self):
        for value in ['NaN','Infinity','-1.00','0.001','100000000000000.00',10]:
            self.assertEqual(self.config({'expectedRevision':0,'designFee':value}).status_code,400)
        self.assertEqual(self.config({'expectedRevision':0,'owners':{'d1':'missing'}}).status_code,400)
        self.assertEqual(self.config({'expectedRevision':0,'owners':{'bad':'designer'}}).status_code,400)
        self.prepare()
        self.assertEqual(self.config({'expectedRevision':0,'designFee':'200'}).status_code,409)
        self.assertEqual(self.confirm(0).status_code,409)
        self.assertEqual(self.confirm(1,key='bad').status_code,400)

    def test_report_matches_departments_by_id_and_keeps_signed_shares(self):
        self.prepare(design='100.00', gross='-100.00')
        self.assertEqual(self.config({'expectedRevision':1, 'owners':{'q1':'reviewer'}}).status_code, 200)
        self.assertEqual(self.confirm(2, 'd1').status_code, 201)
        self.assertEqual(self.confirm(3, 'q1').status_code, 201)
        directory = ([{'deptId':'design', 'name':'设计部'}, {'deptId':'sales', 'name':'售前部'}], [
            {'userId':'designer', 'name':'重名人员', 'departmentIds':['design', 'design'],
             'departments':[{'deptId':'sales', 'name':'售前部'}]},
            {'userId':'reviewer', 'name':'重名人员', 'departmentIds':['sales']},
            {'userId':'invisible', 'name':'设计人员', 'departmentIds':['sales']},
        ], 2)
        with patch.object(finance, 'get_auth_organization_snapshot', return_value=directory):
            report = self.data(finance.output_report(self.request('get','/',query={'year':2026})))
        self.assertEqual(report['summary']['totalValue'], '28.00')
        self.assertEqual([p['userId'] for p in report['people']], ['designer', 'reviewer'])
        designer, reviewer = report['people']
        self.assertEqual(designer['departmentNames'], ['设计部', '售前部'])
        self.assertEqual(designer['name'], '设计人员')  # Retain the confirmation name snapshot.
        self.assertEqual(designer['sharePercent'], '107.1')
        self.assertEqual(reviewer['sharePercent'], '-7.1')
        self.assertEqual(reviewer['departmentNames'], ['售前部'])
        self.assertEqual(report['departmentDirectoryError'], '')
        self.assertEqual(self.data(finance.output_report(self.request('get','/',query={'year':2025})))['people'], [])
        confirmation = PresalesValueConfirmation.objects.get(item_key='d1')
        response = finance.revoke(self.request('post','/',{'expectedRevision':4, 'reason':'调整确认', 'requestKey':token()}), self.project.pk, confirmation.pk)
        self.assertEqual(response.status_code, 200)
        report = self.data(finance.output_report(self.request('get','/',query={'year':2026})))
        self.assertEqual(report['summary']['totalValue'], '-2.00')
        self.assertEqual(report['people'][0]['sharePercent'], '100.0')

    def test_report_zero_total_and_missing_department_are_explicit(self):
        self.prepare(design='0.00', gross='0.00')
        self.assertEqual(self.confirm(1).status_code, 201)
        report = self.data(finance.output_report(self.request('get','/',query={'year':2026})))
        self.assertEqual(report['people'][0]['totalValue'], '0.00')
        self.assertIsNone(report['people'][0]['sharePercent'])
        self.assertEqual(report['people'][0]['departmentNames'], [])

    def test_department_outage_does_not_hide_values_or_write_records(self):
        self.prepare()
        self.assertEqual(self.confirm(1).status_code, 201)
        count = PresalesValueConfirmation.objects.count()
        with patch.object(finance, 'get_auth_organization_snapshot', side_effect=finance.AuthOrgClientError('directory offline')):
            response = finance.output_report(self.request('get','/',query={'year':2026}))
        self.assertEqual(response.status_code, 200)
        report = self.data(response)
        self.assertEqual(report['people'][0]['totalValue'], '30.02')
        self.assertEqual(report['people'][0]['sharePercent'], '100.0')
        self.assertEqual(report['people'][0]['departmentNames'], [])
        self.assertIn('部门目录读取失败', report['departmentDirectoryError'])
        self.assertEqual(PresalesValueConfirmation.objects.count(), count)

    def test_roles_scope_proxy_and_csv(self):
        AppPermissionRule.objects.create(permission='sales',scope_type='employee',target_id='sales')
        self.prepare()
        self.assertEqual(self.config(None,user_id='sales',admin=False).status_code,200)
        self.assertFalse(self.data(self.config(None,user_id='sales',admin=False))['item']['abilities']['canWrite'])
        self.assertEqual(self.config({'expectedRevision':1,'designFee':'1.00'},user_id='sales',admin=False).status_code,403)
        self.assertEqual(self.confirm(1,user_id='sales',admin=False,proxy=True).status_code,403)
        self.assertEqual(self.config(None,user_id='none',admin=False).status_code,403)
        with patch.object(tasks,'projects',return_value=ServiceProject.objects.filter(pk=self.other.pk)):
            self.assertEqual(self.config().status_code,404)
            report=self.data(finance.output_report(self.request('get','/',query={'year':2026})))
            self.assertEqual(len(report['projects']),1)
            self.assertEqual(report['summary']['eventCount'],0)
        r=self.confirm(1,proxy=True)
        self.assertEqual(r.status_code,201,r.content)
        row=PresalesValueConfirmation.objects.get()
        self.assertEqual((row.created_by,row.created_actor_id),('system-admin','actor-admin'))
        self.assertEqual(row.operator_snapshot['actor_id'],'actor-admin')
        self.assertTrue(row.operator_snapshot['user_name'])
        csv=finance.output_export(self.request('get','/',query={'year':2026})).content.decode('utf-8-sig')
        self.assertIn('30.02',csv)
        self.assertIn('设计人员',csv)
        self.assertEqual(self.data(finance.output_report(self.request('get','/',query={'year':2025})))['summary']['eventCount'],0)

    def draft(self,payload=None,**options):
        return discussion.draft(self.request('patch' if payload is not None else 'get','/',payload,**options),self.task.pk)

    def test_private_drafts_versioning_and_audit_boundaries(self):
        r=self.draft({'expectedRevision':0,'taskRevision':1,'text':'机密私人草稿'},proxy=True)
        self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(self.data(self.draft())['item']['text'],'机密私人草稿')
        self.assertEqual(self.data(self.draft(user_id='other-admin'))['item']['text'],'')
        self.assertEqual(self.draft({'expectedRevision':0,'taskRevision':1,'text':'覆盖'}).status_code,409)
        self.assertNotIn('机密私人草稿',tasks.task_item(self.request('get','/'),self.task.pk).content.decode())
        self.assertFalse(ProjectEvent.objects.filter(after_values__icontains='机密私人草稿').exists())
        self.assertEqual(PresalesTaskDraft.objects.get().created_actor_id,'actor-admin')

    def test_comments_pagination_idempotency_and_task_revision(self):
        payload={'text':'正式回复','expectedRevision':1,'requestKey':token()}
        post=lambda p:discussion.comments(self.request('post','/',p,proxy=True),self.task.pk)
        self.assertEqual(post(payload).status_code,201)
        self.assertEqual(post(payload).status_code,200)
        self.assertEqual(post({**payload,'text':'另一内容'}).status_code,409)
        self.task.refresh_from_db()
        self.assertEqual(self.task.revision,1)
        self.assertEqual(PresalesTaskComment.objects.get().created_actor_id,'actor-admin')
        for i in range(31):
            PresalesTaskComment.objects.create(task=self.task,text=str(i),author_name='人员',request_key=token())
        page=self.data(discussion.comments(self.request('get','/',query={'page':2}),self.task.pk))
        self.assertEqual((len(page['items']),page['total']),(2,32))
        self.assertEqual(tasks.task_item(self.request('delete','/',{'expectedRevision':1}),self.task.pk).status_code,409)

    def test_submission_atomicity_and_designated_reviewer(self):
        self.draft({'expectedRevision':0,'taskRevision':1,'text':'私人草稿'})
        payload={'expectedRevision':1,'action':'submit','submissionText':'最终成果说明','draftRevision':0,'submissionRequestKey':token()}
        call=lambda p:tasks.task_transition(self.request('post','/',p),self.task.pk)
        self.assertEqual(call(payload).status_code,409)
        self.assertFalse(PresalesTaskComment.objects.exists())
        self.task.refresh_from_db();self.assertEqual(self.task.status,'in_progress')
        r=call({**payload,'draftRevision':1})
        self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(PresalesTaskDraft.objects.get().text,'')
        self.assertEqual(self.task.reviews.get().snapshot['submissionText'],'最终成果说明')
        row=self.data(r)['item']
        self.assertEqual(call({'expectedRevision':row['revision'],'action':'approve'}).status_code,403)
        r=tasks.task_transition(self.request('post','/',{'expectedRevision':row['revision'],'action':'approve'},user_id='reviewer'),self.task.pk)
        self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(self.data(r)['item']['status'],'completed')

    def test_task_readonly_and_project_scope(self):
        for status in ['pending_review','completed','cancelled']:
            self.task.status=status;self.task.save()
            self.assertEqual(self.draft({'expectedRevision':0,'taskRevision':1,'text':'禁止'}).status_code,409)
            self.assertEqual(discussion.comments(self.request('post','/',{'text':'禁止','requestKey':token(),'expectedRevision':1}),self.task.pk).status_code,409)
        with patch.object(tasks,'projects',return_value=ServiceProject.objects.none()):
            self.assertEqual(self.draft().status_code,404)
            self.assertEqual(discussion.comments(self.request('get','/'),self.task.pk).status_code,404)


@skipUnless(connection.vendor=='postgresql','PostgreSQL concurrency verification')
class PlatformConcurrencyTests(RequestMixin,TransactionTestCase):
    def setUp(self):
        self.factory=RequestFactory()
        self.project=ServiceProject.objects.create(code='CONCURRENT',name='并发项目',service_type='presales',status='in_progress')
        PresalesAccounting.objects.create(project=self.project,design_fee=Decimal('100.00'),owners={'d1':{'userId':'owner','name':'人员'}})

    def test_concurrent_confirmation_is_serialized(self):
        gate=Barrier(2)
        def run(_):
            close_old_connections()
            try:
                gate.wait()
                return finance.confirm(self.request('post','/',{'expectedRevision':1,'itemKey':'d1','confirmedDate':'2026-11-08','requestKey':token()}),self.project.pk).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(run,range(2)))
        self.assertEqual(sorted(results),[201,409])
        self.assertEqual(PresalesValueConfirmation.objects.filter(revoked_at__isnull=True).count(),1)

    def test_concurrent_replay_creates_only_one_confirmation(self):
        gate=Barrier(2)
        key=token()
        def run(_):
            close_old_connections()
            try:
                gate.wait()
                return finance.confirm(self.request('post','/',{'expectedRevision':1,'itemKey':'d1','confirmedDate':'2026-11-08','requestKey':key}),self.project.pk).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(run,range(2)))
        self.assertEqual(sorted(results),[200,201])
        self.assertEqual(PresalesValueConfirmation.objects.count(),1)

    def test_concurrent_personal_draft_save_detects_conflict(self):
        task=PresalesTask.objects.create(code='CONCURRENT-T',project=self.project,title='并发草稿',status='in_progress')
        gate=Barrier(2)
        def run(i):
            close_old_connections()
            try:
                gate.wait()
                return discussion.draft(self.request('patch','/',{'expectedRevision':0,'taskRevision':1,'text':f'草稿{i}'}),task.pk).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(run,range(2)))
        self.assertEqual(sorted(results),[200,409])
        self.assertEqual(PresalesTaskDraft.objects.count(),1)
