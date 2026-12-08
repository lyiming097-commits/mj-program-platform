#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "${ROOT_DIR}"
python3 scripts/appctl.py prepare

exec docker compose \
  -f "${ROOT_DIR}/compose.yaml" \
  -f "${ROOT_DIR}/.runtime/compose.apps.yaml" \
  "$@"
