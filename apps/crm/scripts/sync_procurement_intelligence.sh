#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLATFORM_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
LOG_DIR="${PLATFORM_ROOT}/logs"
LOG_FILE="${LOG_DIR}/crm_procurement_intelligence_sync.log"
LOCK_FILE="/tmp/mj_crm_procurement_intelligence_sync.lock"
LOOKBACK_DAYS="${CRM_PROCUREMENT_LOOKBACK_DAYS:-3}"
BETWEEN_DATE_SLEEP="${CRM_PROCUREMENT_BETWEEN_DATE_SLEEP:-2}"

export TZ=Asia/Shanghai

mkdir -p "${LOG_DIR}"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] CRM procurement sync skipped: already running" >>"${LOG_FILE}"
  exit 0
fi

{
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] CRM procurement sync start; lookback=${LOOKBACK_DAYS}"
  cd "${PLATFORM_ROOT}"
  docker compose \
    --env-file server.env.docker \
    -f compose.yaml \
    -f .runtime/compose.apps.yaml \
    exec -T crm-backend \
    python manage.py sync_procurement_intelligence \
      --lookback-days "${LOOKBACK_DAYS}" \
      --between-date-sleep "${BETWEEN_DATE_SLEEP}"
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] CRM procurement sync done"
} >>"${LOG_FILE}" 2>&1
