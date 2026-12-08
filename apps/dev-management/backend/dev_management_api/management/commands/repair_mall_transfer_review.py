"""Explicitly repair one operator-confirmed Mall approval missed by a transfer."""
from types import SimpleNamespace

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ...audit.models import AuditLog
from ...requirements.models import DevelopmentRequirement, RequirementIdentity, RequirementOrigin
from ...shared.audit import record_audit_change
from ...shared.audit_snapshots import software_defect_snapshot
from ...software_defects.models import SoftwareDefect


class Command(BaseCommand):
    help = "Repair a confirmed Mall transfer approval; dry run unless --apply is specified."

    def add_arguments(self, parser):
        parser.add_argument("--requirement-id", type=int, required=True)
        parser.add_argument("--conversion-audit-id", type=int, required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        requirement_id = options["requirement_id"]
        reason = options["reason"].strip()
        if not reason:
            raise CommandError("修复原因不能为空")
        identity = RequirementIdentity.objects.select_for_update().filter(hardware_id=requirement_id).first()
        anchor = DevelopmentRequirement.all_objects.select_for_update().filter(pk=requirement_id, deleted_at__isnull=True).first()
        origin = RequirementOrigin.objects.select_for_update().filter(requirement_id=requirement_id).first()
        if (not identity or identity.active_kind != "software" or not anchor or not anchor.transferred_at
                or not origin or origin.origin_app != RequirementOrigin.ORIGIN_MAIJIE_MALL):
            raise CommandError("仅可修复已转为软件的有效商城需求")
        software = SoftwareDefect.objects.select_for_update().filter(pk=identity.software_id, deleted_at__isnull=True).first()
        conversion = AuditLog.objects.filter(pk=options["conversion_audit_id"], object_type="requirement",
                                             object_id=str(requirement_id), action="change_product").first()
        if (software is None or conversion is None
                or conversion.before_values.get("stage") != "待审核"
                or conversion.after_values.get("stage") != "未排期"
                or conversion.after_values.get("conversion") != {
                    "sourceId": requirement_id, "sourceKind": "hardware", "targetId": software.pk, "targetKind": "software",
                }):
            raise CommandError("转换日志或当前有效需求不匹配，未修改数据")
        later = AuditLog.objects.filter(object_type="requirement", object_id=str(requirement_id),
                                         action__in=("review", "resubmit"), pk__gt=conversion.pk)
        if (origin.review_result_preserved and origin.preserved_review_result == "通过"
                and later.filter(action="review", after_values__reviewRepair__conversionAuditId=conversion.pk).exists()):
            self.stdout.write(f"已修复，无需重复处理：{anchor.requirement_no}")
            return
        if not origin.review_result_preserved or origin.preserved_review_result != "待审核" or later.exists():
            raise CommandError("审核结果已变化，请重新核对，未修改数据")
        self.stdout.write(f"{'应用' if options['apply'] else '预演'}：{anchor.requirement_no} 审核结果 待审核 → 通过；软件阶段保持 {software.stage}")
        if not options["apply"]:
            return
        origin.preserved_review_result = "通过"
        origin.save(update_fields=["preserved_review_result"])
        # Record the correction now as the system, never invent a historical
        # reviewer or backdate a review that was not actually recorded.
        snapshot = software_defect_snapshot(software)
        snapshot.update(stage="未排期", reviewResult="通过", reviewRepair={
            "conversionAuditId": conversion.pk,
            "conversionAt": conversion.created_at.isoformat(),
            "reason": reason,
            "currentSoftwareStage": software.stage,
        })
        request = SimpleNamespace(headers={}, auth_user_id="system:repair", auth_user_name="系统修复")
        record_audit_change(request, object_type="requirement", object_id=anchor.pk, action="review",
                            summary="修复商城转软件需求的审核结果", before={"stage": "待审核", "reviewResult": "待审核"}, after=snapshot)
