#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
platform_root="$(cd "${script_dir}/../../.." && pwd)"
mkdir -p "${platform_root}/logs"
exec 9>/tmp/mj_crm_attendance_snapshot.lock
flock -n 9 || exit 0
{
  printf '[%s] Attendance monthly snapshot\n' "$(date -u +%FT%TZ)"
  docker exec mj_crm_backend python manage.py snapshot_crm_attendance
} >>"${platform_root}/logs/crm_attendance_snapshot.log" 2>&1
