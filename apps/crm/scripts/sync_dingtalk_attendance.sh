#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLATFORM_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
LOG_DIR="${PLATFORM_ROOT}/logs"
LOG_FILE="${LOG_DIR}/crm_dingtalk_attendance_sync.log"
LOCK_FILE="/tmp/mj_crm_dingtalk_attendance_sync.lock"
SYNC_TZ="${SYNC_TZ:-Asia/Shanghai}"
END_DATE="${END_DATE:-}"
START_DATE="${START_DATE:-}"

mkdir -p "${LOG_DIR}"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] attendance sync skipped: already running" >>"${LOG_FILE}"
  exit 0
fi

if [ -z "${END_DATE}" ]; then
  END_DATE="$(TZ="${SYNC_TZ}" date -d 'yesterday' +%F)"
fi
if [ -z "${START_DATE}" ]; then
  START_DATE="$(TZ="${SYNC_TZ}" date -d "${END_DATE} -92 days" +%F)"
fi

{
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] attendance sync start range=${START_DATE}..${END_DATE} tz=${SYNC_TZ}"
  cd "${PLATFORM_ROOT}"
  docker compose \
    --env-file server.env.docker \
    -f compose.yaml \
    -f .runtime/compose.apps.yaml \
    exec -T crm-backend \
    python manage.py sync_dingtalk_attendance \
      --start-date "${START_DATE}" \
      --end-date "${END_DATE}"
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] attendance sync done"
} >>"${LOG_FILE}" 2>&1
