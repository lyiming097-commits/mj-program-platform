from django.core.management.base import BaseCommand

from product_archive.file_cleanup import cleanup_orphaned_archive_files


class Command(BaseCommand):
    help = "删除未被产品档案引用的过期上传文件"

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=float, default=24)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--limit", type=int, default=1000)

    def handle(self, *args, **options):
        removed = cleanup_orphaned_archive_files(
            older_than_seconds=max(0, options["hours"]) * 3600,
            dry_run=options["dry_run"],
            limit=max(1, options["limit"]),
        )
        action = "可清理" if options["dry_run"] else "已清理"
        self.stdout.write(self.style.SUCCESS(f"{action} {len(removed)} 个产品档案孤立文件"))
