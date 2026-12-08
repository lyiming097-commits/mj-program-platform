#!/usr/bin/env python3
"""Prepare a private history candidate from the frozen archive. Never alters production routes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
ARCHIVE = ROOT / 'backups/apps/service-consolidation/service-consolidation-20261109-024008'
BASE = '/__preview/after-sales-history/'
PINNED = {'backend': 'sha256:8d5bcb72cf65b756e4e715914176f9f8606819867a75b4cd4e7f488c7297a50a',
          'frontend': 'sha256:f3c84e8a36203aa071a2304354ce74ac6aef2d5e654662013d79d04576fbd7c9'}


def run(*args, **kwargs):
    return subprocess.run(list(args), check=True, **kwargs)


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')
    path.chmod(0o600)


def assert_disk():
    subprocess.run(
        ['/usr/bin/python3', str(ROOT / 'scripts/check-backup-storage.py'), str(ROOT / 'backups')],
        check=True, stdout=subprocess.DEVNULL,
    )


def current_auth_binding():
    """History is a read-only instance of the currently registered service.

    The frozen service identity was retired during consolidation. Resolve only
    the current service name and its read-only credential mount, never its DB.
    """
    info = json.loads(subprocess.check_output(['docker', 'inspect', 'mj_after_sales_2_backend']))[0]
    env = dict(item.split('=', 1) for item in info['Config']['Env'] if '=' in item)
    name = env.get('SERVICE_NAME', '')
    if name != 'after-sales-2-backend':
        raise RuntimeError('Unexpected current Auth service identity')
    target = env['AUTH_SERVICE_INTROSPECTION_SECRET_FILE']
    mount = next(item for item in info['Mounts'] if item['Destination'] == target)
    if mount['RW'] or not Path(mount['Source']).is_file():
        raise RuntimeError('Expected existing read-only Auth credential mount')
    return name, mount['Source']


def extract_file(archive, member, destination):
    with tarfile.open(archive) as tar, destination.open('wb') as output:
        source = tar.extractfile(member)
        if source is None:
            raise RuntimeError('Missing archive member: ' + member)
        shutil.copyfileobj(source, output)


def extract_safe(archive, destination):
    with tarfile.open(archive) as tar:
        for member in tar:
            if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                raise RuntimeError('Unexpected non-regular archive member')
            target = (destination / member.name).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise RuntimeError('Unsafe archive path')
            if member.isdir(): target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as source, target.open('wb') as output:
                    shutil.copyfileobj(source, output)


def image_files(image, remote, destination):
    container = subprocess.check_output(['docker', 'create', '--network', 'none', image], text=True).strip()
    try:
        destination.mkdir(parents=True, exist_ok=True)
        run('docker', 'cp', f'{container}:{remote}/.', str(destination), stdout=subprocess.DEVNULL)
    finally:
        run('docker', 'rm', container, stdout=subprocess.DEVNULL)


def prepare(work):
    assert_disk()
    if not work.is_relative_to((ROOT / 'backups/apps/after-sales-history').resolve()):
        raise RuntimeError('Candidate must live under backups/apps/after-sales-history')
    if work.exists(): raise RuntimeError('Use a new candidate directory; existing candidates are never overwritten')
    inventory=json.loads((ARCHIVE/'inventory.sha256.json').read_text())['files']
    for name in ('final-production.tgz','source-before.tgz'):
        blob=ARCHIVE/name
        if blob.stat().st_size != inventory[name]['bytes'] or hashlib.sha256(blob.read_bytes()).hexdigest() != inventory[name]['sha256']:
            raise RuntimeError('Archive integrity check failed: '+name)
    work.mkdir(parents=True, mode=0o700)
    extract_file(ARCHIVE / 'final-production.tgz', 'production/rollback.private.json', work / 'original-compose.private.json')
    original = json.loads((work / 'original-compose.private.json').read_text())
    for kind, image in PINNED.items():
        if original['services'][f'after-sales-{kind}']['image'] != image:
            raise RuntimeError('Frozen image does not match reviewed baseline')
        run('docker', 'image', 'inspect', image, stdout=subprocess.DEVNULL)
    # Source archive is provenance only; running backend and UI come from pinned production images.
    extract_safe(ARCHIVE / 'source-before.tgz', work / 'source-archive')
    extract_file(ARCHIVE / 'final-production.tgz', 'production/frozen-after-sales.dump', work / 'history.dump')
    extract_file(ARCHIVE / 'final-production.tgz', 'production/frozen-after-sales-uploads.tgz', work / 'media.tgz')
    extract_safe(work / 'media.tgz', work / 'media')
    image_files(PINNED['backend'], '/app', work / 'released-backend')
    frontend = work / 'source/apps/after-sales-history/frontend'
    shutil.copytree(HERE / 'frontend', frontend)
    image_files(PINNED['frontend'], '/usr/share/nginx/html', frontend / 'released')
    shutil.copytree(HERE / 'backend', work / 'overlay')
    for name in ['postgres-admin', 'postgres-reader', 'django']:
        (work / (name + '.secret')).write_text(secrets.token_hex(32))
        (work / (name + '.secret')).chmod(0o600)
    # Reuse only the existing service's Auth secret mount, never copy it into frontend/build assets.
    service = original['services']['after-sales-backend']
    auth_name, auth_secret = current_auth_binding()
    env = {k: v for k,v in service['environment'].items() if k in {
        'AUTH_COOKIE_NAME','AUTH_COOKIE_SAMESITE','AUTH_COOKIE_SECURE','DJANGO_ALLOWED_HOSTS',
        'DJANGO_CSRF_TRUSTED_ORIGINS','CORS_ALLOWED_ORIGINS','AUTH_INTROSPECTION_TIMEOUT_SECONDS'}}
    env.update({'DB_ENGINE':'postgres','DB_HOST':'history-db','DB_NAME':'history','DB_USER':'history_reader',
                'DB_PASSWORD_FILE':'/run/secrets/reader', 'DJANGO_SECRET_KEY_FILE':'/run/secrets/django',
                'AUTH_SERVICE_INTROSPECTION_SECRET_FILE':'/run/secrets/auth', 'SERVICE_NAME':auth_name,
                'AUTH_INTROSPECTION_URL':'http://history-egress:8080/api/internal/auth/introspect',
                'AUTH_ORG_INTERNAL_URL':'http://history-egress:8080/api/internal/org',
                'CRM_PROJECT_SOURCE_URL':'http://history-egress:8080/api/crm/',
                'DJANGO_SETTINGS_MODULE':'history_settings','PYTHONPATH':'/history:/app',
                'RUN_MIGRATIONS':'0','RUN_SYNCDB':'0','COLLECT_STATIC':'0','DJANGO_DEBUG':'0','MEDIA_ROOT':'/app/uploads'})
    nginx_image = PINNED['frontend']
    def mount(source, target): return {'type':'bind','source':str(source),'target':target,'read_only':True}
    compose = {'name':'mj-after-sales-history','services':{},'networks':{
        'history':{'internal':True}, 'database':{'internal':True}, 'preview_edge':{},
        **{name:{'external':True,'name':network} for name,network in [('auth','mj_program_auth_edge'),('crm','mj_program_crm_edge'),('current','mj_program_after_sales_2_edge')]}}}
    services = compose['services']
    services['history-db'] = {'image':'postgres:17.4-alpine3.21','container_name':'mj_after_sales_history_db',
        'environment':{'POSTGRES_DB':'history','POSTGRES_USER':'history_owner','POSTGRES_PASSWORD_FILE':'/run/secrets/admin'},
        'volumes':[mount(work/'postgres-admin.secret','/run/secrets/admin'),{'type':'bind','source':str(work/'database'),'target':'/var/lib/postgresql/data'}],
        'networks':['database'],'healthcheck':{'test':['CMD','pg_isready','-U','history_owner','-d','history'],'interval':'3s','retries':20}}
    services['history-backend'] = {'image':PINNED['backend'],'container_name':'mj_after_sales_history_backend',
        'environment':env,'networks':['history','database'],'read_only':True,'tmpfs':['/tmp'],
        'command':['gunicorn','mj_backend.wsgi:application','--bind','0.0.0.0:8000','--workers','2','--timeout','120','--access-logfile','-'],
        'volumes':[mount(work/'overlay','/history'),mount(work/'media','/app/uploads'),mount(work/'postgres-reader.secret','/run/secrets/reader'),
                   mount(work/'django.secret','/run/secrets/django'),mount(auth_secret,'/run/secrets/auth')]}
    services['history-egress'] = {'image':nginx_image,'container_name':'mj_after_sales_history_egress',
        'entrypoint':['nginx','-g','daemon off;'],'networks':['history','auth','crm','current'],
        'volumes':[mount(work/'egress.conf','/etc/nginx/nginx.conf')], 'read_only':True,'tmpfs':['/var/cache/nginx','/var/run','/tmp']}
    services['after-sales-history-frontend'] = {'image':nginx_image,'container_name':'mj_after_sales_history_frontend',
        'entrypoint':['nginx','-g','daemon off;'],'networks':['history','preview_edge'],'ports':['127.0.0.1:18179:80'],
        'build':{'context':str(work),'args':{'VITE_API_BASE_URL':'','VITE_DING_CORP_ID':'${DINGTALK_CORP_ID:?production DingTalk configuration required}'}},
        'volumes':[mount(work/'web.conf','/etc/nginx/nginx.conf'),mount(work/'dist','/usr/share/nginx/html')],
        'read_only':True,'tmpfs':['/var/cache/nginx','/var/run','/tmp']}
    for service in services.values():
        service['restart'] = 'unless-stopped'
    dump(work/'compose.private.json',compose)
    (work/'database').mkdir()
    (work/'dist').mkdir()
    proxy = '''proxy_set_header Host $http_host; proxy_set_header X-Forwarded-Host $http_host;
        proxy_set_header X-Forwarded-Proto https; proxy_set_header Cookie $http_cookie;
        proxy_set_header Authorization $http_authorization; proxy_redirect off;'''
    (work/'web.conf').write_text('''events {}\nhttp { include /etc/nginx/mime.types;
      server { listen 80; root /usr/share/nginx/html; add_header Cache-Control "no-store" always;
      location = /healthz { return 200 'ok'; }
      location ^~ '''+BASE+'''api/ { '''+proxy+'''
        proxy_pass http://history-backend:8000/api/after-sales/; }
      location '''+BASE+''' { alias /usr/share/nginx/html/; try_files $uri $uri/ '''+BASE+'''index.html; }
      location / { return 404; }
    }}''')
    proxy = proxy.replace('$http_host', 'oa.hzmaijie.com')
    locations = []
    def route(path, target, method='GET', regex=False):
        locations.append(f'location {"~" if regex else "="} {path} {{ if ($request_method != {method}) {{ return 403; }} {proxy} proxy_pass http://{target}:8000; }}')
    route('/api/internal/auth/introspect','auth-backend','POST')
    route('/api/internal/org/users/departments','auth-backend','POST')
    route('/api/internal/org/users/search','auth-backend','POST')
    route('/api/internal/org/departments/search','auth-backend','POST')
    route('/api/internal/directory/company-entities/search','auth-backend','POST')
    route('/api/after-sales-2/session/','after-sales-2-backend')
    route('^/api/crm/opportunities(?:/[^/]+)?$','crm-backend',regex=True)
    (work/'egress.conf').write_text('events {}\nhttp { access_log /dev/stdout; server { listen 8080;\n'+'\n'.join(locations)+'\nlocation / { return 403; } }}')
    inventory = {kind:image for kind,image in PINNED.items()}
    inventory['frozenDumpSha256'] = hashlib.sha256((work/'history.dump').read_bytes()).hexdigest()
    inventory['state']='prepared-not-opened'
    dump(work/'provenance.json', inventory)
    print(str(work))


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory',type=Path,required=True)
    args=parser.parse_args()
    os.umask(0o077)
    prepare(args.directory.resolve())
