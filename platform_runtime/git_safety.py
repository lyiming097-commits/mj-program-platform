from __future__ import annotations

import os
from pathlib import Path
from typing import Sequence


_GIT_CONFIG_OVERRIDES = (
    "core.excludesFile=",
    "core.fsmonitor=false",
    "core.ignoreStat=false",
    "core.untrackedCache=false",
    "diff.ignoreSubmodules=none",
)


def sanitized_git_environment() -> dict[str, str]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    }
    environment["GIT_CONFIG_NOSYSTEM"] = "1"
    environment["GIT_CONFIG_GLOBAL"] = os.devnull
    return environment


def hardened_git_command(
    command: Sequence[str],
    *,
    safe_directory: Path | None = None,
) -> list[str]:
    values = list(command)
    if not values or values[0] != "git":
        raise ValueError("Git command must start with 'git'")
    prefix = ["git"]
    if safe_directory is not None:
        resolved = Path(safe_directory).resolve(strict=True)
        if not resolved.is_dir():
            raise ValueError(f"Git safe directory must be an existing directory: {resolved}")
        prefix.extend(["-c", f"safe.directory={resolved.as_posix()}"])
    for override in _GIT_CONFIG_OVERRIDES:
        prefix.extend(["-c", override])
    return [*prefix, *values[1:]]
