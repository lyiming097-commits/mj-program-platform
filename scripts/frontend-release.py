#!/usr/bin/env python3
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from platform_runtime.frontend_release import main

if __name__ == '__main__':
    raise SystemExit(main())
