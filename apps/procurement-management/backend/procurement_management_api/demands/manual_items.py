"""Local auxiliary identities and replay protection for internal demands."""
import hashlib

from django.db import connection

from ..shared.errors import require
from ..shared.services import signature
from .models import DemandSubmission


def submission_replay(ctx, data):
    key = data.get("submissionId")
    if not key:
        require(not any(row.get("executionMode", data.get("executionMode", "product_flow")) == "direct_purchase" for row in data.get("lines", [])), "辅料需求缺少提交标识")
        return None
    if connection.vendor == "postgresql":
        lock = int.from_bytes(hashlib.sha256(f"internal-demand:{key}".encode()).digest()[:8], "big", signed=True)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock])
    previous = DemandSubmission.objects.select_related("document").filter(pk=key).first()
    if previous:
        require(previous.signature == signature({"userId": ctx.user_id, "data": data}),
                "该提交标识已用于其他需求内容，请核对原单", code="IDEMPOTENCY_CONFLICT", status=409)
        from ..access.permissions import visible_demands
        require(visible_demands(ctx).filter(pk=previous.document_id).exists(), "无权访问原需求", status=403)
        return previous.document
    return None


def remember_submission(ctx, data, document):
    if data.get("submissionId"):
        DemandSubmission.objects.create(id=data["submissionId"], document=document,
            signature=signature({"userId": ctx.user_id, "data": data}))

