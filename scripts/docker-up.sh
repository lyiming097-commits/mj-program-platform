#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE_ARG="${1:-.env.docker}"
if [[ "${ENV_FILE_ARG}" = /* ]]; then
  ENV_FILE="${ENV_FILE_ARG}"
else
  ENV_FILE="${ROOT_DIR}/${ENV_FILE_ARG}"
fi

if [ ! -f "${ENV_FILE}" ]; then
  NAMED_EXAMPLE_FILE="${ENV_FILE}.example"
  if [ -f "${NAMED_EXAMPLE_FILE}" ]; then
    cp "${NAMED_EXAMPLE_FILE}" "${ENV_FILE}"
    echo "Created ${ENV_FILE} from ${NAMED_EXAMPLE_FILE}. Review non-secret deployment settings before production use."
  else
    cp "${ROOT_DIR}/.env.docker.example" "${ENV_FILE}"
    echo "Created ${ENV_FILE} from .env.docker.example. Review non-secret deployment settings before production use."
  fi
fi

cd "${ROOT_DIR}"
python3 scripts/appctl.py secrets ensure
python3 scripts/appctl.py prepare
docker compose \
  -f "${ROOT_DIR}/compose.yaml" \
  -f "${ROOT_DIR}/.runtime/compose.apps.yaml" \
  --env-file "${ENV_FILE}" \
  up -d --build

PORT="$(grep -E '^GATEWAY_HTTP_PORT=' "${ENV_FILE}" | tail -n 1 | cut -d= -f2-)"
PORT="${PORT:-8080}"
echo "mj_program is starting at: http://localhost:${PORT}"
echo "Use 'scripts/compose.sh --env-file ${ENV_FILE} ps' to check service health."
