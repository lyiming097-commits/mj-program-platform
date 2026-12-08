from __future__ import annotations

import argparse
import os
import platform
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Optional, Sequence, TextIO

from .app_registry import (
    APP_ID_RE,
    LoadedManifest,
    ManifestError,
    check_secret_permissions,
    discover_manifests,
    ensure_secrets,
    validate_runtime_model,
)
from .mutation_lock import (
    MUTATION_LOCK_HELD_ENV,
    MutationLockError,
    acquire_mutation_lock,
    release_mutation_lock,
)
from .process_environment import deployment_subprocess_environment
from .scaffold import TASK_BASE_REF_PLACEHOLDER, _python_api_module, scaffold_app


DEFAULT_ENV_FILE = "server.env.docker"
DEFAULT_LOCAL_ENV_FILE = "local.env.docker"
DOCKER_PROBE_TIMEOUT_SECONDS = 20

REQUIRED_REPOSITORY_DIRECTORIES = (
    Path("apps"),
    Path("packages/platform-backend/platform_auth"),
    Path("packages/platform-ui"),
)
REQUIRED_REPOSITORY_FILES = (
    Path(".gitattributes"),
    Path(".dockerignore"),
    Path("compose.yaml"),
    Path("docker/backend/entrypoint.sh"),
    Path("docker/backend/sitecustomize.py"),
    Path("docker/frontend/nginx.conf"),
    Path("docker/gateway/nginx.conf"),
    Path("platform_runtime/templates/frontend-package-lock.json"),
    Path("platform_runtime/atomic_exchange.py"),
    Path("platform_runtime/post_commit.py"),
    Path("platform_runtime/process_environment.py"),
    Path("platform_runtime/strict_json.py"),
    Path("scripts/app-deploy.sh"),
    Path("scripts/app-deploy.ps1"),
    Path("scripts/package_app.py"),
    Path("scripts/import_app.py"),
    Path("scripts/backup_app_db.py"),
    Path("scripts/restore_app_db.py"),
)

CommandRunner = Callable[..., Any]
ExecutableFinder = Callable[[str], Optional[str]]


class NewAppError(RuntimeError):
    pass


class NewAppCancelled(NewAppError):
    pass


def build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Create, validate and optionally deploy a standard platform App",
    )
    parser.add_argument("app_id", metavar="APP_ID", help="lowercase App id, for example erp")
    parser.add_argument("--name", help="Portal display name; defaults to APP_ID")
    parser.add_argument("--description", help="Portal description")
    parser.add_argument("--icon", default="PanelsTopLeft", help="Lucide icon name")
    parser.add_argument("--order", type=int, default=100, help="Portal sort order")
    parser.add_argument(
        "--env-file",
        help=(
            f"deployment environment file; --deploy defaults to {DEFAULT_ENV_FILE}, "
            f"while a later-deploy hint defaults to {DEFAULT_LOCAL_ENV_FILE}"
        ),
    )
    deploy_group = parser.add_mutually_exclusive_group()
    deploy_group.add_argument("--deploy", dest="deploy", action="store_true", help="deploy after validation")
    deploy_group.add_argument("--no-deploy", dest="deploy", action="store_false", help="create without deploying")
    parser.set_defaults(deploy=None)
    parser.add_argument("--yes", action="store_true", help="skip the final interactive confirmation")
    return parser


def _normalize_app_id(raw_app_id: str) -> str:
    app_id = str(raw_app_id or "").strip().lower()
    if not APP_ID_RE.fullmatch(app_id):
        raise NewAppError(
            "APP_ID must contain only lowercase letters, digits and hyphens, start with a letter or digit, "
            "and be at most 64 characters"
        )
    return app_id


def _is_interactive(stream: TextIO) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, OSError):
        return False


def _prompt_text(prompt: str, default: str, *, stdin: TextIO, stdout: TextIO) -> str:
    suffix = f" [{default}]" if default else " (optional)"
    print(f"{prompt}{suffix}: ", end="", flush=True, file=stdout)
    value = stdin.readline()
    if not value:
        return default
    normalized = value.strip()
    return normalized or default


def _prompt_yes_no(prompt: str, *, default: bool, stdin: TextIO, stdout: TextIO) -> bool:
    suffix = "Y/n" if default else "y/N"
    while True:
        print(f"{prompt} [{suffix}]: ", end="", flush=True, file=stdout)
        value = stdin.readline()
        if not value or not value.strip():
            return default
        normalized = value.strip().lower()
        if normalized in {"y", "yes"}:
            return True
        if normalized in {"n", "no"}:
            return False
        print("Please answer yes or no.", file=stdout)


def _check_repository(root: Path) -> None:
    if not root.is_dir():
        raise NewAppError(f"Repository root does not exist: {root}")
    missing = [
        relative_path.as_posix()
        for relative_path in REQUIRED_REPOSITORY_DIRECTORIES
        if not (root / relative_path).is_dir()
    ]
    missing.extend(
        relative_path.as_posix()
        for relative_path in REQUIRED_REPOSITORY_FILES
        if not (root / relative_path).is_file()
    )
    if missing:
        raise NewAppError("Not a complete platform repository; missing: " + ", ".join(missing))


def _check_target(root: Path, app_id: str) -> Path:
    target = root / "apps" / app_id
    if target.exists() or target.is_symlink():
        raise NewAppError(f"Target App directory already exists: apps/{app_id}")
    return target


def _resolve_env_file(root: Path, raw_path: str) -> Path:
    candidate = Path(str(raw_path or "").strip())
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    if not resolved.is_file():
        raise NewAppError(f"Deployment environment file not found: {resolved}")
    return resolved


def _probe_command(
    command: Sequence[str],
    *,
    root: Path,
    runner: CommandRunner,
    description: str,
) -> None:
    try:
        completed = runner(
            list(command),
            cwd=root,
            shell=False,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=DOCKER_PROBE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise NewAppError(f"{description} timed out") from exc
    except OSError as exc:
        raise NewAppError(f"Unable to run {description}: {exc}") from exc
    if completed.returncode == 0:
        return
    stderr = str(getattr(completed, "stderr", "") or "").strip()
    stdout = str(getattr(completed, "stdout", "") or "").strip()
    detail = (stderr or stdout).splitlines()[-1] if stderr or stdout else f"exit {completed.returncode}"
    raise NewAppError(f"{description} failed: {detail}")


def _check_docker(root: Path, *, runner: CommandRunner, which: ExecutableFinder) -> str:
    docker = which("docker")
    if not docker:
        raise NewAppError("Docker executable was not found in PATH")
    _probe_command([docker, "compose", "version"], root=root, runner=runner, description="Docker Compose check")
    _probe_command([docker, "info"], root=root, runner=runner, description="Docker daemon check")
    return docker


def _build_deploy_command(
    root: Path,
    *,
    app_id: str,
    env_file: Path,
    platform_name: str,
    which: ExecutableFinder,
) -> list[str]:
    normalized_platform = platform_name.lower()
    if normalized_platform in {"windows", "darwin"}:
        powershell = which("pwsh")
        if normalized_platform == "windows" and not powershell:
            powershell = which("powershell")
        if not powershell:
            requirement = "PowerShell 7 (pwsh)" if normalized_platform == "darwin" else "PowerShell"
            raise NewAppError(f"{requirement} executable was not found in PATH")
        return [
            powershell,
            "-NoProfile",
            "-File",
            str(root / "scripts" / "app-deploy.ps1"),
            "-AppId",
            app_id,
            "-EnvFileName",
            str(env_file),
        ]
    bash = which("bash")
    if not bash:
        raise NewAppError("Bash executable was not found in PATH")
    return [bash, str(root / "scripts" / "app-deploy.sh"), app_id, str(env_file)]


def _run_deployment(
    root: Path,
    *,
    app_id: str,
    env_file: Path,
    runner: CommandRunner,
    which: ExecutableFinder,
    platform_name: str,
) -> None:
    command = _build_deploy_command(
        root,
        app_id=app_id,
        env_file=env_file,
        platform_name=platform_name,
        which=which,
    )
    try:
        child_environment = deployment_subprocess_environment()
        child_environment[MUTATION_LOCK_HELD_ENV] = "1"
        completed = runner(
            command,
            cwd=root,
            shell=False,
            check=False,
            env=child_environment,
        )
    except OSError as exc:
        raise NewAppError(f"Unable to start App deployment: {exc}") from exc
    if completed.returncode != 0:
        raise NewAppError(f"App deployment failed with exit code {completed.returncode}")


def _find_manifest(manifests: list[LoadedManifest], app_id: str) -> LoadedManifest:
    manifest = next((item for item in manifests if item.app_id == app_id), None)
    if manifest is None:
        raise NewAppError(f"Generated App manifest was not discovered: {app_id}")
    return manifest


def _relative_display(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)


def _manual_deploy_command(*, app_id: str, env_file_name: str, platform_name: str) -> str:
    normalized_platform = platform_name.lower()
    if normalized_platform == "windows":
        quoted_env_file = "'" + env_file_name.replace("'", "''") + "'"
        return (
            f".\\scripts\\app-deploy.ps1 -AppId {app_id} "
            f"-EnvFileName {quoted_env_file}"
        )
    if normalized_platform == "darwin":
        return shlex.join(
            [
                "pwsh",
                "-NoProfile",
                "-File",
                "scripts/app-deploy.ps1",
                "-AppId",
                app_id,
                "-EnvFileName",
                env_file_name,
            ]
        )
    return shlex.join(["scripts/app-deploy.sh", app_id, env_file_name])


def _print_kept_app_recovery(
    *,
    root: Path,
    target: Path,
    app_id: str,
    env_file_name: str,
    platform_name: str,
    stderr: TextIO,
) -> None:
    print(
        f"The generated App was kept at {_relative_display(root, target)}; "
        "created secrets and database volumes were not removed.",
        file=stderr,
    )
    print("After fixing the reported error, validate with: python3 scripts/appctl.py check", file=stderr)
    print(
        "Deploy when ready: "
        + _manual_deploy_command(
            app_id=app_id,
            env_file_name=env_file_name,
            platform_name=platform_name,
        ),
        file=stderr,
    )


def _print_result(
    *,
    root: Path,
    manifest: LoadedManifest,
    env_file: Optional[Path],
    env_file_name: str,
    deployed: bool,
    secrets_created: int,
    secrets_existing: int,
    platform_name: str,
    stdout: TextIO,
) -> None:
    app_id = manifest.app_id
    app_directory = root / "apps" / app_id
    api_module = _python_api_module(app_id)
    print("", file=stdout)
    print(f"App directory: {_relative_display(root, app_directory)}", file=stdout)
    print(f"Manifest: apps/{app_id}/app.manifest.yaml", file=stdout)
    print(f"Backend entry: apps/{app_id}/backend/{api_module}/views.py", file=stdout)
    print(f"Frontend entry: apps/{app_id}/frontend/src/App.vue", file=stdout)
    print(f"Frontend styles: apps/{app_id}/frontend/src/styles.css", file=stdout)
    package_python = "py -3" if platform_name.lower() == "windows" else "python3"
    print(
        "Package for handoff (replace the task baseline): "
        f"{package_python} scripts/package_app.py {app_id} --base {TASK_BASE_REF_PLACEHOLDER}",
        file=stdout,
    )
    print("Collaboration guide: docs/APP_COLLABORATION.md", file=stdout)
    print(f"Secrets: {secrets_created} created, {secrets_existing} already present", file=stdout)
    print("Routes:", file=stdout)
    for route in manifest.data["routes"]:
        suffix = " (exact)" if route.get("exact") else ""
        print(f"  {route['path']} -> {route['target']}{suffix}", file=stdout)
    if deployed:
        print(f"Deployment: complete ({env_file})", file=stdout)
        return
    print("Deployment: not run", file=stdout)
    print(
        "Deploy later: "
        + _manual_deploy_command(
            app_id=app_id,
            env_file_name=env_file_name,
            platform_name=platform_name,
        ),
        file=stdout,
    )


def run_new_app(
    args: argparse.Namespace,
    *,
    root: Path,
    stdin: TextIO,
    stdout: TextIO,
    runner: CommandRunner,
    which: ExecutableFinder,
    platform_name: str,
) -> None:
    root = root.resolve()
    app_id = _normalize_app_id(args.app_id)
    interactive = _is_interactive(stdin)

    name = args.name
    if name is None:
        name = _prompt_text("App display name", app_id, stdin=stdin, stdout=stdout) if interactive else app_id
    description = args.description
    if description is None:
        description = _prompt_text("App description", "", stdin=stdin, stdout=stdout) if interactive else ""
    deploy = args.deploy
    if deploy is None:
        deploy = (
            _prompt_yes_no("Deploy after creation?", default=False, stdin=stdin, stdout=stdout)
            if interactive
            else False
        )
    args.env_file = args.env_file or (DEFAULT_ENV_FILE if deploy else DEFAULT_LOCAL_ENV_FILE)

    _check_repository(root)
    _check_target(root, app_id)

    action = "create and deploy" if deploy else "create without deploying"
    if interactive and not args.yes:
        if not _prompt_yes_no(
            f"Proceed to {action} apps/{app_id}?",
            default=True,
            stdin=stdin,
            stdout=stdout,
        ):
            raise NewAppCancelled("Cancelled; no files were created")

    env_file = None
    if deploy:
        env_file = _resolve_env_file(root, args.env_file)
        _check_docker(root, runner=runner, which=which)

    try:
        mutation_lock = acquire_mutation_lock(root)
    except MutationLockError as exc:
        raise NewAppError(str(exc)) from exc
    try:
        existing_manifests = discover_manifests(root)
        validate_runtime_model(root, existing_manifests)
        target = scaffold_app(
            root,
            app_id=app_id,
            name=name,
            description=description,
            icon=args.icon,
            order=args.order,
            existing_manifests=existing_manifests,
        )
        print(f"Created validated App skeleton: {_relative_display(root, target)}", file=stdout)

        manifests = discover_manifests(root)
        target_manifest = _find_manifest(manifests, app_id)
        validate_runtime_model(root, manifests)
        secrets_created, secrets_existing = ensure_secrets(root, [target_manifest])
        check_secret_permissions(root, [target_manifest])
        print("Validated the complete runtime model and the new App secrets", file=stdout)

        if deploy:
            assert env_file is not None
            _run_deployment(
                root,
                app_id=app_id,
                env_file=env_file,
                runner=runner,
                which=which,
                platform_name=platform_name,
            )

        _print_result(
            root=root,
            manifest=target_manifest,
            env_file=env_file,
            env_file_name=args.env_file,
            deployed=bool(deploy),
            secrets_created=secrets_created,
            secrets_existing=secrets_existing,
            platform_name=platform_name,
            stdout=stdout,
        )
    finally:
        release_mutation_lock(mutation_lock)


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    root: Optional[Path] = None,
    stdin: Optional[TextIO] = None,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
    runner: CommandRunner = subprocess.run,
    which: ExecutableFinder = shutil.which,
    platform_name: Optional[str] = None,
) -> int:
    parser = build_cli_parser()
    args = parser.parse_args(argv)
    root = (root or Path(__file__).resolve().parents[1]).resolve()
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    platform_name = platform_name or platform.system()

    target_existed = False
    target: Optional[Path] = None
    try:
        normalized_app_id = _normalize_app_id(args.app_id)
        target = root / "apps" / normalized_app_id
        target_existed = target.exists() or target.is_symlink()
        run_new_app(
            args,
            root=root,
            stdin=stdin,
            stdout=stdout,
            runner=runner,
            which=which,
            platform_name=platform_name,
        )
    except NewAppCancelled as exc:
        print(str(exc), file=stdout)
        return 0
    except (ManifestError, NewAppError, OSError, subprocess.SubprocessError) as exc:
        print(f"new-app: {exc}", file=stderr)
        if target is not None and not target_existed and (target.exists() or target.is_symlink()):
            _print_kept_app_recovery(
                root=root,
                target=target,
                app_id=normalized_app_id,
                env_file_name=args.env_file,
                platform_name=platform_name,
                stderr=stderr,
            )
        return 1
    except KeyboardInterrupt:
        print("new-app: interrupted", file=stderr)
        if target is not None and not target_existed and (target.exists() or target.is_symlink()):
            _print_kept_app_recovery(
                root=root,
                target=target,
                app_id=normalized_app_id,
                env_file_name=args.env_file,
                platform_name=platform_name,
                stderr=stderr,
            )
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
