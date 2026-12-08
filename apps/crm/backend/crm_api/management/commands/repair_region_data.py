from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Retired: region inference and legacy name repairs are no longer supported."

    def handle(self, *args, **options):
        raise CommandError("旧区域修复已停用，请使用 sync_platform_regions 按后台当前编码清理")
