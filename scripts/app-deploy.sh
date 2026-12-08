#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_ID="${1:-}"
ENV_FILE_ARG="${2:-server.env.docker}"

if [ -z "${APP_ID}" ]; then
  echo "Usage: scripts/app-deploy.sh <app-id> [env-file]" >&2
  exit 1
fi

if [[ "${ENV_FILE_ARG}" = /* ]]; then
  ENV_FILE="${ENV_FILE_ARG}"
else
  ENV_FILE="${ROOT_DIR}/${ENV_FILE_ARG}"
fi

if [ ! -f "${ENV_FILE}" ]; then
  echo "Env file not found: ${ENV_FILE}" >&2
  exit 1
fi

cd "${ROOT_DIR}"
if ! APP_SERVICES_OUTPUT="$(python3 scripts/appctl.py services --app "${APP_ID}")"; then
  exit 1
fi
mapfile -t APP_SERVICES <<<"${APP_SERVICES_OUTPUT}"
if [ "${#APP_SERVICES[@]}" -eq 0 ] || [ -z "${APP_SERVICES[0]}" ]; then
  echo "No services found for app: ${APP_ID}" >&2
  exit 1
fi

mkdir -p "${ROOT_DIR}/.runtime"
LOCK_FILE="${ROOT_DIR}/.runtime/platform-app-mutation.lock"
DEPLOY_LOCK_FD=""
DEPLOY_LOCK_HELD=0
STAGE_DIR=""
BACKUP_DIR=""
INTEGRATION_STARTED=0
APP_MUTATION_STARTED=0
APP_START_STARTED=0
HAS_PREVIOUS_RUNTIME=0
RUNTIME_SNAPSHOT_READY=0
CLEANUP_STARTED=0
WAIT_TIMEOUT=""
COMPOSE_SUPPORTS_WAIT_TIMEOUT=0
declare -A PREVIOUS_CONTAINER_IDS=()
declare -A PREVIOUS_CONTAINER_IMAGE_IDS=()
declare -A PREVIOUS_CONTAINER_IMAGE_REFS=()
declare -A PREVIOUS_CONTAINER_RUNNING=()
declare -A PREBUILD_IMAGE_IDS=()
declare -A CONFIGURED_IMAGE_REFS=()
declare -A SERVICE_HAS_BUILD=()
STAGE_COMPOSE_ARGS=()
ROLLBACK_COMPOSE_ARGS=()

release_deploy_lock() {
  if [ "${DEPLOY_LOCK_HELD}" = "1" ]; then
    flock -u "${DEPLOY_LOCK_FD}" >/dev/null 2>&1 || true
    exec {DEPLOY_LOCK_FD}>&-
    DEPLOY_LOCK_HELD=0
  fi
}

cleanup_stage_after_success() {
  local stage_dir="${STAGE_DIR}" cleanup_error=""
  [ -n "${stage_dir}" ] || return 0
  if ! cleanup_error="$(rm -rf -- "${stage_dir}" 2>&1)"; then
    printf '%s\n' \
      "Warning: App deployed successfully, but could not remove deployment stage directory ${stage_dir}: ${cleanup_error:-unknown cleanup error}" \
      >&2 || true
    return 0
  fi
  STAGE_DIR=""
}

if [ "${MJ_PLATFORM_MUTATION_LOCK_HELD:-0}" != "1" ]; then
  exec {DEPLOY_LOCK_FD}>"${LOCK_FILE}"
  if ! flock -n "${DEPLOY_LOCK_FD}"; then
    echo "Another App import or deployment is already running; try again later." >&2
    exec {DEPLOY_LOCK_FD}>&-
    exit 1
  fi
  DEPLOY_LOCK_HELD=1
fi
trap release_deploy_lock EXIT

compose_up_and_wait() {
  local compose_args_name="$1"
  shift
  local -n compose_args_ref="${compose_args_name}"
  if [ "${COMPOSE_SUPPORTS_WAIT_TIMEOUT}" = "1" ]; then
    docker compose "${compose_args_ref[@]}" up --wait --wait-timeout "${WAIT_TIMEOUT}" "$@"
  else
    timeout --foreground "${WAIT_TIMEOUT}s" docker compose "${compose_args_ref[@]}" up --wait "$@"
  fi
}

snapshot_app_state() {
  local service model_values configured_image has_build container_id inspect_values
  for service in "${APP_SERVICES[@]}"; do
    model_values="$(
      docker compose "${STAGE_COMPOSE_ARGS[@]}" config --format json \
        | python3 -c 'import json, sys; service = json.load(sys.stdin)["services"][sys.argv[1]]; print(str(service.get("image") or "") + "\t" + ("1" if service.get("build") is not None else "0"))' "${service}"
    )"
    IFS=$'\t' read -r configured_image has_build <<<"${model_values}"
    CONFIGURED_IMAGE_REFS["${service}"]="${configured_image}"
    SERVICE_HAS_BUILD["${service}"]="${has_build}"
    if [ "${has_build}" = "1" ] && [ -n "${configured_image}" ]; then
      PREBUILD_IMAGE_IDS["${service}"]="$(docker image inspect --format '{{.Id}}' "${configured_image}" 2>/dev/null || true)"
    else
      PREBUILD_IMAGE_IDS["${service}"]=""
    fi

    # Older Compose releases report "no such service" when a configured service
    # has never had a container. The config model above already proved ownership.
    container_id="$(
      docker compose "${STAGE_COMPOSE_ARGS[@]}" ps -a -q "${service}" 2>/dev/null \
        | head -n 1 \
        || true
    )"
    PREVIOUS_CONTAINER_IDS["${service}"]="${container_id}"
    if [ -z "${container_id}" ]; then
      PREVIOUS_CONTAINER_IMAGE_IDS["${service}"]=""
      PREVIOUS_CONTAINER_IMAGE_REFS["${service}"]=""
      PREVIOUS_CONTAINER_RUNNING["${service}"]="false"
      continue
    fi
    inspect_values="$(docker inspect --format '{{.Image}}|{{.Config.Image}}|{{.State.Running}}' "${container_id}")"
    IFS='|' read -r \
      PREVIOUS_CONTAINER_IMAGE_IDS["${service}"] \
      PREVIOUS_CONTAINER_IMAGE_REFS["${service}"] \
      PREVIOUS_CONTAINER_RUNNING["${service}"] <<<"${inspect_values}"
  done
}

restore_runtime_files() {
  local runtime_file
  [ "${INTEGRATION_STARTED}" = "1" ] || return 0
  if [ "${RUNTIME_SNAPSHOT_READY}" = "1" ] && [ "${HAS_PREVIOUS_RUNTIME}" = "1" ]; then
    for runtime_file in apps-registry.json compose.apps.yaml nginx.conf; do
      cp "${BACKUP_DIR}/${runtime_file}" "${ROOT_DIR}/.runtime/${runtime_file}"
    done
  else
    rm -f \
      "${ROOT_DIR}/.runtime/apps-registry.json" \
      "${ROOT_DIR}/.runtime/compose.apps.yaml" \
      "${ROOT_DIR}/.runtime/nginx.conf"
  fi
}

rollback_app_state() {
  [ "${APP_MUTATION_STARTED}" = "1" ] || return 0

  local service image_id image_ref configured_image prebuild_image_id
  local -a restore_services=()
  local -a stop_after_restore=()
  echo "Restoring previous App image tags and any changed containers..." >&2

  for service in "${APP_SERVICES[@]}"; do
    image_id="${PREVIOUS_CONTAINER_IMAGE_IDS[${service}]:-}"
    image_ref="${PREVIOUS_CONTAINER_IMAGE_REFS[${service}]:-}"
    configured_image="${CONFIGURED_IMAGE_REFS[${service}]:-}"
    prebuild_image_id="${PREBUILD_IMAGE_IDS[${service}]:-}"
    if [ -n "${image_id}" ] && [ -n "${image_ref}" ]; then
      docker image tag "${image_id}" "${image_ref}" || \
        echo "Warning: could not restore image tag ${image_ref}" >&2
    fi
    if [ "${SERVICE_HAS_BUILD[${service}]:-0}" = "1" ] \
      && [ -n "${prebuild_image_id}" ] \
      && [ -n "${configured_image}" ]; then
      docker image tag "${prebuild_image_id}" "${configured_image}" || \
        echo "Warning: could not restore pre-build image tag ${configured_image}" >&2
    fi

    # Builds and candidate checks only change tags. Keep serving the existing
    # containers unless we actually attempted to start the candidate.
    [ "${APP_START_STARTED}" = "1" ] || continue
    if [ -n "${PREVIOUS_CONTAINER_IDS[${service}]:-}" ]; then
      restore_services+=("${service}")
      if [ "${PREVIOUS_CONTAINER_RUNNING[${service}]:-false}" != "true" ]; then
        stop_after_restore+=("${service}")
      fi
    else
      docker compose "${STAGE_COMPOSE_ARGS[@]}" rm -s -f "${service}" >/dev/null 2>&1 || true
    fi
  done

  if [ "${#restore_services[@]}" -gt 0 ]; then
    if ! compose_up_and_wait ROLLBACK_COMPOSE_ARGS \
      -d --no-build --force-recreate "${restore_services[@]}"; then
      echo "Warning: previous App containers did not become healthy during rollback." >&2
    fi
  fi
  for service in "${stop_after_restore[@]}"; do
    docker compose "${ROLLBACK_COMPOSE_ARGS[@]}" stop "${service}" >/dev/null 2>&1 || true
  done

  for service in "${APP_SERVICES[@]}"; do
    configured_image="${CONFIGURED_IMAGE_REFS[${service}]:-}"
    if [ "${SERVICE_HAS_BUILD[${service}]:-0}" = "1" ] \
      && [ -z "${PREBUILD_IMAGE_IDS[${service}]:-}" ] \
      && [ -n "${configured_image}" ]; then
      docker image rm "${configured_image}" >/dev/null 2>&1 || true
    fi
  done
}

cleanup_and_rollback() {
  local status="$1"
  if [ "${CLEANUP_STARTED}" = "1" ]; then
    exit "${status}"
  fi
  CLEANUP_STARTED=1
  trap - ERR
  trap '' INT TERM
  set +e
  restore_runtime_files
  rollback_app_state
  if [ "${INTEGRATION_STARTED}" = "1" ] && [ "${HAS_PREVIOUS_RUNTIME}" = "1" ]; then
    docker compose \
      -f "${ROOT_DIR}/compose.yaml" \
      -f "${BACKUP_DIR}/compose.apps.yaml" \
      --env-file "${ENV_FILE}" \
      up -d --no-build --force-recreate auth-backend gateway portal-backend || true
  fi
  echo "Deployment failed; previous runtime, App images and App containers were restored where available." >&2
  echo "Database volumes were preserved; review migrations before retrying the deployment." >&2
  if [ -n "${STAGE_DIR}" ]; then
    rm -rf -- "${STAGE_DIR}"
    STAGE_DIR=""
  fi
  release_deploy_lock
  exit "${status}"
}
trap 'cleanup_and_rollback $?' ERR
trap 'cleanup_and_rollback 130' INT
trap 'cleanup_and_rollback 143' TERM

python3 scripts/appctl.py secrets ensure
WAIT_TIMEOUT="${APP_DEPLOY_WAIT_TIMEOUT_SECONDS:-180}"
if ! [[ "${WAIT_TIMEOUT}" =~ ^[1-9][0-9]*$ ]]; then
  echo "APP_DEPLOY_WAIT_TIMEOUT_SECONDS must be a positive integer" >&2
  false
fi
COMPOSE_UP_HELP="$(docker compose up --help 2>&1)"
if [[ "${COMPOSE_UP_HELP}" == *"--wait-timeout"* ]]; then
  COMPOSE_SUPPORTS_WAIT_TIMEOUT=1
fi
mkdir -p "${ROOT_DIR}/backups/apps/${APP_ID}"
STAGE_DIR="$(mktemp -d "${ROOT_DIR}/backups/apps/${APP_ID}/app-deploy.XXXXXX")"
BACKUP_DIR="${STAGE_DIR}/previous"

mkdir -p "${BACKUP_DIR}"
HAS_PREVIOUS_RUNTIME=1
for runtime_file in apps-registry.json compose.apps.yaml nginx.conf; do
  if [ -f "${ROOT_DIR}/.runtime/${runtime_file}" ]; then
    cp "${ROOT_DIR}/.runtime/${runtime_file}" "${BACKUP_DIR}/${runtime_file}"
  else
    HAS_PREVIOUS_RUNTIME=0
  fi
done
RUNTIME_SNAPSHOT_READY=1

python3 scripts/appctl.py prepare --output-dir "${STAGE_DIR}"

STAGE_COMPOSE_ARGS=(
  -f "${ROOT_DIR}/compose.yaml"
  -f "${STAGE_DIR}/compose.apps.yaml"
  --env-file "${ENV_FILE}"
)
if [ "${HAS_PREVIOUS_RUNTIME}" = "1" ]; then
  ROLLBACK_COMPOSE_ARGS=(
    -f "${ROOT_DIR}/compose.yaml"
    -f "${BACKUP_DIR}/compose.apps.yaml"
    --env-file "${ENV_FILE}"
  )
else
  ROLLBACK_COMPOSE_ARGS=("${STAGE_COMPOSE_ARGS[@]}")
fi

docker compose "${STAGE_COMPOSE_ARGS[@]}" config --quiet
if [[ " ${APP_SERVICES[*]} " == *" ${APP_ID}-frontend "* ]]; then
  python3 scripts/frontend-release.py check --app "${APP_ID}" --env-file "${ENV_FILE}" --compose-file "${STAGE_DIR}/compose.apps.yaml"
fi
snapshot_app_state
APP_MUTATION_STARTED=1
docker compose "${STAGE_COMPOSE_ARGS[@]}" build "${APP_SERVICES[@]}"
if [ "${APP_ID}" = "auth" ]; then
  python3 scripts/frontend-release.py verify-image --app auth --env-file "${ENV_FILE}" --compose-file "${STAGE_DIR}/compose.apps.yaml"
fi
APP_START_STARTED=1
compose_up_and_wait STAGE_COMPOSE_ARGS -d --no-build "${APP_SERVICES[@]}"
docker compose "${STAGE_COMPOSE_ARGS[@]}" run \
  --rm --no-deps \
  -v "${STAGE_DIR}/nginx.conf:/etc/nginx/nginx.conf:ro" \
  gateway nginx -t

INTEGRATION_STARTED=1
python3 scripts/appctl.py prepare

COMPOSE_ARGS=(
  -f "${ROOT_DIR}/compose.yaml"
  -f "${ROOT_DIR}/.runtime/compose.apps.yaml"
  --env-file "${ENV_FILE}"
)
docker compose "${COMPOSE_ARGS[@]}" config --quiet
compose_up_and_wait COMPOSE_ARGS -d --no-build --force-recreate auth-backend
compose_up_and_wait COMPOSE_ARGS -d --no-build --force-recreate gateway
compose_up_and_wait COMPOSE_ARGS -d --no-build --force-recreate portal-backend

APP_MUTATION_STARTED=0
INTEGRATION_STARTED=0
trap - ERR INT TERM
cleanup_stage_after_success
release_deploy_lock

echo "App deployed: ${APP_ID}"
