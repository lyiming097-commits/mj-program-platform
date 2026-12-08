from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path


PACKAGE_SCHEMA_VERSION = 1
PLATFORM_API_VERSION = 2
PLATFORM_DEPENDENCY_ALGORITHM = "sha256-tree-v1"

# Standard Apps copy these repository-owned paths into their images; .dockerignore
# controls which files are visible to those COPY instructions. They are outside
# apps/<app-id>, so a package must identify the exact shared build inputs against
# which it was developed and tested.
PLATFORM_DEPENDENCY_PATHS = (
    ".gitattributes",
    ".dockerignore",
    "packages/platform-backend/platform_auth",
    "packages/platform-ui",
    "docker/backend/sitecustomize.py",
    "docker/backend/entrypoint.sh",
)

_SKIPPED_DIRECTORY_NAMES = frozenset(
    {
        ".cache",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
        "coverage",
        "dist",
        "node_modules",
        "test-results",
    }
)
_SKIPPED_FILE_NAMES = frozenset({".coverage", ".ds_store", "thumbs.db"})
_SKIPPED_FILE_SUFFIXES = (".log", ".pyc", ".pyo")
_COPY_CHUNK_SIZE = 1024 * 1024


class PlatformDependencyError(RuntimeError):
    pass


@dataclass(frozen=True)
class PlatformDependencyFingerprint:
    algorithm: str
    sha256: str
    file_count: int

    def as_metadata(self) -> dict[str, object]:
        return {
            "algorithm": self.algorithm,
            "sha256": self.sha256,
            "fileCount": self.file_count,
        }


def _is_skipped(path: Path, *, directory: bool) -> bool:
    lowered = path.name.casefold()
    if directory:
        return lowered in _SKIPPED_DIRECTORY_NAMES
    return lowered in _SKIPPED_FILE_NAMES or lowered.endswith(_SKIPPED_FILE_SUFFIXES)


def _is_reparse_point(file_stat: os.stat_result) -> bool:
    attributes = int(getattr(file_stat, "st_file_attributes", 0))
    reparse_flag = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    return bool(attributes & reparse_flag)


def _collect_dependency_files(root: Path) -> list[tuple[str, Path]]:
    files: list[tuple[str, Path]] = []

    def visit(path: Path) -> None:
        try:
            path_stat = path.lstat()
        except OSError as exc:
            raise PlatformDependencyError(f"Unable to inspect shared platform dependency {path}: {exc}") from exc
        relative = path.relative_to(root).as_posix()
        if stat.S_ISLNK(path_stat.st_mode) or _is_reparse_point(path_stat):
            raise PlatformDependencyError(
                f"Shared platform dependencies must not contain symlinks or reparse points: {relative}"
            )
        if stat.S_ISREG(path_stat.st_mode):
            if not _is_skipped(path, directory=False):
                files.append((relative, path))
            return
        if not stat.S_ISDIR(path_stat.st_mode):
            raise PlatformDependencyError(
                f"Shared platform dependencies may contain only regular files and directories: {relative}"
            )
        if _is_skipped(path, directory=True):
            return
        try:
            entries = sorted(path.iterdir(), key=lambda item: item.name)
        except OSError as exc:
            raise PlatformDependencyError(f"Unable to list shared platform dependency {relative}: {exc}") from exc
        for entry in entries:
            visit(entry)

    for raw_path in PLATFORM_DEPENDENCY_PATHS:
        dependency_path = root / raw_path
        if not dependency_path.exists() and not dependency_path.is_symlink():
            raise PlatformDependencyError(f"Required shared platform dependency is missing: {raw_path}")
        visit(dependency_path)

    if not files:
        raise PlatformDependencyError("Shared platform dependency set contains no files")
    return sorted(files, key=lambda item: item[0])


def calculate_platform_dependency_fingerprint(root: Path) -> PlatformDependencyFingerprint:
    root = root.resolve()
    digest = hashlib.sha256()
    files = _collect_dependency_files(root)
    for relative_path, path in files:
        try:
            encoded_path = relative_path.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise PlatformDependencyError(
                f"Shared platform dependency path is not portable UTF-8: {relative_path!r}"
            ) from exc
        file_digest = hashlib.sha256()
        size = 0
        descriptor = -1
        try:
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            descriptor = os.open(path, flags)
            with os.fdopen(descriptor, "rb") as source:
                descriptor = -1
                before = os.fstat(source.fileno())
                if not stat.S_ISREG(before.st_mode):
                    raise PlatformDependencyError(
                        f"Shared platform dependency is no longer a regular file: {relative_path}"
                    )
                while True:
                    chunk = source.read(_COPY_CHUNK_SIZE)
                    if not chunk:
                        break
                    file_digest.update(chunk)
                    size += len(chunk)
                after = os.fstat(source.fileno())
        except OSError as exc:
            raise PlatformDependencyError(f"Unable to read shared platform dependency {relative_path}: {exc}") from exc
        finally:
            if descriptor >= 0:
                os.close(descriptor)
        if (
            before.st_dev != after.st_dev
            or before.st_ino != after.st_ino
            or before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns
            or size != before.st_size
        ):
            raise PlatformDependencyError(
                f"Shared platform dependency changed while it was being fingerprinted: {relative_path}"
            )

        # Length-prefix every variable field so two different trees cannot produce
        # the same record stream through path/content boundary ambiguity.
        digest.update(b"file\0")
        digest.update(len(encoded_path).to_bytes(8, "big"))
        digest.update(encoded_path)
        digest.update(size.to_bytes(8, "big"))
        digest.update(file_digest.digest())

    return PlatformDependencyFingerprint(
        algorithm=PLATFORM_DEPENDENCY_ALGORITHM,
        sha256=digest.hexdigest(),
        file_count=len(files),
    )
