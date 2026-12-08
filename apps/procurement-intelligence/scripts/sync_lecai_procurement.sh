#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLATFORM_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
LOG_DIR="${PLATFORM_ROOT}/logs"
LOG_FILE="${LOG_DIR}/procurement_intelligence_sync.log"
LOCK_FILE="/tmp/mj_procurement_intelligence_sync.lock"
ACCOUNT_LOCK_FILE="/tmp/mj_procurement_intelligence_lecai_account.lock"
MAX_PAGES="${LECAI_MAX_PAGES:-0}"
BUSINESS_DATE="${PROCUREMENT_RELEASED_DATE:-$(TZ=Asia/Shanghai date -d 'yesterday' '+%F')}"

export TZ=Asia/Shanghai

mkdir -p "${LOG_DIR}"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] sync skipped: already running" >>"${LOG_FILE}"
  exit 0
fi
exec 8>"${ACCOUNT_LOCK_FILE}"
if ! flock -w 600 8; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] sync failed: Lecai account busy" >>"${LOG_FILE}"
  exit 1
fi

{
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] sync start; released date ${BUSINESS_DATE}"
  cd "${PLATFORM_ROOT}"
  docker compose \
    --env-file server.env.docker \
    -f compose.yaml \
    -f .runtime/compose.apps.yaml \
    exec -T procurement-intelligence-backend \
    python manage.py sync_lecai_procurement \
      --page-size 100 \
      --max-pages "${MAX_PAGES}" \
      --released-date "${BUSINESS_DATE}" \
      --sleep 0.5 \
      --timeout 30 \
      --skip-content-details
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] list sync done"
} >>"${LOG_FILE}" 2>&1
