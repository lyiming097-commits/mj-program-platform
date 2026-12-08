"""Advance independent daily arrangements and maintain the service heartbeat."""
import logging
from pathlib import Path
import signal
from threading import Event
from time import monotonic

from django.core.management.base import BaseCommand, CommandError


logger = logging.getLogger(__name__)
HEARTBEAT = Path("/tmp/task-timeline-rollover.heartbeat")
REMINDER_SCAN_INTERVAL = 300


class Command(BaseCommand):
    help = "Move unfinished daily positions to the current business day."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true")

    def handle(self, *args, **options):
        stop = Event()
        reminder_day = None
        next_reminder_scan = 0
        if options["watch"]:
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, lambda *_args: stop.set())
        while not stop.is_set():
            failed = False
            try:
                from ...models import TaskTodoTimelineCursor
                from ...daily_arrangements import ensure_current
                from django.utils import timezone
                today, tick = timezone.localdate(), monotonic()
                if reminder_day != today or tick >= next_reminder_scan:
                    # A deadline can be added after today's first scan. Repeat
                    # the idempotent current-day scan without replaying history.
                    reminder_day = today
                    next_reminder_scan = tick + REMINDER_SCAN_INTERVAL
                    try:
                        from ...task_reminder_schedule import generate_checkpoints
                        generate_checkpoints()
                    except Exception:
                        failed = True
                        logger.exception("Task reminder checkpoint generation failed")
                owners = TaskTodoTimelineCursor.objects.filter(arrangements_enabled=True,
                    rolled_through__lt=timezone.localdate()).order_by("rolled_through", "pk").values_list("owner_user_id", flat=True)
                for owner in owners.iterator():
                    if stop.is_set():
                        break
                    try:
                        ensure_current(owner, max_days=7 if options["watch"] else None)
                    except Exception:
                        failed = True
                        logger.exception("Daily arrangement rollover failed for owner %s", owner)
                # Liveness is independent of a single user's business failure.
                HEARTBEAT.touch()
            except Exception:
                failed = True
                logger.exception("Personal-work compatibility heartbeat failed")
            if not options["watch"]:
                if failed:
                    raise CommandError("Daily arrangement rollover failed for one or more users; see logged errors.")
                return
            stop.wait(30)
