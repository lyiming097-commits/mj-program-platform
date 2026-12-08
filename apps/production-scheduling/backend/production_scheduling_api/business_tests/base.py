"""Isolated local source fixtures; no task or warehouse integration is enabled."""
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4
from django.test import TestCase
from django.urls import resolve
from django.utils import timezone
from rest_framework.test import APIRequestFactory
from ..catalogs.models import Ledger, Item
from ..tasks.models import ProductionSource, SourceProduct
from ..shared.serializers import wire


def organization():
    return ([{'deptId':1,'name':'测试部门','parentDeptId':None}], [
        {'userId':user,'name':user,'rawName':user,'status':'active','accountStatus':'enabled',
         'departmentIds':[1],'departments':[{'deptId':1}]} for user in
        ['manager','manager2','buyer','supervisor','production','outsider']], 10)


PREFIX = "/api/production-scheduling/"

class ProcurementMixin:
    def setUp(self):
        self.factory = APIRequestFactory()
        mock = patch('production_scheduling_api.access.queries.get_auth_organization_snapshot', return_value=organization())
        mock.start(); self.addCleanup(mock.stop)
        self.ledger, _ = Ledger.objects.get_or_create(code='__production_workspace__', defaults={'name':'生产排程','subject_id':'','created_by_user_id':'manager'})
        self.other = Ledger.objects.create(code='OTHER', name='隔离账套二', subject_id='18',created_by_user_id='manager')
        from .process_fixtures import sample_processes, sample_groups
        sample_processes(self.ledger)
        sample_groups(self.ledger)
        self.item = Item.objects.create(code='ITEM-1',name='隔离物料',unit='件',kind='finished',default_supply='make',created_by_user_id='manager')

    @property
    def due(self):
        return (timezone.localdate()+timedelta(days=7)).isoformat()

    def received_task(self):
        task = ProductionSource.objects.create(ledger=self.ledger,number=str(uuid4()),title='隔离生产来源',
            status='running',received_at=timezone.now(),confirmed_delivery_date=self.due,created_by_user_id='manager')
        product = SourceProduct.objects.create(ledger=self.ledger,task=task,line_no=1,item=self.item,item_code=self.item.code,
            item_name=self.item.name,unit='件',quantity='10',supply='make',source_signature='test',created_by_user_id='manager')
        return {'id':str(task.pk),'ledgerId':str(self.ledger.pk),'products':[{'id':str(product.pk)}]}

    def api(self, method, path, data=None, *, user='manager', status=200, actor=None, system_admin=None):
        request = getattr(self.factory,method.lower())('/api/production-scheduling/'+path,data=wire(data or {}),format='json')
        request.auth_user_id=user; request.auth_user_name=user
        request.auth_actor_user_id=actor or user; request.auth_is_proxy=bool(actor and actor!=user)
        request.auth_can_use_system_admin=(user!='outsider') if system_admin is None else system_admin
        match=resolve(request.path); response=match.func(request,**match.kwargs)
        self.assertEqual(response.status_code,status,getattr(response,'data',response))
        import json
        return response.data if hasattr(response,'data') else json.loads(response.content)

    def ctx(self, user='manager', actor=None):
        from ..access.queries import AccessContext
        deps,people,revision=organization()
        return AccessContext(user,actor or user,bool(actor and actor!=user),deps,people,revision)


class ProcurementTests(ProcurementMixin, TestCase):
    pass
