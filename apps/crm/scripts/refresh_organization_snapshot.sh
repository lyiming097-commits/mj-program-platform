#!/usr/bin/env bash
set -euo pipefail

exec 9>>/run/lock/mj_crm_organization_snapshot.lock
flock -n -E 75 9 || {
  status=$?
  if [[ "$status" == 75 ]]; then
    printf '[%s] CRM organization snapshot skipped because another run holds the lock\n' "$(date -u +%FT%TZ)"
    exit 0
  fi
  exit "$status"
}

docker exec -e 'PGOPTIONS=-c lock_timeout=5000 -c statement_timeout=60000' \
  mj_crm_backend python manage.py refresh_crm_organization_snapshot "$@" || {
  status=$?
  printf '[%s] CRM organization snapshot failed (exit %s)\n' "$(date -u +%FT%TZ)" "$status" >&2
  exit "$status"
}
