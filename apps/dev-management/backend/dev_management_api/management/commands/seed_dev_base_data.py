from django.core.management.base import BaseCommand
from django.db import transaction

from ..base_data import BASE_SEED_ACTOR_ID, seed_missing_base_templates


class Command(BaseCommand):
    help = "Create the production-safe base project templates without demo business data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report templates that would be created without writing data.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        dry_run = bool(options["dry_run"])
        _templates, result = seed_missing_base_templates(
            actor_user_id=BASE_SEED_ACTOR_ID,
            dry_run=dry_run,
        )
        mode = "DRY RUN" if dry_run else "DONE"
        self.stdout.write(self.style.SUCCESS(
            f"{mode}: templates {result['created']} created, {result['skipped']} skipped; "
            f"stages {result['stages']}, tasks {result['tasks']}, outputs {result['outputs']}."
        ))
