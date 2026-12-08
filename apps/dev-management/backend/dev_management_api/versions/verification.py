from django.db import transaction
from django.utils import timezone

from .models import VersionLog, VersionVerification
from ..shared.audit import record_audit_change
from ..shared.authentication import raw_request
from ..shared.exceptions import DomainError
from ..shared.services import actor_context


def verification_values(version):
    rows = {row.kind: row for row in version.verifications.all()}
    return [
        {
            "kind": kind,
            "verified": bool(rows.get(kind) and rows[kind].verified_at),
            "userId": rows[kind].verified_by_user_id if kind in rows else "",
            "userName": rows[kind].verified_by_name_snapshot if kind in rows else "",
            "verifiedAt": rows[kind].verified_at.isoformat() if kind in rows and rows[kind].verified_at else None,
        }
        for kind, _label in VersionVerification.KIND_CHOICES
    ]


class VersionVerificationService:
    @staticmethod
    def lock(version_id):
        from .branch_lifecycle import lock_branch
        branch_id = VersionLog.objects.filter(pk=version_id, deleted_at__isnull=True).values_list("branch_id", flat=True).first()
        if branch_id is None:
            raise DomainError("版本不存在或已删除", code="VERSION_NOT_FOUND", status_code=404)
        lock_branch(branch_id)
        version = VersionLog.objects.select_for_update(of=("self",)).select_related("branch").filter(
            pk=version_id, deleted_at__isnull=True, branch__deleted_at__isnull=True,
        ).first()
        if version is None:
            raise DomainError("版本不存在或已删除", code="VERSION_NOT_FOUND", status_code=404)
        return version

    @staticmethod
    def _snapshot(version):
        return {"verifications": verification_values(version), "verificationRevision": version.verification_revision}

    @classmethod
    def reset_locked(cls, version, *, request):
        # A content change invalidates stale verification requests even when all items are unchecked.
        before = cls._snapshot(version)
        version.verifications.update(verified_at=None, verified_by_user_id="", verified_by_name_snapshot="")
        version.verification_revision += 1
        version.save(update_fields=["verification_revision"])
        if request is not None:
            record_audit_change(
                request, object_type="version", object_id=version.pk, action="reset_verification",
                summary=version.version_label, before=before, after=cls._snapshot(version),
            )

    @classmethod
    @transaction.atomic
    def set(cls, *, version_id, data, request):
        from .main_access import require_branch_write
        from .services import VersionService

        if not isinstance(data, dict):
            raise DomainError("核验参数格式无效", code="INVALID_VERSION_VERIFICATION")
        kind, verified, expected_revision = data.get("kind"), data.get("verified"), data.get("expectedRevision")
        if (
            not isinstance(kind, str)
            or kind not in dict(VersionVerification.KIND_CHOICES)
            or type(verified) is not bool
            or type(expected_revision) is not int
            or expected_revision < 0
        ):
            raise DomainError("核验项、核验状态或修订号无效", code="INVALID_VERSION_VERIFICATION")
        version = cls.lock(version_id)
        require_branch_write(request, version.branch)
        VersionService._ensure_active(version.branch)
        VersionService._ensure_product_mutable(version.branch)
        if version.branch.branch_type == "frozen":
            raise DomainError("不迭代分支不能维护版本", code="VERSION_BRANCH_FROZEN", status_code=409)
        if expected_revision != version.verification_revision:
            raise DomainError(
                "版本核验或内容已发生变化，请刷新后重试",
                code="VERSION_VERIFICATION_CONFLICT", status_code=409,
            )
        row = version.verifications.filter(kind=kind).first()
        if bool(row and row.verified_at) == verified:
            return version
        before = cls._snapshot(version)
        if row is None:
            row = VersionVerification(version=version, kind=kind)
        identity = actor_context(request)
        row.verified_at = timezone.now() if verified else None
        row.verified_by_user_id = identity["actor_user_id"] if verified else ""
        row.verified_by_name_snapshot = identity["actor_name"] if verified else ""
        row.save()
        version.verification_revision += 1
        version.save(update_fields=["verification_revision"])
        record_audit_change(
            request, object_type="version", object_id=version.pk,
            action="verify" if verified else "unverify", summary=version.version_label,
            before=before, after=cls._snapshot(version),
        )
        return version
