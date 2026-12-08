from copy import deepcopy
from unittest.mock import patch
from .base import ProcurementTests, organization
from .. import org_client
from ..access.models import BusinessRoleRule

class OrgContextCacheTests(ProcurementTests):
    def setUp(self):
        super().setUp();self.org_patch.stop();org_client._snapshots.clear()
        self.departments,self.employees,self.revision=organization();self.calls=[]
        def remote(path,payload):
            self.calls.append((path,payload.copy()))
            rows=self.departments if path.startswith('departments') else self.employees
            offset=payload.get('offset',0);limit=payload.get('limit',100)
            return dict(ok=True,orgRevision=self.revision,total=len(rows),items=deepcopy(rows[offset:offset+limit]))
        self.remote=patch.object(org_client,'_post',side_effect=remote);self.remote.start();self.addCleanup(self.remote.stop)
    def test_cached_directory_does_not_cache_business_grants_or_proxy_identity(self):
        self.assertTrue(self.api('get','access/me',user='buyer')['capabilities']['canUseBusiness'])
        self.assertEqual(len(self.calls),3)
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        data=self.api('get','access/me',user='buyer',actor='manager')
        self.assertEqual(data['roles'],[]);self.assertEqual(len(self.calls),4)
        self.api('post','purchase-followup/query',{},user='buyer',actor='manager',status=403)
        self.assertEqual(self.calls[-1][1]['limit'],1)
    def test_department_moves_and_disabled_employees_apply_at_new_revision(self):
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        BusinessRoleRule.objects.create(role='purchaser',scope_type='department',target_id='2',target_name='采购部',created_by_user_id='manager')
        self.assertTrue(self.api('get','access/me',user='buyer')['capabilities']['canUseBusiness'])
        employee=next(e for e in self.employees if e['userId']=='buyer')
        employee.update(departmentIds=[3],departments=[{'deptId':3}]);self.revision+=1
        self.assertFalse(self.api('get','access/me',user='buyer')['capabilities']['canUseBusiness'])
        employee.update(status='inactive',accountStatus='disabled');self.revision+=1
        self.api('get','access/me',user='buyer',status=403)
        with patch.object(org_client,'_post',side_effect=org_client.AuthOrgClientError('offline')):
            self.api('get','access/me',user='manager',status=503)
