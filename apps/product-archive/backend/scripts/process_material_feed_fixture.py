"""Loopback fixture for the two-App material-feed acceptance test; never shipped as an endpoint."""
import json
import os
import sys
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

if 'isolated' not in os.environ.get('DB_NAME', '') or os.environ.get('DB_HOST') != '127.0.0.1':
    raise RuntimeError('An explicit loopback isolated database is required')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mj_backend.settings')
import django
django.setup()
from django.core.handlers.wsgi import WSGIRequest
from django.core.management import call_command
from django.http import JsonResponse
from django.utils import timezone
from product_archive.internal_materials import product_catalog_materials
from product_archive.models import ProductArchiveBaseBomMaterial as Material

call_command('migrate', interactive=False, verbosity=0, stdout=sys.stderr)
if Material.objects.exists():
    raise RuntimeError('The source fixture database must be empty')
Material.objects.bulk_create([
    Material(material_code=f'HTTP-{i:05}', material_name=f'隔离自制件 {i}',
             supply_type='自制', unit='' if i <= 10805 else '件')
    for i in range(1, 11779)
], batch_size=500)
Material.objects.create(material_code='HTTP-BUY', material_name='隔离外购件', supply_type='外购', unit='件')
Material.objects.create(material_code='HTTP-RETIRED', material_name='隔离废弃件', supply_type='自制', material_status='废弃', unit='件')
Material.objects.update(updated_at=timezone.now()-timedelta(hours=1))
metrics = {'requests': 0, 'bytes': 0, 'maxPageSize': 0, 'authChecks': 0}


class AuthFixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        metrics['authChecks'] += 1
        authorized = (self.headers.get('X-Internal-Service') == 'production-scheduling-backend'
                      and self.headers.get('X-Internal-Auth-Secret') == 'isolated-material-fixture-only')
        payload = {'ok': authorized, 'serviceName': 'production-scheduling-backend'}
        body = json.dumps(payload).encode()
        self.send_response(200 if authorized else 403)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(body)


auth = ThreadingHTTPServer(('127.0.0.1', 0), AuthFixture)
os.environ['AUTH_SERVICE_VALIDATION_URL'] = f'http://127.0.0.1:{auth.server_port}/validate'
threading.Thread(target=auth.serve_forever, daemon=True).start()


def application(environ, start_response):
    req = WSGIRequest(environ)
    if req.path == '/api/internal/product-catalog/materials/':
        response = product_catalog_materials(req)
        metrics['requests'] += 1
        metrics['bytes'] += len(response.content)
        metrics['maxPageSize'] = max(metrics['maxPageSize'], len(json.loads(response.content).get('items', [])))
    elif req.path == '/__test__/advance' and req.method == 'POST':
        now = timezone.now()
        Material.objects.filter(material_code='HTTP-00001').update(unit='件', updated_at=now)
        Material.objects.filter(material_code='HTTP-00002').update(supply_type='外购', updated_at=now)
        Material.objects.filter(material_code='HTTP-00003').update(deleted_at=now, updated_at=now)
        Material.objects.filter(material_code='HTTP-RETIRED').update(material_status='启用', updated_at=now)
        response = JsonResponse({'ok': True})
    elif req.path == '/__test__/metrics':
        response = JsonResponse(metrics)
    else:
        response = JsonResponse({'ok': False}, status=404)
    start_response(f'{response.status_code} {response.reason_phrase}', list(response.items()))
    return [response.content]


class Quiet(WSGIRequestHandler):
    def log_message(self, *_):
        pass


server = make_server('127.0.0.1', 0, application, handler_class=Quiet)
print(json.dumps({'origin': f'http://127.0.0.1:{server.server_port}'}), flush=True)
server.serve_forever()
