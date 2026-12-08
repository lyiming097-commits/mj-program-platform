#!/usr/bin/env python3
from pathlib import Path
import sys


ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from platform_runtime.app_database import restore_main


if __name__ == "__main__":
    raise SystemExit(restore_main(root=ROOT_DIR))
