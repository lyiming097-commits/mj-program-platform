from __future__ import annotations

import argparse
import copy
import hashlib
import ipaddress
import json
import os
import platform
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Optional, Sequence, TextIO

from .app_registry import (
    APP_ID_RE,
    LoadedManifest,
    ManifestError,
    _validate_cross_manifest,
    _validate_manifest,
    discover_manifests,
    validate_runtime_model,
)
from .app_database import AppDatabaseError, backup_app_database
from .atomic_exchange import AtomicExchangeError, exchange_directory_entries
from .git_safety import hardened_git_command, sanitized_git_environment
from .scaffold import _allocate_app_networks
from .scaffold import _backend_files, _frontend_files, _manifest, _network_definition
from .path_safety import portable_component_problem
from .post_commit import report_post_commit_warning
from .process_environment import deployment_subprocess_environment
from .strict_json import DuplicateJsonKeyError, loads_without_duplicate_keys
from .mutation_lock import (
    MUTATION_LOCK_HELD_ENV,
    MutationLock,
    MutationLockError,
    acquire_mutation_lock,
    release_mutation_lock,
)
from .package_protocol import (
    PACKAGE_SCHEMA_VERSION,
    PLATFORM_API_VERSION,
    PLATFORM_DEPENDENCY_ALGORITHM,
    PlatformDependencyError,
    PlatformDependencyFingerprint,
    calculate_platform_dependency_fingerprint,
)


MAX_FILES = 10_000
MAX_FILE_SIZE = 100 * 1024 * 1024
MAX_TOTAL_SIZE = 500 * 1024 * 1024
MAX_METADATA_SIZE = 1024 * 1024
MAX_MANIFEST_SIZE = 2 * 1024 * 1024
MAX_PATH_BYTES = 1024
READ_CHUNK_SIZE = 1024 * 1024
MAX_ARCHIVE_ENTRIES = MAX_FILES * 2 + 2
MAX_ARCHIVE_SIZE = MAX_TOTAL_SIZE + MAX_METADATA_SIZE + 64 * 1024 * 1024
PROTECTED_APP_IDS = frozenset({"auth", "portal"})
STANDARD_RUNTIME_SERVICE_FIELDS = (
    "build",
    "cap_drop",
    "depends_on",
    "container_name",
    "environment",
    "healthcheck",
    "image",
    "init",
    "labels",
    "logging",
    "networks",
    "read_only",
    "restart",
    "shm_size",
    "stdin_open",
    "stop_grace_period",
    "stop_signal",
    "tmpfs",
    "tty",
    "ulimits",
    "volumes",
    "working_dir",
    "entrypoint",
    "command",
    "user",
    "pull_policy",
    "platform",
)

FORBIDDEN_DIRECTORY_NAMES = frozenset(
    {
        ".git",
        ".local",
        ".local-data",
        ".postgres",
        ".runtime",
        "secrets",
        "secret",
        "node_modules",
        "dist",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".cache",
        ".venv",
        "venv",
        "coverage",
        "backups",
        "blob-report",
        "export",
        "local-data",
        "logs",
        "playwright-report",
        "test-results",
    }
)
FORBIDDEN_BACKEND_DIRECTORIES = frozenset(
    {
        ("backend", "images"),
        ("backend", "files"),
        ("backend", "media"),
        ("backend", "uploads"),
        ("backend", "staticfiles"),
        ("backend", ".thumb_cache"),
    }
)
FORBIDDEN_FILE_NAMES = frozenset(
    {
        "db.sqlite3",
        ".ds_store",
        "thumbs.db",
        "nohup.out",
        ".coverage",
        ".git",
        "credentials.json",
        "id_ed25519",
        "id_rsa",
        "service-account.json",
        "secret",
        "secrets",
    }
)
FORBIDDEN_FILE_SUFFIXES = (
    ".pyc",
    ".pyo",
    ".secret",
    ".log",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
GIT_HEAD_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
GIT_COMMAND_TIMEOUT_SECONDS = 10
DESCRIPTOR_RELATIVE_WALK_SUPPORTED = (
    os.open in os.supports_dir_fd
    and os.stat in os.supports_dir_fd
    and os.listdir in os.supports_fd
    and bool(getattr(os, "O_DIRECTORY", 0))
    and bool(getattr(os, "O_NOFOLLOW", 0))
)
DESCRIPTOR_RELATIVE_PUBLISH_SUPPORTED = (
    DESCRIPTOR_RELATIVE_WALK_SUPPORTED
    and os.unlink in os.supports_dir_fd
    and os.link in os.supports_dir_fd
    and os.rename in os.supports_dir_fd
)


CommandRunner = Callable[..., Any]
ExecutableFinder = Callable[[str], Optional[str]]
RuntimeValidator = Callable[[Path, list[LoadedManifest]], None]
DatabaseBackup = Callable[..., Path]


class ImportAppError(RuntimeError):
    pass


class ImportAppCancelled(ImportAppError):
    pass


@dataclass(frozen=True)
class PackageFile:
    path: str
    size: int
    sha256: str


@dataclass(frozen=True)
class PackageMetadata:
    app_id: str
    git_head: str
    git_dirty: bool
    base_git_commit: str
    outside_changes_allowed: bool
    platform_dependencies: PlatformDependencyFingerprint
    files: tuple[PackageFile, ...]

    @property
    def total_size(self) -> int:
        return sum(item.size for item in self.files)


@dataclass(frozen=True)
class SourceVerification:
    expected_base: str | None
    baseline_verified: bool


@dataclass(frozen=True)
class ImportResult:
    app_id: str
    file_count: int
    total_size: int
    git_head: str | None
    git_dirty: bool | None
    base_git_commit: str
    outside_changes_allowed: bool
    unverified_source_allowed: bool
    platform_dependency_sha256: str
    archive_sha256: str
    archive_hash_verified: bool
    network_assignments: tuple[tuple[str, str, str], ...]
    database_backup: Path | None
    source_backup: Path | None
    receipt_path: Path | None
    runtime_changes_allowed: bool
    installed: bool
    replaced: bool
    deployed: bool


def build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Safely validate, install and optionally deploy a packaged platform App",
    )
    parser.add_argument("package", metavar="PACKAGE.zip", help="package created by scripts/package_app.py")
    parser.add_argument(
        "--install",
        action="store_true",
        help="atomically install the validated App into apps/ (default: validate only)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help=(
            "validate or install an update for an existing App; central installation preserves "
            "the old source and requires supported same-filesystem Linux atomic exchange"
        ),
    )
    parser.add_argument(
        "--deploy",
        action="store_true",
        help="deploy after installation; requires --install and --env-file",
    )
    parser.add_argument("--env-file", help="deployment environment file (required with --deploy)")
    parser.add_argument(
        "--expected-sha256",
        metavar="HEX",
        help="independently supplied SHA-256 digest for the complete ZIP archive",
    )
    parser.add_argument(
        "--expected-base",
        metavar="GIT_REF",
        help=(
            "independently assigned platform baseline tag/commit; required unless "
            "--allow-unverified-source is explicitly approved"
        ),
    )
    parser.add_argument(
        "--skip-db-backup",
        action="store_true",
        help="DANGEROUS: replace and deploy an existing App without first backing up its database",
    )
    parser.add_argument(
        "--allow-runtime-changes",
        action="store_true",
        help=(
            "DANGEROUS: allow App runtime files or Compose settings that differ from the "
            "standard scaffold"
        ),
    )
    parser.add_argument(
        "--allow-unverified-source",
        action="store_true",
        help=(
            "DANGEROUS: accept an unavailable/untrusted Git baseline or a package created with "
            "--allow-outside-changes; shared platform dependency mismatches remain forbidden"
        ),
    )
    parser.add_argument("--yes", action="store_true", help="skip the installation confirmation")
    return parser


def _require_exact_fields(value: dict[str, Any], expected: set[str], context: str) -> None:
    missing = sorted(expected.difference(value))
    unknown = sorted(set(value).difference(expected))
    details = []
    if missing:
        details.append("missing: " + ", ".join(missing))
    if unknown:
        details.append("unknown: " + ", ".join(unknown))
    if details:
        raise ImportAppError(f"{context} has invalid fields ({'; '.join(details)})")


def _has_control_character(value: str) -> bool:
    return any(unicodedata.category(character) in {"Cc", "Cf"} for character in value)


def _is_reparse_point(file_stat: os.stat_result) -> bool:
    attributes = int(getattr(file_stat, "st_file_attributes", 0))
    reparse_flag = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    return bool(attributes & reparse_flag)


def _canonical_archive_path(raw_path: str, *, directory: bool = False) -> PurePosixPath:
    if not isinstance(raw_path, str) or not raw_path:
        raise ImportAppError("Archive paths must be non-empty strings")
    if "\\" in raw_path or "\x00" in raw_path or _has_control_character(raw_path):
        raise ImportAppError(f"Unsafe archive path: {raw_path!r}")
    try:
        encoded_path = raw_path.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ImportAppError(f"Archive path is not valid portable UTF-8: {raw_path!r}") from exc
    if len(encoded_path) > MAX_PATH_BYTES:
        raise ImportAppError(f"Archive path exceeds {MAX_PATH_BYTES} UTF-8 bytes: {raw_path!r}")

    normalized_input = raw_path[:-1] if directory and raw_path.endswith("/") else raw_path
    path = PurePosixPath(normalized_input)
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        raise ImportAppError(f"Unsafe archive path: {raw_path!r}")
    if str(path) != normalized_input:
        raise ImportAppError(f"Non-canonical archive path: {raw_path!r}")
    for part in path.parts:
        portability_problem = portable_component_problem(part)
        if portability_problem is not None:
            raise ImportAppError(
                f"Non-portable archive path component {part!r} ({portability_problem}): {raw_path!r}"
            )
    return path


def _collision_key(path: PurePosixPath) -> str:
    return unicodedata.normalize("NFC", path.as_posix()).casefold()


def _validate_app_file_path(raw_path: str, app_id: str) -> PurePosixPath:
    path = _canonical_archive_path(raw_path)
    if len(path.parts) < 3 or path.parts[:2] != ("apps", app_id):
        raise ImportAppError(f"Package file must be inside apps/{app_id}/: {raw_path!r}")

    relative_parts = path.parts[2:]
    lowered = tuple(part.casefold() for part in relative_parts)
    directory_parts = lowered[:-1]
    forbidden_directories = sorted(
        part
        for part in directory_parts
        if part in FORBIDDEN_DIRECTORY_NAMES or part.startswith("dist-")
    )
    if forbidden_directories:
        raise ImportAppError(
            f"Package contains forbidden directory {forbidden_directories[0]!r}: {raw_path}"
        )
    if len(lowered) >= 2 and lowered[:2] in FORBIDDEN_BACKEND_DIRECTORIES:
        raise ImportAppError(f"Package contains generated backend data directory: {raw_path}")

    file_name = lowered[-1]
    if (
        file_name.startswith(".env")
        or ".env." in file_name
        or file_name.endswith(".env")
        or file_name.endswith(".env.docker")
    ):
        raise ImportAppError(f"Package contains forbidden environment file: {raw_path}")
    if (
        file_name in FORBIDDEN_FILE_NAMES
        or file_name.endswith(FORBIDDEN_FILE_SUFFIXES)
        or file_name.endswith(".dump")
        or file_name.endswith(".sqlite")
        or ".sqlite3" in file_name
    ):
        raise ImportAppError(f"Package contains forbidden generated or sensitive file: {raw_path}")
    return path


def _parse_metadata(raw: bytes) -> PackageMetadata:
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ImportAppError("app-package.json must be UTF-8") from exc
    try:
        value = loads_without_duplicate_keys(decoded)
    except json.JSONDecodeError as exc:
        raise ImportAppError(f"app-package.json is not valid JSON: {exc}") from exc
    except DuplicateJsonKeyError as exc:
        raise ImportAppError(f"app-package.json contains {exc}") from exc
    if not isinstance(value, dict):
        raise ImportAppError("app-package.json must contain a JSON object")
    schema_version = value.get("schemaVersion")
    if isinstance(schema_version, bool) or schema_version != PACKAGE_SCHEMA_VERSION:
        raise ImportAppError(
            f"Unsupported package schemaVersion {schema_version!r}; "
            f"expected {PACKAGE_SCHEMA_VERSION}"
        )
    platform_api_version = value.get("platformApiVersion")
    if isinstance(platform_api_version, bool) or platform_api_version != PLATFORM_API_VERSION:
        raise ImportAppError(
            f"Incompatible platformApiVersion {platform_api_version!r}; "
            f"expected {PLATFORM_API_VERSION}. Regenerate the package with the current platform tools."
        )
    _require_exact_fields(
        value,
        {
            "schemaVersion",
            "platformApiVersion",
            "appId",
            "source",
            "platformDependencies",
            "files",
        },
        "app-package.json",
    )

    app_id = value["appId"]
    if not isinstance(app_id, str) or not APP_ID_RE.fullmatch(app_id):
        raise ImportAppError("app-package.json.appId is invalid")

    source = value["source"]
    if not isinstance(source, dict):
        raise ImportAppError("app-package.json.source must be an object")
    _require_exact_fields(
        source,
        {"gitHead", "gitDirty", "baseGitCommit", "outsideChangesAllowed"},
        "app-package.json.source",
    )
    git_head = source["gitHead"]
    if not isinstance(git_head, str) or not GIT_HEAD_RE.fullmatch(git_head):
        raise ImportAppError("app-package.json.source.gitHead must be a 40- or 64-character lowercase commit id")
    git_dirty = source["gitDirty"]
    if not isinstance(git_dirty, bool):
        raise ImportAppError("app-package.json.source.gitDirty must be a boolean")
    base_git_commit = source["baseGitCommit"]
    if not isinstance(base_git_commit, str) or not GIT_HEAD_RE.fullmatch(base_git_commit):
        raise ImportAppError(
            "app-package.json.source.baseGitCommit must be a 40- or 64-character lowercase commit id"
        )
    outside_changes_allowed = source["outsideChangesAllowed"]
    if not isinstance(outside_changes_allowed, bool):
        raise ImportAppError("app-package.json.source.outsideChangesAllowed must be a boolean")

    raw_dependencies = value["platformDependencies"]
    if not isinstance(raw_dependencies, dict):
        raise ImportAppError("app-package.json.platformDependencies must be an object")
    _require_exact_fields(
        raw_dependencies,
        {"algorithm", "sha256", "fileCount"},
        "app-package.json.platformDependencies",
    )
    dependency_algorithm = raw_dependencies["algorithm"]
    if dependency_algorithm != PLATFORM_DEPENDENCY_ALGORITHM:
        raise ImportAppError(
            "app-package.json.platformDependencies.algorithm must be "
            f"{PLATFORM_DEPENDENCY_ALGORITHM!r}"
        )
    dependency_sha256 = raw_dependencies["sha256"]
    if not isinstance(dependency_sha256, str) or not SHA256_RE.fullmatch(dependency_sha256):
        raise ImportAppError(
            "app-package.json.platformDependencies.sha256 must be a lowercase SHA-256 digest"
        )
    dependency_file_count = raw_dependencies["fileCount"]
    if (
        isinstance(dependency_file_count, bool)
        or not isinstance(dependency_file_count, int)
        or dependency_file_count <= 0
    ):
        raise ImportAppError(
            "app-package.json.platformDependencies.fileCount must be a positive integer"
        )
    platform_dependencies = PlatformDependencyFingerprint(
        algorithm=dependency_algorithm,
        sha256=dependency_sha256,
        file_count=dependency_file_count,
    )

    raw_files = value["files"]
    if not isinstance(raw_files, list) or not raw_files:
        raise ImportAppError("app-package.json.files must be a non-empty list")
    if len(raw_files) > MAX_FILES:
        raise ImportAppError(f"Package contains more than {MAX_FILES} files")

    files: list[PackageFile] = []
    paths: set[str] = set()
    collision_keys: set[str] = set()
    total_size = 0
    for index, raw_file in enumerate(raw_files):
        context = f"app-package.json.files[{index}]"
        if not isinstance(raw_file, dict):
            raise ImportAppError(f"{context} must be an object")
        _require_exact_fields(raw_file, {"path", "size", "sha256"}, context)
        path = _validate_app_file_path(raw_file["path"], app_id)
        path_text = path.as_posix()
        if path_text in paths:
            raise ImportAppError(f"Duplicate package file path: {path_text}")
        collision_key = _collision_key(path)
        if collision_key in collision_keys:
            raise ImportAppError(f"Package file paths collide by case or Unicode normalization: {path_text}")
        paths.add(path_text)
        collision_keys.add(collision_key)

        size = raw_file["size"]
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ImportAppError(f"{context}.size must be a non-negative integer")
        if size > MAX_FILE_SIZE:
            raise ImportAppError(f"Package file exceeds {MAX_FILE_SIZE} bytes: {path_text}")
        total_size += size
        if total_size > MAX_TOTAL_SIZE:
            raise ImportAppError(f"Package files exceed {MAX_TOTAL_SIZE} total bytes")

        sha256 = raw_file["sha256"]
        if not isinstance(sha256, str) or not SHA256_RE.fullmatch(sha256):
            raise ImportAppError(f"{context}.sha256 must be a lowercase SHA-256 digest")
        files.append(PackageFile(path=path_text, size=size, sha256=sha256))

    ordered_paths = [item.path for item in files]
    if ordered_paths != sorted(ordered_paths):
        raise ImportAppError("app-package.json.files must be sorted by path")

    required_paths = {
        f"apps/{app_id}/app.manifest.yaml",
    }
    missing_required = sorted(required_paths.difference(paths))
    if missing_required:
        raise ImportAppError("Package is missing required file(s): " + ", ".join(missing_required))
    if not any(path.startswith(f"apps/{app_id}/backend/") for path in paths):
        raise ImportAppError("Package must contain apps/<app-id>/backend/")
    if not any(path.startswith(f"apps/{app_id}/frontend/") for path in paths):
        raise ImportAppError("Package must contain apps/<app-id>/frontend/")

    return PackageMetadata(
        app_id=app_id,
        git_head=git_head,
        git_dirty=git_dirty,
        base_git_commit=base_git_commit,
        outside_changes_allowed=outside_changes_allowed,
        platform_dependencies=platform_dependencies,
        files=tuple(files),
    )


def _run_source_git(
    root: Path,
    command: Sequence[str],
    runner: CommandRunner,
) -> subprocess.CompletedProcess[Any]:
    try:
        return runner(
            hardened_git_command(command, safe_directory=root),
            cwd=root,
            shell=False,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=GIT_COMMAND_TIMEOUT_SECONDS,
            env=sanitized_git_environment(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ImportAppError(f"Unable to verify package Git baseline: {exc}") from exc


def _source_git_error(result: subprocess.CompletedProcess[Any]) -> str:
    raw_error = result.stderr or ""
    if isinstance(raw_error, bytes):
        return raw_error.decode(errors="replace").strip() or f"Git exited with status {result.returncode}"
    return str(raw_error).strip() or f"Git exited with status {result.returncode}"


def _validate_package_compatibility(
    root: Path,
    metadata: PackageMetadata,
    *,
    allow_unverified_source: bool,
    expected_base: str | None,
    git_runner: CommandRunner = subprocess.run,
) -> SourceVerification:
    if metadata.outside_changes_allowed and not allow_unverified_source:
        raise ImportAppError(
            "Package source was created with --allow-outside-changes; reject it or repeat the import only "
            "after explicit source review with --allow-unverified-source"
        )

    normalized_expected_base = str(expected_base or "").strip()
    if normalized_expected_base and (
        normalized_expected_base.startswith("-")
        or any(ord(character) < 32 for character in normalized_expected_base)
    ):
        raise ImportAppError("--expected-base must be a Git ref or commit and must not start with '-'")
    if not normalized_expected_base and not allow_unverified_source:
        raise ImportAppError(
            "A trusted baseline must be supplied independently with --expected-base. "
            "Use the exact tag or commit assigned to the developer."
        )

    repository_root_verified = False
    try:
        top_level_result = _run_source_git(
            root,
            ["git", "rev-parse", "--show-toplevel"],
            git_runner,
        )
    except ImportAppError:
        if not allow_unverified_source:
            raise
    else:
        if top_level_result.returncode != 0:
            if not allow_unverified_source:
                raise ImportAppError(
                    "Unable to identify the server Git repository root: "
                    f"{_source_git_error(top_level_result)}"
                )
        else:
            raw_git_top_level = str(top_level_result.stdout or "").strip()
            try:
                git_top_level = Path(raw_git_top_level).resolve() if raw_git_top_level else None
            except (OSError, RuntimeError) as exc:
                if not allow_unverified_source:
                    raise ImportAppError("Server Git returned an invalid repository root") from exc
                git_top_level = None
            if git_top_level == root:
                repository_root_verified = True
            elif not allow_unverified_source:
                raise ImportAppError(
                    f"Server Git repository root mismatch: expected {root}, got {git_top_level}"
                )

    expected_base_verified = False
    if normalized_expected_base and repository_root_verified:
        try:
            expected_result = _run_source_git(
                root,
                ["git", "rev-parse", "--verify", f"{normalized_expected_base}^{{commit}}"],
                git_runner,
            )
        except ImportAppError:
            if not allow_unverified_source:
                raise
        else:
            if expected_result.returncode == 0:
                resolved_expected_base = str(expected_result.stdout or "").strip().lower()
                if not GIT_HEAD_RE.fullmatch(resolved_expected_base):
                    raise ImportAppError(
                        "Server Git returned an invalid independently assigned baseline commit id"
                    )
                if resolved_expected_base != metadata.base_git_commit:
                    raise ImportAppError(
                        "Package baseline does not match the independently assigned baseline: "
                        f"package has {metadata.base_git_commit}, {normalized_expected_base!r} resolves to "
                        f"{resolved_expected_base}"
                    )
                expected_base_verified = True
            elif not allow_unverified_source:
                raise ImportAppError(
                    f"Unable to resolve independently assigned baseline {normalized_expected_base!r}: "
                    f"{_source_git_error(expected_result)}"
                )

    if not allow_unverified_source:
        if not expected_base_verified:
            raise ImportAppError("The independently assigned Git baseline could not be verified")
        base_result = _run_source_git(
            root,
            ["git", "rev-parse", "--verify", f"{metadata.base_git_commit}^{{commit}}"],
            git_runner,
        )
        if base_result.returncode != 0:
            raise ImportAppError(
                f"Package Git baseline {metadata.base_git_commit} is not available in the server repository: "
                f"{_source_git_error(base_result)}. Fetch the trusted baseline or use "
                "--allow-unverified-source only after manual review."
            )
        resolved_base = str(base_result.stdout or "").strip().lower()
        if resolved_base != metadata.base_git_commit:
            raise ImportAppError("Server Git resolved the package baseline to an unexpected commit id")

        head_result = _run_source_git(
            root,
            ["git", "rev-parse", "--verify", "HEAD^{commit}"],
            git_runner,
        )
        if head_result.returncode != 0:
            raise ImportAppError(
                f"Unable to resolve the server Git HEAD: {_source_git_error(head_result)}"
            )
        server_head = str(head_result.stdout or "").strip().lower()
        if not GIT_HEAD_RE.fullmatch(server_head):
            raise ImportAppError("Server Git returned an invalid HEAD commit id")

        ancestor_result = _run_source_git(
            root,
            ["git", "merge-base", "--is-ancestor", metadata.base_git_commit, server_head],
            git_runner,
        )
        if ancestor_result.returncode == 1:
            raise ImportAppError(
                f"Package Git baseline {metadata.base_git_commit} is not an ancestor of server HEAD {server_head}; "
                "the package was built against a different or newer platform history"
            )
        if ancestor_result.returncode != 0:
            raise ImportAppError(
                f"Unable to verify package baseline ancestry: {_source_git_error(ancestor_result)}"
            )

    try:
        local_dependencies = calculate_platform_dependency_fingerprint(root)
    except PlatformDependencyError as exc:
        raise ImportAppError(f"Unable to fingerprint server shared platform dependencies: {exc}") from exc
    if local_dependencies != metadata.platform_dependencies:
        raise ImportAppError(
            "Shared platform dependency fingerprint mismatch: package expects "
            f"{metadata.platform_dependencies.sha256} ({metadata.platform_dependencies.file_count} files), "
            f"server has {local_dependencies.sha256} ({local_dependencies.file_count} files). "
            "Update/rebase the App and create a new package against this platform version."
        )
    return SourceVerification(
        expected_base=normalized_expected_base or None,
        baseline_verified=expected_base_verified,
    )


def _zip_entry_kind(info: zipfile.ZipInfo) -> str:
    mode = (info.external_attr >> 16) & 0xFFFF
    file_type = stat.S_IFMT(mode)
    if info.is_dir():
        if file_type not in {0, stat.S_IFDIR}:
            raise ImportAppError(f"ZIP directory entry has an invalid file type: {info.filename}")
        return "directory"
    if file_type == stat.S_IFLNK:
        raise ImportAppError(f"ZIP symbolic links are forbidden: {info.filename}")
    if file_type not in {0, stat.S_IFREG}:
        raise ImportAppError(f"ZIP special files are forbidden: {info.filename}")
    return "file"


def _read_metadata(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    if info.file_size > MAX_METADATA_SIZE:
        raise ImportAppError(f"app-package.json exceeds {MAX_METADATA_SIZE} bytes")
    with archive.open(info, "r") as source:
        raw = source.read(MAX_METADATA_SIZE + 1)
    if len(raw) > MAX_METADATA_SIZE or len(raw) != info.file_size:
        raise ImportAppError("app-package.json has an invalid size")
    return raw


def _inspect_archive(archive: zipfile.ZipFile) -> tuple[PackageMetadata, dict[str, zipfile.ZipInfo]]:
    infos = archive.infolist()
    if not infos:
        raise ImportAppError("ZIP package is empty")
    if len(infos) > MAX_ARCHIVE_ENTRIES:
        raise ImportAppError(f"ZIP package contains more than {MAX_ARCHIVE_ENTRIES} entries")

    metadata_info: zipfile.ZipInfo | None = None
    file_infos: dict[str, zipfile.ZipInfo] = {}
    all_collision_keys: set[str] = set()
    directories: list[PurePosixPath] = []

    for info in infos:
        if info.flag_bits & 0x1:
            raise ImportAppError(f"Encrypted ZIP entries are not supported: {info.filename}")
        kind = _zip_entry_kind(info)
        path = _canonical_archive_path(info.filename, directory=kind == "directory")
        collision_key = _collision_key(path)
        if collision_key in all_collision_keys:
            raise ImportAppError(f"Duplicate or colliding ZIP path: {info.filename}")
        all_collision_keys.add(collision_key)

        if kind == "directory":
            directories.append(path)
            continue
        path_text = path.as_posix()
        if path_text == "app-package.json":
            metadata_info = info
            continue
        file_infos[path_text] = info

    if metadata_info is None:
        raise ImportAppError("ZIP root is missing app-package.json")
    metadata = _parse_metadata(_read_metadata(archive, metadata_info))
    manifest_archive_path = f"apps/{metadata.app_id}/app.manifest.yaml"
    manifest_info = file_infos.get(manifest_archive_path)
    if manifest_info is not None and manifest_info.file_size > MAX_MANIFEST_SIZE:
        raise ImportAppError(
            f"app.manifest.yaml exceeds the {MAX_MANIFEST_SIZE}-byte manifest safety limit"
        )
    allowed_directory_prefix = ("apps", metadata.app_id)
    for directory in directories:
        if directory.parts == ("apps",):
            continue
        if len(directory.parts) < 2 or directory.parts[:2] != allowed_directory_prefix:
            raise ImportAppError(f"ZIP contains a directory outside apps/{metadata.app_id}/: {directory}")

    for path_text, info in file_infos.items():
        _validate_app_file_path(path_text, metadata.app_id)
        if info.file_size > MAX_FILE_SIZE:
            raise ImportAppError(f"ZIP entry exceeds {MAX_FILE_SIZE} bytes: {path_text}")

    declared_paths = {item.path for item in metadata.files}
    actual_paths = set(file_infos)
    missing = sorted(declared_paths.difference(actual_paths))
    extra = sorted(actual_paths.difference(declared_paths))
    if missing or extra:
        details = []
        if missing:
            details.append("missing from ZIP: " + ", ".join(missing[:10]))
        if extra:
            details.append("undeclared in metadata: " + ", ".join(extra[:10]))
        raise ImportAppError("ZIP file list does not match app-package.json (" + "; ".join(details) + ")")
    return metadata, file_infos


def _extract_verified_files(
    archive: zipfile.ZipFile,
    metadata: PackageMetadata,
    file_infos: dict[str, zipfile.ZipInfo],
    staging_root: Path,
) -> Path:
    observed_total = 0
    for declared in metadata.files:
        info = file_infos[declared.path]
        if info.file_size != declared.size:
            raise ImportAppError(
                f"Size mismatch for {declared.path}: metadata={declared.size}, ZIP={info.file_size}"
            )
        destination = staging_root.joinpath(*PurePosixPath(declared.path).parts)
        try:
            destination.resolve(strict=False).relative_to(staging_root.resolve())
        except (OSError, RuntimeError, ValueError) as exc:
            raise ImportAppError(f"Archive destination escapes the staging directory: {declared.path}") from exc
        destination.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        observed_size = 0
        with archive.open(info, "r") as source, destination.open("xb") as output:
            while True:
                chunk = source.read(READ_CHUNK_SIZE)
                if not chunk:
                    break
                observed_size += len(chunk)
                observed_total += len(chunk)
                if observed_size > declared.size or observed_size > MAX_FILE_SIZE:
                    raise ImportAppError(f"Extracted file exceeds its declared size: {declared.path}")
                if observed_total > MAX_TOTAL_SIZE:
                    raise ImportAppError(f"Extracted files exceed {MAX_TOTAL_SIZE} total bytes")
                digest.update(chunk)
                output.write(chunk)
        if observed_size != declared.size:
            raise ImportAppError(
                f"Extracted size mismatch for {declared.path}: expected {declared.size}, got {observed_size}"
            )
        observed_digest = digest.hexdigest()
        if observed_digest != declared.sha256:
            raise ImportAppError(
                f"SHA-256 mismatch for {declared.path}: expected {declared.sha256}, got {observed_digest}"
            )
        mode = (info.external_attr >> 16) & 0o777
        os.chmod(destination, 0o755 if mode & 0o111 else 0o644)
    return staging_root / "apps" / metadata.app_id


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        if path.stat().st_size > MAX_MANIFEST_SIZE:
            raise ImportAppError(
                f"app.manifest.yaml exceeds the {MAX_MANIFEST_SIZE}-byte manifest safety limit"
            )
    except OSError as exc:
        raise ImportAppError(f"Unable to inspect app.manifest.yaml: {exc}") from exc
    try:
        raw = loads_without_duplicate_keys(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError as exc:
        raise ImportAppError("app.manifest.yaml must be UTF-8") from exc
    except json.JSONDecodeError as exc:
        raise ImportAppError(
            f"app.manifest.yaml must use the JSON subset of YAML and contain valid JSON: {exc}"
        ) from exc
    except DuplicateJsonKeyError as exc:
        raise ImportAppError(f"app.manifest.yaml contains {exc}") from exc
    if not isinstance(raw, dict):
        raise ImportAppError("app.manifest.yaml must contain a JSON object")
    return raw


def _explicit_ipam_networks(manifest: dict[str, Any], app_id: str) -> dict[str, dict[str, Any]]:
    try:
        networks = manifest["compose"]["networks"]
    except (KeyError, TypeError) as exc:
        raise ImportAppError(f"{app_id}: manifest does not declare Compose networks") from exc
    if not isinstance(networks, dict) or len(networks) != 2:
        raise ImportAppError(f"{app_id}: imported Apps must declare exactly two Compose networks")
    for network_name, network in networks.items():
        if not isinstance(network, dict):
            raise ImportAppError(f"{app_id}: network {network_name!r} must be an object")
        ipam = network.get("ipam")
        configs = ipam.get("config") if isinstance(ipam, dict) else None
        if not isinstance(configs, list) or len(configs) != 1 or not isinstance(configs[0], dict):
            raise ImportAppError(
                f"{app_id}: network {network_name!r} must declare exactly one explicit IPAM config"
            )
    return networks


def _assign_new_networks(
    raw_manifest: dict[str, Any],
    normalized_manifest: dict[str, Any],
    existing_manifests: list[LoadedManifest],
) -> None:
    app_id = normalized_manifest["id"]
    _explicit_ipam_networks(raw_manifest, app_id)
    normalized_networks = _explicit_ipam_networks(normalized_manifest, app_id)
    gateway_networks = normalized_manifest["gatewayNetworks"]
    if len(gateway_networks) != 1:
        raise ImportAppError(f"{app_id}: imported Apps must declare exactly one gateway network")
    edge_name = gateway_networks[0]
    database_names = [name for name in normalized_networks if name != edge_name]
    if len(database_names) != 1:
        raise ImportAppError(f"{app_id}: unable to identify the App database network")
    database_name = database_names[0]
    edge_subnet, database_subnet = _allocate_app_networks(existing_manifests)
    slug = app_id.replace("-", "_")
    raw_manifest["compose"]["networks"][edge_name] = _network_definition(
        f"mj_program_{slug}_edge",
        edge_subnet,
    )
    raw_manifest["compose"]["networks"][database_name] = _network_definition(
        f"mj_program_{slug}_db",
        database_subnet,
        internal=True,
    )


def _preserve_existing_networks(
    raw_manifest: dict[str, Any],
    normalized_manifest: dict[str, Any],
    existing_manifest: LoadedManifest,
) -> None:
    app_id = normalized_manifest["id"]
    incoming_networks = _explicit_ipam_networks(raw_manifest, app_id)
    _explicit_ipam_networks(normalized_manifest, app_id)
    server_networks = existing_manifest.data["compose"]["networks"]
    if set(incoming_networks) != set(server_networks):
        raise ImportAppError(
            f"{app_id}: replacement network keys must match the installed App exactly; "
            f"incoming={sorted(incoming_networks)}, installed={sorted(server_networks)}"
        )
    for network_name in sorted(incoming_networks):
        server_network = server_networks[network_name]
        ipam = server_network.get("ipam") if isinstance(server_network, dict) else None
        configs = ipam.get("config") if isinstance(ipam, dict) else None
        if not isinstance(configs, list) or len(configs) != 1 or not isinstance(configs[0], dict):
            raise ImportAppError(
                f"{app_id}: installed network {network_name!r} has no reusable explicit IPAM config"
            )
        # Network definitions are server-owned state. Preserve the physical
        # name, isolation flag and all IPAM details, not only the subnet.
        raw_manifest["compose"]["networks"][network_name] = copy.deepcopy(server_network)


def _preserve_existing_storage(
    raw_manifest: dict[str, Any],
    normalized_manifest: dict[str, Any],
    existing_manifest: LoadedManifest,
) -> None:
    app_id = normalized_manifest["id"]
    incoming_compose = normalized_manifest["compose"]
    server_compose = existing_manifest.data["compose"]
    if incoming_compose["volumes"] != server_compose["volumes"]:
        raise ImportAppError(
            f"{app_id}: replacement volume definitions must match the installed App exactly"
        )

    incoming_postgres = [
        name
        for name, service in incoming_compose["services"].items()
        if service.get("x-platform-template") == "postgres"
    ]
    server_postgres = [
        name
        for name, service in server_compose["services"].items()
        if service.get("x-platform-template") == "postgres"
    ]
    if len(incoming_postgres) != 1 or incoming_postgres != server_postgres:
        raise ImportAppError(
            f"{app_id}: replacement PostgreSQL service must match the installed App exactly"
        )
    postgres_name = incoming_postgres[0]
    incoming_mounts = incoming_compose["services"][postgres_name].get("volumes", [])
    server_mounts = server_compose["services"][postgres_name].get("volumes", [])
    if incoming_mounts != server_mounts:
        raise ImportAppError(
            f"{app_id}.{postgres_name}: replacement database volume mounts must match the installed App exactly"
        )

    raw_manifest["compose"]["volumes"] = copy.deepcopy(server_compose["volumes"])
    raw_manifest["compose"]["services"][postgres_name]["volumes"] = copy.deepcopy(server_mounts)


def _network_assignments(manifest: dict[str, Any]) -> tuple[tuple[str, str, str], ...]:
    assignments = []
    for network_name, network in sorted(manifest["compose"]["networks"].items()):
        config = network["ipam"]["config"][0]
        assignments.append((network_name, config["subnet"], config["gateway"]))
    return tuple(assignments)


def _validate_import_service_security(manifest: dict[str, Any]) -> None:
    app_id = manifest["id"]
    for service_name, service in manifest["compose"]["services"].items():
        if "cap_add" in service:
            raise ImportAppError(f"{app_id}.{service_name}: imported Apps may not use cap_add")
        if "security_opt" in service:
            raise ImportAppError(f"{app_id}.{service_name}: imported Apps may not set security_opt")


def _contains_unescaped_dollar(value: str) -> bool:
    index = 0
    while index < len(value):
        dollar = value.find("$", index)
        if dollar < 0:
            return False
        if dollar + 1 < len(value) and value[dollar + 1] == "$":
            index = dollar + 2
            continue
        return True
    return False


def _compose_strings(value: Any, path: tuple[str, ...] = ()):
    if isinstance(value, dict):
        for raw_key, child in value.items():
            key = str(raw_key)
            if _contains_unescaped_dollar(key):
                yield (*path, "<key>"), key
            yield from _compose_strings(child, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _compose_strings(child, (*path, str(index)))
    elif isinstance(value, str):
        yield path, value


def _validate_import_compose_interpolation(manifest: dict[str, Any]) -> None:
    standard_manifest = _manifest(
        manifest["id"],
        manifest["name"],
        manifest["description"],
        manifest["icon"],
        manifest["order"],
        edge_subnet=ipaddress.IPv4Network("198.19.10.0/24"),
        database_subnet=ipaddress.IPv4Network("198.19.11.0/24"),
    )
    expected = dict(_compose_strings(standard_manifest["compose"]))
    for path, value in _compose_strings(manifest["compose"]):
        if _contains_unescaped_dollar(value) and expected.get(path) != value:
            location = ".".join((manifest["id"], "compose", *path))
            raise ImportAppError(
                f"{location}: unapproved Compose variable interpolation is forbidden; "
                "use a literal value, an App Secret, or '$$' for a container-side dollar sign"
            )


def _normalized_dockerfile(path: Path) -> str:
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ImportAppError(f"Unable to read standard Dockerfile {path}: {exc}") from exc
    if "\r" in content.replace("\r\n", ""):
        raise ImportAppError(f"Dockerfile contains unsupported carriage returns: {path}")
    return content.replace("\r\n", "\n")


def _validate_standard_runtime_files(staged_app: Path, manifest: dict[str, Any]) -> None:
    app_id = manifest["id"]
    standard_manifest = _manifest(
        app_id,
        manifest["name"],
        manifest["description"],
        manifest["icon"],
        manifest["order"],
        edge_subnet=ipaddress.IPv4Network("198.19.10.0/24"),
        database_subnet=ipaddress.IPv4Network("198.19.11.0/24"),
    )
    expected_services = standard_manifest["compose"]["services"]
    actual_services = manifest["compose"]["services"]
    if manifest["compose"]["volumes"] != standard_manifest["compose"]["volumes"]:
        raise ImportAppError(
            f"{app_id}: volume layout differs from the standard scaffold; review it separately and use "
            "--allow-runtime-changes only when explicitly approved"
        )
    expected_layout = {
        name: service.get("x-platform-template")
        for name, service in expected_services.items()
    }
    actual_layout = {
        name: service.get("x-platform-template")
        for name, service in actual_services.items()
    }
    if actual_layout != expected_layout:
        raise ImportAppError(
            f"{app_id}: service layout differs from the standard scaffold; additional services or "
            "template changes require separate review and --allow-runtime-changes"
        )

    for service_name, expected_service in expected_services.items():
        actual_service = actual_services[service_name]
        for field in STANDARD_RUNTIME_SERVICE_FIELDS:
            if actual_service.get(field) != expected_service.get(field):
                raise ImportAppError(
                    f"{app_id}.{service_name}: runtime field {field!r} differs from the standard scaffold; "
                    "review it separately and use --allow-runtime-changes only when explicitly approved"
                )

    for template in ("backend", "frontend"):
        expected = {
            name: service["build"]
            for name, service in expected_services.items()
            if service.get("x-platform-template") == template
        }
        actual = {
            name: service.get("build")
            for name, service in actual_services.items()
            if service.get("x-platform-template") == template
        }
        if actual != expected:
            raise ImportAppError(
                f"{app_id}: {template} image build definition differs from the standard scaffold; "
                "review it separately and use --allow-runtime-changes only when explicitly approved"
            )

    expected_dockerfiles = {
        "backend/Dockerfile": _backend_files(app_id, manifest["name"])["backend/Dockerfile"],
        "frontend/Dockerfile": _frontend_files(app_id, manifest["name"])["frontend/Dockerfile"],
    }
    for relative_path, expected_content in expected_dockerfiles.items():
        actual_content = _normalized_dockerfile(staged_app / relative_path)
        if actual_content != expected_content:
            raise ImportAppError(
                f"{app_id}: {relative_path} differs from the standard scaffold; review it separately "
                "and use --allow-runtime-changes only when explicitly approved"
            )


def _write_adjusted_manifest(path: Path, manifest: dict[str, Any]) -> None:
    temporary = path.with_name(".app.manifest.yaml.import-tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(temporary, 0o644)
    os.replace(temporary, path)


def _resolve_env_file(root: Path, raw_path: str | os.PathLike[str] | None) -> Path:
    if raw_path is None or not str(raw_path).strip():
        raise ImportAppError("--deploy requires --env-file")
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    if not resolved.is_file():
        raise ImportAppError(f"Deployment environment file not found: {resolved}")
    return resolved


def _stage_and_hash_archive(
    package_path: Path,
    staged_path: Path,
    expected_sha256: str | None,
) -> tuple[str, bool]:
    if expected_sha256 is not None and (
        not isinstance(expected_sha256, str) or not SHA256_RE.fullmatch(expected_sha256)
    ):
        raise ImportAppError("--expected-sha256 must be a 64-character lowercase hex digest")
    digest = hashlib.sha256()
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(package_path, flags)
        with os.fdopen(descriptor, "rb") as stream, staged_path.open("xb") as output:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise ImportAppError(f"App package must be a regular file: {package_path}")
            observed_size = 0
            while True:
                chunk = stream.read(READ_CHUNK_SIZE)
                if not chunk:
                    break
                observed_size += len(chunk)
                if observed_size > MAX_ARCHIVE_SIZE:
                    raise ImportAppError(f"ZIP archive exceeds {MAX_ARCHIVE_SIZE} bytes")
                digest.update(chunk)
                output.write(chunk)
            after = os.fstat(stream.fileno())
    except OSError as exc:
        raise ImportAppError(f"Unable to read App package: {exc}") from exc
    if (
        before.st_dev != after.st_dev
        or before.st_ino != after.st_ino
        or before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or observed_size != before.st_size
    ):
        raise ImportAppError("App package changed while its archive hash was being verified")
    observed = digest.hexdigest()
    if expected_sha256 is not None and observed != expected_sha256:
        raise ImportAppError(
            f"Archive SHA-256 mismatch: expected {expected_sha256}, got {observed}"
        )
    return observed, expected_sha256 is not None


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
            raise ImportAppError(f"{requirement} executable was not found in PATH")
        command = [powershell, "-NoProfile"]
        if normalized_platform == "windows":
            command.extend(["-ExecutionPolicy", "Bypass"])
        command.extend([
            "-File",
            str(root / "scripts" / "app-deploy.ps1"),
            "-AppId",
            app_id,
            "-EnvFileName",
            str(env_file),
        ])
        return command
    bash = which("bash")
    if not bash:
        raise ImportAppError("Bash executable was not found in PATH")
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
        raise ImportAppError(f"Unable to start App deployment: {exc}") from exc
    if completed.returncode != 0:
        raise ImportAppError(f"App deployment failed with exit code {completed.returncode}")


def _rollback_source_directory(
    target: Path,
    backup: Path | None,
    staging_root: Path,
    *,
    previous_target_stat: os.stat_result | None = None,
    candidate_stat: os.stat_result | None = None,
) -> None:
    failed_target = staging_root / "failed-app"
    if backup is None:
        if target.exists() or target.is_symlink():
            os.replace(target, failed_target)
        return
    if previous_target_stat is None or candidate_stat is None:
        raise ImportAppError("Cannot safely identify the source directories needed for rollback")
    if not target.is_dir() or not backup.is_dir():
        raise ImportAppError(
            f"Cannot restore previous App source; target or backup is missing: {target}, {backup}"
        )

    target_identity = _stat_identity(os.stat(target, follow_symlinks=False))
    backup_identity = _stat_identity(os.stat(backup, follow_symlinks=False))
    previous_identity = _stat_identity(previous_target_stat)
    candidate_identity = _stat_identity(candidate_stat)
    if target_identity == candidate_identity and backup_identity == previous_identity:
        _exchange_directories(target, backup)
    elif target_identity != previous_identity or backup_identity != candidate_identity:
        raise ImportAppError(
            "Cannot safely restore previous App source because the exchanged directories changed"
        )
    os.replace(backup, failed_target)


def _stat_identity(file_stat: os.stat_result) -> tuple[int, int]:
    return int(file_stat.st_dev), int(file_stat.st_ino)


def _exchange_directories(
    left: Path,
    right: Path,
    *,
    require_durability: bool = False,
) -> None:
    left_before = os.stat(left, follow_symlinks=False)
    right_before = os.stat(right, follow_symlinks=False)
    if not stat.S_ISDIR(left_before.st_mode) or not stat.S_ISDIR(right_before.st_mode):
        raise ImportAppError(f"Atomic source exchange requires two real directories: {left}, {right}")
    if left_before.st_dev != right_before.st_dev:
        raise ImportAppError("App source and import staging directory must be on the same filesystem")

    left_parent_before = os.stat(left.parent, follow_symlinks=False)
    right_parent_before = os.stat(right.parent, follow_symlinks=False)
    open_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    left_parent_descriptor = os.open(left.parent, open_flags)
    right_parent_descriptor = -1
    post_commit_errors: list[str] = []
    exchange_error: AtomicExchangeError | None = None
    try:
        right_parent_descriptor = os.open(right.parent, open_flags)
        if _stat_identity(left_parent_before) != _stat_identity(os.fstat(left_parent_descriptor)):
            raise ImportAppError(f"Source staging parent changed while it was opened: {left.parent}")
        if _stat_identity(right_parent_before) != _stat_identity(os.fstat(right_parent_descriptor)):
            raise ImportAppError(f"Installed Apps parent changed while it was opened: {right.parent}")

        blocked_signals = {
            candidate
            for candidate in (
                getattr(signal, "SIGHUP", None),
                getattr(signal, "SIGINT", None),
                getattr(signal, "SIGQUIT", None),
                getattr(signal, "SIGTERM", None),
            )
            if candidate is not None
        }
        previous_mask = None
        if hasattr(signal, "pthread_sigmask"):
            previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, blocked_signals)
        try:
            try:
                exchange_directory_entries(
                    left_parent_descriptor,
                    left.name,
                    right_parent_descriptor,
                    right.name,
                )
            except AtomicExchangeError as exc:
                exchange_error = exc
            left_after = os.stat(left, follow_symlinks=False)
            right_after = os.stat(right, follow_symlinks=False)
        finally:
            if previous_mask is not None:
                signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)

        exchanged = (
            _stat_identity(left_after) == _stat_identity(right_before)
            and _stat_identity(right_after) == _stat_identity(left_before)
        )
        unchanged = (
            _stat_identity(left_after) == _stat_identity(left_before)
            and _stat_identity(right_after) == _stat_identity(right_before)
        )
        if not exchanged:
            if exchange_error is not None and unchanged:
                raise ImportAppError(str(exchange_error)) from exchange_error
            raise ImportAppError(
                "Atomic App source exchange ended in an unknown state; no further source mutation was attempted"
            )

        for description, descriptor in (
            ("source staging parent", left_parent_descriptor),
            ("installed Apps parent", right_parent_descriptor),
        ):
            try:
                os.fsync(descriptor)
            except OSError as exc:
                post_commit_errors.append(f"{description} fsync failed: {exc}")
    finally:
        for descriptor in (right_parent_descriptor, left_parent_descriptor):
            if descriptor < 0:
                continue
            try:
                os.close(descriptor)
            except OSError as exc:
                post_commit_errors.append(f"directory descriptor close failed: {exc}")

    if post_commit_errors:
        message = (
            "App source directories were atomically exchanged, but post-exchange durability/cleanup "
            "was incomplete: " + "; ".join(post_commit_errors)
        )
        if require_durability:
            raise ImportAppError(message)
        report_post_commit_warning(message)


def _preflight_atomic_directory_exchange(root: Path) -> None:
    runtime_directory = root / ".runtime"
    apps_directory = root / "apps"
    if os.stat(runtime_directory, follow_symlinks=False).st_dev != os.stat(
        apps_directory,
        follow_symlinks=False,
    ).st_dev:
        raise ImportAppError("apps/ and .runtime/ must be on the same filesystem for atomic App replacement")
    probe_root = Path(tempfile.mkdtemp(prefix="exchange-probe.", dir=runtime_directory))
    try:
        left_parent = probe_root / "left"
        right_parent = probe_root / "right"
        left_parent.mkdir()
        right_parent.mkdir()
        left = left_parent / "candidate"
        right = right_parent / "installed"
        left.mkdir()
        right.mkdir()
        left_identity = _stat_identity(os.stat(left, follow_symlinks=False))
        right_identity = _stat_identity(os.stat(right, follow_symlinks=False))
        _exchange_directories(left, right, require_durability=True)
        if (
            _stat_identity(os.stat(left, follow_symlinks=False)) != right_identity
            or _stat_identity(os.stat(right, follow_symlinks=False)) != left_identity
        ):
            raise ImportAppError("Atomic directory exchange filesystem probe returned an invalid result")
    finally:
        shutil.rmtree(probe_root, ignore_errors=True)


def _write_import_receipt(
    root: Path,
    *,
    metadata: PackageMetadata,
    archive_sha256: str,
    archive_hash_verified: bool,
    replacing: bool,
    network_assignments: tuple[tuple[str, str, str], ...],
    database_backup: Path | None,
    source_backup: Path | None,
    runtime_changes_allowed: bool,
    unverified_source_allowed: bool,
    expected_base: str | None,
    baseline_verified: bool,
    installed_tree_sha256: str,
    installed_manifest_sha256: str,
    deployed: bool,
) -> Path:
    receipt_directory = root / ".runtime" / "import-receipts"
    _ensure_private_runtime_directory(root / ".runtime", "platform runtime")
    _ensure_private_runtime_directory(receipt_directory, "import receipt")
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    random_suffix = secrets.token_hex(16)
    receipt_name = f"{metadata.app_id}-{timestamp}-{random_suffix}.json"
    receipt_path = receipt_directory / receipt_name
    payload = {
        "schemaVersion": 1,
        "platformApiVersion": PLATFORM_API_VERSION,
        "appId": metadata.app_id,
        "importedAt": datetime.now(timezone.utc).isoformat(),
        "archiveSha256": archive_sha256,
        "archiveHashVerified": archive_hash_verified,
        "source": {
            "gitHead": metadata.git_head,
            "gitDirty": metadata.git_dirty,
            "baseGitCommit": metadata.base_git_commit,
            "outsideChangesAllowed": metadata.outside_changes_allowed,
            "expectedBase": expected_base,
            "baselineVerified": baseline_verified,
            "serverGitHead": _server_git_head(root),
        },
        "platformDependencies": metadata.platform_dependencies.as_metadata(),
        "installedTreeSha256": installed_tree_sha256,
        "installedManifestSha256": installed_manifest_sha256,
        "replace": replacing,
        "networks": [
            {"key": network_name, "subnet": subnet, "gateway": gateway}
            for network_name, subnet, gateway in network_assignments
        ],
        "databaseBackup": str(database_backup) if database_backup is not None else None,
        "sourceBackup": str(source_backup) if source_backup is not None else None,
        "runtimeChangesAllowed": runtime_changes_allowed,
        "unverifiedSourceAllowed": unverified_source_allowed,
        "deployed": deployed,
    }
    encoded_payload = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _publish_private_file(receipt_directory, receipt_name, encoded_payload)
    return receipt_path


def _prepare_import_runtime(root: Path, *, replacing: bool) -> None:
    if not DESCRIPTOR_RELATIVE_WALK_SUPPORTED or not DESCRIPTOR_RELATIVE_PUBLISH_SUPPORTED:
        raise ImportAppError(
            "Secure App installation is unavailable on this operating system because "
            "descriptor-relative no-follow filesystem access is not supported"
        )
    runtime_directory = root / ".runtime"
    _ensure_private_runtime_directory(runtime_directory, "platform runtime")
    receipt_directory = runtime_directory / "import-receipts"
    _ensure_private_runtime_directory(receipt_directory, "import receipt")
    _preflight_private_file_publish(receipt_directory)
    if replacing:
        _ensure_private_runtime_directory(
            runtime_directory / "import-backups",
            "App source backup",
        )
        _preflight_atomic_directory_exchange(root)


def _ensure_private_runtime_directory(path: Path, description: str) -> None:
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        pass
    file_stat = os.stat(path, follow_symlinks=False)
    if (
        stat.S_ISLNK(file_stat.st_mode)
        or _is_reparse_point(file_stat)
        or not stat.S_ISDIR(file_stat.st_mode)
    ):
        raise ImportAppError(f"The {description} path must be a real directory: {path}")
    get_effective_uid = getattr(os, "geteuid", None)
    if get_effective_uid is not None:
        if file_stat.st_uid != get_effective_uid():
            raise ImportAppError(f"The {description} directory must be owned by the current user: {path}")
        current_mode = stat.S_IMODE(file_stat.st_mode)
        if current_mode != 0o700:
            if (
                not getattr(os, "O_DIRECTORY", 0)
                or not getattr(os, "O_NOFOLLOW", 0)
                or not hasattr(os, "fchmod")
            ):
                raise ImportAppError(
                    f"Unable to enforce private permissions on the {description} directory: {path}"
                )
            directory_descriptor = os.open(
                path,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            )
            try:
                opened_stat = os.fstat(directory_descriptor)
                if _stat_signature(file_stat)[:2] != _stat_signature(opened_stat)[:2]:
                    raise ImportAppError(
                        f"The {description} directory changed while it was being secured: {path}"
                    )
                os.fchmod(directory_descriptor, 0o700)
                tightened_stat = os.fstat(directory_descriptor)
            finally:
                os.close(directory_descriptor)
            if (
                _stat_signature(file_stat)[:2] != _stat_signature(tightened_stat)[:2]
                or stat.S_IMODE(tightened_stat.st_mode) != 0o700
            ):
                raise ImportAppError(
                    f"Unable to enforce private permissions on the {description} directory: {path}"
                )


def _write_all(descriptor: int, payload: bytes) -> None:
    view = memoryview(payload)
    while view:
        written = os.write(descriptor, view)
        if written <= 0:
            raise OSError("Unable to finish writing the import receipt")
        view = view[written:]


def _publish_private_file(directory: Path, final_name: str, payload: bytes) -> None:
    temporary_name = f".{final_name}.tmp-{secrets.token_hex(16)}"
    if not DESCRIPTOR_RELATIVE_PUBLISH_SUPPORTED:
        raise ImportAppError(
            "Secure import receipt publishing is unavailable on this operating system"
        )

    directory_before = os.stat(directory, follow_symlinks=False)
    directory_descriptor = os.open(
        directory,
        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
    )
    temporary_descriptor = -1
    published = False
    post_publish_errors: list[str] = []
    try:
        directory_opened = os.fstat(directory_descriptor)
        if _stat_signature(directory_before) != _stat_signature(directory_opened):
            raise ImportAppError(
                f"The import receipt directory changed while it was being opened: {directory}"
            )
        temporary_descriptor = os.open(
            temporary_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=directory_descriptor,
        )
        _write_all(temporary_descriptor, payload)
        os.fsync(temporary_descriptor)
        os.close(temporary_descriptor)
        temporary_descriptor = -1
        os.link(
            temporary_name,
            final_name,
            src_dir_fd=directory_descriptor,
            dst_dir_fd=directory_descriptor,
            follow_symlinks=False,
        )
        published = True
        # The final hard link is the commit point; subsequent cleanup is best effort.
        try:
            os.fsync(directory_descriptor)
        except OSError as exc:
            post_publish_errors.append(f"directory fsync failed: {exc}")
    finally:
        if temporary_descriptor >= 0:
            try:
                os.close(temporary_descriptor)
            except OSError:
                pass
        try:
            os.unlink(temporary_name, dir_fd=directory_descriptor)
        except OSError as exc:
            if published:
                post_publish_errors.append(f"temporary link cleanup failed: {exc}")
        try:
            os.close(directory_descriptor)
        except OSError as exc:
            if published:
                post_publish_errors.append(f"directory descriptor close failed: {exc}")
    if post_publish_errors:
        report_post_commit_warning(
            "Import receipt was published, but post-publish durability/cleanup was incomplete: "
            + "; ".join(post_publish_errors)
        )


def _preflight_private_file_publish(directory: Path) -> None:
    if not DESCRIPTOR_RELATIVE_PUBLISH_SUPPORTED:
        raise ImportAppError(
            "Secure import receipt publishing is unavailable on this operating system"
        )
    directory_before = os.stat(directory, follow_symlinks=False)
    directory_descriptor = os.open(
        directory,
        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
    )
    probe_name = f".import-receipt-probe-{secrets.token_hex(16)}"
    linked_name = f"{probe_name}.linked"
    probe_descriptor = -1
    try:
        directory_opened = os.fstat(directory_descriptor)
        if _stat_signature(directory_before) != _stat_signature(directory_opened):
            raise ImportAppError(
                f"The import receipt directory changed during preflight: {directory}"
            )
        probe_descriptor = os.open(
            probe_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=directory_descriptor,
        )
        os.fsync(probe_descriptor)
        os.close(probe_descriptor)
        probe_descriptor = -1
        os.link(
            probe_name,
            linked_name,
            src_dir_fd=directory_descriptor,
            dst_dir_fd=directory_descriptor,
            follow_symlinks=False,
        )
        os.fsync(directory_descriptor)
        os.unlink(linked_name, dir_fd=directory_descriptor)
        os.unlink(probe_name, dir_fd=directory_descriptor)
        os.fsync(directory_descriptor)
    except OSError as exc:
        raise ImportAppError(
            "The import receipt filesystem does not support durable atomic private files: "
            f"{exc}"
        ) from exc
    finally:
        if probe_descriptor >= 0:
            try:
                os.close(probe_descriptor)
            except OSError:
                pass
        for name in (linked_name, probe_name):
            try:
                os.unlink(name, dir_fd=directory_descriptor)
            except OSError:
                pass
        try:
            os.close(directory_descriptor)
        except OSError:
            pass


def _move_directory_entry_durably(
    source: Path,
    destination: Path,
    *,
    description: str,
) -> None:
    source_parent_before = os.stat(source.parent, follow_symlinks=False)
    destination_parent_before = os.stat(destination.parent, follow_symlinks=False)
    if source_parent_before.st_dev != destination_parent_before.st_dev:
        raise ImportAppError(
            f"{description} requires source and destination on the same filesystem"
        )

    open_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    source_parent_descriptor = os.open(source.parent, open_flags)
    destination_parent_descriptor = -1
    committed = False
    post_commit_errors: list[str] = []
    try:
        destination_parent_descriptor = os.open(destination.parent, open_flags)
        if _stat_identity(source_parent_before) != _stat_identity(
            os.fstat(source_parent_descriptor)
        ):
            raise ImportAppError(f"{description} source parent changed while it was opened")
        if _stat_identity(destination_parent_before) != _stat_identity(
            os.fstat(destination_parent_descriptor)
        ):
            raise ImportAppError(f"{description} destination parent changed while it was opened")

        source_before = os.stat(
            source.name,
            dir_fd=source_parent_descriptor,
            follow_symlinks=False,
        )
        if not stat.S_ISDIR(source_before.st_mode) or _is_reparse_point(source_before):
            raise ImportAppError(f"{description} source must be a real directory: {source}")
        try:
            os.stat(
                destination.name,
                dir_fd=destination_parent_descriptor,
                follow_symlinks=False,
            )
        except FileNotFoundError:
            pass
        else:
            raise ImportAppError(f"{description} destination already exists: {destination}")

        blocked_signals = {
            candidate
            for candidate in (
                getattr(signal, "SIGHUP", None),
                getattr(signal, "SIGINT", None),
                getattr(signal, "SIGQUIT", None),
                getattr(signal, "SIGTERM", None),
            )
            if candidate is not None
        }
        previous_mask = None
        if hasattr(signal, "pthread_sigmask"):
            previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, blocked_signals)
        try:
            os.rename(
                source.name,
                destination.name,
                src_dir_fd=source_parent_descriptor,
                dst_dir_fd=destination_parent_descriptor,
            )
            committed = True
            published = os.stat(
                destination.name,
                dir_fd=destination_parent_descriptor,
                follow_symlinks=False,
            )
            if _stat_identity(published) != _stat_identity(source_before):
                raise ImportAppError(f"{description} ended with an unexpected destination identity")
            try:
                os.stat(
                    source.name,
                    dir_fd=source_parent_descriptor,
                    follow_symlinks=False,
                )
            except FileNotFoundError:
                pass
            else:
                raise ImportAppError(f"{description} left an unexpected source entry behind")

            for parent_description, descriptor in (
                ("source parent", source_parent_descriptor),
                ("destination parent", destination_parent_descriptor),
            ):
                try:
                    os.fsync(descriptor)
                except OSError as exc:
                    post_commit_errors.append(f"{parent_description} fsync failed: {exc}")
        finally:
            if previous_mask is not None:
                signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)
    finally:
        for descriptor in (destination_parent_descriptor, source_parent_descriptor):
            if descriptor < 0:
                continue
            try:
                os.close(descriptor)
            except OSError as exc:
                if committed:
                    post_commit_errors.append(f"directory descriptor close failed: {exc}")

    if post_commit_errors:
        report_post_commit_warning(
            f"{description} completed, but post-commit durability/cleanup was incomplete: "
            + "; ".join(post_commit_errors)
        )


def _persist_source_backup(root: Path, app_id: str, backup: Path) -> Path:
    backup_directory = root / ".runtime" / "import-backups"
    _ensure_private_runtime_directory(root / ".runtime", "platform runtime")
    _ensure_private_runtime_directory(backup_directory, "App source backup")
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    destination = backup_directory / f"{app_id}-{timestamp}-{secrets.token_hex(16)}"
    _move_directory_entry_durably(
        backup,
        destination,
        description="Previous App source backup preservation",
    )
    return destination


def _stat_timestamp_ns(file_stat: os.stat_result, name: str) -> int:
    nanoseconds = getattr(file_stat, f"st_{name}_ns", None)
    if nanoseconds is not None:
        return int(nanoseconds)
    return int(getattr(file_stat, f"st_{name}") * 1_000_000_000)


def _stat_signature(file_stat: os.stat_result) -> tuple[int, int, int, int, int, int, int]:
    return (
        int(file_stat.st_dev),
        int(file_stat.st_ino),
        int(file_stat.st_mode),
        int(file_stat.st_nlink),
        int(file_stat.st_size),
        _stat_timestamp_ns(file_stat, "mtime"),
        _stat_timestamp_ns(file_stat, "ctime"),
    )


def _assert_unchanged(
    before: os.stat_result,
    after: os.stat_result,
    *,
    description: str,
) -> None:
    if _stat_signature(before) != _stat_signature(after):
        raise ImportAppError(f"Installed App entry changed while it was being hashed: {description}")


def _verify_published_directory_identity(
    staged_stat: os.stat_result,
    target: Path,
) -> None:
    published_stat = os.stat(target, follow_symlinks=False)
    if (
        stat.S_ISLNK(published_stat.st_mode)
        or _is_reparse_point(published_stat)
        or not stat.S_ISDIR(published_stat.st_mode)
    ):
        raise ImportAppError(f"Published App root must be a real directory: {target}")
    staged_identity = (staged_stat.st_dev, staged_stat.st_ino, staged_stat.st_mode)
    published_identity = (
        published_stat.st_dev,
        published_stat.st_ino,
        published_stat.st_mode,
    )
    if staged_identity != published_identity:
        raise ImportAppError(
            "Installed App source changed while it was being atomically published"
        )


def _hash_open_regular_file(
    descriptor: int,
    *,
    expected_stat: os.stat_result,
    description: str,
) -> tuple[int, str, int, os.stat_result]:
    opened_stat = os.fstat(descriptor)
    _assert_unchanged(expected_stat, opened_stat, description=description)
    if not stat.S_ISREG(opened_stat.st_mode) or _is_reparse_point(opened_stat):
        raise ImportAppError(f"Installed App contains a non-regular file: {description}")
    if opened_stat.st_nlink != 1:
        raise ImportAppError(f"Installed App contains a hard-linked file: {description}")
    if opened_stat.st_size > MAX_FILE_SIZE:
        raise ImportAppError(f"Installed App file exceeds {MAX_FILE_SIZE} bytes: {description}")

    digest = hashlib.sha256()
    size = 0
    while True:
        chunk = os.read(descriptor, READ_CHUNK_SIZE)
        if not chunk:
            break
        digest.update(chunk)
        size += len(chunk)
        if size > MAX_FILE_SIZE:
            raise ImportAppError(f"Installed App file exceeds {MAX_FILE_SIZE} bytes: {description}")
    after_stat = os.fstat(descriptor)
    _assert_unchanged(opened_stat, after_stat, description=description)
    if size != opened_stat.st_size:
        raise ImportAppError(f"Installed App file changed while it was being hashed: {description}")
    executable = 1 if stat.S_IMODE(after_stat.st_mode) & 0o111 else 0
    return size, digest.hexdigest(), executable, after_stat


def _hash_regular_file(path: Path) -> tuple[int, str]:
    expected_stat = os.stat(path, follow_symlinks=False)
    if stat.S_ISLNK(expected_stat.st_mode) or _is_reparse_point(expected_stat):
        raise ImportAppError(f"Installed App contains a symbolic link or reparse point: {path}")
    if not stat.S_ISREG(expected_stat.st_mode):
        raise ImportAppError(f"Installed App contains a non-regular file: {path}")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    descriptor = os.open(path, flags)
    try:
        size, digest, _executable, _after_stat = _hash_open_regular_file(
            descriptor,
            expected_stat=expected_stat,
            description=str(path),
        )
        return size, digest
    finally:
        os.close(descriptor)


def _validate_installed_component(name: str, relative_path: str) -> None:
    if not name or name in {".", ".."} or _has_control_character(name):
        raise ImportAppError(f"Installed App contains an unsafe path: {relative_path!r}")
    portability_problem = portable_component_problem(name)
    if portability_problem is not None:
        raise ImportAppError(
            f"Installed App contains a non-portable path component {name!r} "
            f"({portability_problem}): {relative_path}"
        )
    try:
        encoded_path = relative_path.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ImportAppError(
            f"Installed App path is not valid portable UTF-8: {relative_path!r}"
        ) from exc
    if len(encoded_path) > MAX_PATH_BYTES:
        raise ImportAppError(
            f"Installed App path exceeds {MAX_PATH_BYTES} UTF-8 bytes: {relative_path}"
        )


def _tree_sha256(records: Sequence[tuple[str, int, str, int]]) -> str:
    digest = hashlib.sha256()
    for relative_path, size, file_sha256, executable in sorted(records):
        encoded_path = relative_path.encode("utf-8")
        digest.update(len(encoded_path).to_bytes(8, "big"))
        digest.update(encoded_path)
        digest.update(size.to_bytes(8, "big"))
        digest.update(bytes.fromhex(file_sha256))
        digest.update(bytes([executable]))
    return digest.hexdigest()


def _installed_tree_fingerprints(
    app_root: Path,
    *,
    ensure_durability: bool = False,
) -> tuple[str, str]:
    records: list[tuple[str, int, str, int]] = []
    manifest_sha256: str | None = None
    file_count = 0
    entry_count = 0
    total_size = 0
    snapshot_entry_stats: dict[str, os.stat_result] = {}
    snapshot_directory_stats: dict[str, os.stat_result] = {}
    snapshot_children: dict[str, tuple[str, ...]] = {}

    root_stat = os.stat(app_root, follow_symlinks=False)
    if (
        stat.S_ISLNK(root_stat.st_mode)
        or _is_reparse_point(root_stat)
        or not stat.S_ISDIR(root_stat.st_mode)
    ):
        raise ImportAppError(f"Installed App root must be a real directory: {app_root}")

    secure_descriptor_walk = DESCRIPTOR_RELATIVE_WALK_SUPPORTED
    if not secure_descriptor_walk:
        raise ImportAppError(
            "Secure App installation is unavailable on this operating system because "
            "descriptor-relative no-follow filesystem access is not supported"
        )

    def record_file(relative_path: str, size: int, file_sha256: str, executable: int) -> None:
        nonlocal file_count, total_size, manifest_sha256
        file_count += 1
        total_size += size
        if file_count > MAX_FILES:
            raise ImportAppError(f"Installed App contains more than {MAX_FILES} files")
        if total_size > MAX_TOTAL_SIZE:
            raise ImportAppError(f"Installed App files exceed {MAX_TOTAL_SIZE} total bytes")
        records.append((relative_path, size, file_sha256, executable))
        if relative_path == "app.manifest.yaml":
            manifest_sha256 = file_sha256

    def count_entry(relative_path: str) -> None:
        nonlocal entry_count
        entry_count += 1
        if entry_count > MAX_ARCHIVE_ENTRIES:
            raise ImportAppError(
                f"Installed App contains more than {MAX_ARCHIVE_ENTRIES} filesystem entries"
            )

    if secure_descriptor_walk:
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        file_flags = (
            os.O_RDONLY
            | getattr(os, "O_BINARY", 0)
            | os.O_NOFOLLOW
            | getattr(os, "O_NONBLOCK", 0)
        )
        parent_path = app_root.parent
        parent_stat = os.stat(parent_path, follow_symlinks=False)
        if (
            stat.S_ISLNK(parent_stat.st_mode)
            or _is_reparse_point(parent_stat)
            or not stat.S_ISDIR(parent_stat.st_mode)
        ):
            raise ImportAppError(f"Installed App parent must be a real directory: {parent_path}")
        parent_descriptor = os.open(parent_path, directory_flags)
        root_descriptor = -1
        try:
            parent_opened = os.fstat(parent_descriptor)
            _assert_unchanged(parent_stat, parent_opened, description=str(parent_path))
            root_from_parent = os.stat(
                app_root.name,
                dir_fd=parent_descriptor,
                follow_symlinks=False,
            )
            _assert_unchanged(root_stat, root_from_parent, description=str(app_root))
            root_descriptor = os.open(
                app_root.name,
                directory_flags,
                dir_fd=parent_descriptor,
            )
            root_opened = os.fstat(root_descriptor)
            _assert_unchanged(root_from_parent, root_opened, description=str(app_root))

            def visit(directory_descriptor: int, relative_parts: tuple[str, ...]) -> None:
                directory_before = os.fstat(directory_descriptor)
                names = sorted(os.listdir(directory_descriptor))
                collision_keys: set[str] = set()
                final_entry_stats: dict[str, os.stat_result] = {}

                for name in names:
                    relative_path = PurePosixPath(*relative_parts, name).as_posix()
                    _validate_installed_component(name, relative_path)
                    collision_key = unicodedata.normalize("NFC", name).casefold()
                    if collision_key in collision_keys:
                        raise ImportAppError(
                            "Installed App paths collide by case or Unicode normalization: "
                            f"{relative_path}"
                        )
                    collision_keys.add(collision_key)
                    count_entry(relative_path)

                    entry_before = os.stat(
                        name,
                        dir_fd=directory_descriptor,
                        follow_symlinks=False,
                    )
                    if stat.S_ISLNK(entry_before.st_mode) or _is_reparse_point(entry_before):
                        raise ImportAppError(
                            "Installed App contains a symbolic link or reparse point: "
                            f"{relative_path}"
                        )
                    if stat.S_ISDIR(entry_before.st_mode):
                        child_descriptor = os.open(
                            name,
                            directory_flags,
                            dir_fd=directory_descriptor,
                        )
                        try:
                            child_opened = os.fstat(child_descriptor)
                            _assert_unchanged(
                                entry_before,
                                child_opened,
                                description=relative_path,
                            )
                            visit(child_descriptor, (*relative_parts, name))
                            child_after = os.fstat(child_descriptor)
                            _assert_unchanged(
                                child_opened,
                                child_after,
                                description=relative_path,
                            )
                        finally:
                            os.close(child_descriptor)
                        current = os.stat(
                            name,
                            dir_fd=directory_descriptor,
                            follow_symlinks=False,
                        )
                        _assert_unchanged(child_after, current, description=relative_path)
                        final_entry_stats[name] = current
                        continue
                    if not stat.S_ISREG(entry_before.st_mode):
                        raise ImportAppError(
                            f"Installed App contains a special file: {relative_path}"
                        )

                    file_descriptor = os.open(
                        name,
                        file_flags,
                        dir_fd=directory_descriptor,
                    )
                    try:
                        size, file_sha256, executable, file_after = _hash_open_regular_file(
                            file_descriptor,
                            expected_stat=entry_before,
                            description=relative_path,
                        )
                        if ensure_durability:
                            try:
                                os.fsync(file_descriptor)
                            except OSError as exc:
                                raise ImportAppError(
                                    f"Unable to durably stage App file {relative_path}: {exc}"
                                ) from exc
                    finally:
                        os.close(file_descriptor)
                    record_file(relative_path, size, file_sha256, executable)
                    final_entry_stats[name] = file_after

                if sorted(os.listdir(directory_descriptor)) != names:
                    description = PurePosixPath(*relative_parts).as_posix() or "."
                    raise ImportAppError(
                        f"Installed App directory changed while it was being hashed: {description}"
                    )
                for name, expected_stat in final_entry_stats.items():
                    current = os.stat(
                        name,
                        dir_fd=directory_descriptor,
                        follow_symlinks=False,
                    )
                    relative_path = PurePosixPath(*relative_parts, name).as_posix()
                    _assert_unchanged(expected_stat, current, description=relative_path)
                    snapshot_entry_stats[relative_path] = current
                directory_key = PurePosixPath(*relative_parts).as_posix() or "."
                if ensure_durability:
                    try:
                        os.fsync(directory_descriptor)
                    except OSError as exc:
                        raise ImportAppError(
                            f"Unable to durably stage App directory {directory_key}: {exc}"
                        ) from exc
                directory_after = os.fstat(directory_descriptor)
                _assert_unchanged(
                    directory_before,
                    directory_after,
                    description=directory_key,
                )
                snapshot_directory_stats[directory_key] = directory_after
                snapshot_children[directory_key] = tuple(names)

            def verify_snapshot(
                directory_descriptor: int,
                relative_parts: tuple[str, ...],
            ) -> None:
                directory_key = PurePosixPath(*relative_parts).as_posix() or "."
                names = tuple(sorted(os.listdir(directory_descriptor)))
                if names != snapshot_children[directory_key]:
                    raise ImportAppError(
                        f"Installed App directory changed after it was hashed: {directory_key}"
                    )
                for name in names:
                    relative_path = PurePosixPath(*relative_parts, name).as_posix()
                    expected_stat = snapshot_entry_stats[relative_path]
                    current = os.stat(
                        name,
                        dir_fd=directory_descriptor,
                        follow_symlinks=False,
                    )
                    _assert_unchanged(expected_stat, current, description=relative_path)
                    if not stat.S_ISDIR(expected_stat.st_mode):
                        continue
                    child_descriptor = os.open(
                        name,
                        directory_flags,
                        dir_fd=directory_descriptor,
                    )
                    try:
                        child_opened = os.fstat(child_descriptor)
                        _assert_unchanged(current, child_opened, description=relative_path)
                        verify_snapshot(child_descriptor, (*relative_parts, name))
                        child_after = os.fstat(child_descriptor)
                        _assert_unchanged(child_opened, child_after, description=relative_path)
                    finally:
                        os.close(child_descriptor)
                    rebound = os.stat(
                        name,
                        dir_fd=directory_descriptor,
                        follow_symlinks=False,
                    )
                    _assert_unchanged(child_after, rebound, description=relative_path)
                _assert_unchanged(
                    snapshot_directory_stats[directory_key],
                    os.fstat(directory_descriptor),
                    description=directory_key,
                )

            visit(root_descriptor, ())
            verify_snapshot(root_descriptor, ())
            root_after = os.fstat(root_descriptor)
            _assert_unchanged(root_opened, root_after, description=str(app_root))
            current_root = os.stat(
                app_root.name,
                dir_fd=parent_descriptor,
                follow_symlinks=False,
            )
            _assert_unchanged(root_after, current_root, description=str(app_root))
            parent_after = os.fstat(parent_descriptor)
            _assert_unchanged(parent_opened, parent_after, description=str(parent_path))
            current_parent = os.stat(parent_path, follow_symlinks=False)
            _assert_unchanged(parent_after, current_parent, description=str(parent_path))
        finally:
            if root_descriptor >= 0:
                os.close(root_descriptor)
            os.close(parent_descriptor)
    else:
        raise AssertionError("unreachable secure App tree verification branch")

    if manifest_sha256 is None:
        raise ImportAppError("Installed App tree is missing app.manifest.yaml")
    return _tree_sha256(records), manifest_sha256


def _installed_tree_sha256(app_root: Path) -> str:
    tree_sha256, _manifest_sha256 = _installed_tree_fingerprints(app_root)
    return tree_sha256


def _server_git_head(root: Path) -> str | None:
    def run_git(arguments: Sequence[str]) -> str | None:
        try:
            completed = subprocess.run(
                hardened_git_command(["git", *arguments], safe_directory=root),
                cwd=root,
                shell=False,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=GIT_COMMAND_TIMEOUT_SECONDS,
                env=sanitized_git_environment(),
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if completed.returncode != 0:
            return None
        return str(completed.stdout or "").strip()

    top_level = run_git(["rev-parse", "--show-toplevel"])
    if not top_level:
        return None
    try:
        if Path(top_level).resolve() != root.resolve():
            return None
    except (OSError, RuntimeError):
        return None

    candidate = (run_git(["rev-parse", "--verify", "HEAD^{commit}"]) or "").lower()
    return candidate if GIT_HEAD_RE.fullmatch(candidate) else None


def import_app(
    root: Path,
    package_path: Path,
    *,
    install: bool = False,
    replace: bool = False,
    deploy: bool = False,
    env_file: str | os.PathLike[str] | None = None,
    expected_sha256: str | None = None,
    expected_base: str | None = None,
    skip_db_backup: bool = False,
    allow_runtime_changes: bool = False,
    allow_unverified_source: bool = False,
    confirm: Callable[[str, bool], bool] | None = None,
    runner: CommandRunner = subprocess.run,
    which: ExecutableFinder = shutil.which,
    platform_name: str | None = None,
    runtime_validator: RuntimeValidator = validate_runtime_model,
    database_backup: DatabaseBackup = backup_app_database,
    source_git_runner: CommandRunner = subprocess.run,
) -> ImportResult:
    root = root.resolve()
    package_path = package_path.resolve()
    if deploy and not install:
        raise ImportAppError("--deploy requires --install")
    resolved_env_file = _resolve_env_file(root, env_file) if deploy else None
    if not (root / "apps").is_dir():
        raise ImportAppError(f"Platform apps directory not found: {root / 'apps'}")
    if package_path.is_symlink():
        raise ImportAppError(f"App package must not be a symbolic link: {package_path}")
    if not package_path.is_file():
        raise ImportAppError(f"App package not found: {package_path}")

    staging_parent = root / ".runtime"
    _ensure_private_runtime_directory(staging_parent, "platform runtime")
    staging_root = Path(tempfile.mkdtemp(prefix="app-import.", dir=staging_parent))
    import_lock: MutationLock | None = None
    preserve_staging = False
    backup: Path | None = None
    target: Path | None = None
    try:
        if install:
            try:
                import_lock = acquire_mutation_lock(root)
            except MutationLockError as exc:
                raise ImportAppError(str(exc)) from exc
        staged_package = staging_root / "package.zip"
        archive_sha256, archive_hash_verified = _stage_and_hash_archive(
            package_path,
            staged_package,
            expected_sha256,
        )
        try:
            with zipfile.ZipFile(staged_package, "r") as archive:
                metadata, file_infos = _inspect_archive(archive)
                staged_app = _extract_verified_files(
                    archive,
                    metadata,
                    file_infos,
                    staging_root,
                )
        except (zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
            raise ImportAppError(f"Invalid ZIP package: {exc}") from exc

        source_verification = _validate_package_compatibility(
            root,
            metadata,
            allow_unverified_source=allow_unverified_source,
            expected_base=expected_base,
            git_runner=source_git_runner,
        )

        target = root / "apps" / metadata.app_id
        if metadata.app_id in PROTECTED_APP_IDS:
            raise ImportAppError(
                f"Platform core App {metadata.app_id!r} cannot be installed through the App package importer"
            )
        if target.is_symlink():
            raise ImportAppError(f"Target App path must not be a symbolic link: apps/{metadata.app_id}")

        existing_manifests = discover_manifests(root)
        installed_manifest = next(
            (manifest for manifest in existing_manifests if manifest.app_id == metadata.app_id),
            None,
        )
        target_exists = target.exists()
        if target_exists and installed_manifest is None:
            raise ImportAppError(
                f"Target directory exists but has no valid discovered manifest: apps/{metadata.app_id}"
            )
        if installed_manifest is not None and not replace:
            raise ImportAppError(
                f"App {metadata.app_id!r} is already installed; pass --replace to validate or install an update"
            )
        if installed_manifest is None and replace:
            raise ImportAppError(f"App {metadata.app_id!r} is not installed; --replace is not applicable")

        manifest_path = staged_app / "app.manifest.yaml"
        raw_manifest = _read_manifest(manifest_path)
        if raw_manifest.get("id") != metadata.app_id:
            raise ImportAppError(
                f"Manifest id {raw_manifest.get('id')!r} does not match package appId {metadata.app_id!r}"
            )
        normalized_before_ipam = _validate_manifest(copy.deepcopy(raw_manifest), manifest_path)
        if installed_manifest is None:
            _assign_new_networks(raw_manifest, normalized_before_ipam, existing_manifests)
            base_manifests = existing_manifests
        else:
            _preserve_existing_networks(raw_manifest, normalized_before_ipam, installed_manifest)
            _preserve_existing_storage(raw_manifest, normalized_before_ipam, installed_manifest)
            base_manifests = [
                manifest for manifest in existing_manifests if manifest.app_id != metadata.app_id
            ]
        _write_adjusted_manifest(manifest_path, raw_manifest)
        normalized = _validate_manifest(copy.deepcopy(raw_manifest), manifest_path)
        _validate_import_service_security(normalized)
        _validate_import_compose_interpolation(normalized)
        if not allow_runtime_changes:
            _validate_standard_runtime_files(staged_app, normalized)
        candidate = LoadedManifest(path=target / "app.manifest.yaml", data=normalized)
        combined = [*base_manifests, candidate]
        _validate_cross_manifest(combined)
        runtime_validator(root, combined)

        network_assignments = _network_assignments(normalized)
        replacing = installed_manifest is not None
        if skip_db_backup and not (replacing and install and deploy):
            raise ImportAppError(
                "--skip-db-backup is only valid when replacing, installing and deploying an existing App"
            )
        if not install:
            return ImportResult(
                app_id=metadata.app_id,
                file_count=len(metadata.files),
                total_size=metadata.total_size,
                git_head=metadata.git_head,
                git_dirty=metadata.git_dirty,
                base_git_commit=metadata.base_git_commit,
                outside_changes_allowed=metadata.outside_changes_allowed,
                unverified_source_allowed=allow_unverified_source,
                platform_dependency_sha256=metadata.platform_dependencies.sha256,
                archive_sha256=archive_sha256,
                archive_hash_verified=archive_hash_verified,
                network_assignments=network_assignments,
                database_backup=None,
                source_backup=None,
                receipt_path=None,
                runtime_changes_allowed=allow_runtime_changes,
                installed=False,
                replaced=replacing,
                deployed=False,
            )

        if confirm is not None and not confirm(metadata.app_id, replacing):
            raise ImportAppCancelled("App installation cancelled")

        _prepare_import_runtime(root, replacing=replacing)
        staged_tree_sha256, staged_manifest_sha256 = _installed_tree_fingerprints(
            staged_app,
            ensure_durability=True,
        )
        staged_root_stat = os.stat(staged_app, follow_symlinks=False)

        database_backup_path: Path | None = None
        if replacing and deploy and not skip_db_backup:
            assert resolved_env_file is not None
            try:
                database_backup_path = database_backup(
                    root,
                    app_id=metadata.app_id,
                    env_file_name=str(resolved_env_file),
                )
            except (AppDatabaseError, ManifestError, OSError) as exc:
                raise ImportAppError(
                    f"Database backup failed; App source was not replaced: {exc}"
                ) from exc

        previous_target_stat: os.stat_result | None = None
        if replacing:
            previous_target_stat = os.stat(target, follow_symlinks=False)
            backup = staged_app
        try:
            if replacing:
                _exchange_directories(staged_app, target)
            else:
                _move_directory_entry_durably(
                    staged_app,
                    target,
                    description="New App source publication",
                )
            _verify_published_directory_identity(staged_root_stat, target)
            if replacing:
                assert backup is not None and previous_target_stat is not None
                _verify_published_directory_identity(previous_target_stat, backup)
            installed_tree_sha256 = staged_tree_sha256
            installed_manifest_sha256 = staged_manifest_sha256
        except BaseException as installation_error:
            try:
                _rollback_source_directory(
                    target,
                    backup,
                    staging_root,
                    previous_target_stat=previous_target_stat,
                    candidate_stat=staged_root_stat,
                )
            except BaseException as restore_error:
                preserve_staging = True
                raise ImportAppError(
                    "App source installation failed and the previous source could not be restored. "
                    f"Recovery files were preserved at {staging_root}. "
                    f"Original error: {installation_error}; restore error: {restore_error}"
                ) from installation_error
            raise

        try:
            # Re-discovery verifies the exact directory now visible to the platform.
            discover_manifests(root)
            if deploy:
                assert resolved_env_file is not None
                _run_deployment(
                    root,
                    app_id=metadata.app_id,
                    env_file=resolved_env_file,
                    runner=runner,
                    which=which,
                    platform_name=platform_name or platform.system(),
                )
        except BaseException as deployment_error:
            try:
                _rollback_source_directory(
                    target,
                    backup,
                    staging_root,
                    previous_target_stat=previous_target_stat,
                    candidate_stat=staged_root_stat,
                )
            except BaseException as rollback_error:
                preserve_staging = True
                raise ImportAppError(
                    "App installation/deployment failed and source rollback also failed. "
                    f"Recovery files were preserved at {staging_root}. "
                    f"Original error: {deployment_error}; rollback error: {rollback_error}"
                ) from deployment_error
            if isinstance(deployment_error, ImportAppError):
                raise
            raise ImportAppError(f"App installation failed: {deployment_error}") from deployment_error

        source_backup_path: Path | None = None
        if backup is not None:
            try:
                source_backup_path = _persist_source_backup(root, metadata.app_id, backup)
                backup = source_backup_path
            except (ImportAppError, OSError) as exc:
                preserve_staging = True
                raise ImportAppError(
                    "App was installed successfully, but the previous source backup could not be preserved; "
                    f"recovery files remain at {staging_root}: {exc}"
                ) from exc

        try:
            receipt_path = _write_import_receipt(
                root,
                metadata=metadata,
                archive_sha256=archive_sha256,
                archive_hash_verified=archive_hash_verified,
                replacing=replacing,
                network_assignments=network_assignments,
                database_backup=database_backup_path,
                source_backup=source_backup_path,
                runtime_changes_allowed=allow_runtime_changes,
                unverified_source_allowed=allow_unverified_source,
                expected_base=source_verification.expected_base,
                baseline_verified=source_verification.baseline_verified,
                installed_tree_sha256=installed_tree_sha256,
                installed_manifest_sha256=installed_manifest_sha256,
                deployed=deploy,
            )
        except (ImportAppError, OSError) as exc:
            raise ImportAppError(
                f"App was installed successfully, but its import receipt could not be written: {exc}"
            ) from exc

        return ImportResult(
            app_id=metadata.app_id,
            file_count=len(metadata.files),
            total_size=metadata.total_size,
            git_head=metadata.git_head,
            git_dirty=metadata.git_dirty,
            base_git_commit=metadata.base_git_commit,
            outside_changes_allowed=metadata.outside_changes_allowed,
            unverified_source_allowed=allow_unverified_source,
            platform_dependency_sha256=metadata.platform_dependencies.sha256,
            archive_sha256=archive_sha256,
            archive_hash_verified=archive_hash_verified,
            network_assignments=network_assignments,
            database_backup=database_backup_path,
            source_backup=source_backup_path,
            receipt_path=receipt_path,
            runtime_changes_allowed=allow_runtime_changes,
            installed=True,
            replaced=replacing,
            deployed=deploy,
        )
    except (ImportAppError, ManifestError):
        raise
    except OSError as exc:
        raise ImportAppError(f"App import failed: {exc}") from exc
    finally:
        if not preserve_staging:
            shutil.rmtree(staging_root, ignore_errors=True)
        release_mutation_lock(import_lock)


def _is_interactive(stream: TextIO) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, OSError):
        return False


def _prompt_install(app_id: str, replacing: bool, *, stdin: TextIO, stdout: TextIO) -> bool:
    action = "Replace" if replacing else "Install"
    print(f"{action} App {app_id!r} in apps/{app_id}? [y/N]: ", end="", flush=True, file=stdout)
    answer = stdin.readline()
    return bool(answer and answer.strip().lower() in {"y", "yes"})


def _format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KiB"
    return f"{size / (1024 * 1024):.1f} MiB"


def main(
    argv: Sequence[str] | None = None,
    *,
    root: Path | None = None,
    stdin: TextIO = sys.stdin,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    parser = build_cli_parser()
    args = parser.parse_args(argv)
    if args.deploy and not args.install:
        parser.error("--deploy requires --install")
    if args.deploy and not args.env_file:
        parser.error("--deploy requires --env-file")
    if args.skip_db_backup and not (args.install and args.replace and args.deploy):
        parser.error("--skip-db-backup requires --install --replace --deploy")
    repository_root = (root or Path(__file__).resolve().parents[1]).resolve()

    confirmation: Callable[[str, bool], bool] | None = None
    if args.install and not args.yes:
        if not _is_interactive(stdin):
            print("Import failed: --install is non-interactive; pass --yes to confirm", file=stderr)
            return 1
        confirmation = lambda app_id, replacing: _prompt_install(
            app_id,
            replacing,
            stdin=stdin,
            stdout=stdout,
        )
    try:
        if args.skip_db_backup:
            print(
                "WARNING: database backup explicitly skipped; a failed or incompatible migration may be unrecoverable.",
                file=stderr,
            )
        if args.allow_runtime_changes:
            print(
                "WARNING: non-standard runtime files or Compose settings explicitly allowed; "
                "manual security review is required.",
                file=stderr,
            )
        if args.allow_unverified_source:
            print(
                "WARNING: package Git provenance checks explicitly bypassed; manual source review is required.",
                file=stderr,
            )
        result = import_app(
            repository_root,
            Path(args.package),
            install=args.install,
            replace=args.replace,
            deploy=args.deploy,
            env_file=args.env_file,
            expected_sha256=args.expected_sha256,
            expected_base=args.expected_base,
            skip_db_backup=args.skip_db_backup,
            allow_runtime_changes=args.allow_runtime_changes,
            allow_unverified_source=args.allow_unverified_source,
            confirm=confirmation,
        )
    except ImportAppCancelled as exc:
        print(str(exc), file=stderr)
        return 1
    except (ImportAppError, ManifestError) as exc:
        print(f"Import failed: {exc}", file=stderr)
        return 1

    source = result.git_head or "unknown"
    dirty_note = " (dirty working tree)" if result.git_dirty is True else ""
    print(
        f"Validated App package: {result.app_id} "
        f"({result.file_count} files, {_format_size(result.total_size)}, source {source}{dirty_note})",
        file=stdout,
    )
    print(f"Archive SHA-256: {result.archive_sha256}", file=stdout)
    print(f"Git baseline: {result.base_git_commit}", file=stdout)
    print(f"Shared platform fingerprint: {result.platform_dependency_sha256}", file=stdout)
    if result.outside_changes_allowed:
        print("WARNING: package metadata records changes outside the App directory.", file=stdout)
    if result.unverified_source_allowed:
        print("WARNING: package source provenance was accepted with an operator override.", file=stdout)
    if not result.archive_hash_verified:
        print(
            "WARNING: archive hash not independently verified; use --expected-sha256 with a digest received separately.",
            file=stdout,
        )
    for network_name, subnet, gateway in result.network_assignments:
        print(f"  network {network_name}: {subnet} (gateway {gateway})", file=stdout)
    if not result.installed:
        print("Validation only: no files were installed.", file=stdout)
    elif result.deployed:
        print(f"Installed and deployed App: {result.app_id}", file=stdout)
    elif result.replaced:
        print(f"Replaced App source: {result.app_id} (not deployed)", file=stdout)
    else:
        print(f"Installed App source: {result.app_id} (not deployed)", file=stdout)
    if result.database_backup is not None:
        print(f"Database backup: {result.database_backup}", file=stdout)
    if result.source_backup is not None:
        print(f"Previous App source backup: {result.source_backup}", file=stdout)
    if result.receipt_path is not None:
        print(f"Import receipt: {result.receipt_path}", file=stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
