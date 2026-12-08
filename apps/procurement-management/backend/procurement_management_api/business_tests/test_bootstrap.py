from unittest.mock import patch
from .base import ProcurementTests, organization
from ..access.models import BusinessRoleRule
from ..workbench.models import UserWorkspacePreference
from ..org_client import AuthOrgClientError


class BootstrapTests(ProcurementTests):
    def test_compact_payload_matches_legacy_and_one_live_context(self):
        UserWorkspacePreference.objects.create(user_id='buyer',workspace='procurement',configuration={'ledgerId':str(self.other.pk)},created_by_user_id='buyer')
        with patch('procurement_management_api.access.queries.get_auth_organization_snapshot',return_value=organization()) as directory:
            data=self.api('get','bootstrap',user='buyer')
        self.assertEqual(directory.call_count,1)
        self.assertEqual(data['access'],self.api('get','access/me',user='buyer'))
        self.assertEqual({r['id'] for r in data['ledgers']},{str(self.ledger.pk),str(self.other.pk)})
        self.assertEqual(len(data['preferences']),1)
        self.assertFalse(data['session']['canManageApp'])
        self.assertFalse(any(k in data for k in ['employees','items','tasks','purchases','departments']))

    def test_proxy_revocation_and_inactive_identity_do_not_reuse_authorization(self):
        data=self.api('get','bootstrap',user='buyer',actor='manager')
        self.assertEqual(data['access']['roles'],['purchaser'])
        self.assertTrue(data['session']['isProxying'])
        self.assertFalse(data['session']['canManageApp'])
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        data=self.api('get','bootstrap',user='buyer',actor='manager')
        self.assertEqual(data['access']['roles'],[])
        self.assertEqual(data['ledgers'],[])
        deps,people,rev=organization()
        with patch('procurement_management_api.access.queries.get_auth_organization_snapshot',return_value=(deps,[p for p in people if p['userId']!='buyer'],rev+1)):
            self.api('get','bootstrap',user='buyer',status=403)

    def test_no_ledgers_keeps_session_and_preferences(self):
        self.ledger.enabled=False;self.ledger.save()
        self.other.enabled=False;self.other.save()
        data=self.api('get','bootstrap',user='buyer')
        self.assertEqual(data['ledgers'],[])
        self.assertEqual(data['session']['userId'],'buyer')

    def test_directory_failure_does_not_serve_previous_authorization(self):
        self.api('get','bootstrap',user='buyer')
        with patch('procurement_management_api.access.queries.get_auth_organization_snapshot',side_effect=AuthOrgClientError('组织目录不可用')):
            data=self.api('get','bootstrap',user='buyer',status=503)
        self.assertEqual(data['code'],'AUTH_ORG_UNAVAILABLE')
        self.assertNotIn('access',data)
