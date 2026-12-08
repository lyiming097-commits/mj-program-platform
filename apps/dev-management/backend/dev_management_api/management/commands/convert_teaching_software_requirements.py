from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "固定教学软件目录转换已停用，请改用 reconcile_archive_requirement_kinds。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        message = "固定教学软件目录规则已停用。请改用 reconcile_archive_requirement_kinds，写入须另行授权。"
        if options["apply"]:
            raise CommandError(message)
        self.stdout.write(message)
