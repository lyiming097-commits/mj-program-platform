from django.core.management.base import BaseCommand, CommandError
from crm_api.crm.attendance_management import create_month_snapshot, parse_month


class Command(BaseCommand):
    help = "按当月生效的个人考勤设置生成快照，保留已有月度记录；新进入考勤名单者套用默认分组。"

    def add_arguments(self, parser):
        parser.add_argument("--month", help="指定已开始的月份 YYYY-MM，默认北京时间本月")

    def handle(self, *args, **options):
        try:
            month = parse_month(options["month"]) if options["month"] else None
            result = create_month_snapshot(month)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Attendance snapshot {result['month']}: created={result['created']}, preserved={result['existing']}")
