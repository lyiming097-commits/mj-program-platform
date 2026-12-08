from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Callable, Optional, Sequence, TextIO

from .app_registry import APP_ID_RE, ManifestError, discover_manifests, validate_runtime_model
from .git_safety import hardened_git_command, sanitized_git_environment
from .package_protocol import (
    PACKAGE_SCHEMA_VERSION,
    PLATFORM_API_VERSION,
    PlatformDependencyError,
    PlatformDependencyFingerprint,
    calculate_platform_dependency_fingerprint,
)
from .path_safety import portable_component_problem
from .post_commit import report_post_commit_warning
from .strict_json import DuplicateJsonKeyError, loads_without_duplicate_keys


PACKAGE_METADATA_PATH = "app-package.json"
DEFAULT_EXPORT_DIRECTORY = Path("export")
DEFAULT_BASE_REF = "origin/main"

MAX_FILE_COUNT = 10_000
MAX_FILE_SIZE = 100 * 1024 * 1024
MAX_TOTAL_SIZE = 500 * 1024 * 1024
MAX_MANIFEST_SIZE = 2 * 1024 * 1024
MAX_METADATA_SIZE = 1024 * 1024
MAX_ARCHIVE_PATH_BYTES = 1024
COPY_CHUNK_SIZE = 1024 * 1024
GIT_COMMAND_TIMEOUT_SECONDS = 10

SKIPPED_DIRECTORY_NAMES = frozenset(
    {
        ".cache",
        ".local",
        ".local-data",
        ".mypy_cache",
        ".postgres",
        ".pytest_cache",
        ".ruff_cache",
        ".runtime",
        ".venv",
        "__pycache__",
        "backups",
        "blob-report",
        "coverage",
        "dist",
        "export",
        "local-data",
        "logs",
        "node_modules",
        "playwright-report",
        "test-results",
        "venv",
    }
)
FORBIDDEN_DIRECTORY_NAMES = frozenset({".git", "secret", "secrets"})
SKIPPED_FILE_NAMES = frozenset(
    {
        ".coverage",
        ".ds_store",
        "nohup.out",
        "thumbs.db",
    }
)
FORBIDDEN_FILE_NAMES = frozenset(
    {
        ".env",
        ".git",
        "credentials.json",
        "db.sqlite3",
        "id_ed25519",
        "id_rsa",
        "secret",
        "secrets",
        "service-account.json",
    }
)
SKIPPED_FILE_SUFFIXES = (".log", ".pyc", ".pyo")
FORBIDDEN_FILE_SUFFIXES = (
    ".env",
    ".env.docker",
    ".key",
    ".p12",
    ".pem",
    ".pfx",
    ".secret",
)
SKIPPED_APP_PATHS = frozenset(
    {
        "backend/.thumb_cache",
        "backend/files",
        "backend/images",
        "backend/media",
        "backend/staticfiles",
        "backend/uploads",
    }
)
GIT_HEAD_RE = re.compile(r"^[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?$")

GitRunner = Callable[..., Any]


class PackageAppError(RuntimeError):
    pass


@dataclass(frozen=True)
class FileSnapshot:
    device: int
    inode: int
    size: int
    modified_ns: int
    mode: int
    links: int


@dataclass(frozen=True)
class PackageFile:
    source_path: Path
    archive_path: str
    size: int
    sha256: str
    snapshot: FileSnapshot
    archive_mode: int


@dataclass(frozen=True)
class PackageResult:
    output_path: Path
    archive_sha256: str
    file_count: int
    total_size: int
    git_head: Optional[str]
    git_dirty: Optional[bool]
    base_git_commit: str
    outside_changes_allowed: bool
    platform_dependencies: PlatformDependencyFingerprint
    skipped_paths: tuple[str, ...]


def build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Create a validated, self-describing ZIP package for one platform App",
    )
    parser.add_argument("app_id", metavar="APP_ID", help="lowercase App id, for example inventory")
    parser.add_argument(
        "--output",
        metavar="PATH",
        help="output ZIP path; defaults to export/APP_ID.app.zip",
    )
    parser.add_argument(
        "--base",
        required=True,
        metavar="GIT_REF",
        help="trusted platform baseline tag or commit assigned for this task",
    )
    parser.add_argument(
        "--allow-outside-changes",
        action="store_true",
        help=(
            "DANGEROUS: package even when changes outside apps/APP_ID exist; "
            "the exception is recorded and rejected by the importer unless separately approved"
        ),
    )
    return parser


def _normalize_app_id(raw_app_id: str) -> str:
    app_id = str(raw_app_id or "").strip().lower()
    if not APP_ID_RE.fullmatch(app_id):
        raise PackageAppError(
            "APP_ID must contain only lowercase letters, digits and hyphens, start with a letter or digit, "
            "and be at most 64 characters"
        )
    return app_id


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _is_reparse_point(file_stat: os.stat_result) -> bool:
    attributes = int(getattr(file_stat, "st_file_attributes", 0))
    reparse_flag = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    return bool(attributes & reparse_flag)


def _resolve_output(root: Path, app_root: Path, app_id: str, raw_output: Optional[str]) -> Path:
    candidate = Path(raw_output) if raw_output else DEFAULT_EXPORT_DIRECTORY / f"{app_id}.app.zip"
    if not candidate.is_absolute():
        candidate = root / candidate
    if candidate.is_symlink():
        raise PackageAppError(f"Output path must not be a symbolic link: {candidate}")
    try:
        output = candidate.resolve(strict=False)
    except RuntimeError as exc:
        raise PackageAppError(f"Unable to resolve output path: {candidate}") from exc
    if output == app_root or _is_within(output, app_root):
        raise PackageAppError("The output ZIP must be outside the App source directory")
    if output.exists() or output.is_symlink():
        raise PackageAppError(f"Output path already exists; choose a new path or remove it first: {output}")
    return output


def _validate_required_structure(app_root: Path, app_id: str) -> None:
    if not app_root.is_dir():
        raise PackageAppError(f"App directory does not exist: apps/{app_id}")
    if app_root.is_symlink() or _is_reparse_point(app_root.lstat()):
        raise PackageAppError(f"App directory must not be a symbolic link: apps/{app_id}")

    manifest_path = app_root / "app.manifest.yaml"
    for name in ("backend", "frontend"):
        required_directory = app_root / name
        if (
            not required_directory.is_dir()
            or required_directory.is_symlink()
            or _is_reparse_point(required_directory.lstat())
        ):
            raise PackageAppError(f"Required App directory is missing or invalid: apps/{app_id}/{name}")
    if (
        not manifest_path.is_file()
        or manifest_path.is_symlink()
        or _is_reparse_point(manifest_path.lstat())
    ):
        raise PackageAppError(f"Required App manifest is missing or invalid: apps/{app_id}/app.manifest.yaml")

    try:
        manifest_stat = manifest_path.stat()
    except OSError as exc:
        raise PackageAppError(f"Unable to inspect apps/{app_id}/app.manifest.yaml: {exc}") from exc
    if manifest_stat.st_size > MAX_MANIFEST_SIZE:
        raise PackageAppError(
            f"App manifest exceeds the {MAX_MANIFEST_SIZE}-byte safety limit: apps/{app_id}/app.manifest.yaml"
        )
    try:
        manifest = loads_without_duplicate_keys(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, DuplicateJsonKeyError) as exc:
        raise PackageAppError(
            f"App manifest must use the JSON subset of YAML and contain valid UTF-8 JSON: {exc}"
        ) from exc
    if not isinstance(manifest, dict):
        raise PackageAppError("App manifest must contain a JSON object")
    if manifest.get("id") != app_id:
        raise PackageAppError(
            f"App manifest id must match its directory: expected {app_id!r}, got {manifest.get('id')!r}"
        )


def _validate_platform_model(root: Path, app_id: str) -> None:
    try:
        manifests = discover_manifests(root)
        validate_runtime_model(root, manifests)
    except ManifestError as exc:
        raise PackageAppError(f"Platform manifest validation failed: {exc}") from exc
    if not any(manifest.app_id == app_id for manifest in manifests):
        raise PackageAppError(f"Validated platform model does not contain App {app_id!r}")


def _validate_entry_name(name: str, relative_path: str) -> None:
    if name in {"", ".", ".."} or "\\" in name:
        raise PackageAppError(f"Unsafe App path: {relative_path}")
    if any(unicodedata.category(character) in {"Cc", "Cf"} for character in name):
        raise PackageAppError(f"App paths must not contain control/format characters: {relative_path!r}")
    portability_problem = portable_component_problem(name)
    if portability_problem is not None:
        raise PackageAppError(f"Non-portable App path component {name!r} ({portability_problem}): {relative_path}")


def _is_skipped_directory_name(name: str) -> bool:
    lowered = name.casefold()
    return lowered in SKIPPED_DIRECTORY_NAMES or lowered.startswith("dist-")


def _is_skipped_file_name(name: str) -> bool:
    lowered = name.casefold()
    return lowered in SKIPPED_FILE_NAMES or lowered.endswith(SKIPPED_FILE_SUFFIXES)


def _is_forbidden_file_name(name: str) -> bool:
    lowered = name.casefold()
    if (
        lowered in FORBIDDEN_FILE_NAMES
        or lowered.startswith(".env")
        or ".env." in lowered
        or lowered.endswith(".dump")
        or lowered.endswith(".sqlite")
        or ".sqlite3" in lowered
    ):
        return True
    return any(lowered.endswith(suffix) for suffix in FORBIDDEN_FILE_SUFFIXES)


def _is_skipped_app_path(relative_path: str) -> bool:
    lowered = relative_path.casefold()
    return any(lowered == prefix or lowered.startswith(prefix + "/") for prefix in SKIPPED_APP_PATHS)


def _open_regular_file(
    path: Path,
    display_path: str,
    *,
    writable: bool = False,
) -> BinaryIO:
    flags = (os.O_RDWR if writable else os.O_RDONLY) | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise PackageAppError(f"Unable to open {display_path}: {exc}") from exc
    try:
        file_stat = os.fstat(descriptor)
        if not stat.S_ISREG(file_stat.st_mode):
            raise PackageAppError(f"Only regular files can be packaged: {display_path}")
        return os.fdopen(descriptor, "r+b" if writable else "rb")
    except Exception:
        os.close(descriptor)
        raise


def _snapshot(file_stat: os.stat_result) -> FileSnapshot:
    return FileSnapshot(
        device=int(file_stat.st_dev),
        inode=int(file_stat.st_ino),
        size=int(file_stat.st_size),
        modified_ns=int(file_stat.st_mtime_ns),
        mode=stat.S_IMODE(file_stat.st_mode),
        links=int(file_stat.st_nlink),
    )


def _same_snapshot(left: FileSnapshot, right: FileSnapshot) -> bool:
    return left == right


def _hash_source_file(path: Path, display_path: str) -> tuple[str, FileSnapshot]:
    digest = hashlib.sha256()
    with _open_regular_file(path, display_path) as source:
        before = _snapshot(os.fstat(source.fileno()))
        if before.links != 1:
            raise PackageAppError(f"Hard-linked files cannot be packaged: {display_path}")
        if before.size > MAX_FILE_SIZE:
            raise PackageAppError(
                f"File exceeds the {MAX_FILE_SIZE}-byte per-file safety limit: {display_path}"
            )
        while True:
            chunk = source.read(COPY_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
        after = _snapshot(os.fstat(source.fileno()))
    if not _same_snapshot(before, after):
        raise PackageAppError(f"File changed while it was being inspected: {display_path}")
    return digest.hexdigest(), after


def _collect_files(app_root: Path, app_id: str) -> tuple[list[PackageFile], list[str]]:
    files: list[PackageFile] = []
    skipped_paths: list[str] = []
    total_size = 0
    casefold_paths: dict[str, str] = {}

    def visit(directory: Path, relative_directory: Path) -> None:
        nonlocal total_size
        try:
            with os.scandir(directory) as scanner:
                entries = sorted(scanner, key=lambda item: item.name)
        except OSError as exc:
            display = relative_directory.as_posix() or "."
            raise PackageAppError(f"Unable to inspect apps/{app_id}/{display}: {exc}") from exc

        for entry in entries:
            relative_path = relative_directory / entry.name
            relative_posix = relative_path.as_posix()
            display_path = f"apps/{app_id}/{relative_posix}"
            _validate_entry_name(entry.name, display_path)
            archive_path = display_path
            try:
                encoded_archive_path = archive_path.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise PackageAppError(
                    f"App path is not valid portable UTF-8: {display_path!r}"
                ) from exc
            if len(encoded_archive_path) > MAX_ARCHIVE_PATH_BYTES:
                raise PackageAppError(
                    f"Archive path exceeds the {MAX_ARCHIVE_PATH_BYTES}-byte safety limit: {display_path}"
                )
            folded_path = unicodedata.normalize("NFC", archive_path).casefold()
            previous_path = casefold_paths.setdefault(folded_path, archive_path)
            if previous_path != archive_path:
                raise PackageAppError(
                    f"App contains paths that collide by case or Unicode normalization: "
                    f"{previous_path!r} and {archive_path!r}"
                )

            try:
                entry_stat = entry.stat(follow_symlinks=False)
            except OSError as exc:
                raise PackageAppError(f"Unable to inspect {display_path}: {exc}") from exc
            if stat.S_ISLNK(entry_stat.st_mode) or _is_reparse_point(entry_stat):
                raise PackageAppError(
                    f"Symbolic links and filesystem reparse points are not allowed in App packages: {display_path}"
                )
            if stat.S_ISDIR(entry_stat.st_mode):
                if entry.name.casefold() in FORBIDDEN_DIRECTORY_NAMES:
                    raise PackageAppError(f"Forbidden sensitive directory: {display_path}")
                if _is_skipped_directory_name(entry.name) or _is_skipped_app_path(relative_posix):
                    skipped_paths.append(display_path + "/")
                    continue
                visit(Path(entry.path), relative_path)
                continue
            if not stat.S_ISREG(entry_stat.st_mode):
                raise PackageAppError(f"Only regular files and directories are allowed: {display_path}")
            if _is_forbidden_file_name(entry.name):
                raise PackageAppError(f"Forbidden sensitive file: {display_path}")
            if _is_skipped_file_name(entry.name) or _is_skipped_app_path(relative_posix):
                skipped_paths.append(display_path)
                continue

            if len(files) >= MAX_FILE_COUNT:
                raise PackageAppError(f"App exceeds the {MAX_FILE_COUNT}-file safety limit")
            file_sha256, file_snapshot = _hash_source_file(Path(entry.path), display_path)
            total_size += file_snapshot.size
            if total_size > MAX_TOTAL_SIZE:
                raise PackageAppError(
                    f"App exceeds the {MAX_TOTAL_SIZE}-byte total uncompressed safety limit"
                )
            files.append(
                PackageFile(
                    source_path=Path(entry.path),
                    archive_path=archive_path,
                    size=file_snapshot.size,
                    sha256=file_sha256,
                    snapshot=file_snapshot,
                    archive_mode=0o755 if file_snapshot.mode & 0o111 else 0o644,
                )
            )

    visit(app_root, Path())
    return sorted(files, key=lambda item: item.archive_path), sorted(skipped_paths)


def _run_git(
    command: Sequence[str],
    root: Path,
    runner: GitRunner,
    *,
    text: bool = True,
) -> Optional[subprocess.CompletedProcess[Any]]:
    try:
        completed = runner(
            hardened_git_command(command, safe_directory=root),
            cwd=root,
            shell=False,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=text,
            timeout=GIT_COMMAND_TIMEOUT_SECONDS,
            env=sanitized_git_environment(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed


def _git_error(result: Optional[subprocess.CompletedProcess[Any]]) -> str:
    if result is None:
        return "Git is unavailable or the command timed out"
    raw_error = result.stderr or ""
    if isinstance(raw_error, bytes):
        return raw_error.decode(errors="replace").strip() or f"Git exited with status {result.returncode}"
    return str(raw_error).strip() or f"Git exited with status {result.returncode}"


def _resolve_git_commit(root: Path, ref: str, runner: GitRunner, *, label: str) -> str:
    result = _run_git(["git", "rev-parse", "--verify", f"{ref}^{{commit}}"], root, runner)
    if result is None or result.returncode != 0:
        raise PackageAppError(f"Unable to resolve {label} {ref!r}: {_git_error(result)}")
    candidate = str(result.stdout or "").strip()
    if not GIT_HEAD_RE.fullmatch(candidate):
        raise PackageAppError(f"Git returned an invalid commit id for {label} {ref!r}")
    return candidate.lower()


def _nul_delimited_paths(result: subprocess.CompletedProcess[Any], *, operation: str) -> set[bytes]:
    if result.returncode != 0:
        raise PackageAppError(f"Unable to {operation}: {_git_error(result)}")
    raw_output = result.stdout or b""
    if isinstance(raw_output, str):
        raw_output = os.fsencode(raw_output)
    return {item for item in raw_output.split(b"\0") if item}


def _display_git_path(raw_path: bytes) -> str:
    return os.fsdecode(raw_path)


def _git_source_info(
    root: Path,
    app_id: str,
    base_ref: str,
    allow_outside_changes: bool,
    runner: GitRunner,
    ignored_worktree_paths: frozenset[bytes] = frozenset(),
) -> dict[str, Any]:
    normalized_base = str(base_ref or "").strip()
    if not normalized_base or normalized_base.startswith("-") or any(
        ord(character) < 32 for character in normalized_base
    ):
        raise PackageAppError("--base must be a non-empty Git ref or commit and must not start with '-'")

    top_level_result = _run_git(["git", "rev-parse", "--show-toplevel"], root, runner)
    if top_level_result is None or top_level_result.returncode != 0:
        raise PackageAppError(f"Unable to identify the Git repository root: {_git_error(top_level_result)}")
    try:
        git_top_level = Path(str(top_level_result.stdout or "").strip()).resolve()
    except (OSError, RuntimeError) as exc:
        raise PackageAppError("Git returned an invalid repository root") from exc
    if git_top_level != root:
        raise PackageAppError(
            f"Git repository root mismatch: expected {root}, got {git_top_level}. "
            "Run the packager from a complete standalone platform checkout."
        )

    head = _resolve_git_commit(root, "HEAD", runner, label="current HEAD")
    base_commit = _resolve_git_commit(root, normalized_base, runner, label="Git baseline")
    ancestor_result = _run_git(
        ["git", "merge-base", "--is-ancestor", base_commit, head],
        root,
        runner,
    )
    if ancestor_result is None:
        raise PackageAppError(f"Unable to verify Git baseline ancestry: {_git_error(ancestor_result)}")
    if ancestor_result.returncode == 1:
        raise PackageAppError(
            f"Git baseline {normalized_base!r} ({base_commit}) is not an ancestor of current HEAD {head}; "
            "update/rebase the task branch before packaging"
        )
    if ancestor_result.returncode != 0:
        raise PackageAppError(f"Unable to verify Git baseline ancestry: {_git_error(ancestor_result)}")

    index_result = _run_git(["git", "ls-files", "-v", "-z"], root, runner, text=False)
    if index_result is None:
        raise PackageAppError(f"Unable to inspect Git index flags: {_git_error(index_result)}")
    index_records = _nul_delimited_paths(index_result, operation="inspect Git index flags")
    hidden_index_paths = sorted(
        record[2:]
        for record in index_records
        if len(record) >= 3 and (record[:1] == b"S" or record[:1].islower())
    )
    if hidden_index_paths:
        displayed = ", ".join(repr(_display_git_path(path)) for path in hidden_index_paths[:10])
        remainder = len(hidden_index_paths) - min(len(hidden_index_paths), 10)
        suffix = f", and {remainder} more" if remainder else ""
        raise PackageAppError(
            "Git assume-unchanged/skip-worktree flags can hide source changes and are forbidden while "
            f"packaging: {displayed}{suffix}. Clear the index flags or use a normal non-sparse worktree."
        )

    diff_result = _run_git(
        [
            "git",
            "diff",
            "--name-only",
            "-z",
            "--no-renames",
            "--ignore-submodules=none",
            base_commit,
            "--",
        ],
        root,
        runner,
        text=False,
    )
    if diff_result is None:
        raise PackageAppError(f"Unable to inspect Git changes from the baseline: {_git_error(diff_result)}")
    changed_paths = _nul_delimited_paths(diff_result, operation="inspect Git changes from the baseline")

    untracked_result = _run_git(
        ["git", "ls-files", "--others", "--exclude-standard", "-z"],
        root,
        runner,
        text=False,
    )
    if untracked_result is None:
        raise PackageAppError(f"Unable to inspect untracked files: {_git_error(untracked_result)}")
    changed_paths.update(_nul_delimited_paths(untracked_result, operation="inspect untracked files"))
    changed_paths.difference_update(ignored_worktree_paths)

    allowed_root = f"apps/{app_id}".encode("ascii")
    allowed_prefix = allowed_root + b"/"
    outside_paths = sorted(
        path for path in changed_paths if path != allowed_root and not path.startswith(allowed_prefix)
    )
    if outside_paths and not allow_outside_changes:
        displayed = ", ".join(repr(_display_git_path(path)) for path in outside_paths[:10])
        remainder = len(outside_paths) - min(len(outside_paths), 10)
        suffix = f", and {remainder} more" if remainder else ""
        raise PackageAppError(
            f"Git changes outside apps/{app_id}/ are not allowed: {displayed}{suffix}. "
            "Restore or commit them on another branch/worktree before packaging. "
            "Use --allow-outside-changes only after explicit platform-owner review."
        )

    return {
        "gitHead": head,
        "gitDirty": bool(changed_paths),
        "baseGitCommit": base_commit,
        "outsideChangesAllowed": bool(allow_outside_changes),
    }


def _validate_git_file_coverage(
    root: Path,
    app_id: str,
    files: Sequence[PackageFile],
    runner: GitRunner,
) -> None:
    app_path = f"apps/{app_id}"
    packaged_paths = {os.fsencode(item.archive_path) for item in files}

    tracked_result = _run_git(
        ["git", "ls-files", "--cached", "-z", "--", app_path],
        root,
        runner,
        text=False,
    )
    if tracked_result is None:
        raise PackageAppError(f"Unable to inspect tracked App files: {_git_error(tracked_result)}")
    tracked_paths = _nul_delimited_paths(tracked_result, operation="inspect tracked App files")
    omitted_tracked_paths = []
    for raw_path in tracked_paths.difference(packaged_paths):
        filesystem_path = root / os.fsdecode(raw_path)
        try:
            exists = os.path.lexists(filesystem_path)
        except OSError:
            exists = True
        if exists:
            omitted_tracked_paths.append(raw_path)
    if omitted_tracked_paths:
        displayed = ", ".join(
            repr(_display_git_path(path)) for path in sorted(omitted_tracked_paths)[:10]
        )
        raise PackageAppError(
            "Tracked App files would be skipped from the package: "
            f"{displayed}. Remove generated files from Git or rename business source paths that use reserved names."
        )

    ignored_result = _run_git(
        ["git", "ls-files", "--others", "--ignored", "--exclude-standard", "-z", "--", app_path],
        root,
        runner,
        text=False,
    )
    if ignored_result is None:
        raise PackageAppError(f"Unable to inspect ignored App files: {_git_error(ignored_result)}")
    ignored_paths = _nul_delimited_paths(ignored_result, operation="inspect ignored App files")
    hidden_packaged_paths = sorted(ignored_paths.intersection(packaged_paths))
    if hidden_packaged_paths:
        displayed = ", ".join(
            repr(_display_git_path(path)) for path in hidden_packaged_paths[:10]
        )
        raise PackageAppError(
            "App files selected for delivery are hidden by Git ignore rules: "
            f"{displayed}. Remove the ignore rule or explicitly track the source before packaging."
        )


def _metadata(
    app_id: str,
    source: dict[str, Any],
    platform_dependencies: PlatformDependencyFingerprint,
    files: Sequence[PackageFile],
) -> dict[str, Any]:
    return {
        "schemaVersion": PACKAGE_SCHEMA_VERSION,
        "platformApiVersion": PLATFORM_API_VERSION,
        "appId": app_id,
        "source": source,
        "platformDependencies": platform_dependencies.as_metadata(),
        "files": [
            {"path": item.archive_path, "size": item.size, "sha256": item.sha256}
            for item in files
        ],
    }


def _zip_info(archive_path: str, mode: int = 0o644) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(archive_path, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | mode) << 16
    return info


def _copy_file_to_archive(archive: zipfile.ZipFile, item: PackageFile) -> None:
    digest = hashlib.sha256()
    written = 0
    with _open_regular_file(item.source_path, item.archive_path) as source:
        before = _snapshot(os.fstat(source.fileno()))
        if not _same_snapshot(before, item.snapshot):
            raise PackageAppError(f"File changed before it could be packaged: {item.archive_path}")
        with archive.open(
            _zip_info(item.archive_path, item.archive_mode),
            mode="w",
            force_zip64=True,
        ) as destination:
            while True:
                chunk = source.read(COPY_CHUNK_SIZE)
                if not chunk:
                    break
                destination.write(chunk)
                digest.update(chunk)
                written += len(chunk)
        after = _snapshot(os.fstat(source.fileno()))
    if not _same_snapshot(before, after) or written != item.size or digest.hexdigest() != item.sha256:
        raise PackageAppError(f"File changed while it was being packaged: {item.archive_path}")


def _write_archive(
    output: Path,
    metadata: dict[str, Any],
    files: Sequence[PackageFile],
    *,
    validate_before_publish: Callable[[Path], None] | None = None,
) -> str:
    metadata_bytes = (
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    if len(metadata_bytes) > MAX_METADATA_SIZE:
        raise PackageAppError(
            f"app-package.json exceeds the {MAX_METADATA_SIZE}-byte metadata safety limit"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=output.parent,
        prefix=f".{output.name}.",
        suffix=".tmp",
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    directory_descriptor = -1
    published = False
    archive_sha256 = ""
    try:
        with zipfile.ZipFile(
            temporary_path,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=9,
            allowZip64=True,
        ) as archive:
            archive.writestr(_zip_info(PACKAGE_METADATA_PATH), metadata_bytes)
            for item in files:
                _copy_file_to_archive(archive, item)
        if validate_before_publish is not None:
            validate_before_publish(temporary_path)
        digest = hashlib.sha256()
        with _open_regular_file(
            temporary_path,
            "temporary App package",
            writable=True,
        ) as stream:
            before = _snapshot(os.fstat(stream.fileno()))
            os.fsync(stream.fileno())
            while True:
                chunk = stream.read(COPY_CHUNK_SIZE)
                if not chunk:
                    break
                digest.update(chunk)
            after = _snapshot(os.fstat(stream.fileno()))
            if not _same_snapshot(before, after):
                raise PackageAppError("Temporary App package changed before it could be published")
        archive_sha256 = digest.hexdigest()
        if hasattr(os, "O_DIRECTORY"):
            directory_descriptor = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.link(temporary_path, output)
        except FileExistsError as exc:
            raise PackageAppError(
                f"Output path already exists; choose a new path or remove it first: {output}"
            ) from exc
        published = True
    except BaseException:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        if directory_descriptor >= 0:
            try:
                os.close(directory_descriptor)
            except OSError:
                pass
        raise

    post_commit_errors: list[str] = []
    if directory_descriptor >= 0:
        try:
            os.fsync(directory_descriptor)
        except OSError as exc:
            post_commit_errors.append(f"output directory fsync failed: {exc}")
    try:
        temporary_path.unlink()
    except OSError as exc:
        post_commit_errors.append(f"temporary link cleanup failed: {exc}")
    else:
        if directory_descriptor >= 0:
            try:
                os.fsync(directory_descriptor)
            except OSError as exc:
                post_commit_errors.append(f"output directory cleanup fsync failed: {exc}")
    if directory_descriptor >= 0:
        try:
            os.close(directory_descriptor)
        except OSError as exc:
            post_commit_errors.append(f"output directory descriptor close failed: {exc}")
    if published and post_commit_errors:
        report_post_commit_warning(
            "App package was published, but post-publish durability/cleanup was incomplete: "
            + "; ".join(post_commit_errors)
        )
    return archive_sha256


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(COPY_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def package_app(
    root: Path,
    app_id: str,
    *,
    output: Optional[str] = None,
    base_ref: str = DEFAULT_BASE_REF,
    allow_outside_changes: bool = False,
    git_runner: GitRunner = subprocess.run,
) -> PackageResult:
    root = root.resolve()
    normalized_app_id = _normalize_app_id(app_id)
    expected_app_root = root / "apps" / normalized_app_id
    if expected_app_root.is_symlink():
        raise PackageAppError(f"App directory must not be a symbolic link: apps/{normalized_app_id}")
    try:
        app_root = expected_app_root.resolve(strict=False)
    except RuntimeError as exc:
        raise PackageAppError(f"Unable to resolve App directory: apps/{normalized_app_id}") from exc
    if app_root != expected_app_root:
        raise PackageAppError(f"App directory must not resolve outside apps/{normalized_app_id}")
    _validate_required_structure(app_root, normalized_app_id)
    output_path = _resolve_output(root, app_root, normalized_app_id, output)
    _validate_platform_model(root, normalized_app_id)

    source = _git_source_info(
        root,
        normalized_app_id,
        base_ref,
        allow_outside_changes,
        git_runner,
    )
    try:
        platform_dependencies = calculate_platform_dependency_fingerprint(root)
    except PlatformDependencyError as exc:
        raise PackageAppError(f"Unable to fingerprint shared platform dependencies: {exc}") from exc
    files, skipped_paths = _collect_files(app_root, normalized_app_id)
    _validate_git_file_coverage(root, normalized_app_id, files, git_runner)
    package_metadata = _metadata(normalized_app_id, source, platform_dependencies, files)

    initial_file_evidence = tuple(
        (item.archive_path, item.size, item.sha256, item.archive_mode)
        for item in files
    )

    def validate_before_publish(temporary_archive: Path) -> None:
        ignored_paths: set[bytes] = set()
        try:
            relative_temporary = temporary_archive.relative_to(root).as_posix()
        except ValueError:
            pass
        else:
            ignored_paths.add(os.fsencode(relative_temporary))

        final_source = _git_source_info(
            root,
            normalized_app_id,
            base_ref,
            allow_outside_changes,
            git_runner,
            frozenset(ignored_paths),
        )
        if final_source != source:
            raise PackageAppError("Git source state changed while the App package was being created")
        try:
            final_dependencies = calculate_platform_dependency_fingerprint(root)
        except PlatformDependencyError as exc:
            raise PackageAppError(f"Unable to recheck shared platform dependencies: {exc}") from exc
        if final_dependencies != platform_dependencies:
            raise PackageAppError("Shared platform dependencies changed while the App package was being created")
        final_files, _final_skipped_paths = _collect_files(app_root, normalized_app_id)
        _validate_git_file_coverage(root, normalized_app_id, final_files, git_runner)
        final_file_evidence = tuple(
            (item.archive_path, item.size, item.sha256, item.archive_mode)
            for item in final_files
        )
        if final_file_evidence != initial_file_evidence:
            raise PackageAppError("App source changed while the App package was being created")

    archive_sha256 = _write_archive(
        output_path,
        package_metadata,
        files,
        validate_before_publish=validate_before_publish,
    )
    return PackageResult(
        output_path=output_path,
        archive_sha256=archive_sha256,
        file_count=len(files),
        total_size=sum(item.size for item in files),
        git_head=source["gitHead"],
        git_dirty=source["gitDirty"],
        base_git_commit=source["baseGitCommit"],
        outside_changes_allowed=source["outsideChangesAllowed"],
        platform_dependencies=platform_dependencies,
        skipped_paths=tuple(skipped_paths),
    )


def _display_path(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _print_result(result: PackageResult, root: Path, stdout: TextIO) -> None:
    git_head = result.git_head or "unavailable"
    if result.git_dirty is None:
        git_dirty = "unavailable"
    else:
        git_dirty = "yes" if result.git_dirty else "no"
    print(f"App package: {_display_path(root, result.output_path)}", file=stdout)
    print(f"Files: {result.file_count}", file=stdout)
    print(f"Uncompressed bytes: {result.total_size}", file=stdout)
    print(f"Git HEAD: {git_head}", file=stdout)
    print(f"Git dirty: {git_dirty}", file=stdout)
    print(f"Git baseline: {result.base_git_commit}", file=stdout)
    print(
        f"Outside-App changes allowed: {'yes' if result.outside_changes_allowed else 'no'}",
        file=stdout,
    )
    print(
        "Shared platform fingerprint: "
        f"{result.platform_dependencies.sha256} ({result.platform_dependencies.file_count} files)",
        file=stdout,
    )
    print(f"Skipped generated entries: {len(result.skipped_paths)}", file=stdout)
    for path in result.skipped_paths[:10]:
        print(f"  {path}", file=stdout)
    if len(result.skipped_paths) > 10:
        print(f"  ... and {len(result.skipped_paths) - 10} more", file=stdout)
    print(f"ZIP SHA256: {result.archive_sha256}", file=stdout)


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    root: Optional[Path] = None,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
    git_runner: GitRunner = subprocess.run,
) -> int:
    parser = build_cli_parser()
    args = parser.parse_args(argv)
    root = (root or Path(__file__).resolve().parents[1]).resolve()
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    try:
        result = package_app(
            root,
            args.app_id,
            output=args.output,
            base_ref=args.base,
            allow_outside_changes=args.allow_outside_changes,
            git_runner=git_runner,
        )
    except (PackageAppError, OSError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        print(f"package-app: {exc}", file=stderr)
        return 1
    except KeyboardInterrupt:
        print("package-app: interrupted", file=stderr)
        return 130
    _print_result(result, root, stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
