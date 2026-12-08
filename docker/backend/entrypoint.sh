#!/usr/bin/env sh
set -eu

load_file_backed_secrets() {
  for file_variable in $(env | sed -n 's/^\([A-Z][A-Z0-9_]*\)=.*$/\1/p'); do
    case "${file_variable}" in
      *_SECRET_FILE|*_PASSWORD_FILE|*_KEY_FILE|*_TOKEN_FILE|*_CREDENTIAL_FILE)
        ;;
      *)
        continue
        ;;
    esac

    file_path="$(printenv "${file_variable}" || true)"
    [ -n "${file_path}" ] || continue
    if [ ! -f "${file_path}" ] || [ ! -r "${file_path}" ]; then
      echo "Secret file is missing or unreadable: ${file_variable}" >&2
      exit 1
    fi
    variable_name="${file_variable%_FILE}"
    variable_value="$(cat "${file_path}")"
    export "${variable_name}=${variable_value}"
    unset "${file_variable}"
  done
}

wait_for_database() {
  python - <<'PY'
import os
import sys
import time

engine = os.getenv("DB_ENGINE", "").lower()
if engine not in {"postgres", "postgresql", "django.db.backends.postgresql"}:
    sys.exit(0)

import psycopg

host = os.getenv("DB_HOST", "postgres")
port = int(os.getenv("DB_PORT", "5432") or "5432")
user = os.getenv("DB_USER", "mj_user")
password = os.getenv("DB_PASSWORD", "")
database = os.getenv("DB_NAME", "mj_db")
deadline = time.time() + int(os.getenv("DB_WAIT_TIMEOUT", "90"))
last_error = None

while time.time() < deadline:
    try:
        conn = psycopg.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            dbname=database,
            connect_timeout=3,
        )
        conn.close()
        print(f"PostgreSQL is ready at {host}:{port}/{database}")
        sys.exit(0)
    except Exception as exc:
        last_error = exc
        print(f"Waiting for PostgreSQL at {host}:{port}/{database}: {exc}")
        time.sleep(2)

raise SystemExit(f"PostgreSQL did not become ready: {last_error}")
PY
}

load_file_backed_secrets

if [ "${WAIT_FOR_DB:-1}" = "1" ]; then
  wait_for_database
fi

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  migrate_args="--fake-initial --noinput"
  if [ "${RUN_SYNCDB:-0}" = "1" ]; then
    migrate_args="--run-syncdb ${migrate_args}"
  fi
  python manage.py migrate ${migrate_args}
fi

if [ "${RUN_SYNC_INTERNAL_SERVICES:-0}" = "1" ]; then
  python manage.py sync_internal_services --registry "${APP_REGISTRY_FILE:?APP_REGISTRY_FILE is required}"
fi

if [ "${RUN_SYNC_APP_REGISTRY:-0}" = "1" ]; then
  python manage.py sync_app_registry
fi

if [ "${PRUNE_AUTH_HISTORY:-0}" = "1" ]; then
  python manage.py prune_auth_history --days "${AUTH_HISTORY_RETENTION_DAYS:-180}"
fi

if [ "${COLLECT_STATIC:-0}" = "1" ]; then
  python manage.py collectstatic --noinput
fi

if [ -n "${RUN_AS_UID:-}" ]; then
  exec setpriv \
    --reuid="${RUN_AS_UID}" \
    --regid="${RUN_AS_GID:-${RUN_AS_UID}}" \
    --clear-groups \
    "$@"
fi

exec "$@"
