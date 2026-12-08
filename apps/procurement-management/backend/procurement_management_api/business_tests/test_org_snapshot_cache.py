from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from unittest.mock import patch
from django.test import SimpleTestCase
from .. import org_client as client

class OrgSnapshotCacheTests(SimpleTestCase):
    def setUp(self):
        client._snapshots.clear()
        self.revision=7;self.calls=[];self.lock=Lock()
    def remote(self,path,payload):
        with self.lock:
            self.calls.append((path,payload.copy()))
        items=[{'deptId':'d','name':'采购部'}] if path.startswith('departments') else [{'userId':'u','status':'active','departmentIds':['d']}]
        return dict(ok=True,orgRevision=self.revision,items=items,total=1)
    def test_hits_still_probe_and_return_deep_copies_changes_rebuild(self):
        with patch.object(client,'_post',side_effect=self.remote):
            first=client.get_auth_organization_snapshot();first[1][0]['departmentIds'].append('foreign')
            second=client.get_auth_organization_snapshot()
            self.assertEqual(second[1][0]['departmentIds'],['d'])
            self.assertEqual(len(self.calls),4)
            self.assertEqual(self.calls[-1][1]['limit'],1)
            self.revision=8
            self.assertEqual(client.get_auth_organization_snapshot()[2],8)
            self.assertEqual(len(self.calls),7)
            self.assertEqual(len(client._snapshots),1)
    def test_probe_and_rebuild_fail_closed(self):
        with patch.object(client,'_post',side_effect=self.remote):
            client.get_auth_organization_snapshot()
        with patch.object(client,'_post',side_effect=client.AuthOrgClientError('offline')):
            with self.assertRaises(client.AuthOrgClientError):client.get_auth_organization_snapshot()
        self.revision=8
        def failure(path,payload):
            if path.startswith('users'):raise client.AuthOrgClientError('users offline')
            return self.remote(path,payload)
        with patch.object(client,'_post',side_effect=failure):
            with self.assertRaises(client.AuthOrgClientError):client.get_auth_organization_snapshot()
    def test_concurrent_rebuild_is_coalesced_and_identity_isolated(self):
        with patch.object(client,'_post',side_effect=self.remote):
            with ThreadPoolExecutor(max_workers=8) as pool:
                results=list(pool.map(lambda _:client.get_auth_organization_snapshot(),range(8)))
            self.assertEqual(len(self.calls),10) # eight live probes, one directory pair
            self.assertEqual(len(results),8)
            with patch.object(client,'_service_name',return_value='different-service'):
                client.get_auth_organization_snapshot()
            self.assertEqual(len(self.calls),13)
    def test_version_changes_retry_three_times_without_caching_partial_data(self):
        def changing(path,payload):
            data=self.remote(path,payload)
            if path.startswith('users'):data['orgRevision']+=1
            return data
        with patch.object(client,'_post',side_effect=changing):
            with self.assertRaises(client.AuthOrgClientError):client.get_auth_organization_snapshot()
        self.assertEqual(len(self.calls),9)
        self.assertFalse(client._snapshots)
