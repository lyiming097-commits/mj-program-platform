from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from .post_commit import report_post_commit_warning


MUTATION_LOCK_FILE = "platform-app-mutation.lock"
MUTATION_LOCK_HELD_ENV = "MJ_PLATFORM_MUTATION_LOCK_HELD"


class MutationLockError(RuntimeError):
    pass


@dataclass(frozen=True)
class MutationLock:
    descriptor: int
    windows: bool


def _is_reparse_point(file_stat: os.stat_result) -> bool:
    attributes = int(getattr(file_stat, "st_file_attributes", 0))
    reparse_flag = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    return bool(attributes & reparse_flag)


def _secure_runtime_directory(root: Path) -> Path:
    runtime_directory = root / ".runtime"
    try:
        runtime_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        before = os.stat(runtime_directory, follow_symlinks=False)
    except OSError as exc:
        raise MutationLockError(f"Unable to prepare the platform runtime directory: {exc}") from exc
    if (
        stat.S_ISLNK(before.st_mode)
        or _is_reparse_point(before)
        or not stat.S_ISDIR(before.st_mode)
    ):
        raise MutationLockError(
            f"The platform runtime path must be a real directory: {runtime_directory}"
        )

    get_effective_uid = getattr(os, "geteuid", None)
    if get_effective_uid is None:
        return runtime_directory
    if before.st_uid != get_effective_uid():
        raise MutationLockError(
            f"The platform runtime directory must be owned by the current user: {runtime_directory}"
        )
    if stat.S_IMODE(before.st_mode) == 0o700:
        return runtime_directory
    if (
        not getattr(os, "O_DIRECTORY", 0)
        or not getattr(os, "O_NOFOLLOW", 0)
        or not hasattr(os, "fchmod")
    ):
        raise MutationLockError(
            f"Unable to enforce private permissions on the platform runtime directory: {runtime_directory}"
        )

    descriptor = -1
    try:
        descriptor = os.open(
            runtime_directory,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
        opened = os.fstat(descriptor)
        if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
            raise MutationLockError(
                f"The platform runtime directory changed while it was being secured: {runtime_directory}"
            )
        os.fchmod(descriptor, 0o700)
        secured = os.fstat(descriptor)
        if stat.S_IMODE(secured.st_mode) != 0o700:
            raise MutationLockError(
                f"Unable to enforce private permissions on the platform runtime directory: {runtime_directory}"
            )
    except OSError as exc:
        raise MutationLockError(
            f"Unable to enforce private permissions on the platform runtime directory: {exc}"
        ) from exc
    finally:
        if descriptor >= 0:
            try:
                os.close(descriptor)
            except OSError:
                pass
    return runtime_directory


def acquire_mutation_lock(root: Path) -> MutationLock:
    runtime_directory = _secure_runtime_directory(root)
    lock_path = runtime_directory / MUTATION_LOCK_FILE
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        raise MutationLockError(f"Unable to open platform App mutation lock: {exc}") from exc

    try:
        opened = os.fstat(descriptor)
        current = os.stat(lock_path, follow_symlinks=False)
        if (
            stat.S_ISLNK(current.st_mode)
            or _is_reparse_point(current)
            or not stat.S_ISREG(opened.st_mode)
            or _is_reparse_point(opened)
            or (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino)
        ):
            raise MutationLockError(f"The platform App mutation lock must be a real file: {lock_path}")
        get_effective_uid = getattr(os, "geteuid", None)
        if get_effective_uid is not None:
            if opened.st_uid != get_effective_uid() or opened.st_nlink != 1:
                raise MutationLockError(
                    f"The platform App mutation lock must be owned only by the current user: {lock_path}"
                )
            if stat.S_IMODE(opened.st_mode) != 0o600:
                os.fchmod(descriptor, 0o600)
                if stat.S_IMODE(os.fstat(descriptor).st_mode) != 0o600:
                    raise MutationLockError(
                        f"Unable to enforce private permissions on the platform App mutation lock: {lock_path}"
                    )
    except (MutationLockError, OSError) as exc:
        try:
            os.close(descriptor)
        except OSError:
            pass
        if isinstance(exc, MutationLockError):
            raise
        raise MutationLockError(f"Unable to validate platform App mutation lock: {exc}") from exc

    windows = os.name == "nt"
    try:
        if windows:
            import msvcrt

            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b"\0")
            os.lseek(descriptor, 0, os.SEEK_SET)
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, OSError) as exc:
        os.close(descriptor)
        raise MutationLockError(
            "Another App creation, import or deployment is already running; try again later"
        ) from exc
    return MutationLock(descriptor=descriptor, windows=windows)


def release_mutation_lock(lock: MutationLock | None) -> None:
    if lock is None:
        return
    errors: list[str] = []
    try:
        try:
            if lock.windows:
                import msvcrt

                os.lseek(lock.descriptor, 0, os.SEEK_SET)
                msvcrt.locking(lock.descriptor, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.descriptor, fcntl.LOCK_UN)
        except Exception as exc:
            errors.append(f"unlock failed: {exc}")
    finally:
        try:
            os.close(lock.descriptor)
        except Exception as exc:
            errors.append(f"descriptor close failed: {exc}")
    if errors:
        report_post_commit_warning(
            "Platform App mutation lock release was incomplete after the operation result was determined: "
            + "; ".join(errors)
        )
