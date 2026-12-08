from __future__ import annotations

import argparse
import os
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Callable, Iterator, Optional, Sequence, TextIO

from .app_registry import (
    APP_ID_RE,
    LoadedManifest,
    ManifestError,
    check_secret_permissions,
    discover_manifests,
    prepare_runtime,
)
from .mutation_lock import (
    MutationLock,
    MutationLockError,
    acquire_mutation_lock,
    release_mutation_lock,
)
from .post_commit import report_post_commit_warning


DEFAULT_ENV_FILE = "server.env.docker"
COPY_CHUNK_SIZE = 1024 * 1024
CommandRunner = Callable[..., subprocess.CompletedProcess]


class AppDatabaseError(RuntimeError):
    pass


class AppDatabaseRestoreCancelled(AppDatabaseError):
    pass


@dataclass(frozen=True)
class RestoreResult:
    app_id: str
    archive: Path
    postgres_service: str
    backend_service: str
    restored: bool
    safety_backup: Path | None


def _resolve_env_file(root: Path, raw_path: str) -> Path:
    path = Path(raw_path)
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    if not path.is_file():
        raise AppDatabaseError(f"Environment file not found: {path}")
    return path


def _find_manifest(manifests: list[LoadedManifest], app_id: str) -> LoadedManifest:
    matches = [manifest for manifest in manifests if manifest.app_id == app_id]
    if not matches:
        raise AppDatabaseError(f"Unknown App id: {app_id}")
    return matches[0]


def _postgres_service(manifest: LoadedManifest) -> str:
    services = [
        name
        for name, service in manifest.data["compose"]["services"].items()
        if service.get("x-platform-template") == "postgres"
    ]
    if len(services) != 1:
        raise AppDatabaseError(
            f"{manifest.app_id} must declare exactly one PostgreSQL service for automatic database operations"
        )
    return services[0]


def _backend_service(manifest: LoadedManifest) -> str:
    services = [
        name
        for name, service in manifest.data["compose"]["services"].items()
        if service.get("x-platform-template") == "backend"
    ]
    if len(services) != 1:
        raise AppDatabaseError(
            f"{manifest.app_id} must declare exactly one backend service for automatic restore"
        )
    return services[0]


def _compose_command(root: Path, env_file: Path) -> list[str]:
    return [
        "docker",
        "compose",
        "-f",
        str(root / "compose.yaml"),
        "-f",
        str(root / ".runtime" / "compose.apps.yaml"),
        "--env-file",
        str(env_file),
    ]


def _default_output(root: Path, app_id: str, now: datetime) -> Path:
    timestamp = now.astimezone(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return root / "backups" / "apps" / app_id / f"{app_id}-db-{timestamp}.dump"


def _error_detail(completed: subprocess.CompletedProcess) -> str:
    stderr = completed.stderr
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", errors="replace")
    detail = str(stderr or "").strip()
    return detail.splitlines()[-1] if detail else f"exit {completed.returncode}"


def backup_app_database(
    root: Path,
    *,
    app_id: str,
    env_file_name: str = DEFAULT_ENV_FILE,
    output: Optional[Path] = None,
    runner: CommandRunner = subprocess.run,
    now: Optional[datetime] = None,
) -> Path:
    root = root.resolve()
    app_id = str(app_id or "").strip().lower()
    if not APP_ID_RE.fullmatch(app_id):
        raise AppDatabaseError(f"Invalid App id: {app_id!r}")

    env_file = _resolve_env_file(root, env_file_name)
    manifests = discover_manifests(root)
    manifest = _find_manifest(manifests, app_id)
    postgres_service = _postgres_service(manifest)
    check_secret_permissions(root, manifests)
    prepare_runtime(root, manifests)

    output_path = output or _default_output(root, app_id, now or datetime.now(timezone.utc))
    if not output_path.is_absolute():
        output_path = root / output_path
    output_path = output_path.resolve()
    if output_path.exists():
        raise AppDatabaseError(f"Backup output already exists: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    compose_command = _compose_command(root, env_file)
    dump_command = [
        *compose_command,
        "exec",
        "-T",
        postgres_service,
        "sh",
        "-ec",
        'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" '
        "--format=custom --no-owner --no-acl",
    ]

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.",
        suffix=".tmp",
        dir=output_path.parent,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    directory_descriptor = -1
    published = False
    try:
        with temporary_path.open("wb") as stream:
            try:
                completed = runner(
                    dump_command,
                    cwd=root,
                    shell=False,
                    check=False,
                    stdout=stream,
                    stderr=subprocess.PIPE,
                )
            except OSError as exc:
                raise AppDatabaseError(f"Unable to run PostgreSQL backup: {exc}") from exc
        if completed.returncode != 0:
            raise AppDatabaseError(f"PostgreSQL backup failed: {_error_detail(completed)}")
        if temporary_path.stat().st_size == 0:
            raise AppDatabaseError("PostgreSQL backup produced an empty file")
        os.chmod(temporary_path, 0o600)
        verify_command = [
            *compose_command,
            "exec",
            "-T",
            postgres_service,
            "pg_restore",
            "--list",
        ]
        with temporary_path.open("rb") as stream:
            try:
                verified = runner(
                    verify_command,
                    cwd=root,
                    shell=False,
                    check=False,
                    stdin=stream,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
            except OSError as exc:
                raise AppDatabaseError(f"Unable to verify PostgreSQL backup: {exc}") from exc
        if verified.returncode != 0:
            raise AppDatabaseError(
                f"PostgreSQL backup verification failed: {_error_detail(verified)}"
            )
        with temporary_path.open("rb") as stream:
            os.fsync(stream.fileno())
        if hasattr(os, "O_DIRECTORY"):
            directory_descriptor = os.open(output_path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.link(temporary_path, output_path)
        except FileExistsError as exc:
            raise AppDatabaseError(f"Backup output already exists: {output_path}") from exc
        except OSError as exc:
            raise AppDatabaseError(f"Unable to publish PostgreSQL backup atomically: {exc}") from exc
        published = True
    finally:
        if not published:
            try:
                temporary_path.unlink()
            except OSError:
                pass
            if directory_descriptor >= 0:
                try:
                    os.close(directory_descriptor)
                except OSError:
                    pass

    post_commit_errors: list[str] = []
    if directory_descriptor >= 0:
        try:
            os.fsync(directory_descriptor)
        except OSError as exc:
            post_commit_errors.append(f"backup directory fsync failed: {exc}")
    try:
        temporary_path.unlink()
    except OSError as exc:
        post_commit_errors.append(f"temporary link cleanup failed: {exc}")
    else:
        if directory_descriptor >= 0:
            try:
                os.fsync(directory_descriptor)
            except OSError as exc:
                post_commit_errors.append(f"backup directory cleanup fsync failed: {exc}")
    if directory_descriptor >= 0:
        try:
            os.close(directory_descriptor)
        except OSError as exc:
            post_commit_errors.append(f"backup directory descriptor close failed: {exc}")
    if post_commit_errors:
        report_post_commit_warning(
            "PostgreSQL backup was published, but post-publish durability/cleanup was incomplete: "
            + "; ".join(post_commit_errors)
        )

    return output_path


def _resolve_archive_path(root: Path, raw_path: Path) -> Path:
    candidate = raw_path if raw_path.is_absolute() else root / raw_path
    # abspath intentionally does not follow the final symbolic link. Calling
    # Path.resolve() here would hide the fact that the operator supplied one.
    archive = Path(os.path.abspath(candidate))
    try:
        archive_stat = archive.lstat()
    except FileNotFoundError as exc:
        raise AppDatabaseError(f"PostgreSQL archive not found: {archive}") from exc
    except OSError as exc:
        raise AppDatabaseError(f"Unable to inspect PostgreSQL archive {archive}: {exc}") from exc
    if stat.S_ISLNK(archive_stat.st_mode):
        raise AppDatabaseError(f"PostgreSQL archive must not be a symbolic link: {archive}")
    if not stat.S_ISREG(archive_stat.st_mode):
        raise AppDatabaseError(f"PostgreSQL archive must be a regular file: {archive}")
    if archive_stat.st_size == 0:
        raise AppDatabaseError(f"PostgreSQL archive is empty: {archive}")
    return archive


def _is_reparse_point(file_stat: os.stat_result) -> bool:
    attributes = int(getattr(file_stat, "st_file_attributes", 0))
    reparse_flag = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    return bool(attributes & reparse_flag)


def _ensure_private_directory(path: Path, description: str) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    before = os.stat(path, follow_symlinks=False)
    if _is_reparse_point(before) or not stat.S_ISDIR(before.st_mode):
        raise AppDatabaseError(f"The {description} path must be a real directory: {path}")
    get_effective_uid = getattr(os, "geteuid", None)
    if get_effective_uid is not None and before.st_uid != get_effective_uid():
        raise AppDatabaseError(f"The {description} directory must be owned by the current user: {path}")
    current_mode = stat.S_IMODE(before.st_mode)
    if get_effective_uid is not None and current_mode != 0o700:
        if (
            not getattr(os, "O_DIRECTORY", 0)
            or not getattr(os, "O_NOFOLLOW", 0)
            or not hasattr(os, "fchmod")
        ):
            raise AppDatabaseError(
                f"Unable to enforce private permissions on the {description} directory: {path}"
            )
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            opened = os.fstat(descriptor)
            if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
                raise AppDatabaseError(
                    f"The {description} directory changed while it was being secured: {path}"
                )
            os.fchmod(descriptor, 0o700)
            after = os.fstat(descriptor)
        finally:
            os.close(descriptor)
    else:
        after = os.stat(path, follow_symlinks=False)
    if (
        (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino)
        or (get_effective_uid is not None and stat.S_IMODE(after.st_mode) != 0o700)
    ):
        raise AppDatabaseError(f"Unable to secure the {description} directory: {path}")


def _archive_stat_signature(file_stat: os.stat_result) -> tuple[int, int, int, int, int, int, int]:
    return (
        int(file_stat.st_dev),
        int(file_stat.st_ino),
        int(file_stat.st_mode),
        int(file_stat.st_nlink),
        int(file_stat.st_size),
        int(getattr(file_stat, "st_mtime_ns", file_stat.st_mtime * 1_000_000_000)),
        int(getattr(file_stat, "st_ctime_ns", file_stat.st_ctime * 1_000_000_000)),
    )


@contextmanager
def _open_archive(archive: Path) -> Iterator[BinaryIO]:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_CLOEXEC", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(archive, flags)
    except OSError as exc:
        raise AppDatabaseError(f"Unable to open PostgreSQL archive {archive}: {exc}") from exc
    try:
        opened_stat = os.fstat(descriptor)
        try:
            current_stat = archive.lstat()
        except OSError as exc:
            raise AppDatabaseError(
                f"PostgreSQL archive changed while it was being opened: {archive}"
            ) from exc
        if stat.S_ISLNK(current_stat.st_mode):
            raise AppDatabaseError(f"PostgreSQL archive must not be a symbolic link: {archive}")
        if not stat.S_ISREG(opened_stat.st_mode):
            raise AppDatabaseError(f"PostgreSQL archive must be a regular file: {archive}")
        if opened_stat.st_size == 0:
            raise AppDatabaseError(f"PostgreSQL archive is empty: {archive}")
        if (opened_stat.st_dev, opened_stat.st_ino) != (current_stat.st_dev, current_stat.st_ino):
            raise AppDatabaseError(f"PostgreSQL archive changed while it was being opened: {archive}")
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1
            yield stream
    finally:
        if descriptor >= 0:
            os.close(descriptor)


@contextmanager
def _private_restore_archive_snapshot(root: Path, archive: Path) -> Iterator[BinaryIO]:
    runtime_directory = root / ".runtime"
    snapshot_directory = runtime_directory / "database-restore"
    _ensure_private_directory(runtime_directory, "platform runtime")
    _ensure_private_directory(snapshot_directory, "database restore snapshot")
    descriptor, temporary_name = tempfile.mkstemp(
        prefix="archive-",
        suffix=".dump",
        dir=snapshot_directory,
    )
    snapshot_path = Path(temporary_name)
    snapshot_stream: BinaryIO | None = None
    try:
        snapshot_stream = os.fdopen(descriptor, "w+b")
        descriptor = -1
        with _open_archive(archive) as source_stream:
            before = os.fstat(source_stream.fileno())
            copied = 0
            while True:
                chunk = source_stream.read(COPY_CHUNK_SIZE)
                if not chunk:
                    break
                snapshot_stream.write(chunk)
                copied += len(chunk)
            after = os.fstat(source_stream.fileno())
        if _archive_stat_signature(before) != _archive_stat_signature(after) or copied != before.st_size:
            raise AppDatabaseError(
                f"PostgreSQL archive changed while its private restore snapshot was being created: {archive}"
            )
        snapshot_stream.flush()
        os.fsync(snapshot_stream.fileno())
        snapshot_stream.seek(0)
        yield snapshot_stream
    finally:
        if snapshot_stream is not None:
            try:
                snapshot_stream.close()
            except OSError as exc:
                report_post_commit_warning(
                    "Database restore snapshot stream cleanup was incomplete after the restore "
                    f"result was determined: {snapshot_path}: {exc}"
                )
        elif descriptor >= 0:
            try:
                os.close(descriptor)
            except OSError as exc:
                report_post_commit_warning(
                    f"Database restore snapshot descriptor cleanup was incomplete: {snapshot_path}: {exc}"
                )
        try:
            snapshot_path.unlink()
        except OSError as exc:
            report_post_commit_warning(
                "Database restore snapshot cleanup was incomplete; the private 0600 snapshot remains at "
                f"{snapshot_path}: {exc}"
            )


def _run_database_command(
    runner: CommandRunner,
    command: list[str],
    *,
    root: Path,
    description: str,
    **kwargs,
) -> subprocess.CompletedProcess:
    try:
        completed = runner(
            command,
            cwd=root,
            shell=False,
            check=False,
            stderr=subprocess.PIPE,
            **kwargs,
        )
    except OSError as exc:
        raise AppDatabaseError(f"Unable to {description}: {exc}") from exc
    if completed.returncode != 0:
        raise AppDatabaseError(f"Unable to {description}: {_error_detail(completed)}")
    return completed


def _validate_restore_archive(
    root: Path,
    *,
    compose_command: list[str],
    postgres_service: str,
    archive_stream: BinaryIO,
    runner: CommandRunner,
) -> None:
    _run_database_command(
        runner,
        [*compose_command, "exec", "-T", postgres_service, "pg_restore", "--list"],
        root=root,
        description="validate PostgreSQL archive",
        stdin=archive_stream,
        stdout=subprocess.DEVNULL,
    )


def _completed_stdout(completed: subprocess.CompletedProcess) -> str:
    output = completed.stdout
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace").strip()
    return str(output or "").strip()


def _wait_for_backend_health(
    root: Path,
    *,
    compose_command: list[str],
    backend_service: str,
    timeout_seconds: float,
    runner: CommandRunner,
    monotonic: Callable[[], float],
    sleeper: Callable[[float], None],
) -> None:
    deadline = monotonic() + timeout_seconds
    last_status = "container not found"
    while True:
        listed = _run_database_command(
            runner,
            [*compose_command, "ps", "-q", backend_service],
            root=root,
            description=f"locate backend service {backend_service}",
            stdout=subprocess.PIPE,
            text=True,
        )
        listed_output = _completed_stdout(listed)
        container_id = listed_output.splitlines()[0] if listed_output else ""
        if container_id:
            inspected = _run_database_command(
                runner,
                [
                    "docker",
                    "inspect",
                    "--format",
                    "{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}",
                    container_id,
                ],
                root=root,
                description=f"inspect backend service {backend_service}",
                stdout=subprocess.PIPE,
                text=True,
            )
            last_status = _completed_stdout(inspected).lower() or "unknown"
            if last_status == "healthy":
                return
            if last_status in {"dead", "exited", "removing", "unhealthy"}:
                raise AppDatabaseError(
                    f"Backend service {backend_service} did not recover after restore: {last_status}"
                )
        if monotonic() >= deadline:
            raise AppDatabaseError(
                f"Timed out waiting for backend service {backend_service} health "
                f"after {timeout_seconds:g} seconds (last status: {last_status})"
            )
        sleeper(min(1.0, max(0.0, deadline - monotonic())))


def restore_app_database(
    root: Path,
    *,
    app_id: str,
    archive: Path,
    env_file_name: str = DEFAULT_ENV_FILE,
    perform_restore: bool = False,
    confirmed: bool = False,
    health_timeout_seconds: float = 120.0,
    runner: CommandRunner = subprocess.run,
    database_backup: Callable[..., Path] = backup_app_database,
    monotonic: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
) -> RestoreResult:
    root = root.resolve()
    app_id = str(app_id or "").strip().lower()
    if not APP_ID_RE.fullmatch(app_id):
        raise AppDatabaseError(f"Invalid App id: {app_id!r}")
    if health_timeout_seconds <= 0:
        raise AppDatabaseError("Health timeout must be greater than zero")
    if perform_restore and not confirmed:
        raise AppDatabaseRestoreCancelled(
            "Database restore was not confirmed; use --yes or type the exact App id interactively"
        )

    archive_path = _resolve_archive_path(root, archive)
    env_file = _resolve_env_file(root, env_file_name)
    mutation_lock: MutationLock | None = None
    try:
        try:
            mutation_lock = acquire_mutation_lock(root)
        except MutationLockError as exc:
            raise AppDatabaseError(str(exc)) from exc

        manifests = discover_manifests(root)
        manifest = _find_manifest(manifests, app_id)
        postgres_service = _postgres_service(manifest)
        backend_service = _backend_service(manifest)
        check_secret_permissions(root, manifests)
        prepare_runtime(root, manifests)
        compose_command = _compose_command(root, env_file)

        with _private_restore_archive_snapshot(root, archive_path) as archive_stream:
            _validate_restore_archive(
                root,
                compose_command=compose_command,
                postgres_service=postgres_service,
                archive_stream=archive_stream,
                runner=runner,
            )
            if not perform_restore:
                return RestoreResult(
                    app_id=app_id,
                    archive=archive_path,
                    postgres_service=postgres_service,
                    backend_service=backend_service,
                    restored=False,
                    safety_backup=None,
                )

            try:
                safety_backup = database_backup(
                    root,
                    app_id=app_id,
                    env_file_name=str(env_file),
                )
            except (AppDatabaseError, ManifestError, OSError) as exc:
                raise AppDatabaseError(
                    f"Safety backup failed; the database was not changed: {exc}"
                ) from exc

            restore_error: BaseException | None = None
            restart_error: AppDatabaseError | None = None
            stop_attempted = False
            try:
                stop_attempted = True
                _run_database_command(
                    runner,
                    [*compose_command, "stop", "--timeout", "30", backend_service],
                    root=root,
                    description=f"stop backend service {backend_service}",
                    stdout=subprocess.DEVNULL,
                )
                archive_stream.seek(0)
                restore_command = [
                    *compose_command,
                    "exec",
                    "-T",
                    postgres_service,
                    "sh",
                    "-ec",
                    'exec pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" '
                    "--clean --if-exists --no-owner --no-acl --exit-on-error --single-transaction",
                ]
                _run_database_command(
                    runner,
                    restore_command,
                    root=root,
                    description=f"restore PostgreSQL database for {app_id}",
                    stdin=archive_stream,
                    stdout=subprocess.DEVNULL,
                )
            except BaseException as exc:
                restore_error = exc
            finally:
                if stop_attempted:
                    try:
                        _run_database_command(
                            runner,
                            [*compose_command, "start", backend_service],
                            root=root,
                            description=f"restart backend service {backend_service}",
                            stdout=subprocess.DEVNULL,
                        )
                    except AppDatabaseError as exc:
                        restart_error = exc

            if restore_error is not None:
                if restart_error is not None:
                    raise AppDatabaseError(
                        f"{restore_error}; additionally, {restart_error}. "
                        f"Pre-restore safety backup: {safety_backup}"
                    ) from restore_error
                raise AppDatabaseError(
                    f"{restore_error}. Pre-restore safety backup: {safety_backup}"
                ) from restore_error
            if restart_error is not None:
                raise AppDatabaseError(
                    f"{restart_error}. Pre-restore safety backup: {safety_backup}"
                ) from restart_error

            try:
                _wait_for_backend_health(
                    root,
                    compose_command=compose_command,
                    backend_service=backend_service,
                    timeout_seconds=health_timeout_seconds,
                    runner=runner,
                    monotonic=monotonic,
                    sleeper=sleeper,
                )
            except AppDatabaseError as exc:
                raise AppDatabaseError(
                    f"{exc}. Pre-restore safety backup: {safety_backup}"
                ) from exc
            return RestoreResult(
                app_id=app_id,
                archive=archive_path,
                postgres_service=postgres_service,
                backend_service=backend_service,
                restored=True,
                safety_backup=safety_backup,
            )
    finally:
        release_mutation_lock(mutation_lock)


def _positive_timeout(raw_value: str) -> float:
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number greater than zero") from exc
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return value


def build_restore_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Validate a PostgreSQL custom dump for one App, or restore it with explicit confirmation"
        )
    )
    parser.add_argument("app_id", metavar="APP_ID")
    parser.add_argument("archive", metavar="CUSTOM_DUMP", type=Path)
    parser.add_argument("--env-file", default=DEFAULT_ENV_FILE)
    parser.add_argument(
        "--restore",
        action="store_true",
        help="perform the destructive restore; without this flag only validation is run",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="confirm non-interactively (requires --restore)",
    )
    parser.add_argument(
        "--health-timeout",
        type=_positive_timeout,
        default=120.0,
        metavar="SECONDS",
    )
    return parser


def _is_interactive(stream: TextIO) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, OSError):
        return False


def _confirm_restore(app_id: str, *, stdin: TextIO, stdout: TextIO) -> bool:
    print(
        f"This will replace the PostgreSQL database for App {app_id!r}. "
        f"Type the exact App id ({app_id}) to continue: ",
        end="",
        flush=True,
        file=stdout,
    )
    answer = stdin.readline()
    return bool(answer and answer.strip() == app_id)


def restore_main(
    argv: Optional[Sequence[str]] = None,
    *,
    root: Optional[Path] = None,
    runner: CommandRunner = subprocess.run,
    database_backup: Callable[..., Path] = backup_app_database,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    args = build_restore_cli_parser().parse_args(argv)
    root = (root or Path(__file__).resolve().parents[1]).resolve()
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr

    if args.yes and not args.restore:
        print("restore-app-db: --yes requires --restore", file=stderr)
        return 2

    confirmed = False
    if args.restore:
        if args.yes:
            confirmed = True
        elif not _is_interactive(stdin):
            print(
                "restore-app-db: non-interactive restore requires both --restore and --yes",
                file=stderr,
            )
            return 2
        elif not _confirm_restore(args.app_id.strip().lower(), stdin=stdin, stdout=stdout):
            print("Database restore cancelled; no database changes were made.", file=stdout)
            return 2
        else:
            confirmed = True

    try:
        result = restore_app_database(
            root,
            app_id=args.app_id,
            archive=args.archive,
            env_file_name=args.env_file,
            perform_restore=args.restore,
            confirmed=confirmed,
            health_timeout_seconds=args.health_timeout,
            runner=runner,
            database_backup=database_backup,
        )
    except AppDatabaseRestoreCancelled as exc:
        print(f"restore-app-db: {exc}", file=stderr)
        return 2
    except (AppDatabaseError, ManifestError) as exc:
        print(f"restore-app-db: {exc}", file=stderr)
        return 1

    if not result.restored:
        print(f"PostgreSQL archive is valid: {result.archive}", file=stdout)
        print(
            f"Plan only: App {result.app_id}; stop {result.backend_service}; "
            f"restore through {result.postgres_service}; restart and check backend health.",
            file=stdout,
        )
        print("No database changes were made. Add --restore and confirm to execute.", file=stdout)
        return 0

    print(f"App database restore completed: {result.app_id}", file=stdout)
    print(f"Pre-restore safety backup: {result.safety_backup}", file=stdout)
    print(f"Backend service is healthy: {result.backend_service}", file=stdout)
    return 0


def build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Back up one manifest-managed App PostgreSQL database")
    parser.add_argument("app_id", metavar="APP_ID")
    parser.add_argument("--env-file", default=DEFAULT_ENV_FILE)
    parser.add_argument("--output", type=Path)
    return parser


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    root: Optional[Path] = None,
    runner: CommandRunner = subprocess.run,
) -> int:
    args = build_cli_parser().parse_args(argv)
    root = (root or Path(__file__).resolve().parents[1]).resolve()
    mutation_lock = None
    try:
        mutation_lock = acquire_mutation_lock(root)
        output = backup_app_database(
            root,
            app_id=args.app_id,
            env_file_name=args.env_file,
            output=args.output,
            runner=runner,
        )
    except (AppDatabaseError, ManifestError, MutationLockError) as exc:
        print(f"backup-app-db: {exc}", file=sys.stderr)
        return 1
    finally:
        release_mutation_lock(mutation_lock)
    print(f"App database backup written to: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
