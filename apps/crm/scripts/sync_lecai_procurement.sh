#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLATFORM_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
LOG_DIR="${PLATFORM_ROOT}/logs"
LOG_FILE="${LOG_DIR}/crm_lecai_procurement_sync.log"
LOCK_FILE="/tmp/mj_crm_lecai_procurement_sync.lock"
MAX_PAGES="${LECAI_MAX_PAGES:-1}"
SLEEP_SECONDS="${LECAI_SLEEP_SECONDS:-0.5}"
TIMEOUT_SECONDS="${LECAI_TIMEOUT_SECONDS:-30}"

mkdir -p "${LOG_DIR}"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] procurement sync skipped: already running" >>"${LOG_FILE}"
  exit 0
fi

{
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] procurement sync start"
  cd "${PLATFORM_ROOT}"
  docker compose \
    --env-file server.env.docker \
    -f compose.yaml \
    -f .runtime/compose.apps.yaml \
    exec -T crm-backend \
    python manage.py import_lecai_procurement \
      --crawl \
      --max-pages "${MAX_PAGES}" \
      --sleep "${SLEEP_SECONDS}" \
      --timeout "${TIMEOUT_SECONDS}"
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] procurement sync done"
} >>"${LOG_FILE}" 2>&1

exit 0
