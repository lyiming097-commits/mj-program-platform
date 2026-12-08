#!/usr/bin/python3
"""Validate the host's managed backup pool without allowing system-disk fallback."""
import argparse
import json
import os
from pathlib import Path
import subprocess


DEFAULT_CONFIG = Path('/etc/mj-backup-pool.json')


class BackupStorageError(RuntimeError):
    pass


def _mount(path):
    try:
        result = subprocess.check_output(
            ['findmnt', '-J', '-T', str(path), '-o', 'TARGET,SOURCE,FSTYPE,UUID,OPTIONS'],
            text=True, stderr=subprocess.PIPE,
        )
        rows = json.loads(result)['filesystems']
        if len(rows) != 1:
            raise ValueError('Expected one mount')
        return rows[0]
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as exc:
        raise BackupStorageError(f'Cannot verify backup mount: {path}') from exc


def validate_backup_path(path=None, *, config_path=DEFAULT_CONFIG, branches_only=False):
    config_path = Path(config_path)
    try:
        stat = config_path.stat()
        if stat.st_uid != 0 or stat.st_mode & 0o022:
            raise BackupStorageError('Backup pool configuration must be root-owned and not writable by others')
        config = json.loads(config_path.read_text())
        pool = Path(config['mountpoint'])
        branches = config['branches']
        if len(branches) != 4 or len({row['uuid'] for row in branches}) != 4:
            raise BackupStorageError('Expected four distinct backup disks')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise BackupStorageError('Backup pool configuration is missing or invalid') from exc
    for branch in branches:
        disk = Path(branch['mountpoint'])
        row = _mount(disk)
        if (row['target'] != str(disk) or row['fstype'] != 'xfs'
                or row['uuid'] != branch['uuid'] or 'rw' not in row['options'].split(',')):
            raise BackupStorageError(f'Expected writable backup disk is not mounted: {disk}')
        directory = Path(branch['directory'])
        if not directory.is_dir() or directory.is_symlink() or directory.stat().st_dev != disk.stat().st_dev:
            raise BackupStorageError(f'Backup branch is not on its expected disk: {directory}')
    if branches_only:
        return {'ok': True, 'branches': len(branches)}
    mounted = _mount(pool)
    if (mounted['target'] != str(pool) or mounted['fstype'] != 'fuse.mergerfs'
            or mounted['source'] != config['fsname'] or 'rw' not in mounted['options'].split(',')):
        raise BackupStorageError('Managed backup pool is not mounted')
    try:
        actual = os.getxattr(pool / '.mergerfs', 'user.mergerfs.branches').decode().split(':')
        expected = [row['directory'] + '=RW' for row in branches]
        if actual != expected:
            raise BackupStorageError('Mounted pool branches do not match the managed disks')
    except OSError as exc:
        raise BackupStorageError('Cannot verify the live mergerfs branch configuration') from exc
    requested = Path(path or pool).resolve()
    existing = requested
    while not existing.exists():
        if existing == existing.parent:
            raise BackupStorageError('No existing parent for backup destination')
        existing = existing.parent
    destination = _mount(existing)
    if (destination['fstype'] != 'fuse.mergerfs'
            or destination['source'].split('[', 1)[0] != config['fsname']
            or existing.stat().st_dev != pool.stat().st_dev
            or 'rw' not in destination['options'].split(',')):
        raise BackupStorageError(f'Backup destination is outside the managed pool: {requested}')
    return {'ok': True, 'path': str(requested), 'mountpoint': str(pool), 'branches': len(branches)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', nargs='?')
    parser.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    parser.add_argument('--branches-only', action='store_true')
    args = parser.parse_args()
    try:
        result = validate_backup_path(args.path, config_path=args.config, branches_only=args.branches_only)
    except BackupStorageError as exc:
        parser.exit(1, str(exc) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
