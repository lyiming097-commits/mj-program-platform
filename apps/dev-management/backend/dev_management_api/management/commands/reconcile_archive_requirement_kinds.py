"""Explicit archive classification maintenance; never run on GET or startup."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.http import HttpRequest

from ...requirements.archive_classification import lock_archive_classification, reconcile_requirement, target_kind, waiting_for_review
from ...requirements.models import DevelopmentRequirement
from ...requirements.product_transfer import _check_relations
from ...software_defects.models import SoftwareDefect


class Command(BaseCommand):
    help = "按软件产品档案关联整理需求类型；默认只读预览，--apply 逐条事务保存并审计。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--actor-user-id", default="", help="执行人的平台稳定 ID；写入必填，沿用实际业务权限。")

    def handle(self, *args, **options):
        apply = options["apply"]
        actor = options["actor_user_id"].strip()
        if apply and not actor:
            raise CommandError("--apply 必须指定 --actor-user-id，并先取得历史数据整理授权。")
        request = HttpRequest()
        request.auth_user_id = actor
        request.auth_user_name = actor
        counts = {"转软件": 0, "转硬件": 0, "等待审核": 0, "冲突": 0, "一致": 0}
        seeds = [(kind, item.pk) for kind, model in (("hardware", DevelopmentRequirement), ("software", SoftwareDefect))
                 for item in model.objects.filter(product_source="archive", deleted_at__isnull=True).order_by("pk")]
        for source_kind, pk in seeds:
            model = DevelopmentRequirement if source_kind == "hardware" else SoftwareDefect
            try:
                with transaction.atomic():
                    lock_archive_classification()
                    item = model.objects.filter(pk=pk, deleted_at__isnull=True).first()
                    if item is None:
                        continue
                    number = getattr(item, "requirement_no", getattr(item, "defect_no", ""))
                    label = f"{number}《{item.title}》"
                    if waiting_for_review(item):
                        status = "等待审核"
                    else:
                        kind = target_kind(item)
                        status = "一致" if kind == source_kind else "转软件" if kind == "software" else "转硬件"
                        if kind != source_kind:
                            target_model = SoftwareDefect if kind == "software" else DevelopmentRequirement
                            scope = {field: getattr(item, field) for field in (
                                "product_source", "product_scope_level", "product_archive_id", "product_domain_name",
                                "product_category_a_name", "product_category_b_name", "product_name_snapshot",
                            )}
                            _check_relations(item, target_model(**scope), kind, request, check_permissions=bool(actor))
                            identity = getattr(item, "logical_identity", None)
                            counterpart = getattr(identity, kind, None)
                            field = "defect_no" if kind == "software" else "requirement_no"
                            if counterpart is not None and counterpart.deleted_at is not None:
                                raise ValueError("历史对应记录已删除")
                            if counterpart is None and target_model.all_objects.filter(**{field: number}).exists():
                                raise ValueError("目标需求编号冲突")
                            if apply:
                                reconcile_requirement(item, request)
                    counts[status] += 1
                    self.stdout.write(f"{status} {label}")
            except Exception as error:
                counts["冲突"] += 1
                self.stdout.write(f"冲突 {source_kind}:{pk}: {error}")
        self.stdout.write(" · ".join(f"{key} {value}" for key, value in counts.items()))
        if not apply:
            self.stdout.write("只读预览，未写入；未指定执行人时不预判其权限。写入须单独授权并指定 --apply --actor-user-id。")
