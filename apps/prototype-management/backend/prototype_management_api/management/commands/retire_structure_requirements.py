from django.core.management.base import BaseCommand, CommandError
from prototype_management_api.retired_structure import prepare, cleanup


class Command(BaseCommand):
    help = "一次性备份并清理已移除的结构树、需求和专属附件；无业务访问入口"

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--prepare", action="store_true")
        group.add_argument("--cleanup", action="store_true")
        parser.add_argument("--directory")
        parser.add_argument("--database-backup")
        parser.add_argument("--manifest")
        parser.add_argument("--database", default="default")

    def handle(self, **options):
        try:
            if options["prepare"]:
                if not options["directory"] or not options["database_backup"]:
                    raise CommandError("--prepare 需要 --directory 和 --database-backup")
                path = prepare(options["directory"], options["database_backup"], options["database"])
                self.stdout.write("备份及附件清单已生成：" + str(path))
            else:
                if not options["manifest"]:
                    raise CommandError("--cleanup 需要 --manifest")
                result = cleanup(options["manifest"], options["database"])
                if result["errors"]:
                    raise CommandError("部分文件清理失败；进度已保存，可使用相同清单重试")
                self.stdout.write("专属附件清理完成：" + str(len(result["deleted"])))
        except (ValueError, OSError, KeyError) as exc:
            raise CommandError(str(exc)) from exc
