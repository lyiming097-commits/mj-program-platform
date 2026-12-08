#!/usr/bin/env python3
"""Host-side read-only export: production credentials remain inside the source container."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from platform_runtime.backup_storage import BackupStorageError, validate_backup_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--container', default='mj_product_archive_backend')
    parser.add_argument('--require-frozen', action='store_true')
    args = parser.parse_args()
    path = args.output.resolve()
    backup_roots = [Path(__file__).resolve().parents[3] / 'backups',
                    Path('/data/disk1/backups/mj_program_platform'),
                    Path('/data/backup-pool/mj_program_platform')]
    if not any(path.is_relative_to(root) for root in backup_roots):
        parser.error('Output must be under the platform backup pool directory')
    parent = path.parent
    while not parent.exists():parent = parent.parent
    try:
        validate_backup_path(parent)
    except BackupStorageError as exc:
        parser.error(str(exc))
    path.parent.mkdir(parents=True, exist_ok=True)
    script = """import os, django, json, sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE','mj_backend.settings')
django.setup()
from product_archive.management.commands.export_bom_module import snapshot, exact_json
data=snapshot()
if sys.argv[1]=='frozen' and not data.get('sourceFrozenAt'):
    raise RuntimeError('Source BOM must be frozen before the final export')
sys.stdout.write(json.dumps(data,default=exact_json,ensure_ascii=False,sort_keys=True))
"""
    with path.open('xb') as output:
        path.chmod(0o600)
        subprocess.run(['docker','exec',args.container,'python','-c',script,'frozen' if args.require_frozen else 'rehearsal'],stdout=output,check=True)
    raw = path.read_bytes()
    data = json.loads(raw)
    print(json.dumps({'file': str(path), 'sha256': hashlib.sha256(raw).hexdigest(), 'sourceFrozenAt': data.get('sourceFrozenAt'),
        'counts': {key:len(data[key]) for key in ('products','materials','boms','nodes','groups','permissions','combinations','combinationItems','history')}}, ensure_ascii=False))


if __name__ == '__main__':main()
