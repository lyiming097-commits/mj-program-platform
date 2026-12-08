from __future__ import annotations

import os
from pathlib import Path


FILE_BACKED_SUFFIXES = (
    "_SECRET_FILE",
    "_PASSWORD_FILE",
    "_KEY_FILE",
    "_TOKEN_FILE",
    "_CREDENTIAL_FILE",
)
MAX_SECRET_BYTES = 64 * 1024


def load_file_backed_environment() -> None:
    for file_variable, raw_path in tuple(os.environ.items()):
        if not file_variable.endswith(FILE_BACKED_SUFFIXES):
            continue
        file_path = Path(str(raw_path or "").strip())
        if not str(file_path):
            continue
        try:
            if not file_path.is_file() or file_path.stat().st_size > MAX_SECRET_BYTES:
                raise RuntimeError(f"Invalid secret file for {file_variable}")
            value = file_path.read_text(encoding="utf-8").rstrip("\r\n")
        except OSError as exc:
            raise RuntimeError(f"Cannot read secret file for {file_variable}") from exc
        os.environ[file_variable.removesuffix("_FILE")] = value


load_file_backed_environment()
