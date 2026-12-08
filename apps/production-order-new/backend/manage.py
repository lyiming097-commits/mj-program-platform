#!/usr/bin/env python3
import os
import sys
from pathlib import Path


def main() -> None:
    for parent in Path(__file__).resolve().parents:
        shared_package = parent / "packages" / "platform-backend"
        # A packaged app may contain an empty ``packages/platform-backend``
        # placeholder.  Only use a directory that actually contains the
        # platform auth package, otherwise it shadows the real shared package
        # higher in the repository tree.
        if (shared_package / "platform_auth" / "client.py").is_file():
            sys.path.insert(0, str(shared_package))
            break
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
