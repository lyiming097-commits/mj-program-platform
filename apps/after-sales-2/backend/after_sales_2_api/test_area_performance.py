from decimal import Decimal
from datetime import date
from unittest.mock import patch
from django.test import TestCase, RequestFactory
from .tests import RequestMixin
from .models import ServiceProject, PresalesAreaPerformance, PresalesTask, ProjectEvent
from . import presales_area_performance as api, presales_tasks


class AreaPerformanceTests(RequestMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.project = ServiceProject.objects.create(code='AREA', name='面积项目', service_type='presales', status='in_progress',
            actual_start_date=date(2026, 11, 1), business_data={'projectInfo': {'designArea': '144.80', 'totalArea': '0'}})
        self.org = patch.object(api, 'get_auth_organization_snapshot', return_value=([
            {'deptId':'1','name':'设计部'}, {'deptId':'2','parentId':'1','name':'建模组'}], [
            {'userId':'a','name':'甲','departmentIds':['1','2']}, {'userId':'b','name':'乙','departmentIds':['2']},
            {'userId':'c','name':'丙','departmentIds':['2']}], 1))
        self.org.start(); self.addCleanup(self.org.stop)

    def get(self):
        return self.data(api.configuration(self.request('get','/'), self.project.pk))['item']

    def payload(self):
        return {**self.get()['config'], 'difficultyName':'简单：复制的项目','difficultyCoefficient':'1',
                'stageName':'概念方案','stageCoefficient':'0.2','resultName':'设计中','resultCoefficient':'0.6',
                'spatialCoefficient':'1', 'roles': {key:{'state':'participating','people':[{'userId':'a','percent':'50'},
                {'userId':'b','percent':'50'}]} for key,_,_ in api.ROLES},
                'expectedRevision':0,'designAreaSourceVersion':self.get()['designAreaSourceVersion']}

    def save(self, payload, **opts):
        return api.configuration(self.request('patch','/',payload,**opts), self.project.pk)

    def report(self, **query):
        return self.data(api.report(self.request('get','/',query={'year':2026, 'search':'面积项目', **query})))

    def test_decimal_formula_seven_roles_largest_remainder_and_audit(self):
        response=self.save(self.payload(),proxy=True)
        self.assertEqual(response.status_code,200,response.content)
        result=self.data(response)['item']
        self.assertEqual(result['performanceArea'],'17.3760')
        for role in result['roles']:
            self.assertEqual(sum(Decimal(p['area']) for p in role['people']),Decimal(role['area']))
        values=api.allocate(Decimal('.0001'),[{'userId':'b','percent':'50'},{'userId':'a','percent':'50'}])
        self.assertEqual([p['area'] for p in values],['0.0000','0.0001'])
        event=ProjectEvent.objects.get(event_type='presales_area_performance')
        self.assertEqual(event.actor_user_id,'actor-admin')
        self.assertEqual(event.after_values['designArea'],'144.80')
        self.assertFalse(result['pending'])

    def test_null_zero_excluded_and_read_is_not_a_write(self):
        self.assertIsNone(self.get()['performanceArea']);self.assertFalse(PresalesAreaPerformance.objects.exists())
        empty_csv=api.report(self.request('get','/',query={'year':2026,'export':'area'})).content.decode('utf-8-sig')
        self.assertIn('待完善',empty_csv)
        self.assertIn('0,144.80,待完善',empty_csv)
        p=self.payload();p['resultName']='';p['resultCoefficient']=None
        p['roles']['video']={'state':'excluded','people':[]}
        self.assertEqual(self.save(p).status_code,200)
        item=self.get();self.assertIsNone(item['performanceArea']);self.assertEqual(item['roles'][3]['area'],'0.0000')
        pending=self.report()['people'][0];self.assertIsNone(pending['totalArea']);self.assertIsNone(pending['roleAreas']['spatial']);self.assertIsNone(pending['sharePercent'])
        p['expectedRevision']=1;p['resultName']='设计中';p['resultCoefficient']='0.6'
        self.project.business_data['projectInfo']['designArea']='0';self.project.save()
        p['designAreaSourceVersion']=self.get()['designAreaSourceVersion']
        self.assertEqual(self.save(p).status_code,200);self.assertEqual(self.get()['performanceArea'],'0.0000')

    def test_validation_revision_source_permissions_and_historical_people(self):
        p=self.payload();p['roles']['spatial']['people'][0]['percent']='49.9999'
        self.assertEqual(self.save(p).status_code,400)
        p=self.payload();p['difficultyCoefficient']='NaN';self.assertEqual(self.save(p).status_code,400)
        p=self.payload();self.assertEqual(self.save(p).status_code,200)
        self.assertEqual(self.save(p).status_code,409)
        p['expectedRevision']=1
        self.project.business_data['projectInfo']['designArea']='200';self.project.save()
        self.assertEqual(self.save(p).status_code,409)
        p['designAreaSourceVersion']=self.get()['designAreaSourceVersion']
        with patch.object(api,'can_write',return_value=False):self.assertEqual(self.save(p).status_code,403)
        with patch.object(api,'get_auth_organization_snapshot',side_effect=api.AuthOrgClientError('offline')):
            self.assertEqual(self.save(p).status_code,200) # unchanged historical user IDs survive directory outages

    def test_department_children_dedup_scope_zero_and_directory_outage(self):
        self.save(self.payload())
        r=self.report(departmentId='1');self.assertEqual(len(r['people']),2)
        self.assertEqual([p['sharePercent'] for p in r['people']],['50.00','50.00'])
        self.assertEqual(r['summary']['projectCount'],1);self.assertEqual(r['scopeLabel'],'当前可见项目范围')
        self.assertEqual(self.report(departmentId='2')['summary']['personalAreaTotal'],r['summary']['personalAreaTotal'])
        with patch.object(api,'get_auth_organization_snapshot',side_effect=api.AuthOrgClientError('offline')):
            r=self.report();self.assertTrue(r['departmentDirectoryError']);self.assertTrue(all(p['sharePercent'] is None for p in r['people']))
        with patch.object(api.tasks,'projects',return_value=ServiceProject.objects.none()):
            r=self.report();self.assertEqual(r['summary']['projectCount'],0);self.assertFalse(r['people'])
        p=self.payload();p['expectedRevision']=1
        self.project.business_data['projectInfo']['designArea']='0';self.project.save()
        p['designAreaSourceVersion']=self.get()['designAreaSourceVersion'];self.save(p)
        self.assertTrue(all(p['sharePercent'] is None for p in self.report()['people']))
        csv=api.report(self.request('get','/',query={'year':2026,'export':'area'})).content.decode('utf-8-sig')
        self.assertIn('面积项目',csv);self.assertIn('0.0000',csv)

    def test_period_filters_and_board_exclusive_counts_paging_export(self):
        self.assertEqual(self.report(year=2025)['summary']['projectCount'],0)
        for i in range(23):
            PresalesTask.objects.create(code=f'BOARD-{i}',project=self.project,title=f'任务{i}',status='in_progress',
                review_status='rejected' if i<2 else 'not_submitted',planned_start_date=date(2026,11,1))
        PresalesTask.objects.create(code='UNPLANNED',project=self.project,title='无排期',status='not_started')
        query={'period':'year','year':2026,'periodScope':'plannedStartDate','pageSize':20}
        board=self.data(presales_tasks.board(self.request('get','/',query=query)))
        columns={c['key']:c for c in board['columns']}
        self.assertEqual(columns['in_progress']['total'],21);self.assertEqual(len(columns['in_progress']['items']),20)
        self.assertEqual(columns['rejected']['total'],2);self.assertEqual(columns['not_started']['total'],0)
        second=self.data(presales_tasks.board(self.request('get','/',query={**query,'page_in_progress':2})))
        self.assertEqual(len(next(c for c in second['columns'] if c['key']=='in_progress')['items']),1)
        self.assertEqual(self.data(presales_tasks.tasks(self.request('get','/',query={**query,'status':'in_progress'})))['total'],21)
        self.assertEqual(self.data(presales_tasks.board(self.request('get','/',query={'period':'all'})))['total'],24)
        self.assertEqual(self.data(presales_tasks.tasks(self.request('get','/')))['total'],24) # legacy semantics


    def test_cross_role_people_and_recalculation_keep_snapshots_without_money_records(self):
        from .models import PresalesAccounting, PresalesValueConfirmation
        p=self.payload();self.assertEqual(self.save(p).status_code,200)
        report=self.report()
        self.assertEqual(len(report['people']),2)
        total=sum(Decimal(role['area']) for role in self.get()['roles'])
        self.assertEqual(sum(Decimal(person['totalArea']) for person in report['people']),total)
        self.project.business_data['projectInfo']['designArea']='0'
        self.project.status='completed';self.project.save()
        self.assertEqual(self.get()['performanceArea'],'0.0000')
        self.assertTrue(self.get()['abilities']['canWrite'])
        p['expectedRevision']=1;p['designAreaSourceVersion']=self.get()['designAreaSourceVersion']
        self.assertEqual(self.save(p).status_code,200)
        self.assertFalse(PresalesAccounting.objects.exists());self.assertFalse(PresalesValueConfirmation.objects.exists())

    def test_directory_outage_selected_department_does_not_show_wrong_people(self):
        self.save(self.payload())
        with patch.object(api,'get_auth_organization_snapshot',side_effect=api.AuthOrgClientError('offline')):
            report=self.report(departmentId='1')
        self.assertEqual(report['people'],[]);self.assertEqual(report['summary']['projectCount'],1)
        self.assertTrue(report['departmentDirectoryError'])

    def test_new_inactive_people_unknown_roles_and_failed_write_are_atomic(self):
        p=self.payload();p['roles']['visual']['people']=[{'userId':'missing','percent':'100'}]
        self.assertEqual(self.save(p).status_code,400)
        self.assertFalse(PresalesAreaPerformance.objects.exists())
        self.assertFalse(ProjectEvent.objects.filter(event_type='presales_area_performance').exists())
        p=self.payload();p['roles']['visual']['state']='unknown';self.assertEqual(self.save(p).status_code,400)
        p=self.payload();p['roles']['visual']['people'][1]['userId']='a';self.assertEqual(self.save(p).status_code,400)
        p=self.payload();p['roles']['visual']['people'][1]['percent']='50.00001';self.assertEqual(self.save(p).status_code,400)
        with patch.object(api,'get_auth_organization_snapshot',return_value=([],[{'userId':'a','name':'甲','active':False}],1)):
            self.assertEqual(self.save(self.payload()).status_code,400)

    def test_inactive_historical_person_is_retained_only_in_existing_role(self):
        p=self.payload()
        for key,_,_ in api.ROLES:
            p['roles'][key]={'state':'excluded','people':[]}
        p['roles']['spatial']={'state':'participating','people':[{'userId':'a','percent':'100'}]}
        self.assertEqual(self.save(p).status_code,200)
        p['expectedRevision']=1
        with patch.object(api,'get_auth_organization_snapshot',return_value=([],[{'userId':'a','name':'甲','active':False}],1)):
            self.assertEqual(self.save(p).status_code,200)
            p['expectedRevision']=2
            p['roles']['modeling']={'state':'participating','people':[{'userId':'a','percent':'100'}]}
            self.assertEqual(self.save(p).status_code,400)
        item=self.get()
        self.assertEqual(item['revision'],2)
        self.assertEqual(item['roles'][0]['people'][0]['name'],'甲')
        self.assertEqual(item['roles'][1]['state'],'excluded')

    def test_board_scope_period_unplanned_and_csv_share_result(self):
        task=PresalesTask.objects.create(code='PLANNED',project=self.project,title='排期任务',status='in_progress',
            planned_start_date=date(2026,11,1),review_status='rejected')
        PresalesTask.objects.create(code='UNPLANNED-EXPORT',project=self.project,title='未排期任务',status='not_started')
        query={'period':'year','year':2026,'periodScope':'plannedStartDate','status':'rejected'}
        listed=self.data(presales_tasks.tasks(self.request('get','/',query=query)))
        stats=self.data(presales_tasks.statistics(self.request('get','/',query=query)))
        self.assertEqual(listed['total'],stats['summary']['taskCount'])
        exported=presales_tasks.export_tasks(self.request('get','/',query=query))
        text=''.join(chunk.decode() if isinstance(chunk,bytes) else chunk for chunk in exported.streaming_content)
        self.assertIn('排期任务',text);self.assertNotIn('未排期任务',text)
        stats=self.data(presales_tasks.statistics(self.request('get','/',query={**query,'status':''})))
        self.assertEqual(stats['unplannedCount'],1)
        with patch.object(presales_tasks,'projects',return_value=ServiceProject.objects.none()):
            board=self.data(presales_tasks.board(self.request('get','/',query={'period':'all'})))
            self.assertEqual(board['total'],0);self.assertTrue(all(c['total']==0 for c in board['columns']))

    def test_fixed_rules_metadata_and_every_mapping(self):
        expected = {
            'difficulty': [('简单：复制的项目','1.0'),('中等：有部分难度项目','1.2'),('复杂：新品类项目、文化建设','1.5'),('难：全新品类且有难度的项目','2.0')],
            'stage': [('概念方案','0.2'),('效果图','0.4'),('动画视频','0.6'),('视觉设计','0.6'),('工程量清单','0.6'),('施工图','0.8'),('竣工图','1.0')],
            'result': [('停滞','0.5'),('中途终止','0.5'),('设计中','0.6'),('提交图纸/清单','0.6'),('投标失败','0.7'),('投标成功','1.0')],
        }
        detail = self.get()
        self.assertEqual(detail['coefficientRulesVersion'],1)
        self.assertEqual(detail['historicalCoefficientFields'],[])
        self.assertEqual(self.report()['coefficientRules'],detail['coefficientRules'])
        revision = 0
        for key, values in expected.items():
            self.assertEqual(detail['coefficientRules'][key], [{'name':name,'coefficient':value} for name,value in values])
            for name, coefficient in values:
                with self.subTest(key=key,name=name):
                    p = self.payload();p['expectedRevision']=revision
                    p[key+'Name']=name;p[key+'Coefficient']=coefficient
                    response=self.save(p)
                    self.assertEqual(response.status_code,200,response.content)
                    item=self.data(response)['item'];revision+=1
                    self.assertEqual(item['historicalCoefficientFields'],[])
                    self.assertEqual(item['performanceArea'],api.text_area(Decimal('144.8')*Decimal(p['difficultyCoefficient'])*Decimal(p['stageCoefficient'])*Decimal(p['resultCoefficient'])))

    def test_fixed_rules_reject_unknown_and_tampered_coefficients_atomically(self):
        for key in ('difficulty','stage','result'):
            for name,coefficient in [('其他','1.0'),('任意新增','0'),(self.payload()[key+'Name'],'0.123')]:
                with self.subTest(key=key,name=name,coefficient=coefficient):
                    p=self.payload();p[key+'Name']=name;p[key+'Coefficient']=coefficient
                    response=self.save(p)
                    self.assertEqual(response.status_code,400,response.content)
                    self.assertEqual(self.data(response)['code'],'INVALID_COEFFICIENT_RULE')
        self.assertFalse(PresalesAreaPerformance.objects.exists())
        self.assertFalse(ProjectEvent.objects.filter(event_type='presales_area_performance').exists())

    def test_historical_pairs_survive_only_unchanged_and_are_not_bulk_recalculated(self):
        config=PresalesAreaPerformance.objects.create(project=self.project,revision=3,difficulty_name='旧难度',difficulty_coefficient=Decimal('1.125'),
            stage_name='效果图',stage_coefficient=Decimal('.31'),result_name='旧结果',result_coefficient=Decimal('0'),roles={})
        item=self.get();self.assertEqual(item['historicalCoefficientFields'],['difficulty','stage','result'])
        self.assertEqual(item['performanceArea'],'0.0000')
        config.refresh_from_db();self.assertEqual(config.revision,3)
        p={**item['config'],'roles':{key:{'state':'excluded','people':[]} for key,_,_ in api.ROLES},'expectedRevision':3,'designAreaSourceVersion':item['designAreaSourceVersion']}
        self.assertEqual(self.save(p).status_code,200)
        p['expectedRevision']=4;p['difficultyCoefficient']='1.2'
        self.assertEqual(self.save(p).status_code,400)
        p['difficultyName']='中等：有部分难度项目'
        self.assertEqual(self.save(p).status_code,200)
        self.assertEqual(self.get()['historicalCoefficientFields'],['stage','result'])
        p['expectedRevision']=5;p['stageName']='';p['stageCoefficient']=None
        self.assertEqual(self.save(p).status_code,200)
        self.assertIsNone(self.get()['performanceArea'])
        config.refresh_from_db();self.assertEqual(config.result_coefficient,Decimal('0'))


from unittest import skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connection, connections, close_old_connections
from django.test import TransactionTestCase


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL row locks')
class AreaConcurrencyTests(RequestMixin, TransactionTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.project = ServiceProject.objects.create(code='AREA-CONCURRENT', name='并发项目', service_type='presales',
            status='in_progress', business_data={'projectInfo':{'designArea':'10'}})

    def test_first_configuration_is_serialized_and_design_source_lock_is_shared(self):
        first = self.data(api.configuration(self.request('get','/'), self.project.pk))['item']
        payload = {**first['config'], 'roles':{key:{'state':'excluded','people':[]} for key,_,_ in api.ROLES},
            'expectedRevision':0, 'designAreaSourceVersion':first['designAreaSourceVersion']}
        barrier = Barrier(2)
        def write():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return api.configuration(self.request('patch','/',payload),self.project.pk).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(lambda _:write(),range(2)))
        self.assertEqual(sorted(codes),[200,409])
        self.assertEqual(PresalesAreaPerformance.objects.filter(project=self.project).count(),1)
        self.assertEqual(ProjectEvent.objects.filter(project=self.project,event_type='presales_area_performance').count(),1)
