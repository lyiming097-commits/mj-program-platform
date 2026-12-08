from django.core.management.base import BaseCommand

from ...task_reminder_schedule import generate_checkpoints


class Command(BaseCommand):
    help = "Generate today's ten-day and near-deadline task checkpoints without modifying task plans."

    def handle(self, *args, **options):
        self.stdout.write(f"Created {generate_checkpoints()} task reminder checkpoints.")
