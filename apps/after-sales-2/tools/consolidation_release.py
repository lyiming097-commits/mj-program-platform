#!/usr/bin/env python3
"""Offline runner for a prepared consolidation release.

No work starts without an explicit --execute. Production execution additionally
requires --preview-confirmed. State/config/log files contain private deployment
information and must remain in a 0700 directory. No unrelated services restart.
"""
import argparse
import fcntl
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


class Release:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.state = json.loads((self.root/'release-state.private.json').read_text())
        self.deadline = min(480, max(30, int(self.state.get('abort_seconds', 480)))) if self.state.get('rehearsal') else 480
        self.started = None
        self.opened = (self.root/'opened').exists()

    def log(self, event, **data):
        with (self.root/'cutover.jsonl').open('a') as f:
            f.write(json.dumps({'time':time.time(),'elapsed':None if self.started is None else round(time.time()-self.started,3),'event':event,**data},ensure_ascii=False)+'\n')
            f.flush();os.fsync(f.fileno())
        print(event, flush=True)

    def command(self, args, timeout=90, stdin=None, stdout=None, recovery=False):
        if self.started and not recovery:
            timeout = min(timeout, self.deadline-(time.time()-self.started)-1)
            if timeout <= 0:
                raise RuntimeError('Minute 8 deadline reached')
        if recovery and (self.root/'maintenance-started').exists():
            remaining = float((self.root/'maintenance-started').read_text()) + self.deadline + 120 - time.time()
            if remaining <= 0:
                raise RuntimeError('Recovery deadline exceeded; keep maintenance and preserve all evidence')
            timeout = min(timeout, remaining)
        return subprocess.run(args,check=True,timeout=timeout,stdin=stdin,stdout=stdout,stderr=subprocess.PIPE)

    def compose(self, file, *args, **kw):
        if args and args[0] == 'run' and 'migration' in args:
            args = ('run', '--name', self.state['migration_container'], *args[1:])
        return self.command(['docker','compose','-p',self.state['project'],'-f',str(self.root/file),*args],**kw)

    def persist(self, name, content, recovery=False):
        """Verify the live mount too: previous atomic replaces can orphan its inode."""
        target = Path(self.state['runtime'][name])
        with target.open('wb') as f:
            f.write(content);f.flush();os.fsync(f.fileno())
        mounted=self.state.get('mounted_runtime',{}).get(name)
        if mounted:
            read=['docker','exec',mounted['container'],'cat',mounted['path']]
            if self.command(read,stdout=subprocess.PIPE,recovery=recovery).stdout!=content:
                # Restore the declared read-only mount in a trap, including on failure.
                # This updates only this file without restarting a shared service.
                script='mount -o remount,rw,bind "$1" "$1"; trap \'mount -o remount,ro,bind "$1" "$1"\' EXIT; cat > "$1"; sync'
                pid=self.command(['docker','inspect','--format','{{.State.Pid}}',mounted['container']],stdout=subprocess.PIPE,recovery=recovery).stdout.decode().strip()
                with target.open('rb') as stream:
                    self.command(['docker','run','--rm','--privileged','--pid=host','--network','none','-i','--entrypoint','nsenter',self.state['runtime_helper_image'],'-t',pid,'-m','-p','-r','--','sh','-ec',script,'runtime-config',mounted['path']],stdin=stream,recovery=recovery,timeout=15)
            if self.command(read,stdout=subprocess.PIPE,recovery=recovery).stdout!=content:
                raise RuntimeError('Live mounted runtime verification failed: '+name)

    def gateway(self, candidate, recovery=False):
        self.persist('nginx.conf',(self.root/candidate).read_bytes(),recovery=recovery)
        self.command(['docker','exec',self.state['gateway'],'nginx','-t'],recovery=recovery)
        self.command(['docker','exec',self.state['gateway'],'nginx','-s','reload'],recovery=recovery)

    def gateway_workers(self):
        output=self.command(['docker','top',self.state['gateway'],'-eo','pid,args'],stdout=subprocess.PIPE).stdout.decode()
        return {line.split()[0] for line in output.splitlines() if 'nginx: worker process' in line}

    def drain_gateway(self, previous_workers):
        # Waiting for the previous worker generation also covers bodies still
        # buffered at Nginx before they reach a backend. Never kill shared workers.
        end=time.time()+180
        while previous_workers & self.gateway_workers():
            if time.time()>=end:
                raise RuntimeError('Existing gateway requests have not drained; abort before freezing databases')
            time.sleep(1)
        self.log('existing_requests_and_uploads_drained')

    def verify_maintenance(self):
        script='for p in /after-sales/ /after-sales-2/ /api/after-sales/projects /api/after-sales-2/projects; do result=$(wget -S -O /dev/null "http://127.0.0.1$p" 2>&1 || true); printf "%s\\n" "$result" | grep -Eq "HTTP/1[.][01] 503" || exit 1; done'
        self.command(['docker','exec',self.state['gateway'],'sh','-ec',script],timeout=15)
        self.log('maintenance_http_verified')

    def wait_healthy(self, container, timeout=35, recovery=False):
        end=time.time()+timeout
        while time.time()<end:
            output=self.command(['docker','inspect','--format','{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}',container],stdout=subprocess.PIPE,recovery=recovery).stdout.decode().strip()
            if output in {'healthy','running'}:
                return
            time.sleep(1)
        raise RuntimeError('Service did not become healthy: '+container)

    def backup_database(self, app):
        database=self.state['databases'][app]
        with (self.root/('frozen-'+app+'.dump')).open('wb') as output:
            self.command(['docker','exec',database['container'],'pg_dump','-U',database['user'],'-d',database['name'],'-Fc'],stdout=output)
        self.log('frozen_database_backup',app=app)

    def snapshot(self, app):
        with (self.root/('frozen-'+app+'.json')).open('wb') as output:
            self.compose('runners.private.json','run','--rm','--no-deps',app+'-export',stdout=output)

    def restore_target(self):
        database=self.state['databases']['after-sales-2']
        dump=self.root/'frozen-after-sales-2.dump'
        if not (self.root/'database-mutation-started').exists():
            return
        if not dump.is_file() or dump.stat().st_size==0:
            raise RuntimeError('Frozen target backup is missing; keep maintenance enabled')
        self.command(['docker','exec',database['container'],'dropdb','-U',database['user'],'--force',database['name']],timeout=15,recovery=True)
        self.command(['docker','exec',database['container'],'createdb','-U',database['user'],'-O',database['user'],database['name']],timeout=15,recovery=True)
        with dump.open('rb') as stream:
            self.command(['docker','exec','-i',database['container'],'pg_restore','-U',database['user'],'-d',database['name'],'--no-owner'],stdin=stream,timeout=60,recovery=True)
        self.log('frozen_target_restored')

    def recover(self):
        """Only valid before reopening; refuses destructive restore after new writes."""
        if (self.root/'opened').exists():
            raise RuntimeError('Already reopened: freeze and archive new writes before any recovery; automatic restore is prohibited')
        recovery_lock=(self.root/'recovery.lock').open('w')
        fcntl.flock(recovery_lock,fcntl.LOCK_EX)
        if (self.root/'opened').exists():
            raise RuntimeError('Reopened while waiting for recovery lock; automatic restore prohibited')
        if (self.root/'recovered').exists():
            return
        self.log('recovery_started')
        self.gateway('maintenance-before.conf',recovery=True)
        # Kill an unfinished offline transaction before restoring its database.
        subprocess.run(['docker','rm','-f',self.state['migration_container']],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
        self.command(['docker','stop','-t','5',self.state['containers']['after-sales-2-backend']],timeout=10,recovery=True)
        self.restore_target()
        self.compose('rollback.private.json','up','-d','--no-deps',*self.state['rollback_services'],recovery=True,timeout=60)
        for name in ['after-sales-backend','after-sales-2-backend']:
            self.wait_healthy(self.state['containers'][name],recovery=True,timeout=20)
        self.persist('apps-registry.json',(self.root/'before-apps-registry.json').read_bytes(),recovery=True)
        self.persist('compose.apps.yaml',(self.root/'before-compose.apps.yaml').read_bytes(),recovery=True)
        self.gateway('before-nginx.conf',recovery=True)
        (self.root/'recovered').write_text(str(time.time()))
        self.log('recovery_complete',total_seconds=time.time()-float((self.root/'maintenance-started').read_text()))

    def run(self, preview_confirmed=False, inject=False):
        if not self.state.get('rehearsal') and not preview_confirmed:
            raise RuntimeError('Unified frontend preview confirmation is required before production cutover')
        if inject and not self.state.get('rehearsal'):
            raise RuntimeError('Failure injection is rehearsal-only')
        if any((self.root/name).exists() for name in ['maintenance-started','opened','recovered']):
            raise RuntimeError('Use a fresh prepared release directory for each attempt')
        lock=Path(self.state['platform_lock']).open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for name,path in self.state['runtime'].items():
            if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=self.state['runtime_sha256'][name]:
                raise RuntimeError('Runtime drift since preparation; re-prepare: '+name)
            mounted=self.state.get('mounted_runtime',{}).get(name)
            if mounted:
                actual=self.command(['docker','exec',mounted['container'],'cat',mounted['path']],stdout=subprocess.PIPE).stdout
                if hashlib.sha256(actual).hexdigest()!=self.state['runtime_sha256'][name]:
                    raise RuntimeError('Active mounted runtime drift; re-prepare: '+name)
        # Never build/pull images or perform source backups inside maintenance.
        for image in self.state['candidate_images']:
            self.command(['docker','image','inspect',image],stdout=subprocess.DEVNULL)
        self.started=time.time()
        (self.root/'maintenance-started').write_text(str(self.started))
        watcher=subprocess.Popen([sys.executable,__file__,'--directory',str(self.root),'--watchdog','--execute'],start_new_session=True,stdout=(self.root/'watchdog.log').open('a'),stderr=subprocess.STDOUT)
        try:
            previous_workers=self.gateway_workers()
            self.gateway('maintenance-before.conf')
            self.log('maintenance_enabled')
            self.drain_gateway(previous_workers)
            self.verify_maintenance()
            # SIGTERM drains Gunicorn requests, including uploads and CRM sync;
            # a forced timeout is a cutover failure, never a silent proceed.
            for name in ['after-sales-backend','after-sales-2-backend']:
                self.command(['docker','stop','-t','180',self.state['containers'][name]],timeout=190)
                exit_code=self.command(['docker','inspect','--format','{{.State.ExitCode}}',self.state['containers'][name]],stdout=subprocess.PIPE).stdout.decode().strip()
                if exit_code=='137':
                    raise RuntimeError('Business writer did not drain cleanly')
            self.log('writers_stopped')
            for app in ['after-sales','after-sales-2']:
                self.backup_database(app)
                with (self.root/('frozen-'+app+'-uploads.tgz')).open('wb') as output:
                    self.compose('runners.private.json','run','--rm','--no-deps',app+'-files',stdout=output)
                self.snapshot(app)
            self.log('frozen_inventories_complete')
            (self.root/'database-mutation-started').write_text(str(time.time()))
            self.compose('runners.private.json','run','--rm','--no-deps','migration','manage.py','migrate','--noinput')
            command=['manage.py','consolidate_legacy','--snapshot','/release/frozen-after-sales.json','--seed-baseline','/release/seed-baseline.json','--report-dir','/release/import','--source-media','/legacy-media','--apply','--freeze-token',self.state['freeze_token']]
            if inject:command+=['--fail-after-table','presales_task_reviews']
            self.compose('runners.private.json','run','--rm','--no-deps','migration',*command,timeout=150)
            self.log('transactional_import_verified')
            self.compose('candidate.private.json','up','-d','--no-deps',*self.state['candidate_services'],timeout=55)
            for name in self.state['candidate_services']:
                self.wait_healthy(self.state['candidate_containers'][name],timeout=25)
            self.gateway('maintenance-after.conf')
            self.compose('runners.private.json','run','--rm','--no-deps','migration','manage.py','consolidation_health','--report','/release/import/report.json',timeout=35)
            if time.time()-self.started>=self.deadline:
                raise RuntimeError('Minute 8 deadline reached before reopening')
            # Stop and archive original business frontends/renderers; only legacy
            # guide containers remain. Databases and volumes are retained.
            self.command(['docker','stop','-t','10',*[self.state['containers'][n] for n in ['after-sales-frontend','after-sales-manual-renderer']]],timeout=20)
            with (self.root/'recovery.lock').open('w') as opening_lock:
                fcntl.flock(opening_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                if time.time()-self.started>=self.deadline-5 or (self.root/'recovered').exists():
                    raise RuntimeError('Insufficient time to reopen safely before minute 8')
                self.persist('apps-registry.json',(self.root/'after-apps-registry.json').read_bytes())
                self.persist('compose.apps.yaml',(self.root/'after-compose.apps.yaml').read_bytes())
                # Reopening marker prevents restoring over any possible new writes.
                (self.root/'opened').write_text(str(time.time()))
                self.gateway('after-nginx.conf')
                self.log('opened',maintenance_seconds=time.time()-self.started)
            (self.root/'complete').write_text(str(time.time()))
        except BaseException as exc:
            self.log('cutover_failed',reason=str(exc))
            if not (self.root/'opened').exists():
                self.recover()
            raise
        finally:
            if (self.root/'opened').exists() or (self.root/'recovered').exists():
                watcher.terminate();watcher.wait(timeout=5)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory',required=True)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--preview-confirmed',action='store_true')
    parser.add_argument('--recover',action='store_true')
    parser.add_argument('--watchdog',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--inject-failure',action='store_true')
    args=parser.parse_args()
    if not args.execute:
        parser.error('No action performed: --execute is required')
    release=Release(args.directory)
    if args.watchdog:
        started=float((release.root/'maintenance-started').read_text())
        while time.time()-started<release.deadline:
            if (release.root/'opened').exists() or (release.root/'recovered').exists():return
            time.sleep(1)
        release.recover()
    elif args.recover:release.recover()
    else:release.run(args.preview_confirmed,args.inject_failure)

if __name__=='__main__':main()
