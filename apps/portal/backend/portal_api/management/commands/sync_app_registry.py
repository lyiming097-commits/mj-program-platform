from django.core.management.base import BaseCommand, CommandError

from portal_api.manifest_registry import AppRegistryError, sync_manifest_modules


class Command(BaseCommand):
    help = "Synchronize manifest-managed portal modules from the generated app registry"

    def handle(self, *args, **options):
        try:
            revision = sync_manifest_modules(force=True)
        except AppRegistryError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"Portal app registry synchronized: {revision}"))
