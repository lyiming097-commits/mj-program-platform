#!/usr/bin/env bash
# User crontab fallback when system-wide systemd installation is unavailable.
set -Eeuo pipefail
CRM_COMPLETION_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)"
CRM_COMPLETION_SINCE_FILE="$CRM_COMPLETION_ROOT/.runtime/crm-customer-completion-since"
if [[ ! -s "$CRM_COMPLETION_SINCE_FILE" ]]; then
  echo 'Customer completion reminders are not enabled.'
  exit 0
fi
IFS= read -r CRM_COMPLETION_SINCE < "$CRM_COMPLETION_SINCE_FILE"
exec /usr/bin/docker exec mj_crm_backend python manage.py remind_customer_completion --since "$CRM_COMPLETION_SINCE" --send
