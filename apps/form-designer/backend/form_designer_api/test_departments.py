import json
from unittest.mock import patch

from django.test import TestCase

from .errors import HTTPException
from .services import condition_matches
from . import test_basic_access as basic


class DepartmentFieldTests(TestCase):
    get = basic.BasicAccessTests.get
    write = basic.BasicAccessTests.write
    save_workflow = basic.BasicAccessTests.save_workflow
    act_as = basic.BasicAccessTests.act_as

    def setUp(self):
        basic.BasicAccessTests.setUp(self)
        self.client.defaults['HTTP_X_APPROVAL_DEPARTMENT_VALUES'] = 'reference'
        self.departments += [
            {'deptId': 'empty', 'name': '空部门', 'parentDeptId': 'company', 'pinyin': 'kongbumen', 'pinyinInitials': 'kbm', 'managerUserId': 'private'},
            {'deptId': 'other-team', 'name': '研发', 'parentDeptId': 'empty'},
        ]
        snapshot = patch('form_designer_api.departments.organization_snapshot', side_effect=lambda: (self.departments, self.employees, 42))
        snapshot.start()
        self.addCleanup(snapshot.stop)
        self.form['fields'].append({'id': 'dept', 'type': 'department', 'label': '申请部门', 'required': True})
        self.save_workflow()

    def start_department(self, value):
        return self.write('workflows/basic-flow/runs', {'values': {'reason': '部门测试', 'dept': value}, 'expectedVersion': 1})

    def test_member_directory_is_complete_minimal_and_requires_login(self):
        response = self.get('departments/directory')
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertEqual(data['orgRevision'], 42)
        self.assertEqual(len(data['items']), 4)
        empty = next(row for row in data['items'] if row['deptId'] == 'empty')
        self.assertEqual(empty['departmentPathText'], '公司 / 空部门')
        self.assertEqual(empty['pinyinInitials'], 'kbm')
        self.assertNotIn('managerUserId', empty)
        self.assertEqual(self.client.get('/api/form-designer/departments/directory').status_code, 401)
        self.assertEqual(self.get('permissions/directory').status_code, 403)
        with patch('form_designer_api.departments.organization_snapshot', side_effect=HTTPException(503, '目录暂不可用')):
            self.assertEqual(self.get('departments/directory').status_code, 503)

    def test_submit_persists_authoritative_id_and_name_and_old_text_remains(self):
        result = self.start_department({'deptId': 'empty', 'name': '伪造名称', 'departmentPathText': '伪造路径'})
        self.assertEqual(result.status_code, 201, result.content)
        detail = self.get('approval-records/' + result.json()['id']).json()
        self.assertEqual(detail['values']['dept'], {'deptId': 'empty', 'name': '空部门', 'departmentPathText': '公司 / 空部门'})
        for value in [{'deptId': 'deleted', 'name': '已删除'}, {}, 7, ['empty'], '']:
            self.assertEqual(self.start_department(value).status_code, 422, value)
        legacy = self.start_department('历史手填部门')
        self.assertEqual(legacy.status_code, 201, legacy.content)
        self.assertEqual(self.get('approval-records/' + legacy.json()['id']).json()['values']['dept'], '历史手填部门')

    def test_task_can_change_department_and_keep_removed_snapshot(self):
        result = self.start_department({'deptId': 'empty'})
        self.assertEqual(result.status_code, 201, result.content)
        run = result.json()
        self.act_as('reviewer')
        task = run['tasks'][0]
        response = self.write(f"tasks/{run['id']}/{task['id']}/action", {'action': 'agree', 'values': {'dept': {'deptId': 'other-team', 'name': 'wrong'}}})
        self.assertEqual(response.status_code, 200, response.content)
        value = self.get('approval-records/' + run['id']).json()['values']['dept']
        self.assertEqual(value['departmentPathText'], '公司 / 空部门 / 研发')
        self.departments = [row for row in self.departments if row['deptId'] != 'other-team']
        self.act_as('executor')
        response = self.write(f"tasks/{run['id']}/{run['tasks'][1]['id']}/action", {'action': 'complete', 'values': {'dept': value}})
        self.assertEqual(response.status_code, 200, response.content)

    def test_condition_identity_handles_duplicate_names_and_legacy_rules(self):
        fields = {'dept': {'type': 'department'}}
        actual = {'dept': {'deptId': 'team', 'name': '研发'}}
        def matches(expected, op='eq'):
            return condition_matches({'fieldId': 'dept', 'operator': op, 'value': expected}, actual, fields)
        self.assertTrue(matches({'deptId': 'team', 'name': '已更名'}))
        self.assertFalse(matches({'deptId': 'other-team', 'name': '研发'}))
        self.assertTrue(matches('研发'))
        self.assertTrue(matches('研', 'contains'))
        self.assertFalse(matches('', 'empty'))
        self.assertTrue(matches('', 'not_empty'))

    def test_readonly_default_ignores_client_department(self):
        self.form['fields'][-1]['defaultValue'] = {'deptId': 'empty', 'name': '旧名称'}
        self.workflow['publishedSnapshot']['applicantFieldPermissions'].append({'fieldId': 'dept', 'permission': 'readonly'})
        self.save_workflow()
        response = self.start_department({'deptId': 'other-team', 'name': '研发'})
        self.assertEqual(response.status_code, 201, response.content)
        value = self.get('approval-records/' + response.json()['id']).json()['values']['dept']
        self.assertEqual(value['deptId'], 'empty')
        self.assertEqual(value['name'], '空部门')

    def test_old_client_can_process_readonly_department_without_changing_it(self):
        self.workflow['nodes'][1]['fieldPermissions'] = [{'fieldId': 'dept', 'permission': 'readonly'}]
        self.save_workflow()
        response = self.start_department({'deptId': 'empty', 'name': '空部门'})
        self.assertEqual(response.status_code, 201, response.content)
        run = response.json()
        self.act_as('reviewer')
        self.client.defaults['HTTP_X_APPROVAL_DEPARTMENT_VALUES'] = ''
        path = f"tasks/{run['id']}/{run['tasks'][0]['id']}/action"
        self.assertEqual(self.write(path, {'action': 'agree', 'values': {'dept': '研发'}}).status_code, 403)
        response = self.write(path, {'action': 'agree', 'values': {'dept': '空部门'}})
        self.assertEqual(response.status_code, 200, response.content)

    def test_admin_record_edit_uses_same_department_value_contract(self):
        from .models import Form
        Form.objects.filter(pk=self.form['id']).update(schema_json=json.dumps(self.form))
        self.act_as('member', system_admin=True)
        payload = {'title': '部门数据记录', 'applicant': '成员', 'values': {'dept': {'deptId': 'empty', 'name': '错误名称'}}}
        response = self.write('forms/basic-form/records', payload)
        self.assertEqual(response.status_code, 201, response.content)
        saved = response.json()
        self.assertEqual(saved['values']['dept']['name'], '空部门')
        payload['values'] = {'dept': {'deptId': 'team', 'name': '研发'}}
        response = self.write(f"forms/basic-form/records/{saved['id']}", payload, method='put')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['values']['dept']['departmentPathText'], '公司 / 研发')

    def test_older_frontend_reads_names_and_unchanged_edits_keep_bound_ids(self):
        from .departments import legacy_department_payload, preserve_department_references
        response = self.start_department({'deptId': 'empty', 'name': '空部门'})
        self.assertEqual(response.status_code, 201, response.content)
        record_id = response.json()['id']
        self.client.defaults['HTTP_X_APPROVAL_DEPARTMENT_VALUES'] = ''
        self.assertEqual(self.get('approval-records/' + record_id).json()['values']['dept'], '空部门')
        original = {'fields': [{'id': 'dept', 'defaultValue': {'deptId': 'empty', 'name': '空部门'}}],
                    'nodes': [{'id': 'cond', 'branches': [{'id': 'b1', 'value': {'deptId': 'team', 'name': '研发'}}]}]}
        legacy = legacy_department_payload(original)
        self.assertEqual(legacy['fields'][0]['defaultValue'], '空部门')
        self.assertEqual(legacy['nodes'][0]['branches'][0]['value'], '研发')
        self.assertEqual(preserve_department_references(original, legacy), original)
        legacy['fields'][0]['defaultValue'] = '改为手填'
        self.assertEqual(preserve_department_references(original, legacy)['fields'][0]['defaultValue'], '改为手填')
        self.assertEqual(self.get('departments/directory').json()['items'][0]['deptId'], 'company')
