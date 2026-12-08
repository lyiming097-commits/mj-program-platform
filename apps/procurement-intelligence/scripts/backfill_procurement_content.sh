#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLATFORM_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
LOG_DIR="${PLATFORM_ROOT}/logs"
LOG_FILE="${LOG_DIR}/procurement_intelligence_content.log"
LOCK_FILE="/tmp/mj_procurement_intelligence_content.lock"
ACCOUNT_LOCK_FILE="/tmp/mj_procurement_intelligence_lecai_account.lock"
SLEEP_MIN="${PROCUREMENT_CONTENT_SLEEP_MIN:-1}"
SLEEP_MAX="${PROCUREMENT_CONTENT_SLEEP_MAX:-5}"
BATCH_SIZE="${PROCUREMENT_CONTENT_BATCH_SIZE:-300}"
SERVICE="procurement-intelligence-backend"
BACKEND_CONTAINER="mj_procurement_intelligence_backend"

export TZ=Asia/Shanghai

mkdir -p "${LOG_DIR}"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] content backfill skipped: already running" >>"${LOG_FILE}"
  exit 0
fi
exec 8>"${ACCOUNT_LOCK_FILE}"
if ! flock -w 600 8; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] content backfill skipped: Lecai account busy" >>"${LOG_FILE}"
  exit 0
fi

{
  RUN_DATE="$(date '+%F')"
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] content backfill start; random sleep ${SLEEP_MIN}-${SLEEP_MAX}s"
  cd "${PLATFORM_ROOT}"
  compose=(docker compose --env-file server.env.docker -f compose.yaml -f .runtime/compose.apps.yaml)
  backfill=(python manage.py backfill_procurement_content)
  options=(--empty-only --sleep "${SLEEP_MIN}" --sleep-max "${SLEEP_MAX}" --timeout 30)

  # The host cron reads this checkout even while an older backend image is live.
  backend="$(docker inspect --type container --format '{{.Id}} {{.Image}}' "${BACKEND_CONTAINER}")"
  read -r backend_id backend_image <<< "${backend}"
  command_help="$(docker exec "${backend_id}" "${backfill[@]}" --help)"
  if [[ "${command_help}" == *--scheduled-date* ]]; then
    if [[ ! "${BATCH_SIZE}" =~ ^[1-9][0-9]*$ ]]; then
      echo "PROCUREMENT_CONTENT_BATCH_SIZE must be a positive integer" >&2
      exit 1
    fi
    export PROCUREMENT_CONTENT_IMAGE="${backend_image}"
    while [[ "$(date '+%F')" == "${RUN_DATE}" ]]; do
      batch_status="$(
        "${compose[@]}" -f "${SCRIPT_DIR}/compose.content-backfill.yaml" \
          run --rm --no-deps --pull never -T --interactive=false \
          --name mj_procurement_intelligence_content_backfill "${SERVICE}" \
          "${backfill[@]}" "${options[@]}" --limit "${BATCH_SIZE}" --scheduled-date "${RUN_DATE}" \
          2>&1 | tee -a "${LOG_FILE}" | awk '/^正文补全批次状态 (more|done)$/ { status = $NF } END { print status }'
      )" || {
        batch_exit=$?
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] content backfill batch failed; exit ${batch_exit}" >&2
        exit "${batch_exit}"
      }
      case "${batch_status}" in
        more) ;;
        done) break ;;
        *) echo "Content batch exited without reporting its status" >&2; exit 1 ;;
      esac
    done
  else
    docker exec "${backend_id}" "${backfill[@]}" "${options[@]}" --limit 0 --stop-on-date-change
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] content backfill pass done"
} >>"${LOG_FILE}" 2>&1
