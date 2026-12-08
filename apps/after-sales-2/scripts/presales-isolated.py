#!/usr/bin/env python3
"""Run management commands against the dedicated presales sandbox only."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
PYTHON = ROOT / ".local/venvs/after-sales-2/bin/python"
DB_NAME = "after_sales_2_presales_dev_20261103"

if len(sys.argv) < 2 or sys.argv[1] not in {"migrate", "showmigrations", "check", "test", "makemigrations", "sqlmigrate"}:
    raise SystemExit("Usage: presales-isolated.py {migrate|showmigrations|check|test|makemigrations|sqlmigrate} [args...]")
ips = subprocess.check_output(
    ["docker", "inspect", "mj_after_sales_2_postgres", "--format",
     "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}"], text=True).split()
if len(ips) != 1:
    raise SystemExit("Expected one database container IP; inspect networking before running.")
env = os.environ.copy()
env.update(DB_ENGINE="postgresql", DB_NAME=DB_NAME, DB_USER="after_sales_2_user",
           DB_HOST=ips[0], DB_PORT="5432",
           DB_PASSWORD=(ROOT / "secrets/apps/after-sales-2/database-password.secret").read_text().strip(),
           REDIS_URL="", DJANGO_DEBUG="0", DJANGO_SETTINGS_MODULE="mj_backend.settings", DJANGO_DISABLE_LOCAL_APP_MIGRATIONS="0")
# No credentials are printed or passed in command-line arguments.
print("Isolated database: " + DB_NAME, flush=True)
result = subprocess.run([str(PYTHON), str(ROOT / "apps/after-sales-2/backend/manage.py"), *sys.argv[1:]], env=env)
raise SystemExit(result.returncode)
