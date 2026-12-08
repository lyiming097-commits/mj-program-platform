import logging
import signal
import time
from threading import Event

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from feedback_api.notifications import dispatch_one
from feedback_api.daily_summary import enqueue_due_daily_summary
from feedback_api.task_reminders import enqueue_due_task_reminders
from feedback_api.video_uploads import cleanup_expired_video_uploads

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Schedule daily task summaries, dispatch committed cards and reconcile pending results."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        if options["once"]:
            enqueue_due_daily_summary()
            enqueue_due_task_reminders()
            count = 0
            for _ in range(max(1, options["limit"])):
                if not dispatch_one():
                    break
                count += 1
            self.stdout.write(f"Processed {count} notification deliveries")
            return

        stop = Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_args: stop.set())
        self.stdout.write("Task notification dispatcher started")
        next_daily_check = 0
        next_upload_cleanup = 0
        while not stop.is_set():
            try:
                close_old_connections()
                if time.monotonic() >= next_upload_cleanup:
                    next_upload_cleanup = time.monotonic() + 300
                    try:
                        cleanup_expired_video_uploads()
                    except Exception:
                        logger.error("Expired video cleanup failed; retrying in five minutes")
                if time.monotonic() >= next_daily_check:
                    next_daily_check = time.monotonic() + 5
                    try:
                        enqueue_due_daily_summary()
                        enqueue_due_task_reminders()
                    except Exception:
                        logger.error("Daily task summary scheduling failed; retrying in 60 seconds")
                        next_daily_check = time.monotonic() + 60
                if not dispatch_one():
                    stop.wait(2)
            except Exception:
                # A failed claim remains leased and is reconciled after expiry.
                # Log no message bodies, recipients or service credentials.
                logger.error("Task notification dispatcher failed; retrying in 10 seconds")
                close_old_connections()
                stop.wait(10)
