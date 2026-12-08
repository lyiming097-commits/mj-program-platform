import logging
import signal
from threading import Event

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from product_archive.price_notifications import dispatch_one

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Send committed price workflow reminders and reconcile their original request IDs."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        if options["once"]:
            count = 0
            for _ in range(max(1, options["limit"])):
                if not dispatch_one():
                    break
                count += 1
            self.stdout.write(f"Processed {count} price reminders")
            return
        stop = Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_args: stop.set())
        self.stdout.write("Price notification dispatcher started")
        while not stop.is_set():
            try:
                close_old_connections()
                if not dispatch_one():
                    stop.wait(2)
            except Exception:
                # Preserve the leased request for recovery; do not log bodies
                # or credentials or regenerate the message ID after a crash.
                logger.error("Price notification dispatcher failed; retrying in 10 seconds")
                close_old_connections()
                stop.wait(10)
