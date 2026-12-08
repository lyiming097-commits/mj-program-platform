import json
from django.core.management.base import BaseCommand, CommandError
from crm_api.crm.customer_merge import merge_reviewed_customers


class Command(BaseCommand):
    help = "Preview or apply an explicitly reviewed customer-ID merge plan, preserving old-ID aliases."

    def add_arguments(self, parser):
        parser.add_argument("plan", help="JSON groups: target, sources, reason, expected updated_at per ID")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--backup-dir", default="/app/files/admin-repairs")

    def handle(self, *args, **options):
        try:
            with open(options["plan"], encoding="utf-8") as handle:
                plan = json.load(handle)
            report = merge_reviewed_customers(plan, apply=options["apply"], backup_dir=options["backup_dir"])
        except (ValueError, KeyError) as exc:
            raise CommandError(str(exc)) from exc
        if isinstance(report.get("groups"), list):
            report["groups"] = [{k: v for k, v in g.items() if k != "audit"} for g in report["groups"]]
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
