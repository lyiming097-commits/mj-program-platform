#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLATFORM_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
LOG_DIR="${PLATFORM_ROOT}/logs"
LOG_FILE="${LOG_DIR}/crm_opportunity_snapshot.log"
LOCK_FILE="/tmp/mj_crm_opportunity_snapshot.lock"
SNAPSHOT_DATE="${SNAPSHOT_DATE:-}"

mkdir -p "${LOG_DIR}"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] opportunity snapshot skipped: already running" >>"${LOG_FILE}"
  exit 0
fi

{
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] opportunity snapshot start date=${SNAPSHOT_DATE:-today}"
  cd "${PLATFORM_ROOT}"
  if [ -n "${SNAPSHOT_DATE}" ]; then
    docker compose \
      --env-file server.env.docker \
      -f compose.yaml \
      -f .runtime/compose.apps.yaml \
      exec -T crm-backend \
      python manage.py snapshot_crm_opportunities \
        --date "${SNAPSHOT_DATE}"
  else
    docker compose \
      --env-file server.env.docker \
      -f compose.yaml \
      -f .runtime/compose.apps.yaml \
      exec -T crm-backend \
      python manage.py snapshot_crm_opportunities
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] opportunity snapshot done"
} >>"${LOG_FILE}" 2>&1

exit 0
