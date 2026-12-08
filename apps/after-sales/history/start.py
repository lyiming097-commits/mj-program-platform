#!/usr/bin/env python3
"""Start only the isolated loopback candidate; does not publish routes or grant users."""
import argparse
import json
from pathlib import Path
import subprocess
import time
from prepare import assert_disk, ROOT


def start(work):
    assert_disk()
    if not work.is_relative_to((ROOT/'backups/apps/after-sales-history').resolve()):
        raise RuntimeError('Not a history candidate')
    config=json.loads((work/'compose.private.json').read_text())
    if config.get('name') != 'mj-after-sales-history': raise RuntimeError('Wrong compose project')
    for service in config['services'].values():
        name=service['container_name']
        found=subprocess.run(['docker','inspect',name],capture_output=True,text=True)
        if found.returncode == 0:
            info=json.loads(found.stdout)[0]
            if info.get('Config',{}).get('Labels',{}).get('com.docker.compose.project') != 'mj-after-sales-history':
                raise RuntimeError('Container name is owned by another project')
            if name == 'mj_after_sales_history_db':
                mount=next(v for v in info['Mounts'] if v['Destination']=='/var/lib/postgresql/data')
                if Path(mount['Source']).resolve() != (work/'database').resolve():
                    raise RuntimeError('A different historical candidate is already running')
    command=['docker','compose','--env-file',str(ROOT/'server.env.docker'),'-f',str(work/'compose.private.json')]
    def run(args, **kwargs): return subprocess.run(args,check=True,**kwargs)
    if not (work/'restored').exists():
        if subprocess.run(['docker','inspect','mj_after_sales_history_db'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode == 0:
            count=subprocess.check_output(['docker','exec','mj_after_sales_history_db','psql','-U','history_owner','-d','history','-Atc', "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'"],text=True).strip()
            if count != '0': raise RuntimeError('Nonempty database without restore marker: inspect manually')
        run(command+['up','-d','--no-build','history-db'])
        for attempt in range(60):
            if subprocess.run(['docker','exec','mj_after_sales_history_db','pg_isready','-h','127.0.0.1','-U','history_owner','-d','history'],stdout=subprocess.DEVNULL).returncode==0: break
            time.sleep(1)
        else: raise RuntimeError('Database did not become ready')
        with (work/'history.dump').open('rb') as source:
            run(['docker','exec','-i','mj_after_sales_history_db','pg_restore','--exit-on-error','--no-owner','--no-privileges','-U','history_owner','-d','history'],stdin=source)
        password=(work/'postgres-reader.secret').read_text().strip()
        if not password.isalnum(): raise RuntimeError('Invalid generated credential')
        sql=f"""CREATE ROLE history_reader LOGIN PASSWORD '{password}';
REVOKE ALL ON DATABASE history FROM PUBLIC;
GRANT CONNECT ON DATABASE history TO history_reader;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO history_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO history_reader;
ALTER ROLE history_reader SET default_transaction_read_only = on;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM history_reader;
"""
        run(['docker','exec','-i','mj_after_sales_history_db','psql','-v','ON_ERROR_STOP=1','-U','history_owner','-d','history'],input=sql.encode(),stdout=subprocess.DEVNULL)
        (work/'restored').write_text('Frozen snapshot restored once; do not overwrite.\n')
    run(command+['up','-d','--no-build','history-egress','history-backend','after-sales-history-frontend'])
    with (Path(__file__).parent/'tests/auth_connectivity.py').open('rb') as probe:
        run(['docker','exec','-i','mj_after_sales_history_backend','python','-'], stdin=probe)
    print('Private candidate: http://127.0.0.1:18179/__preview/after-sales-history/')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--directory',type=Path,required=True)
    start(p.parse_args().directory.resolve())
