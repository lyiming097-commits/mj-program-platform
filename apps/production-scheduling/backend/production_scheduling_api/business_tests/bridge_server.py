"""Loopback-only receiver fixture, exercising real internal HTTP handlers."""
import os,json
assert os.getenv('DB_HOST')=='127.0.0.1' and os.getenv('DB_PORT')=='55441' and os.getenv('DB_NAME','').startswith('scheduling_bridge_e2e'), 'Isolated database required'
from unittest.mock import patch
from wsgiref.simple_server import make_server,WSGIRequestHandler,WSGIServer
from socketserver import ThreadingMixIn
os.environ.setdefault('DJANGO_SETTINGS_MODULE','mj_backend.settings')
import django
django.setup()
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from .base import organization
from ..access.queries import AccessContext
from .process_fixtures import sample_processes, sample_groups
from ..workspace import workspace
from ..tasks.models import ProductionSource
call_command('migrate',verbosity=0,interactive=False)
assert not ProductionSource.objects.exists(),'Refusing to seed a nonempty database'
deps,people,revision=organization();ctx=AccessContext('manager','manager',False,deps,people,revision)
sample_processes(workspace())
sample_groups(workspace())
patch('production_scheduling_api.access.queries.get_auth_organization_snapshot',return_value=organization()).start()
patch('production_scheduling_api.views.get_auth_organization_snapshot',return_value=organization()).start()
from .. import platform as _platform_setup
from platform_auth.middleware import AuthTokenMiddleware
original=AuthTokenMiddleware.__call__
def auth(self,request):
    request.META['HTTP_AUTHORIZATION']='Bearer isolated-fixture'
    user=request.headers.get('X-Test-User','manager')
    with patch('platform_auth.middleware.introspect_auth_token',return_value={'userId':user,'name':user,'canUseSystemAdmin':user!='outsider','claims':{}}):return original(self,request)
patch.object(AuthTokenMiddleware,'__call__',auth).start()
app=get_wsgi_application()
def application(environ,start_response):
    if environ['PATH_INFO']=='/__test__/tick':
        from ..production_bridge.delivery import tick
        tick();start_response('200 OK',[('Content-Type','application/json')]);return [b'{"ok":true}']
    return app(environ,start_response)
class Quiet(WSGIRequestHandler):
    def log_message(self,*args):pass
class Threaded(ThreadingMixIn,WSGIServer):daemon_threads=True
server=make_server('127.0.0.1',int(os.environ['BRIDGE_TEST_PORT']),application,handler_class=Quiet,server_class=Threaded)
print(json.dumps({'origin':'http://127.0.0.1:'+str(server.server_port)}),flush=True)
server.serve_forever()
