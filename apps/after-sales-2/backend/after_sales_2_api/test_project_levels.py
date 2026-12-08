import csv
import io
from unittest.mock import patch

from django.core.cache import cache
from django.test import RequestFactory, TestCase

from . import crm_source, services, views
from .presales_project_query import presales_project_query
from .project_levels import PRESALES_PROJECT_LEVELS, project_level_fields
from .serializers import project_draft_version
from .tests import CleanDomainMixin, RequestMixin


class ProjectLevelTests(RequestMixin, CleanDomainMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.clear_domain()
        cache.clear()
        self.addCleanup(cache.clear)
        self.project = services.create_project(self.request('post', '/'), {
            'code': 'LEVEL-1', 'name': '手选等级项目', 'customer': '测试学校', 'service_type': 'presales',
            'business_data': {'projectInfo': {'totalArea': '12.00', 'designArea': '0.00',
                                            'projectLevel': '特殊，金额大'}, 'keep': True},
        })

    def save(self, info, **extra):
        self.project.refresh_from_db()
        return views.project_item(self.request('patch', '/', {
            'expectedDraftVersion': project_draft_version(self.project),
            'presalesProjectInfo': {'totalArea': '12', 'designArea': '0', **info}, **extra,
        }), self.project.id)

    def test_all_nine_combinations_and_partial_clear_survive_old_client_saves(self):
        for level in PRESALES_PROJECT_LEVELS:
            parts = project_level_fields({'projectLevel': level})
            self.assertEqual(self.save(parts).status_code, 200)
        for importance, amount in [('特殊', ''), ('', '中'), ('', '')]:
            response = self.save({'projectImportanceLevel': importance, 'projectAmountLevel': amount})
            self.assertEqual(response.status_code, 200, response.content)
            expected = {'projectImportanceLevel': importance, 'projectAmountLevel': amount, 'projectLevel': ''}
            self.assertEqual({key: self.data(response)['item']['businessData']['projectInfo'][key]
                              for key in expected}, expected)
            response = self.save({'projectLevel': ''})
            self.assertEqual(response.status_code, 200)
            self.project.refresh_from_db()
            self.assertEqual(project_level_fields(self.project.business_data['projectInfo']), expected)
        self.assertEqual(self.save({'projectLevel': '常规，金额中'}).status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(self.project.business_data['projectInfo']['projectAmountLevel'], '中')

    def test_read_projects_legacy_without_rewriting_or_creating_history(self):
        original = self.project.business_data.copy()
        for importance in ('常规', '特殊', '重要'):
            for amount in ('小', '大'):
                self.project.business_data = {**original, 'projectInfo': {'projectLevel': f'{importance}，金额{amount}'}}
                self.project.save(update_fields=['business_data'])
                response = self.save({'totalArea': None, 'designArea': None, 'projectLevel': f'{importance}，金额{amount}'})
                self.assertEqual(response.status_code, 200)
                info = self.data(response)['item']['businessData']['projectInfo']
                self.assertEqual((info['projectImportanceLevel'], info['projectAmountLevel']), (importance, amount))
                self.project.refresh_from_db()
                self.assertNotIn('projectAmountLevel', self.project.business_data['projectInfo'])
        self.assertEqual(self.project.events.filter(event_type='project_updated').count(), 0)

    def test_conflicting_or_invalid_fields_are_atomic(self):
        before = self.project.business_data
        cases = [
            {'projectImportanceLevel': '自定义'}, {'projectAmountLevel': '特大'},
            {'projectAmountLevel': True}, {'projectImportanceLevel': []},
            {'projectImportanceLevel': '特殊', 'projectAmountLevel': '中', 'projectLevel': '特殊，金额大'},
        ]
        for values in cases:
            response = self.save(values)
            self.assertEqual(response.status_code, 400, response.content)
            self.project.refresh_from_db()
            self.assertEqual(self.project.business_data, before)

    def test_generic_business_data_preserves_partial_grade_and_validates_changes(self):
        self.assertEqual(self.save({'projectImportanceLevel': '重要', 'projectAmountLevel': ''}).status_code, 200)
        self.project.refresh_from_db()
        version = project_draft_version(self.project)
        data = {**self.project.business_data, 'projectInfo': {'totalArea': '24', 'projectLevel': ''}}
        response = views.project_item(self.request('patch', '/', {
            'businessData': data, 'expectedDraftVersion': version,
        }), self.project.id)
        self.assertEqual(response.status_code, 200, response.content)
        self.project.refresh_from_db()
        self.assertEqual(self.project.business_data['projectInfo']['projectImportanceLevel'], '重要')
        bad = {**data, 'projectInfo': {'projectAmountLevel': '任意'}}
        response = views.project_item(self.request('patch', '/', {'businessData': bad}), self.project.id)
        self.assertEqual(response.status_code, 400)
        data['projectInfo'] = {'projectLevel': '常规，金额中'}
        response = views.project_item(self.request('patch', '/', {'businessData': data}), self.project.id)
        self.assertEqual(response.status_code, 409)
        response = views.project_item(self.request('patch', '/', {
            'businessData': data, 'expectedDraftVersion': version,
        }), self.project.id)
        self.assertEqual(response.status_code, 409)

    def test_noop_does_not_create_history_and_crm_amount_never_changes_grading(self):
        parts = {'projectImportanceLevel': '重要', 'projectAmountLevel': '中'}
        self.assertEqual(self.save(parts).status_code, 200)
        self.project.refresh_from_db()
        version = project_draft_version(self.project)
        event_ids = list(self.project.events.values_list('id', flat=True))
        self.assertEqual(self.save(parts).status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(project_draft_version(self.project), version)
        self.assertEqual(list(self.project.events.values_list('id', flat=True)), event_ids)
        self.project.source_crm_id = 'grade-source'
        for amount in ('0', '499999.99', '500000', '1499999.99', '1500000', '9000000'):
            self.project.crm_snapshot = {'amount': amount, 'name': self.project.name}
            fields = {'business_data': self.project.business_data.copy()}
            crm_source.protect_crm_project_fields(self.project, fields)
            self.assertEqual(project_level_fields(fields['business_data']['projectInfo'])['projectAmountLevel'], '中')

    def test_query_summary_groups_csv_and_partial_display_use_same_grade(self):
        self.assertEqual(self.save({'projectImportanceLevel': '特殊', 'projectAmountLevel': '中'}).status_code, 200)
        services.create_project(self.request('post', '/'), {
            'code': 'LEVEL-2', 'name': '部分填写', 'customer': '测试学校', 'service_type': 'presales',
            'business_data': {'projectInfo': {'projectImportanceLevel': '', 'projectAmountLevel': '中'}},
        })
        def query(**params):
            request = self.request('get', '/', query=params)
            crm_source._remember_scope(request, [], synced=True)
            with patch.object(views, 'sync_crm_presales'):
                return presales_project_query(request)
        all_rows = self.data(query())
        self.assertEqual(len(all_rows['options']['projectLevels']), 9)
        self.assertEqual(all_rows['summary']['count'], 2)
        filtered = self.data(query(projectLevel='特殊，金额中', pageSize=1, groupBy='nature'))
        self.assertEqual(filtered['summary']['count'], 1)
        self.assertEqual(filtered['groups'][0]['items'][0]['id'], self.project.id)
        response = query(export='csv', exportProfile='presales-desktop-v2')
        rows = {row['项目名称']: row for row in csv.DictReader(io.StringIO(response.content.decode('utf-8-sig')))}
        self.assertEqual(rows['手选等级项目']['项目等级'], '特殊，金额中')
        self.assertEqual(rows['部分填写']['项目等级'], '重要等级待完善，金额中')
        self.assertEqual(self.data(query(projectLevel='重要，金额中'))['summary']['count'], 0)
