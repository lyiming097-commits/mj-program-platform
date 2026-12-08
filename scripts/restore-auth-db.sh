#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE_ARG="${1:-.env.docker}"
BACKUP_FILE_ARG="${2:-}"

if [[ "${CONFIRM_RESTORE:-}" != "1" ]]; then
  echo "Restore is destructive. Re-run with CONFIRM_RESTORE=1 after verifying the backup file." >&2
  exit 1
fi

if [[ -z "${BACKUP_FILE_ARG}" ]]; then
  echo "Usage: CONFIRM_RESTORE=1 scripts/restore-auth-db.sh <env-file> <backup-file>" >&2
  exit 1
fi

if [[ "${ENV_FILE_ARG}" = /* ]]; then
  ENV_FILE="${ENV_FILE_ARG}"
else
  ENV_FILE="${ROOT_DIR}/${ENV_FILE_ARG}"
fi

if [[ "${BACKUP_FILE_ARG}" = /* ]]; then
  BACKUP_FILE="${BACKUP_FILE_ARG}"
else
  BACKUP_FILE="${ROOT_DIR}/${BACKUP_FILE_ARG}"
fi

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "Env file not found: ${ENV_FILE}" >&2
  exit 1
fi
if [[ ! -f "${BACKUP_FILE}" ]]; then
  echo "Backup file not found: ${BACKUP_FILE}" >&2
  exit 1
fi

CONTAINER_TMP="/tmp/auth-db-restore.dump"

cd "${ROOT_DIR}"
python3 scripts/appctl.py prepare
docker cp "${BACKUP_FILE}" "mj_auth_postgres:${CONTAINER_TMP}"
docker compose -f "${ROOT_DIR}/compose.yaml" -f "${ROOT_DIR}/.runtime/compose.apps.yaml" --env-file "${ENV_FILE}" exec -T auth-postgres sh -c "pg_restore -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" --clean --if-exists --no-owner --no-acl ${CONTAINER_TMP}"
docker compose -f "${ROOT_DIR}/compose.yaml" -f "${ROOT_DIR}/.runtime/compose.apps.yaml" --env-file "${ENV_FILE}" exec -T auth-postgres rm -f "${CONTAINER_TMP}"
echo "Auth database restored from: ${BACKUP_FILE}"
