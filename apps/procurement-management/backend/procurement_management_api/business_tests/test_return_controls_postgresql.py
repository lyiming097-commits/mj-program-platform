from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4
from django.db import connection, close_old_connections, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone
from .base import ProcurementMixin
from ..supplier_relations.return_services import save_control, followup
from ..supplier_relations.return_serializers import ReturnInput
from ..supplier_relations.models import SupplierAgreement, ReturnControlMaterial, ReturnControlFollowup
from ..shared.errors import DomainError

@skipUnless(connection.vendor=='postgresql','Requires isolated PostgreSQL')
class ReturnControlsPostgreSQLTests(ProcurementMixin,TransactionTestCase):
    def ctx(self):
        from ..access.queries import context
        request=self.factory.get('/');request.auth_user_id='buyer';request.auth_actor_user_id='manager';request.auth_is_proxy=True;request.auth_can_use_system_admin=False
        return context(request)
    def payload(self,**changes):
        serializer=ReturnInput(data={'operationId':str(uuid4()),'supplierId':str(self.profile.supplier_id),'returnCategory':'mould',
            'itemName':'并发模具','quantityLimit':'20','ownerUserId':'buyer','effectiveFrom':timezone.localdate().isoformat(),
            'materialIds':[str(self.item.pk)],**changes});serializer.is_valid(raise_exception=True);return serializer.validated_data
    def race(self,callbacks):
        barrier=Barrier(len(callbacks))
        def run(callback):
            close_old_connections()
            try:barrier.wait(timeout=10);return callback()
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:return list(pool.map(run,callbacks))
    def test_same_operation_once_and_conflict_whole_transaction(self):
        ctx=self.ctx();data=self.payload();results=self.race([lambda:save_control(ctx,data),lambda:save_control(ctx,data)])
        self.assertEqual(results[0],results[1]);self.assertEqual(SupplierAgreement.objects.count(),1);self.assertEqual(ReturnControlMaterial.objects.count(),1)
        data2={**data,'itemName':'不同内容'}
        with self.assertRaises(DomainError):save_control(ctx,data2)
    def test_concurrent_edits_only_one_version_wins(self):
        ctx=self.ctx();row=save_control(ctx,self.payload())
        def update(label):
            try:return save_control(ctx,self.payload(itemName=label),row['id'])
            except DomainError as exc:return exc.code
        results=self.race([lambda:update('编辑甲'),lambda:update('编辑乙')])
        self.assertEqual(sum(x=='VERSION_CONFLICT' for x in results),1)
        self.assertEqual(SupplierAgreement.objects.get(pk=row['id']).row_version,2)
        self.assertEqual(ReturnControlFollowup.objects.count(),1)
    def test_mid_write_failure_rolls_back_agreement_materials_and_audit(self):
        ctx=self.ctx()
        with patch('procurement_management_api.supplier_relations.return_services.log',side_effect=RuntimeError('injected mid transaction')):
            with self.assertRaises(RuntimeError):save_control(ctx,self.payload())
        self.assertEqual(SupplierAgreement.objects.count(),0);self.assertEqual(ReturnControlMaterial.objects.count(),0)
    def test_export_read_only_snapshot_releases_on_response_close(self):
        from django.urls import resolve
        save_control(self.ctx(),self.payload())
        request=self.factory.get('/api/procurement-management/supplier-relations/return-controls/export')
        request.auth_user_id='buyer';request.auth_actor_user_id='buyer';request.auth_is_proxy=False;request.auth_can_use_system_admin=False
        match=resolve(request.path);response=match.func(request,**match.kwargs)
        self.assertEqual(response.status_code,200);self.assertFalse(connection.in_atomic_block)
        response.close();self.assertFalse(connection.in_atomic_block)
        with connection.cursor() as cursor:
            cursor.execute('SHOW transaction_read_only');self.assertEqual(cursor.fetchone()[0],'off')
