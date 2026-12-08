"""Repair only missing prices in explicitly direct-entry Excel data."""

import json
from contextlib import nullcontext
from copy import deepcopy

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from maijie_mall_api.models import (
    AuditLog, Solution, SolutionItem, SolutionTemplate,
    SolutionTemplateWorkingDraft, SolutionWorkingDraft,
)
from maijie_mall_api.solution_direct_import import (
    PRICE_FIELDS, apply_direct_import_payload_defaults, apply_direct_import_price_defaults,
)
from maijie_mall_api.views_sales import _is_product_order_type, _recalculate


class Command(BaseCommand):
    help = "按预算/报价单价补齐直接录入方案的空报价；默认只预览，--commit 才写入"

    def add_arguments(self, parser):
        parser.add_argument("--commit", action="store_true")

    def handle(self, *args, **options):
        commit = options["commit"]
        counts = {"commit": commit, "solution_items": 0, "solutions": 0,
                  "working_drafts": 0, "templates": 0, "template_drafts": 0}
        with transaction.atomic() if commit else nullcontext():
            candidates = SolutionItem.objects.filter(
                Q(snapshot_json__import_direct=True) | Q(snapshot_json__import_match_status="direct"),
            )
            solution_ids = set(candidates.values_list("solution_id", flat=True))
            solutions = Solution.objects.filter(pk__in=solution_ids).select_related("opportunity")
            if commit:
                solutions = solutions.select_for_update(of=("self",)).order_by("pk")
            solutions = {solution.pk: solution for solution in solutions}
            changed_solutions = set()
            for item in candidates.order_by("pk").iterator():
                row = {field: getattr(item, field) for field in PRICE_FIELDS}
                row.update(product_id=item.product_id, snapshot_json=deepcopy(item.snapshot_json))
                before = deepcopy(row)
                if not apply_direct_import_price_defaults(
                    row, is_product_business=_is_product_order_type(solutions[item.solution_id].opportunity.order_type),
                ):
                    continue
                counts["solution_items"] += 1
                changed_solutions.add(item.solution_id)
                if commit:
                    for field in PRICE_FIELDS:
                        setattr(item, field, row[field])
                    item.snapshot_json = row["snapshot_json"]
                    item.save(update_fields=[*PRICE_FIELDS, "snapshot_json", "updated_at"])
                    # Decimal values need string conversion for JSON audit storage.
                    AuditLog.objects.create(
                        object_type="solution_item", object_id=item.pk,
                        action="backfill_direct_import_prices", operator_name="系统价格修复",
                        before_json=json.loads(json.dumps(before, default=str)),
                        after_json=json.loads(json.dumps(row, default=str)),
                        change_summary="直接录入：按预算/报价单价补齐缺失报价，保留已有价格和 A1",
                    )
            counts["solutions"] = len(changed_solutions)
            if commit:
                for solution_id in sorted(changed_solutions):
                    _recalculate(solutions[solution_id])

            for model, kind, related, business_field in (
                (SolutionWorkingDraft, "working_drafts", "solution__opportunity", "opportunity"),
                (SolutionTemplate, "templates", None, "business_type"),
                (SolutionTemplateWorkingDraft, "template_drafts", "template", "template"),
            ):
                query = model.objects.all().order_by("pk")
                if related:
                    query = query.select_related(related)
                if commit:
                    query = query.select_for_update(of=("self",))
                for record in query.iterator():
                    if business_field == "opportunity":
                        product_business = _is_product_order_type(record.solution.opportunity.order_type)
                    elif business_field == "template":
                        product_business = record.template.business_type == "product"
                    else:
                        product_business = record.business_type == "product"
                    payload = deepcopy(record.payload)
                    if not apply_direct_import_payload_defaults(payload, is_product_business=product_business):
                        continue
                    counts[kind] += 1
                    if commit:
                        before_payload = record.payload
                        record.payload = payload
                        record.updated_at = timezone.now()
                        fields = ["payload", "updated_at"]
                        if model is SolutionWorkingDraft:
                            record.revision += 1
                            fields.append("revision")
                        record.save(update_fields=fields)
                        AuditLog.objects.create(
                            object_type=model._meta.model_name, object_id=record.pk,
                            action="backfill_direct_import_prices", operator_name="系统价格修复",
                            before_json=before_payload, after_json=payload,
                            change_summary="直接录入：补齐缺失报价",
                        )
        self.stdout.write(json.dumps(counts, ensure_ascii=False))
