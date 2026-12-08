from __future__ import annotations

from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from crm_api.models import CrmProcurementAnnouncementArchive, CrmProcurementUserRule, Employee
from crm_api.procurement_intelligence_sync import (
    BEIJING_TIMEZONE,
    ProcurementReplayError,
    _eligible_crm_user_ids,
    _replay_date_boundaries,
    _rule_province_keys,
    replay_archived_announcements_for_user,
)


class Command(BaseCommand):
    help = "按当前已保存的个人规则重建指定日期内的招采情报待处理关系。"

    def add_arguments(self, parser):
        parser.add_argument("--start-date", help="开始北京时间日期，格式 YYYY-MM-DD；默认最近 14 天")
        parser.add_argument("--end-date", help="结束北京时间日期，格式 YYYY-MM-DD；默认今天")
        parser.add_argument("--apply", action="store_true", help="实际重建关系；省略时只输出范围和用户数量")

    @staticmethod
    def _parse_date(value: str, label: str) -> date:
        try:
            parsed = date.fromisoformat(value)
        except (TypeError, ValueError) as exc:
            raise CommandError(f"{label}格式不正确，请使用 YYYY-MM-DD") from exc
        if parsed.isoformat() != value:
            raise CommandError(f"{label}格式不正确，请使用 YYYY-MM-DD")
        return parsed

    def handle(self, *args, **options):
        start_text = str(options.get("start_date") or "").strip()
        end_text = str(options.get("end_date") or "").strip()
        if bool(start_text) != bool(end_text):
            raise CommandError("开始日期和结束日期需要同时指定")
        if start_text:
            start_date = self._parse_date(start_text, "开始日期")
            end_date = self._parse_date(end_text, "结束日期")
        else:
            end_date = timezone.localdate(timezone=BEIJING_TIMEZONE)
            start_date = end_date - timedelta(days=13)
        try:
            start_at, end_at = _replay_date_boundaries(start_date, end_date)
        except ProcurementReplayError as exc:
            raise CommandError(str(exc)) from exc

        eligible_user_ids = _eligible_crm_user_ids()
        rules = list(
            CrmProcurementUserRule.objects.select_related("user")
            .filter(
                user_id__in=eligible_user_ids,
                user__status=Employee.STATUS_ACTIVE,
                user__account_status=Employee.ACCOUNT_ENABLED,
            )
            .order_by("user_id")
        )
        employees = list(
            Employee.objects.filter(
                user_id__in=eligible_user_ids,
                status=Employee.STATUS_ACTIVE,
                account_status=Employee.ACCOUNT_ENABLED,
            ).order_by("name", "user_id")
        )
        custom_with_province_count = 0
        custom_without_province_count = 0
        template_or_unsaved_count = 0
        for rule in rules:
            if rule.mode == CrmProcurementUserRule.MODE_CUSTOM:
                if _rule_province_keys(rule):
                    custom_with_province_count += 1
                else:
                    custom_without_province_count += 1
            else:
                template_or_unsaved_count += 1
        template_or_unsaved_count += len(employees) - len(rules)

        archive_count = CrmProcurementAnnouncementArchive.objects.filter(
            released_time__gte=start_at,
            released_time__lt=end_at,
        ).count()
        self.stdout.write(
            f"范围 {start_date.isoformat()} 至 {end_date.isoformat()}（北京时间，含首尾），"
            f"日期内归档 {archive_count} 条；在职 CRM 人员 {len(employees)} 人，"
            f"个人规则含省份 {custom_with_province_count} 人，个人规则未选省份 {custom_without_province_count} 人，"
            f"模板/未保存个人规则 {template_or_unsaved_count} 人。"
        )
        if not options.get("apply"):
            self.stdout.write("当前为预览，未写入数据库；所有在职 CRM 人员都会纳入，模板或无省份规则按零匹配处理。添加 --apply 执行。")
            return

        totals = {
            "scannedCount": 0,
            "matchedCount": 0,
            "addedCount": 0,
            "removedPendingCount": 0,
            "preservedProcessedCount": 0,
            "remainingPendingCount": 0,
            "sourceConflictCount": 0,
        }
        failures = []
        for employee in employees:
            try:
                stats = replay_archived_announcements_for_user(employee, start_date, end_date)
            except Exception as exc:
                failures.append((str(employee.user_id), str(exc)))
                self.stderr.write(f"失败 {employee.name or employee.user_id}（{employee.user_id}）：{exc}")
                continue
            for key in totals:
                totals[key] += int(stats.get(key) or 0)
            self.stdout.write(
                f"完成 {employee.name or employee.user_id}（{employee.user_id}）："
                f"命中 {stats.get('matchedCount', 0)}，新增待处理 {stats.get('addedCount', 0)}，"
                f"移除失配待处理 {stats.get('removedPendingCount', 0)}，"
                f"保留已处理 {stats.get('preservedProcessedCount', 0)}，"
                f"当前待处理 {stats.get('remainingPendingCount', 0)}。"
            )

        self.stdout.write(
            f"汇总：完成 {len(employees) - len(failures)}/{len(employees)} 人，"
            f"扫描 {totals['scannedCount']}，命中 {totals['matchedCount']}，"
            f"新增待处理 {totals['addedCount']}，移除失配待处理 {totals['removedPendingCount']}，"
            f"保留已处理 {totals['preservedProcessedCount']}，"
            f"当前待处理 {totals['remainingPendingCount']}，来源冲突 {totals['sourceConflictCount']}，"
            f"失败 {len(failures)} 人。"
        )
        if failures:
            raise CommandError("部分人员回访失败；已成功人员可安全重复执行，修复后重新运行失败人员。")
