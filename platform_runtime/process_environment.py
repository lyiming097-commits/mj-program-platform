from __future__ import annotations

import os
from collections.abc import Mapping


DEPLOY_ENVIRONMENT_NAMES = frozenset(
    {
        "COMSPEC",
        "COMPOSE_ANSI",
        "COMPOSE_PARALLEL_LIMIT",
        "COMPOSE_PROGRESS",
        "COMPOSE_STATUS_STDOUT",
        "HOME",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "LANG",
        "LOGNAME",
        "NO_PROXY",
        "PATH",
        "PATHEXT",
        "SSH_AUTH_SOCK",
        "SYSTEMROOT",
        "TEMP",
        "TERM",
        "TMP",
        "TMPDIR",
        "USER",
        "USERPROFILE",
        "WINDIR",
        "XDG_CONFIG_HOME",
        "XDG_RUNTIME_DIR",
    }
)
DEPLOY_ENVIRONMENT_PREFIXES = ("DOCKER_", "LC_")


def deployment_subprocess_environment(
    source: Mapping[str, str] | None = None,
) -> dict[str, str]:
    if source is None:
        source = os.environ
    selected: dict[str, str] = {}
    for key, value in source.items():
        normalized_key = key.upper()
        if normalized_key in DEPLOY_ENVIRONMENT_NAMES or normalized_key.startswith(
            DEPLOY_ENVIRONMENT_PREFIXES
        ):
            selected[key] = value
    return selected
