from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from datetime import timedelta
from django.db import close_old_connections,connection
from django.test import TransactionTestCase,skipUnlessDBFeature
from django.utils import timezone
from .base import ProcurementMixin
from ..process_materials.models import ProcessMaterial,ProcessMaterialSyncState as State,ProcessMaterialSyncRun as Run
from ..process_materials.sync import enqueue,claim,tick
from .test_process_material_sync import Feed,raw


@skipUnlessDBFeature('has_select_for_update')
class MaterialConcurrencyTests(ProcurementMixin,TransactionTestCase):
    def concurrent(self,func):
        gate=Barrier(2)
        def call(i):
            close_old_connections();gate.wait()
            try:return func(i)
            finally:connection.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(call,range(2)))

    def test_two_workers_cannot_claim_same_run(self):
        enqueue('manager',uuid4())
        results=self.concurrent(lambda _:claim())
        self.assertEqual(sum(x is not None for x in results),1)
        self.assertEqual(Run.objects.count(),1)

    def test_manual_and_automatic_requests_coalesce(self):
        State.objects.create(key='archive')
        results=self.concurrent(lambda _:enqueue('manager',uuid4()).pk)
        self.assertEqual(results[0],results[1]);self.assertEqual(Run.objects.count(),1)

    def test_unit_confirmation_serializes_with_source_update(self):
        self.assertEqual(tick(Feed([raw(1,unit='')])).status,'succeeded')
        row=ProcessMaterial.objects.get()
        def confirm(i):
            # View requests retain real per-request version and authorization checks.
            response=self.factory.put('/api/production-scheduling/settings/process-materials/archive:1/unit',
                {'expectedVersion':row.row_version,'unit':'件'},format='json')
            response.auth_user_id='manager';response.auth_user_name='manager'
            response.auth_actor_user_id='manager';response.auth_is_proxy=False;response.auth_can_use_system_admin=True
            from ..process_materials.views import Unit
            return Unit.as_view()(response,key='archive:1').status_code
        self.assertEqual(sorted(self.concurrent(confirm)),[200,409])

    def test_source_sync_and_manual_unit_confirmation_cannot_silently_overwrite_each_other(self):
        first=raw(1,unit='')
        self.assertEqual(tick(Feed([first])).status,'succeeded')
        row=ProcessMaterial.objects.get()
        changed={**first,'unit':'件','updatedAt':(timezone.now()-timedelta(minutes=30)).isoformat()}
        State.objects.update(next_attempt_at=None)
        # Let the view expose its actual status: whichever obtains the shared lock
        # first must leave either an explicit review or a visible version conflict.
        def concurrent_update(i):
            if i==0:
                return tick(Feed([changed],until=timezone.now()-timedelta(minutes=10))).status
            request=self.factory.put('/api/production-scheduling/settings/process-materials/archive:1/unit',
                {'expectedVersion':row.row_version,'unit':'套'},format='json')
            request.auth_user_id='manager';request.auth_user_name='manager'
            request.auth_actor_user_id='manager';request.auth_is_proxy=False;request.auth_can_use_system_admin=True
            from ..process_materials.views import Unit
            return Unit.as_view()(request,key='archive:1').status_code
        results=self.concurrent(concurrent_update)
        self.assertEqual(results[0],'succeeded');self.assertIn(results[1],[200,409])
        row.refresh_from_db()
        self.assertEqual(row.source_unit,'件')
        if results[1]==200:
            self.assertTrue(row.needs_review);self.assertEqual(row.item.unit,'套')
        else:
            self.assertFalse(row.needs_review);self.assertEqual(row.item.unit,'件')
