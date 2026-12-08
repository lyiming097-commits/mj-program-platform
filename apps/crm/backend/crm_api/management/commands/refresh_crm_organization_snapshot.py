import json
from time import monotonic

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from crm_api.auth.org_client import AuthOrgClientError
from crm_api.org.sync import refresh_auth_organization_snapshot


class Command(BaseCommand):
    help = "Check Auth organization revision and refresh the CRM snapshot when needed."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Refresh the full snapshot without waiting for a revision change.",
        )

    def handle(self, *args, **options):
        force = options["force"]
        started_at = monotonic()
        try:
            result = refresh_auth_organization_snapshot(force=force, check_revision=not force)
        except AuthOrgClientError as exc:
            raise CommandError(f"CRM organization snapshot refresh failed: {exc}") from exc

        summary = {
            "completedAt": timezone.now().isoformat(),
            "elapsedMs": round((monotonic() - started_at) * 1000),
            "refreshed": result["refreshed"],
            "orgRevision": result["orgRevision"],
        }
        if result["refreshed"]:
            summary.update(
                departmentCount=result["departmentCount"],
                employeeCount=result["employeeCount"],
            )
        self.stdout.write(json.dumps(summary))
