import json

from django.core.management.base import BaseCommand

from crm_api.crm.views import warm_crm_default_caches


class Command(BaseCommand):
    help = "Warm CRM default customer, visit, and opportunity caches."

    def add_arguments(self, parser):
        parser.add_argument(
            "--all",
            action="store_true",
            help="Warm all CRM-accessible active employees.",
        )
        parser.add_argument(
            "--user-id",
            action="append",
            default=[],
            help="Warm a specific DingTalk user ID. Can be passed multiple times.",
        )

    def handle(self, *args, **options):
        user_ids = [
            str(user_id or "").strip()
            for user_id in options["user_id"]
            if str(user_id or "").strip()
        ]
        result = warm_crm_default_caches(user_ids, all_users=bool(options["all"]) and not user_ids)
        result["allUsers"] = bool(options["all"]) and not user_ids
        self.stdout.write(self.style.SUCCESS(json.dumps(result, ensure_ascii=False)))
        self.stdout.flush()
