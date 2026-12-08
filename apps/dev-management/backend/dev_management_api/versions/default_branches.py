"""Initialize archive-product mains from a complete, validated catalog snapshot."""
from __future__ import annotations

from uuid import uuid4

from django.db import IntegrityError, transaction

from .models import VersionBranch
from ..audit.models import AuditLog
from ..shared.audit import AUDIT_DETAIL_VERSION
from ..shared.audit_snapshots import branch_snapshot


SYSTEM_INITIALIZATION_ACTOR = "system-initialization"


def _record_initialization_audit(branch, request_id):
    AuditLog.objects.create(
        object_type="version_branch",
        object_id=str(branch.pk),
        object_label_snapshot=branch.name,
        action="create",
        summary=branch.name,
        actor_user_id=SYSTEM_INITIALIZATION_ACTOR,
        actor_name_snapshot="系统初始化",
        after_values=branch_snapshot(branch),
        detail_version=AUDIT_DETAIL_VERSION,
        request_id=request_id,
    )


@transaction.atomic
def _initialize_product(product, request_id):
    from .main_permissions import locked_management
    from .models import MaterialDefinition
    from .material_definitions import initialize_definition
    from ..development_materials.services import lock_catalog
    locked_management()
    lock_catalog(("archive", product["productArchiveId"]), expose_legacy=False)
    return sum(initialize_definition(row, product, request_id)
               for row in MaterialDefinition.objects.filter(is_active=True, deleted_at__isnull=True))


def initialize_archive_default_branches(products, *, request_id="") -> int:
    """Catalog writes initialize dynamic defaults. GET requests never initialize."""
    request_id = str(request_id or f"default-mains-{uuid4().hex}")[:128]
    created = 0
    for product in products:
        for attempt in range(3):
            try:
                created += _initialize_product(product, request_id)
                break
            except IntegrityError:
                if attempt == 2:
                    raise
    return created
