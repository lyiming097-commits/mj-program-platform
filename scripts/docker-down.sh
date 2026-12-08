#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE_ARG="${1:-.env.docker}"
if [ "$#" -gt 0 ]; then
  shift
fi
if [[ "${ENV_FILE_ARG}" = /* ]]; then
  ENV_FILE="${ENV_FILE_ARG}"
else
  ENV_FILE="${ROOT_DIR}/${ENV_FILE_ARG}"
fi

cd "${ROOT_DIR}"
if [ ! -f "${ROOT_DIR}/.runtime/compose.apps.yaml" ]; then
  python3 scripts/appctl.py prepare
fi
if [ -f "${ENV_FILE}" ]; then
  docker compose -f "${ROOT_DIR}/compose.yaml" -f "${ROOT_DIR}/.runtime/compose.apps.yaml" --env-file "${ENV_FILE}" down "$@"
else
  docker compose -f "${ROOT_DIR}/compose.yaml" -f "${ROOT_DIR}/.runtime/compose.apps.yaml" down "$@"
fi
