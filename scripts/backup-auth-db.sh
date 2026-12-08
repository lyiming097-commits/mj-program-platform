#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE_ARG="${1:-.env.docker}"
OUTPUT_DIR_ARG="${2:-backups}"

if [[ "${ENV_FILE_ARG}" = /* ]]; then
  ENV_FILE="${ENV_FILE_ARG}"
else
  ENV_FILE="${ROOT_DIR}/${ENV_FILE_ARG}"
fi

if [[ "${OUTPUT_DIR_ARG}" = /* ]]; then
  BACKUP_DIR="${OUTPUT_DIR_ARG}"
else
  BACKUP_DIR="${ROOT_DIR}/${OUTPUT_DIR_ARG}"
fi

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "Env file not found: ${ENV_FILE}" >&2
  exit 1
fi

mkdir -p "${BACKUP_DIR}"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_FILE="${BACKUP_DIR}/auth-db-${TIMESTAMP}.dump"
CONTAINER_TMP="/tmp/auth-db-${TIMESTAMP}.dump"

cd "${ROOT_DIR}"
python3 scripts/appctl.py prepare
docker compose -f "${ROOT_DIR}/compose.yaml" -f "${ROOT_DIR}/.runtime/compose.apps.yaml" --env-file "${ENV_FILE}" exec -T auth-postgres sh -c "pg_dump -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" --format=custom --no-owner --no-acl --file=${CONTAINER_TMP}"
docker cp "mj_auth_postgres:${CONTAINER_TMP}" "${BACKUP_FILE}"
docker compose -f "${ROOT_DIR}/compose.yaml" -f "${ROOT_DIR}/.runtime/compose.apps.yaml" --env-file "${ENV_FILE}" exec -T auth-postgres rm -f "${CONTAINER_TMP}"
echo "Auth database backup written to: ${BACKUP_FILE}"
