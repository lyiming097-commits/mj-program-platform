"""Paired PostgreSQL and media backups for dev-management."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .app_database import AppDatabaseError, backup_app_database
from .mutation_lock import MutationLockError, acquire_mutation_lock, release_mutation_lock


APP_ID = "dev-management"
WRITERS = ("dev-management-catalog-scheduler", "dev-management-catalog-worker", "dev-management-backend")
MEDIA_CONTAINER = "mj_dev_management_backend"
MEDIA_MOUNT = "/app/media"
MEDIA_VOLUME = "mj_program_dev_management_media"
DATABASE_CONTAINER = "mj_dev_management_postgres"
BACKUP_PREFIX = "paired-"
RETENTION_DAYS = 30
MIN_RETAINED = 3
MAX_AGE = timedelta(hours=26)
HEALTH_TIMEOUT_SECONDS = 120


class BackupError(RuntimeError):
    pass


def _private_directory(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir() or path.stat().st_uid != os.geteuid():
        raise BackupError(f"Backup directory must be owned by the current user: {path}")
    path.chmod(0o700)


def _run(command: list[str], *, root: Path, stdout=None) -> str:
    completed = subprocess.run(command, cwd=root, stdout=stdout or subprocess.PIPE,
                               stderr=subprocess.PIPE, check=False)
    if completed.returncode:
        detail = completed.stderr.decode("utf-8", errors="replace").strip().splitlines()
        message = detail[-1] if detail else str(completed.returncode)
        raise BackupError(f"Command failed ({' '.join(command[:3])}): {message}")
    return completed.stdout.decode("utf-8", errors="replace").strip() if completed.stdout is not None else ""


def _create_private(path: Path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")


def _compose(root: Path, env_file: Path) -> list[str]:
    return ["docker", "compose", "-f", str(root / "compose.yaml"),
            "-f", str(root / ".runtime" / "compose.apps.yaml"), "--env-file", str(env_file)]


def _validate_services(root: Path, compose: list[str]) -> None:
    running = set(_run([*compose, "ps", "--services", "--status", "running", *WRITERS,
                        "dev-management-postgres"], root=root).splitlines())
    expected = {*WRITERS, "dev-management-postgres"}
    if running != expected:
        raise BackupError(f"All dev-management writers and PostgreSQL must be running: {sorted(expected - running)}")
    mounts = json.loads(_run(["docker", "inspect", "--format", "{{json .Mounts}}", MEDIA_CONTAINER], root=root))
    matches = [mount for mount in mounts if mount.get("Destination") == MEDIA_MOUNT]
    if len(matches) != 1 or matches[0].get("Type") != "volume" or matches[0].get("Name") != MEDIA_VOLUME:
        raise BackupError("The dev-management media mount does not match the expected named volume")


def _check_space(root: Path, compose: list[str], destination: Path) -> None:
    output = _run([*compose, "exec", "-T", "dev-management-backend", "du", "-sb", MEDIA_MOUNT], root=root)
    try:
        media_size = int(output.split()[0])
    except (ValueError, IndexError) as exc:
        raise BackupError("Unable to determine media volume size") from exc
    required = max(2 * 1024**3, 2 * media_size + 1024**3)
    if shutil.disk_usage(destination).free < required:
        raise BackupError(f"Insufficient backup disk space; at least {required} bytes free required")


def _wait_for_writers(root: Path, compose: list[str]) -> None:
    deadline = time.monotonic() + HEALTH_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        try:
            entries = json.loads(_run([*compose, "ps", "--format", "json", *WRITERS], root=root))
            if isinstance(entries, dict):
                entries = [entries]
            by_service = {entry.get("Service"): entry for entry in entries}
            if all(by_service.get(service, {}).get("State") == "running" for service in WRITERS) and (
                by_service["dev-management-backend"].get("Health") == "healthy"
            ):
                return
        except (BackupError, json.JSONDecodeError, KeyError):
            pass
        time.sleep(2)
    raise BackupError("dev-management services did not recover to a healthy state")


def _capture(root: Path, env_file: Path, compose: list[str], directory: Path) -> None:
    image = _run(["docker", "inspect", "--format", "{{.Image}}", DATABASE_CONTAINER], root=root)
    if not image.startswith("sha256:"):
        raise BackupError("Cannot identify the local PostgreSQL image for the media reader")
    attempted_stop = False
    error: BaseException | None = None
    try:
        attempted_stop = True
        _run([*compose, "stop", "--timeout", "120", *WRITERS], root=root)
        backup_app_database(root, app_id=APP_ID, env_file_name=str(env_file), output=directory / "database.dump")
        with _create_private(directory / "media.tar") as output:
            _run(["docker", "run", "--rm", "--network", "none", "--read-only",
                  "--security-opt", "no-new-privileges", "--mount",
                  f"type=volume,source={MEDIA_VOLUME},target=/source,readonly", "--entrypoint", "tar",
                  image, "-C", "/source", "-cf", "-", "."], root=root, stdout=output)
            output.flush()
            os.fsync(output.fileno())
    except BaseException as exc:
        error = exc
    finally:
        if attempted_stop:
            try:
                _run([*compose, "start", *WRITERS], root=root)
                _wait_for_writers(root, compose)
            except BaseException as restart_error:
                raise BackupError(
                    f"Service recovery failed: {restart_error}; capture error: {error}"
                ) from restart_error
    if error is not None:
        raise error


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_media(path: Path) -> None:
    try:
        with tarfile.open(path, "r:gz") as archive:
            for member in archive:
                parts = Path(member.name).parts
                if member.name.startswith("/") or ".." in parts or not (member.isfile() or member.isdir()):
                    raise BackupError(f"Unsafe media archive entry: {member.name}")
                if member.isfile():
                    stream = archive.extractfile(member)
                    if stream is None:
                        raise BackupError(f"Unreadable media archive entry: {member.name}")
                    with stream:
                        for _ in iter(lambda: stream.read(1024 * 1024), b""):
                            pass
    except (tarfile.TarError, EOFError) as exc:
        raise BackupError(f"Invalid media archive: {exc}") from exc
    if path.stat().st_size == 0:
        raise BackupError("Empty media archive")


def _write_private(path: Path, content: bytes) -> None:
    with _create_private(path) as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())


def _finish(directory: Path, timestamp: datetime) -> None:
    source = directory / "media.tar"
    media = directory / "media.tar.gz"
    with source.open("rb") as original, _create_private(media) as target:
        with gzip.GzipFile(fileobj=target, mode="wb", compresslevel=1, mtime=0) as compressed:
            shutil.copyfileobj(original, compressed, length=1024 * 1024)
        target.flush()
        os.fsync(target.fileno())
    _verify_media(media)
    metadata = {
        "app": APP_ID,
        "createdAt": timestamp.isoformat(),
        "files": {name: {"bytes": (directory / name).stat().st_size, "sha256": _sha256(directory / name)}
                  for name in ("database.dump", "media.tar.gz")},
    }
    manifest = json.dumps(metadata, ensure_ascii=True, sort_keys=True).encode("utf-8") + b"\n"
    _write_private(directory / "manifest.json", manifest)
    source.unlink()
    _write_private(directory / "COMPLETE", hashlib.sha256(manifest).hexdigest().encode("ascii") + b"\n")
    if hasattr(os, "O_DIRECTORY"):
        descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _complete_sets(destination: Path) -> list[tuple[datetime, Path]]:
    result = []
    for directory in destination.iterdir():
        if not directory.is_dir() or directory.is_symlink() or not directory.name.startswith(BACKUP_PREFIX):
            continue
        try:
            stamp = datetime.strptime(
                directory.name[len(BACKUP_PREFIX):], "%Y%m%dT%H%M%SZ"
            ).replace(tzinfo=timezone.utc)
            manifest = (directory / "manifest.json").read_bytes()
            if (directory / "COMPLETE").read_text(encoding="ascii").strip() != hashlib.sha256(manifest).hexdigest():
                continue
            files = json.loads(manifest)["files"]
            expected = {"database.dump", "media.tar.gz"}
            if set(files) != expected or any(not (directory / name).is_file() for name in expected):
                continue
        except (ValueError, OSError, KeyError, json.JSONDecodeError):
            continue
        result.append((stamp, directory))
    return sorted(result, reverse=True)


def _prune(destination: Path, now: datetime) -> None:
    for index, (stamp, directory) in enumerate(_complete_sets(destination)):
        if index >= MIN_RETAINED and now - stamp > timedelta(days=RETENTION_DAYS):
            shutil.rmtree(directory)


def check_latest(destination: Path, now: datetime) -> Path:
    sets = _complete_sets(destination) if destination.is_dir() else []
    for stamp, directory in sets:
        if stamp > now + timedelta(minutes=5):
            continue
        if now - stamp > MAX_AGE:
            break
        try:
            files = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))["files"]
            if all(
                (directory / name).stat().st_size == details["bytes"]
                and _sha256(directory / name) == details["sha256"]
                for name, details in files.items()
            ):
                return directory
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    raise BackupError("No verified dev-management backup in the last 26 hours")


def _record_attempt(destination: Path, now: datetime, error: BaseException | None = None) -> None:
    sets = _complete_sets(destination)
    status = {
        "lastAttemptAt": now.isoformat(),
        "lastAttemptResult": "failed" if error else "success",
        "lastSuccessAt": sets[0][0].isoformat() if sets else None,
        "error": str(error)[:500] if error else None,
    }
    descriptor, temporary_name = tempfile.mkstemp(prefix=".status-", suffix=".tmp", dir=destination)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(json.dumps(status, ensure_ascii=True).encode("utf-8") + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination / "status.json")
    finally:
        temporary.unlink(missing_ok=True)


def perform_backup(root: Path, *, env_file: Path, now: datetime | None = None) -> Path:
    root = root.resolve()
    env_file = env_file if env_file.is_absolute() else root / env_file
    if not env_file.is_file():
        raise BackupError(f"Environment file not found: {env_file}")
    now = now or datetime.now(timezone.utc)
    destination = root / "backups" / "apps" / APP_ID / "paired"
    lock = acquire_mutation_lock(root)
    try:
        _private_directory(destination)
        try:
            compose = _compose(root, env_file)
            _validate_services(root, compose)
            _check_space(root, compose, destination)
            directory = destination / f"{BACKUP_PREFIX}{now:%Y%m%dT%H%M%SZ}"
            directory.mkdir(mode=0o700)
            _capture(root, env_file, compose, directory)
            _finish(directory, now)
            _prune(destination, now)
        except BaseException as exc:
            try:
                _record_attempt(destination, now, exc)
            except OSError as status_error:
                print(f"Could not record backup failure: {status_error}", file=sys.stderr)
            raise
        _record_attempt(destination, now)
        return directory
    finally:
        release_mutation_lock(lock)


def main(argv: list[str] | None = None, *, root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create or check a paired dev-management backup")
    parser.add_argument("--env-file", type=Path, default=Path("server.env.docker"))
    parser.add_argument("--check", action="store_true", help="fail if the latest complete set is over 26 hours old")
    args = parser.parse_args(argv)
    root = (root or Path(__file__).resolve().parents[1]).resolve()
    previous_handler = signal.getsignal(signal.SIGTERM)

    def interrupt(_signum, _frame):
        raise BackupError("Interrupted by SIGTERM")

    signal.signal(signal.SIGTERM, interrupt)
    try:
        try:
            if args.check:
                result = check_latest(root / "backups" / "apps" / APP_ID / "paired", datetime.now(timezone.utc))
            else:
                result = perform_backup(root, env_file=args.env_file)
        except (BackupError, AppDatabaseError, MutationLockError, OSError, KeyboardInterrupt) as exc:
            print(f"dev-management backup failed: {exc}", file=sys.stderr)
            return 1
    finally:
        signal.signal(signal.SIGTERM, previous_handler)
    print(f"dev-management backup healthy: {result}")
    return 0
