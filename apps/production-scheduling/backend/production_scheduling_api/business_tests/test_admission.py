from unittest.mock import patch
from uuid import uuid4
from django.test import TestCase,RequestFactory,override_settings
from django.http import JsonResponse
from ..platform import WhitelistMiddleware
from ..org_client import AuthOrgClientError
from ..models import AppPermissionRule
from ..catalogs.models import Ledger,Item
from ..tasks.models import ProductionSource
from ..workshops.aps.models import APSResource,APSPlan
from .base import ProcurementTests,organization


class AdmissionTests(ProcurementTests):
    def test_bootstrap_has_own_empty_scope_and_integration_boundary(self):
        data=self.api('get','bootstrap')
        self.assertEqual(data['session']['userId'],'manager')
        self.assertEqual(data['access']['roles'],['admin'])
        self.assertEqual(data['integrations'],{'taskSource':True,'warehouse':True,'protocol':'procurement-production-v1'})
        self.assertEqual(data['workspace']['id'],str(self.ledger.pk))
        self.assertEqual(len(data['ledgers']),1)
        for path in ['tasks','gantt','capacity','exceptions']:
            result=self.api('post','workshops/aps/'+path+'/query',{})
            self.assertIsInstance(result['items'],list)
        self.assertFalse(ProductionSource.objects.exists())

    def test_auth_effective_identity_controls_proxy_admission(self):
        self.api('get','bootstrap',user='outsider',actor='manager',status=403)
        data=self.api('get','bootstrap',user='manager',actor='outsider')
        self.assertTrue(data['session']['isProxying'])
        self.assertEqual(data['session']['actorUserId'],'outsider')

    def test_application_administrator_does_not_bypass_whitelist(self):
        AppPermissionRule.objects.create(permission='admin',scope_type='employee',target_id='outsider')
        self.api('get','bootstrap',user='outsider',status=403)

    def test_live_directory_failure_does_not_use_previous_context(self):
        self.api('get','bootstrap')
        with patch('production_scheduling_api.access.queries.get_auth_organization_snapshot',side_effect=AuthOrgClientError('组织目录不可用',status_code=503)):
            self.api('get','bootstrap',status=503)

    def test_auth_whitelist_is_not_reinterpreted_as_directory_membership(self):
        departments,people,version=organization()
        with patch('production_scheduling_api.access.queries.get_auth_organization_snapshot',return_value=(departments,[],version+1)):
            self.assertTrue(self.api('get','bootstrap')['session']['canUseSystemAdmin'])

    def test_default_templates_have_no_staff_or_calendar_confirmation(self):
        self.assertEqual(set(APSResource.objects.values_list('code',flat=True)),{'sheet','wood','assembly','electronics'})
        self.assertFalse(APSResource.objects.exclude(staff=0,daily_hours=0,confirmed=False,weekdays=[]).exists())
        plan=self.api('post','workshops/aps/plans',{'operationId':str(uuid4()),'name':'待确认草案','start':'2026-11-17','end':'2026-11-18','items':[]})['item']
        disabled=self.api('post','workshops/aps/plans/'+plan['id']+'/auto',{'operationId':str(uuid4()),'expectedVersion':plan['version']},status=409)
        self.assertEqual(disabled['code'],'APS_AUTO_SCHEDULING_DISABLED')
        self.api('post','workshops/aps/plans/'+plan['id']+'/publish',{'operationId':str(uuid4()),'expectedVersion':plan['version']},status=400)
        self.assertEqual(APSPlan.objects.get(pk=plan['id']).status,'draft')

    def test_retired_ledger_endpoints_cannot_reintroduce_partitions(self):
        before = Ledger.objects.count()
        self.api('get','ledgers',status=410)
        self.api('post','ledgers',{'code':'NEW','name':'新账套','subjectId':'','enabled':True},status=410)
        self.api('post','ledgers/'+str(self.ledger.pk),{},status=410)
        self.assertEqual(Ledger.objects.count(),before)
        self.api('get','bootstrap')
        self.api('put','preferences',{'expectedVersion':1,'defaultLedgerId':str(self.other.pk)})
        data=self.api('get','bootstrap')
        self.assertNotIn('defaultLedgerId',data['preferences']['value'])
        self.assertEqual(data['workspace']['id'],str(self.ledger.pk))

    def test_manual_initialization_is_retired_and_configurations_stay_global(self):
        from ..workshops.models import Workshop
        before = Workshop.objects.count()
        self.api('post','workshops/configurations',{'operationId':str(uuid4())},status=405)
        self.assertEqual(Workshop.objects.count(),before)
        data=self.api('get','workshops/configurations?ledgerId='+str(self.other.pk))
        self.assertEqual(len(data['items']),4)
        self.assertTrue(all(row['operations']==[] for row in data['items']))


class EndpointFenceTests(TestCase):
    def test_all_endpoint_families_are_closed_before_business_lookup(self):
        factory=RequestFactory();called=[]
        middleware=WhitelistMiddleware(lambda request:called.append(request.path) or JsonResponse({'ok':True}))
        for path in ['bootstrap','ledgers','permissions','attachments/'+str(uuid4()),'workshops/export','workshops/aps/plans','assembly/sheets']:
            for user,allowed,status in [('',False,401),('ordinary',False,403),('admin',True,200)]:
                request=factory.get('/api/production-scheduling/'+path)
                request.auth_user_id=user;request.auth_can_use_system_admin=allowed
                self.assertEqual(middleware(request).status_code,status)
        self.assertEqual(len(called),7)

    @patch('platform_auth.middleware.introspect_auth_token')
    def test_real_auth_middleware_rechecks_every_request(self,introspect):
        from .base import organization
        introspect.return_value={'userId':'manager','canUseSystemAdmin':True,'claims':{}}
        with patch('production_scheduling_api.access.queries.get_auth_organization_snapshot',return_value=organization()):
            for _ in range(2):self.assertEqual(self.client.get('/api/production-scheduling/bootstrap',HTTP_AUTHORIZATION='Bearer isolated-token').status_code,200)
            introspect.return_value={'userId':'manager','canUseSystemAdmin':False,'claims':{}}
            self.assertEqual(self.client.get('/api/production-scheduling/bootstrap',HTTP_AUTHORIZATION='Bearer isolated-token').status_code,403)
        self.assertEqual(introspect.call_count,3)
        self.assertEqual(self.client.get('/api/production-scheduling/bootstrap').status_code,401)

    @patch('platform_auth.middleware.introspect_auth_token')
    def test_disabled_auth_session_is_rejected_before_business_lookup(self,introspect):
        from platform_auth.client import AuthIntrospectionError
        introspect.side_effect=AuthIntrospectionError('身份已停用',401,code='IDENTITY_INACTIVE')
        with patch('production_scheduling_api.access.queries.get_auth_organization_snapshot') as directory:
            response=self.client.get('/api/production-scheduling/bootstrap',HTTP_AUTHORIZATION='Bearer isolated-token')
            self.assertEqual(response.status_code,401)
            directory.assert_not_called()
