"""Batch source lines and original attachments for an authorized page."""
from collections import defaultdict

from django.db.models import Prefetch, prefetch_related_objects

from ..attachments.models import AttachmentLink
from .models import DemandLine


def prepare_demand_page(rows, ctx):
    if not rows:
        return
    prefetch_related_objects(rows,
        Prefetch("lines", queryset=DemandLine.objects.order_by("line_no")), "task_links")
    attachments = defaultdict(list)
    for link in AttachmentLink.objects.filter(object_type="demand", object_id__in=[row.pk for row in rows]).select_related("attachment").order_by("attachment_id"):
        attachments[link.object_id].append(link.attachment)
    for row in rows:
        row._read_attachments = attachments[row.pk]
