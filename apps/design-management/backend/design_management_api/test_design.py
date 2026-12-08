import json
import tempfile
from datetime import timedelta
from unittest.mock import patch
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, RequestFactory, override_settings
from django.utils import timezone
from . import design
from .models import DesignTask, Drawing, Delivery, DesignAudit, AppPermissionRule
from .permissions import get_request_roles


class DesignWorkflowTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        setting = override_settings(MEDIA_ROOT=self.temp.name)
        setting.enable(); self.addCleanup(setting.disable)
        self.roles = {'coordinator'}
        self.role_patch = patch('design_management_api.design.get_request_roles', side_effect=lambda request: self.roles)
        self.role_patch.start(); self.addCleanup(self.role_patch.stop)
        self.task = DesignTask.objects.create(source_order_id='order-1', source_line_id='line-1', source_version=timezone.now(),
            source={'orderNo': 'TEST-01', 'productName': '定制壳体', 'quantity': '132', 'unit': '件', 'requirements': '按现场尺寸'},
            assignee_id='designer', assignee_name='设计人员')

    def request(self, method='GET', payload=None, *, who='coordinator'):
        request = getattr(self.factory, method.lower())('/api/design-management/tasks', data=json.dumps(payload or {}) if method != 'GET' else {}, content_type='application/json')
        request.auth_user_id = who
        request.auth_user_name = who
        request.auth_actor_user_id = 'operator' if who == 'proxy' else who
        return request

    def action(self, kind, payload=None, who='coordinator'):
        self.task.refresh_from_db()
        return design.action(self.request('POST', payload or {'revision': self.task.revision}, who=who), self.task.pk, kind)

    def upload(self, name='drawing.pdf', data=b'%PDF-1.7 test drawing', who='coordinator'):
        self.task.refresh_from_db()
        req = self.factory.post('/upload', {'revision': self.task.revision, 'file': SimpleUploadedFile(name, data)})
        req.auth_user_id = req.auth_user_name = req.auth_actor_user_id = who
        return design.upload(req, self.task.pk)

    def start_and_deliver(self):
        self.assertEqual(self.action('start').status_code, 200)
        self.assertEqual(self.upload().status_code, 200)
        self.assertEqual(self.action('deliver').status_code, 200)

    def test_complete_requires_current_cycle_delivery_and_restart_keeps_every_version(self):
        self.assertEqual(self.action('complete').status_code, 409)
        self.start_and_deliver()
        self.assertEqual(self.action('complete').status_code, 200)
        file = Drawing.objects.get()
        self.assertEqual(self.action('restart').status_code, 200)
        self.assertEqual(self.action('complete').status_code, 400)
        self.assertTrue(file.file.storage.exists(file.file.name))
        self.assertEqual(Delivery.objects.count(), 1)
        self.assertEqual(self.upload('drawing-v2.pdf').status_code, 200)
        self.assertEqual(self.action('deliver').status_code, 200)
        self.assertEqual(self.action('complete').status_code, 200)
        self.assertEqual(list(Delivery.objects.values_list('version', 'cycle')), [(2, 2), (1, 1)])

    def test_cannot_restart_unfinished_task(self):
        self.assertEqual(self.action('restart').status_code, 409)
        self.assertEqual(self.task.deliveries.count(), 0)

    def test_assigned_designer_object_scope_and_download(self):
        self.start_and_deliver()
        self.roles = {'designer'}
        self.assertEqual(design.item(self.request(who='other'), self.task.pk).status_code, 404)
        file = Drawing.objects.get()
        self.assertEqual(design.download(self.request(who='other'), file.pk).status_code, 404)
        response = design.download(self.request(who='designer'), file.pk)
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment;', response['Content-Disposition'])
        response.file_to_stream.close()
        self.assertEqual(self.action('complete', who='other').status_code, 404)
        self.assertEqual(self.action('complete', who='designer').status_code, 200)

    def test_no_roles_fail_closed(self):
        self.roles = set()
        self.assertEqual(design.collection(self.request()).status_code, 403)
        self.assertEqual(design.item(self.request(), self.task.pk).status_code, 404)
        self.assertEqual(design.directory(self.request()).status_code, 403)

    def test_revision_conflict_preserves_saved_work(self):
        data = {'revision': self.task.revision, 'progressNote': 'first'}
        self.assertEqual(design.item(self.request('PATCH', data), self.task.pk).status_code, 200)
        data['progressNote'] = 'overwrite'
        self.assertEqual(design.item(self.request('PATCH', data), self.task.pk).status_code, 409)
        self.task.refresh_from_db()
        self.assertEqual(self.task.progress_note, 'first')

    def test_designer_cannot_assign_or_set_schedule(self):
        self.roles = {'designer'}
        for data in ({'assigneeId': 'other'}, {'dueDate': '2026-12-10'}):
            response = design.item(self.request('PATCH', {'revision': self.task.revision, **data}, who='designer'), self.task.pk)
            self.assertEqual(response.status_code, 403)
        with patch('design_management_api.design.designers', return_value=[]):
            self.roles = {'coordinator'}
            response = design.item(self.request('PATCH', {'revision': self.task.revision, 'assigneeId': 'disabled'}), self.task.pk)
            self.assertEqual(response.status_code, 400)

    def test_pending_must_have_assignee_to_start(self):
        self.task.assignee_id = ''; self.task.save()
        self.assertEqual(self.action('start').status_code, 400)

    def test_delivery_note_save_and_completion_lock(self):
        response = design.item(self.request('PATCH', {'revision': self.task.revision, 'deliveryNote': '尺寸复核'}), self.task.pk)
        self.assertEqual(response.status_code, 200)
        self.task.refresh_from_db(); self.assertEqual(self.task.delivery_note, '尺寸复核')
        self.start_and_deliver(); self.assertEqual(self.action('complete').status_code, 200)
        self.task.refresh_from_db()
        response = design.item(self.request('PATCH', {'revision': self.task.revision, 'progressNote': 'overwrite'}), self.task.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.task.delivery_note, '')
        self.assertEqual(Delivery.objects.get().note, '尺寸复核')
        event = DesignAudit.objects.get(action='save')
        self.assertEqual(event.detail['before']['deliveryNote'], '')
        self.assertEqual(event.detail['after']['deliveryNote'], '尺寸复核')

    def test_delivery_note_can_be_explicitly_overridden(self):
        self.task.delivery_note = '已保存说明'; self.task.save()
        self.action('start'); self.upload(); self.task.refresh_from_db()
        response = self.action('deliver', {'revision': self.task.revision, 'note': ''})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Delivery.objects.get().note, '')

    def test_pagination_clamps_outdated_and_huge_pages(self):
        for value in ('2', '999999999999999999999999999999999999'):
            request = self.request(); request.GET = {'page': value}
            response = design.collection(request)
            self.assertEqual(response.status_code, 200)
            data = json.loads(response.content)
            self.assertEqual(data['page'], 1)
            self.assertEqual(len(data['items']), 1)
        request.GET = {'page': '999999999999999999999999999999999999', 'status': 'completed'}
        data = json.loads(design.collection(request).content)
        self.assertEqual((data['page'], data['items']), (1, []))

    def test_upload_storage_failure_does_not_advance_task(self):
        self.action('start'); self.task.refresh_from_db()
        revision = self.task.revision
        storage = Drawing._meta.get_field('file').storage
        with self.assertLogs('design_management_api.design', level='ERROR'), patch.object(storage, 'save', side_effect=OSError('disk unavailable')):
            response = self.upload()
        self.assertEqual(response.status_code, 503)
        self.task.refresh_from_db()
        self.assertEqual(self.task.revision, revision)
        self.assertEqual(Drawing.objects.count(), 0)
        self.assertFalse(self.task.events.filter(action='upload').exists())

    def test_upload_rollback_cleans_file_and_keeps_original_error(self):
        self.action('start'); self.task.refresh_from_db()
        revision = self.task.revision
        with patch('design_management_api.design.audit', side_effect=RuntimeError('audit failed')):
            with self.assertRaisesRegex(RuntimeError, 'audit failed'):
                self.upload()
        self.assertEqual(Drawing.objects.count(), 0)
        self.task.refresh_from_db(); self.assertEqual(self.task.revision, revision)
        from pathlib import Path
        self.assertFalse(any(path.is_file() for path in Path(self.temp.name).rglob('*')))
        storage = Drawing._meta.get_field('file').storage
        with patch('design_management_api.design.audit', side_effect=RuntimeError('original error')):
            with patch.object(storage, 'delete', side_effect=OSError('cleanup failed')):
                with self.assertLogs('design_management_api.design', level='ERROR'), self.assertRaisesRegex(RuntimeError, 'original error'):
                    self.upload()
        self.assertEqual(Drawing.objects.count(), 0)

    def test_committed_removal_succeeds_even_if_storage_cleanup_fails(self):
        self.action('start'); self.upload(); self.task.refresh_from_db()
        file = Drawing.objects.get()
        with patch.object(file.file.storage, 'delete', side_effect=OSError('disk unavailable')):
            with self.assertLogs(level='ERROR'), self.captureOnCommitCallbacks(execute=True):
                response = design.remove_drawing(self.request('POST', {'revision': self.task.revision}), self.task.pk, file.pk)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Drawing.objects.filter(pk=file.pk).exists())
        self.assertEqual(design.download(self.request(), file.pk).status_code, 404)

    def test_upload_validation_and_delivered_file_immutability(self):
        self.assertEqual(self.upload().status_code, 409)
        self.action('start')
        for name, data in [('danger.html', b'<script>'), ('empty.pdf', b'')]:
            self.assertEqual(self.upload(name, data).status_code, 400)
        self.assertEqual(self.upload().status_code, 200)
        file = Drawing.objects.get()
        self.assertNotIn('.pdf', file.file.name)
        self.assertEqual(len(file.sha256), 64)
        self.action('deliver'); self.task.refresh_from_db()
        response = design.remove_drawing(self.request('POST', {'revision': self.task.revision}), self.task.pk, file.pk)
        self.assertEqual(response.status_code, 409)
        self.assertTrue(Drawing.objects.filter(pk=file.pk).exists())

    def test_draft_removal_and_file_cleanup_after_commit(self):
        self.action('start'); self.upload(); self.task.refresh_from_db()
        file = Drawing.objects.get(); path = file.file.name
        with self.captureOnCommitCallbacks(execute=True):
            response = design.remove_drawing(self.request('POST', {'revision': self.task.revision}), self.task.pk, file.pk)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(file.file.storage.exists(path))
        self.assertEqual(Drawing.objects.count(), 0)

    def test_unpublished_drawings_prevent_completion(self):
        self.start_and_deliver(); self.upload('unreleased.pdf')
        self.assertEqual(self.action('complete').status_code, 400)

    def test_audit_keeps_effective_and_proxy_actor(self):
        self.action('start', who='proxy')
        event = DesignAudit.objects.get(action='start')
        self.assertEqual((event.user_id, event.actor_id), ('proxy', 'operator'))

    def test_pending_source_blocks_delivery_and_requires_coordinator(self):
        self.start_and_deliver()
        self.task.refresh_from_db(); self.task.pending_source = {**self.task.source, 'requirements': 'new'}
        self.task.pending_version = self.task.source_version + timedelta(seconds=1); self.task.save()
        self.assertEqual(self.action('complete').status_code, 409)
        self.roles = {'designer'}
        self.assertEqual(self.action('accept-source', who='designer').status_code, 403)
        self.roles = {'coordinator'}
        self.assertEqual(self.action('accept-source').status_code, 200)
        self.task.refresh_from_db()
        self.assertEqual(self.task.cycle, 2)
        self.assertEqual(self.task.source['requirements'], 'new')
        self.assertEqual(self.action('complete').status_code, 400)
        self.assertEqual(Delivery.objects.get().source_snapshot['requirements'], '按现场尺寸')

    def test_search_and_status_counts_are_scoped(self):
        DesignTask.objects.create(source_order_id='private', source_line_id='line', source_version=timezone.now(), source={'productName':'private'}, assignee_id='other')
        self.roles = {'designer'}
        request = self.request(who='designer')
        response = json.loads(design.collection(request).content)
        self.assertEqual(response['total'], 1)
        self.assertEqual(response['counts'], {'pending': 1})


class CommerceIntakeTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.version = timezone.now()
        self.auth = patch('design_management_api.transport.authorize', return_value='production-order-new-backend')
        self.auth.start(); self.addCleanup(self.auth.stop)
        self.payload = {'orderId': 'order', 'sourceVersion': self.version.isoformat(), 'userId': 'commerce', 'actorId': 'proxy-actor',
            'items': [{'lineId':'stable-line', 'productName':'定制产品', 'quantity':'132', 'requirements':'第一版'}]}

    def send(self):
        return design.commerce(self.factory.post('/api/design-management/internal/commerce', json.dumps(self.payload), content_type='application/json'))

    def test_retry_is_idempotent_and_change_is_explicit(self):
        self.assertEqual(self.send().status_code, 200)
        task = DesignTask.objects.get()
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(DesignTask.objects.count(), 1)
        self.assertEqual(DesignAudit.objects.count(), 1)
        self.payload['sourceVersion'] = (self.version + timedelta(seconds=1)).isoformat()
        self.payload['items'][0]['requirements'] = '第二版'
        self.assertEqual(self.send().status_code, 200)
        task.refresh_from_db()
        self.assertEqual(task.source['requirements'], '第一版')
        self.assertEqual(task.pending_source['requirements'], '第二版')
        self.assertEqual(task.status, 'pending')

    def test_stale_or_same_version_different_content_rejected(self):
        self.send()
        self.payload['items'][0]['requirements'] = 'different'
        self.assertEqual(self.send().status_code, 409)
        self.payload['sourceVersion'] = (self.version - timedelta(seconds=1)).isoformat()
        self.assertEqual(self.send().status_code, 409)
        self.assertFalse(DesignTask.objects.get().pending_source)

    def test_batch_validation_atomic_and_unique_line_identity(self):
        self.payload['items'].append({'lineId':'bad', 'productName':'invalid', 'quantity':'NaN'})
        self.assertEqual(self.send().status_code, 400)
        self.assertEqual(DesignTask.objects.count(), 0)
        self.payload['items'][1] = self.payload['items'][0].copy()
        self.assertEqual(self.send().status_code, 400)
        self.assertEqual(DesignTask.objects.count(), 0)

    def test_revert_clears_pending_without_changing_design(self):
        self.send()
        self.payload['sourceVersion'] = (self.version + timedelta(seconds=1)).isoformat()
        self.payload['items'][0]['requirements'] = '第二版'; self.send()
        self.payload['sourceVersion'] = (self.version + timedelta(seconds=2)).isoformat()
        self.payload['items'][0]['requirements'] = '第一版'; self.send()
        task = DesignTask.objects.get()
        self.assertFalse(task.pending_source)
        self.assertEqual(task.source_version, self.version + timedelta(seconds=2))

    def test_internal_api_denies_unverified_service(self):
        self.auth.stop()
        response = self.client.post('/api/design-management/internal/commerce', self.payload, content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get('/api/design-management/internal/commerce/extra').status_code, 401)


class DesignRoleTests(TestCase):
    @patch('design_management_api.permissions.get_auth_user_department_scope', return_value={'directDepartmentIds': {'10'}, 'ancestorDepartmentIds': {'10','1'}})
    def test_multi_roles_exclusions_and_proxy_actor_is_not_inherited(self, scope):
        AppPermissionRule.objects.create(permission='designer', scope_type='departmentSub', target_id='1')
        AppPermissionRule.objects.create(permission='coordinator', scope_type='employee', target_id='person')
        AppPermissionRule.objects.create(permission='designer', scope_type='excludedEmployee', target_id='person')
        req = RequestFactory().get('/'); req.auth_user_id='person'; req.auth_actor_user_id='admin'; req.auth_can_use_system_admin=False
        self.assertEqual(get_request_roles(req), {'coordinator'})
        req.auth_user_id='other'
        self.assertEqual(get_request_roles(req), {'designer'})

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, connections, close_old_connections
from django.test import TransactionTestCase


@skipUnless(connection.vendor == 'postgresql', 'task row locks require PostgreSQL')
class DesignConcurrencyTests(TransactionTestCase):
    def race(self, fn):
        barrier = Barrier(2)
        def worker(index):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return fn(index)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(worker, (1, 2)))

    @patch('design_management_api.design.get_request_roles', return_value={'coordinator'})
    def test_same_revision_allows_only_one_writer(self, _roles):
        task = DesignTask.objects.create(source_order_id='o', source_line_id='l', source_version=timezone.now(), source={'productName':'P'})
        def save(index):
            req = RequestFactory().patch('/tasks', json.dumps({'revision':1,'progressNote':f'writer-{index}'}), content_type='application/json')
            req.auth_user_id = req.auth_user_name = req.auth_actor_user_id = 'coordinator'
            return design.item(req, task.pk).status_code
        self.assertEqual(sorted(self.race(save)), [200, 409])
        task.refresh_from_db()
        self.assertEqual(task.revision, 2)
        self.assertEqual(task.events.count(), 1)

    @patch('design_management_api.transport.authorize', return_value='production-order-new-backend')
    def test_simultaneous_retry_creates_one_task_and_one_receipt(self, _auth):
        payload = {'orderId':'o','sourceVersion':timezone.now().isoformat(),'userId':'commerce','items':[{'lineId':'l','productName':'P','quantity':'1'}]}
        def send(_index):
            return design.commerce(RequestFactory().post('/internal', json.dumps(payload), content_type='application/json')).status_code
        self.assertEqual(self.race(send), [200, 200])
        self.assertEqual(DesignTask.objects.count(), 1)
        self.assertEqual(DesignAudit.objects.count(), 1)

class DesignDirectoryTests(TestCase):
    @patch('design_management_api.design.get_auth_organization_snapshot')
    def test_directory_uses_one_snapshot_and_respects_ancestors_exclusions_and_active_status(self, snapshot):
        snapshot.return_value=([{'id':'1'},{'id':'2','parentDeptId':'1'}],[
            {'id':'allowed','name':'工程师','departmentIds':['2'],'status':'active','accountStatus':'enabled'},
            {'id':'excluded','departmentIds':['2'],'status':'active','accountStatus':'enabled'},
            {'id':'disabled','departmentIds':['2'],'status':'active','accountStatus':'disabled'},
            {'id':'other','departmentIds':['9'],'status':'active','accountStatus':'enabled'}],1)
        AppPermissionRule.objects.create(permission='designer',scope_type='departmentSub',target_id='1')
        AppPermissionRule.objects.create(permission='designer',scope_type='excludedEmployee',target_id='excluded')
        self.assertEqual([row['id'] for row in design.designers()], ['allowed'])
        snapshot.assert_called_once()
