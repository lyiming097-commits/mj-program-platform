"""Refresh the App candidate without changing the saved runtime/backup baseline."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[3]
os.umask(0o077)
release = Path(sys.argv[1]).resolve()
assert release.is_relative_to((ROOT/'backups/apps/procurement-management').resolve())
mount = json.loads(subprocess.check_output(['findmnt','-J','-T',str(ROOT/'backups'),'-o','SOURCE,FSTYPE,UUID']))['filesystems'][0]
assert mount['source'].split('[')[0] == '/dev/sda' and mount['fstype'] == 'xfs' and mount['uuid'] == 'b6a8a116-d267-4755-b300-758729d7750b'
assert (release/'previous/containers.private.json').is_file()
target = release/'source/apps/procurement-management'
ignore = shutil.ignore_patterns('node_modules','dist','__pycache__','*.pyc','*.pyo','*.sqlite3','*.db','.env*','media','staticfiles','.runtime','.local','.venv','.git')
shutil.rmtree(target)
shutil.copytree(ROOT/'apps/procurement-management', target, ignore=ignore)
(target/'frontend/node_modules').symlink_to(ROOT/'apps/procurement-management/frontend/node_modules', target_is_directory=True)
checks = {str(p.relative_to(release/'source')): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in (release/'source').rglob('*') if p.is_file() and 'node_modules' not in p.parts}
(release/'evidence/frozen-source.json').write_text(json.dumps(checks, indent=2))
with tarfile.open(release/'source-final.tar.gz','w:gz',compresslevel=1) as archive:
    archive.add(release/'source',arcname='source',filter=lambda info: None if 'node_modules' in Path(info.name).parts else info)
print('Frozen candidate files:',len(checks))
