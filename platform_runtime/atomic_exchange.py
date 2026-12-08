from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path


RENAME_EXCHANGE = 2
HELPER_TIMEOUT_SECONDS = 10


class AtomicExchangeError(RuntimeError):
    pass


class _InProcessExchangeUnavailable(RuntimeError):
    pass


def _validate_entry_name(name: str) -> bytes:
    if not name or name in {".", ".."} or "/" in name or "\\" in name or "\0" in name:
        raise AtomicExchangeError(f"Invalid directory entry name for atomic exchange: {name!r}")
    return os.fsencode(name)


def _renameat2_with_ctypes(
    left_parent_fd: int,
    left_name: bytes,
    right_parent_fd: int,
    right_name: bytes,
) -> None:
    try:
        import ctypes
    except (ImportError, OSError) as exc:
        raise _InProcessExchangeUnavailable(str(exc)) from exc
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = libc.renameat2
    except (AttributeError, OSError) as exc:
        raise _InProcessExchangeUnavailable(str(exc)) from exc
    renameat2.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    ]
    renameat2.restype = ctypes.c_int
    ctypes.set_errno(0)
    result = renameat2(
        left_parent_fd,
        left_name,
        right_parent_fd,
        right_name,
        RENAME_EXCHANGE,
    )
    if result != 0:
        error_number = ctypes.get_errno()
        raise OSError(error_number, os.strerror(error_number))


def _trusted_helper_python() -> Path:
    for candidate in (Path("/usr/bin/python3"), Path("/usr/bin/python")):
        try:
            resolved = candidate.resolve(strict=True)
            file_stat = resolved.stat()
        except OSError:
            continue
        if not stat.S_ISREG(file_stat.st_mode):
            continue
        if stat.S_IMODE(file_stat.st_mode) & 0o022:
            continue
        try:
            unsafe_parent = any(
                stat.S_IMODE(parent.stat().st_mode) & 0o022
                for parent in (resolved.parent, *resolved.parent.parents)
            )
        except OSError:
            continue
        if unsafe_parent:
            continue
        if resolved == Path(sys.executable).resolve():
            continue
        return resolved
    raise AtomicExchangeError(
        "Atomic directory exchange needs Python ctypes, but this interpreter does not provide it and "
        "no trusted /usr/bin/python3 helper is available"
    )


def _renameat2_with_helper(
    left_parent_fd: int,
    left_name: str,
    right_parent_fd: int,
    right_name: str,
) -> None:
    helper_python = _trusted_helper_python()
    command = [
        str(helper_python),
        "-I",
        str(Path(__file__).resolve()),
        "--exchange-directory-fds",
        str(left_parent_fd),
        left_name,
        str(right_parent_fd),
        right_name,
    ]
    try:
        completed = subprocess.run(
            command,
            shell=False,
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=HELPER_TIMEOUT_SECONDS,
            pass_fds=(left_parent_fd, right_parent_fd),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise AtomicExchangeError(f"Unable to run the atomic directory exchange helper: {exc}") from exc
    if completed.returncode != 0:
        detail = str(completed.stderr or "").strip().splitlines()
        suffix = detail[-1] if detail else f"exit {completed.returncode}"
        raise AtomicExchangeError(f"Atomic directory exchange helper failed: {suffix}")


def exchange_directory_entries(
    left_parent_fd: int,
    left_name: str,
    right_parent_fd: int,
    right_name: str,
) -> None:
    left_name_bytes = _validate_entry_name(left_name)
    right_name_bytes = _validate_entry_name(right_name)
    try:
        _renameat2_with_ctypes(
            left_parent_fd,
            left_name_bytes,
            right_parent_fd,
            right_name_bytes,
        )
    except _InProcessExchangeUnavailable:
        _renameat2_with_helper(
            left_parent_fd,
            left_name,
            right_parent_fd,
            right_name,
        )
    except OSError as exc:
        raise AtomicExchangeError(f"Atomic directory exchange failed: {exc}") from exc


def _helper_main(argv: list[str]) -> int:
    if len(argv) != 5 or argv[0] != "--exchange-directory-fds":
        print("atomic-exchange: invalid helper invocation", file=sys.stderr)
        return 2
    try:
        left_parent_fd = int(argv[1])
        right_parent_fd = int(argv[3])
        left_name = _validate_entry_name(argv[2])
        right_name = _validate_entry_name(argv[4])
        _renameat2_with_ctypes(
            left_parent_fd,
            left_name,
            right_parent_fd,
            right_name,
        )
    except (AtomicExchangeError, _InProcessExchangeUnavailable, OSError, ValueError) as exc:
        print(f"atomic-exchange: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_helper_main(sys.argv[1:]))
