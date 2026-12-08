import time

from django.core.management.base import BaseCommand, CommandError

from production_order_new_api.services.tasks import sync_automatic_urges


class Command(BaseCommand):
    help = "Generate production-order due reminders and overdue escalations."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--interval", type=int, default=300)

    def handle(self, *args, **options):
        interval = options["interval"]
        if interval < 30:
            raise CommandError("interval must be at least 30 seconds")
        while True:
            result = sync_automatic_urges()
            self.stdout.write(
                "reminder maintenance complete: "
                f"created={result['created']} escalated={result['escalated']} closed={result['closed']}"
            )
            if options["once"]:
                return
            time.sleep(interval)
