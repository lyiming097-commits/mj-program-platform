from __future__ import annotations

import sys


def report_post_commit_warning(message: str) -> None:
    try:
        print(f"WARNING: {message}", file=sys.stderr)
    except Exception:
        pass
