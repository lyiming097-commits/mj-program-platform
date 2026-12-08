from __future__ import annotations
from .main_access import require_branch_write
from .branch_lifecycle import lock_branch

from django.db import IntegrityError, transaction
from django.db.models import Case, Count, IntegerField, OuterRef, Prefetch, Q, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import MaterialDefinition, VersionBranch, VersionLog, VersionRequirement
from .labels import normalize_version_label
from ..catalogs import product_archive_client
from ..requirements.models import DevelopmentRequirement
from ..shared.authentication import raw_request
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import branch_snapshot, version_snapshot
from ..shared.exceptions import DomainError
from ..shared.material_areas import material_area, check_material_area, require_independent_material_creation
from ..shared.services import actor_id, actor_name, public_no


class VersionService:
    @staticmethod
    def _clean(value):
        return str(value or "").strip()

    @staticmethod
    def _version_label(value):
        label = normalize_version_label(value)
        if not label:
            raise DomainError("请输入版本号", code="VERSION_LABEL_REQUIRED")
        if len(label) > VersionLog._meta.get_field("version_label").max_length:
            raise DomainError("版本号含 V 前缀最多 128 个字符", code="VERSION_LABEL_TOO_LONG")
        return label

    @staticmethod
    def _include_inactive(value) -> bool:
        return str(value or "").strip().casefold() in {"1", "true"}

    @classmethod
    def _ensure_product_mutable(cls, branch: VersionBranch) -> dict:
        if branch.product_source == VersionBranch.PRODUCT_SOURCE_CUSTOM:
            from ..catalogs.custom_product_service import custom_product_snapshot

            snapshot = custom_product_snapshot(branch.custom_product_id)
            if snapshot["custom_product"].pk != branch.custom_product_id:
                raise DomainError(
                    "版本线自定义产品身份不一致",
                    code="VERSION_BRANCH_PRODUCT_MISMATCH",
                    status_code=409,
                )
            return snapshot
        snapshot = product_archive_client.validated_product_snapshot(branch.product_archive_id)
        if snapshot["product_archive_id"] != branch.product_archive_id:
            raise DomainError(
                "版本线产品身份与产品档案不一致",
                code="VERSION_BRANCH_PRODUCT_MISMATCH",
                status_code=409,
            )
        return snapshot

    @staticmethod
    def _ensure_active(branch: VersionBranch):
        if branch.status != VersionBranch.STATUS_ACTIVE:
            raise DomainError(
                "版本线已停用，只能查看历史记录",
                code="VERSION_BRANCH_INACTIVE",
                status_code=409,
            )

    @staticmethod
    def _ensure_local_root(branch):
        if branch.default_main_kind:
            raise DomainError("受管主干请到版本主干读写权限的管理主干中维护", code="MATERIAL_DEFINITION_MANAGED", status_code=409)

    @staticmethod
    def _branch_name_exists(
        *, branch_type, product_source, product_archive_id, custom_product_id,
        base_version_id, name, material_area="production", exclude_id=None
    ):
        queryset = VersionBranch.objects.filter(status=VersionBranch.STATUS_ACTIVE, name=name, deleted_at__isnull=True)
        if branch_type == VersionBranch.TYPE_MAIN:
            queryset = queryset.filter(branch_type=VersionBranch.TYPE_MAIN, product_source=product_source, material_area=material_area)
            if product_source == VersionBranch.PRODUCT_SOURCE_CUSTOM:
                queryset = queryset.filter(custom_product_id=custom_product_id)
            else:
                queryset = queryset.filter(product_archive_id=product_archive_id)
        else:
            queryset = queryset.filter(
                branch_type__in=(VersionBranch.TYPE_ITERATING, VersionBranch.TYPE_FROZEN),
                base_version_id=base_version_id,
            )
        if exclude_id:
            queryset = queryset.exclude(pk=exclude_id)
        return queryset.exists()

    @staticmethod
    def _branch_name_conflict(branch_type, *, reactivating=False):
        scope = "当前产品" if branch_type == VersionBranch.TYPE_MAIN else "当前来源版本"
        suffix = "，请先重命名冲突记录" if reactivating else ""
        return DomainError(
            f"{scope}已存在同名活动版本线{suffix}",
            code="VERSION_BRANCH_NAME_EXISTS",
            status_code=409,
        )

    @classmethod
    def branch_queryset(cls, filters=None):
        filters = filters or {}
        area = material_area(filters)
        counts = VersionLog.objects.filter(
            branch_id=OuterRef("pk"), deleted_at__isnull=True,
        ).order_by().values("branch_id").annotate(total=Count("pk")).values("total")
        queryset = VersionBranch.objects.filter(deleted_at__isnull=True).select_related(
            "custom_product__tree",
            "parent_branch",
            "base_version",
            "base_version__branch",
        ).annotate(
            version_count=Coalesce(Subquery(counts, output_field=IntegerField()), Value(0)),
            default_main_order=Case(
                *(When(default_main_kind=kind, then=Value(index))
                  for index, kind in enumerate(MaterialDefinition.objects.filter(deleted_at__isnull=True).values_list("pk", flat=True))),
                default=Value(2147483647),
                output_field=IntegerField(),
            ),
        )
        if area is not None:
            queryset = queryset.filter(material_area=area)
        if not cls._include_inactive(filters.get("includeInactive")):
            from .main_access import inactive_branch_ids
            queryset = queryset.exclude(pk__in=inactive_branch_ids()).filter(status=VersionBranch.STATUS_ACTIVE)
        if filters.get("productArchiveId"):
            queryset = queryset.filter(product_archive_id=filters["productArchiveId"])
        if filters.get("productSource"):
            queryset = queryset.filter(product_source=filters["productSource"])
        if filters.get("customTreeId"):
            queryset = queryset.filter(custom_product__tree_id=filters["customTreeId"])
        if filters.get("customProductId"):
            queryset = queryset.filter(custom_product_id=filters["customProductId"])
        if filters.get("branchType"):
            queryset = queryset.filter(branch_type=filters["branchType"])
        if filters.get("search"):
            value = filters["search"]
            queryset = queryset.filter(
                Q(branch_no__icontains=value)
                | Q(name__icontains=value)
                | Q(product_domain_name__icontains=value)
                | Q(product_category_a_name__icontains=value)
                | Q(product_category_b_name__icontains=value)
                | Q(product_name_snapshot__icontains=value)
                | Q(product_kingdee_code_snapshot__icontains=value)
                | Q(custom_product__name__icontains=value)
                | Q(custom_product__internal_code__icontains=value)
            )
        return queryset.order_by(
            "product_source", "product_archive_id", "custom_product_id", "branch_type",
            "default_main_order", "name", "id",
        )

    @classmethod
    def queryset(cls, filters=None):
        filters = filters or {}
        area = material_area(filters)
        queryset = VersionLog.objects.filter(deleted_at__isnull=True, branch__deleted_at__isnull=True).select_related(
            "branch",
            "branch__parent_branch",
            "branch__custom_product__tree",
        ).prefetch_related(
            "verifications",
            Prefetch("requirement_links", queryset=VersionRequirement.objects.select_related(
                "requirement__custom_scope_node__tree",
                "software_defect__custom_scope_node__tree",
                "software_defect__logical_identity__hardware__origin",
            ).prefetch_related("requirement__project_links__project")),
            "attachment_links__attachment",
        )
        if area is not None:
            queryset = queryset.filter(branch__material_area=area)
        if not cls._include_inactive(filters.get("includeInactive")):
            from .main_access import inactive_branch_ids
            queryset = queryset.exclude(branch_id__in=inactive_branch_ids()).filter(branch__status=VersionBranch.STATUS_ACTIVE)
        for key, field in (
            ("versionType", "version_type"),
            ("branchId", "branch_id"),
            ("productArchiveId", "branch__product_archive_id"),
        ):
            if filters.get(key):
                queryset = queryset.filter(**{field: filters[key]})
        if filters.get("productSource"):
            queryset = queryset.filter(branch__product_source=filters["productSource"])
        if filters.get("customTreeId"):
            queryset = queryset.filter(branch__custom_product__tree_id=filters["customTreeId"])
        if filters.get("customProductId"):
            queryset = queryset.filter(branch__custom_product_id=filters["customProductId"])
        if filters.get("search"):
            value = filters["search"]
            queryset = queryset.filter(
                Q(log_no__icontains=value)
                | Q(version_label__icontains=value)
                | Q(branch__name__icontains=value)
                | Q(branch__product_domain_name__icontains=value)
                | Q(branch__product_category_a_name__icontains=value)
                | Q(branch__product_category_b_name__icontains=value)
                | Q(branch__product_name_snapshot__icontains=value)
                | Q(branch__product_kingdee_code_snapshot__icontains=value)
                | Q(branch__custom_product__name__icontains=value)
                | Q(branch__custom_product__internal_code__icontains=value)
            )
        return queryset.order_by("-release_date", "-id")

    @classmethod
    def _source_version(cls, version_id, request):
        source = (
            VersionLog.objects.select_related("branch")
            .filter(pk=version_id, deleted_at__isnull=True, branch__deleted_at__isnull=True)
            .first()
        )
        if source is None:
            raise DomainError("来源版本不存在", code="BASE_VERSION_NOT_FOUND", status_code=404)
        from .verification import VersionVerificationService
        source = VersionVerificationService.lock(source.pk)
        require_branch_write(request, source.branch)
        cls._ensure_active(source.branch)
        if source.branch.branch_type == VersionBranch.TYPE_FROZEN:
            raise DomainError(
                "不迭代分支不能继续创建子分支",
                code="VERSION_BRANCH_FROZEN",
                status_code=409,
            )
        return source

    @classmethod
    @transaction.atomic
    def create_branch(cls, *, data, request):
        requested_area = data.pop("material_area", None)
        area = material_area({"materialArea": requested_area}) if requested_area is not None else "production"
        branch_type = data.pop("branch_type", None)
        base_version_id = data.pop("base_version_id", None)
        product_source = data.pop("product_source", None) or VersionBranch.PRODUCT_SOURCE_ARCHIVE
        product_archive_id = data.pop("product_archive_id", None)
        custom_product_id = data.pop("custom_product_id", None)
        name = cls._clean(data.get("name"))
        if not name:
            raise DomainError("请输入版本线名称", code="BRANCH_NAME_REQUIRED")
        if branch_type not in {
            VersionBranch.TYPE_MAIN,
            VersionBranch.TYPE_ITERATING,
            VersionBranch.TYPE_FROZEN,
        }:
            raise DomainError("请选择有效的版本线类型", code="VERSION_BRANCH_TYPE_INVALID")

        parent_branch = None
        base_version = None
        if branch_type == VersionBranch.TYPE_MAIN:
            from ..access.permission_service import request_has_permission
            from ..shared.authentication import raw_request
            if not request_has_permission(raw_request(request), "version.manage"):
                raise DomainError("没有普通主干管理权限", code="HTTP_403", status_code=403)
            if base_version_id:
                raise DomainError("主干不能设置来源版本", code="MAIN_BRANCH_HAS_NO_BASE")
            require_independent_material_creation(product_source)
            if product_source == VersionBranch.PRODUCT_SOURCE_CUSTOM:
                from ..catalogs.custom_product_service import custom_product_snapshot

                product_snapshot = custom_product_snapshot(custom_product_id)
            else:
                raise DomainError("产品来源无效", code="INVALID_PRODUCT_SOURCE")
        else:
            if not base_version_id:
                raise DomainError("创建分支时必须选择来源版本", code="BASE_VERSION_REQUIRED")
            base_version = cls._source_version(base_version_id, request)
            parent_branch = base_version.branch
            if requested_area is not None:
                check_material_area(parent_branch.material_area, {"materialArea": requested_area})
            area = parent_branch.material_area
            product_snapshot = cls._ensure_product_mutable(parent_branch)
            product_source = parent_branch.product_source

        product_archive_id = product_snapshot.get("product_archive_id")
        custom_product = product_snapshot.get("custom_product")
        if cls._branch_name_exists(
            branch_type=branch_type,
            product_source=product_source,
            product_archive_id=product_archive_id,
            custom_product_id=getattr(custom_product, "pk", None),
            base_version_id=getattr(base_version, "pk", None),
            name=name,
            material_area=area,
        ):
            raise cls._branch_name_conflict(branch_type)

        try:
            with transaction.atomic():
                branch = VersionBranch.objects.create(
                    branch_no=public_no("B"),
                    name=name,
                    branch_type=branch_type,
                    material_area=area,
                    parent_branch=parent_branch,
                    base_version=base_version,
                    created_by_user_id=actor_id(request),
                    **product_snapshot,
                )
        except IntegrityError as exc:
            raise cls._branch_name_conflict(branch_type) from exc
        record_audit_change(
            request,
            object_type="version_branch",
            object_id=branch.pk,
            action="create",
            summary=branch.name,
            after=branch_snapshot(branch),
        )
        return branch

    @classmethod
    @transaction.atomic
    def update_branch(cls, *, branch, data, request):
        branch = lock_branch(branch.pk)
        cls._ensure_local_root(branch)
        check_material_area(branch.material_area, {"materialArea": data.pop("material_area")} if "material_area" in data else {})
        require_branch_write(request, branch)
        cls._ensure_active(branch)
        cls._ensure_product_mutable(branch)
        if "branch_type" in data and data["branch_type"] != branch.branch_type:
            raise DomainError(
                "版本线类型创建后不能修改",
                code="VERSION_BRANCH_TYPE_IMMUTABLE",
                status_code=409,
            )
        if "product_archive_id" in data and data["product_archive_id"] != branch.product_archive_id:
            raise DomainError(
                "版本线所属产品创建后不能修改",
                code="VERSION_BRANCH_PRODUCT_IMMUTABLE",
                status_code=409,
            )
        if "product_source" in data and data["product_source"] != branch.product_source:
            raise DomainError(
                "版本线产品来源创建后不能修改",
                code="VERSION_BRANCH_PRODUCT_IMMUTABLE",
                status_code=409,
            )
        if "custom_product_id" in data and data["custom_product_id"] != branch.custom_product_id:
            raise DomainError(
                "版本线所属产品创建后不能修改",
                code="VERSION_BRANCH_PRODUCT_IMMUTABLE",
                status_code=409,
            )
        if "base_version_id" in data and data["base_version_id"] != branch.base_version_id:
            raise DomainError(
                "版本线来源版本创建后不能修改",
                code="VERSION_BRANCH_BASE_IMMUTABLE",
                status_code=409,
            )
        before = branch_snapshot(branch)
        name = cls._clean(data.get("name", branch.name))
        if not name:
            raise DomainError("请输入版本线名称", code="BRANCH_NAME_REQUIRED")
        if cls._branch_name_exists(
            branch_type=branch.branch_type,
            product_source=branch.product_source,
            product_archive_id=branch.product_archive_id,
            custom_product_id=branch.custom_product_id,
            base_version_id=branch.base_version_id,
            name=name,
            material_area=branch.material_area,
            exclude_id=branch.pk,
        ):
            raise cls._branch_name_conflict(branch.branch_type)
        branch.name = name
        try:
            branch.save(update_fields=["name", "updated_at"])
        except IntegrityError as exc:
            raise cls._branch_name_conflict(branch.branch_type) from exc
        record_audit_change(
            request,
            object_type="version_branch",
            object_id=branch.pk,
            action="rename",
            summary=branch.name,
            before=before,
            after=branch_snapshot(branch),
        )
        return branch

    @classmethod
    @transaction.atomic
    def deactivate_branch(cls, *, branch, request):
        branch = lock_branch(branch.pk)
        require_branch_write(request, branch)
        cls._ensure_local_root(branch)
        cls._ensure_active(branch)
        cls._ensure_product_mutable(branch)
        if branch.child_branches.filter(status=VersionBranch.STATUS_ACTIVE, deleted_at__isnull=True).exists():
            raise DomainError(
                "请先逐级停用活动子分支",
                code="VERSION_BRANCH_HAS_ACTIVE_CHILDREN",
                status_code=409,
            )
        before = branch_snapshot(branch)
        branch.status = VersionBranch.STATUS_INACTIVE
        branch.save(update_fields=["status", "updated_at"])
        record_audit_change(
            request,
            object_type="version_branch",
            object_id=branch.pk,
            action="deactivate",
            summary=branch.name,
            before=before,
            after=branch_snapshot(branch),
        )

    @classmethod
    @transaction.atomic
    def reactivate_branch(cls, *, branch, request):
        branch = lock_branch(branch.pk)
        require_branch_write(request, branch)
        if branch.status == VersionBranch.STATUS_ACTIVE:
            raise DomainError(
                "版本线已经处于启用状态",
                code="VERSION_BRANCH_ALREADY_ACTIVE",
                status_code=409,
            )
        cls._ensure_product_mutable(branch)
        if branch.branch_type != VersionBranch.TYPE_MAIN:
            if branch.parent_branch is None or branch.parent_branch.status != VersionBranch.STATUS_ACTIVE:
                raise DomainError(
                    "请先恢复父级版本线",
                    code="VERSION_BRANCH_PARENT_INACTIVE",
                    status_code=409,
                )
            if (
                branch.base_version is None
                or branch.base_version.deleted_at is not None
                or branch.base_version.branch_id != branch.parent_branch_id
            ):
                raise DomainError(
                    "来源版本不存在或不再属于父级版本线",
                    code="BASE_VERSION_NOT_FOUND",
                    status_code=409,
                )
        if cls._branch_name_exists(
            branch_type=branch.branch_type,
            product_source=branch.product_source,
            product_archive_id=branch.product_archive_id,
            custom_product_id=branch.custom_product_id,
            base_version_id=branch.base_version_id,
            name=branch.name,
            material_area=branch.material_area,
            exclude_id=branch.pk,
        ):
            raise cls._branch_name_conflict(branch.branch_type, reactivating=True)
        before = branch_snapshot(branch)
        branch.status = VersionBranch.STATUS_ACTIVE
        try:
            branch.save(update_fields=["status", "updated_at"])
        except IntegrityError as exc:
            raise cls._branch_name_conflict(branch.branch_type, reactivating=True) from exc
        record_audit_change(
            request,
            object_type="version_branch",
            object_id=branch.pk,
            action="activate",
            summary=branch.name,
            before=before,
            after=branch_snapshot(branch),
        )
        return branch

    @classmethod
    def delete_main(cls, *, branch, request):
        return cls.delete_branch(branch=branch, request=request, main_only=True)

    @classmethod
    @transaction.atomic
    def delete_branch(cls, *, branch, request, main_only=False):
        branch = lock_branch(branch.pk)
        require_branch_write(request, branch)
        cls._ensure_local_root(branch)
        is_main = branch.branch_type == VersionBranch.TYPE_MAIN
        if main_only and not is_main:
            raise DomainError("仅支持删除主干", code="VERSION_MAIN_REQUIRED", status_code=400)
        label = "主干" if is_main else "分支"
        conflict_code = "VERSION_MAIN_DELETE_CONFLICT" if is_main else "VERSION_BRANCH_DELETE_CONFLICT"
        cls._ensure_product_mutable(branch)
        rows = list(VersionBranch.objects.filter(deleted_at__isnull=True).values(
            "id", "parent_branch_id", "base_version_id", "branch_type", "default_main_kind",
            "product_source", "product_archive_id", "custom_product_id",
        ))
        by_id = {row["id"]: row for row in rows}
        children = {}
        for row in rows:
            children.setdefault(row["parent_branch_id"], []).append(row["id"])
        pending, identities = [branch.pk], set()
        while pending:
            identity = pending.pop()
            if identity in identities:
                raise DomainError(f"{label}层级存在循环", code=conflict_code, status_code=409)
            identities.add(identity)
            pending.extend(children.get(identity, ()))
        bases = {row["id"]: row for row in VersionLog.objects.filter(
            pk__in=[by_id[identity]["base_version_id"] for identity in identities if identity != branch.pk],
        ).values("id", "branch_id", "deleted_at")}
        for identity in identities - {branch.pk}:
            row = by_id[identity]
            base = bases.get(row["base_version_id"])
            if (
                row["branch_type"] not in {VersionBranch.TYPE_ITERATING, VersionBranch.TYPE_FROZEN}
                or row["default_main_kind"] is not None
                or any(row[key] != getattr(branch, key) for key in ("product_source", "product_archive_id", "custom_product_id"))
                or base is None or base["deleted_at"] is not None
                or base["branch_id"] != row["parent_branch_id"]
            ):
                raise DomainError(f"{label}层级或来源关系异常", code=conflict_code, status_code=409)
        all_version_ids = VersionLog.objects.filter(branch_id__in=identities).values("pk")
        if VersionBranch.objects.filter(deleted_at__isnull=True).exclude(pk__in=identities).filter(
            Q(parent_branch_id__in=identities) | Q(base_version_id__in=all_version_ids),
        ).exists():
            raise DomainError(f"{label}内容被其他版本线引用", code=conflict_code, status_code=409)
        branches = list(VersionBranch.objects.select_for_update(of=("self",)).filter(
            pk__in=identities, deleted_at__isnull=True,
        ).select_related("parent_branch", "base_version", "custom_product__tree").order_by("pk"))
        versions = list(VersionLog.objects.select_for_update(of=("self",)).filter(
            branch_id__in=identities, deleted_at__isnull=True,
        ).select_related("branch", "branch__custom_product__tree").prefetch_related(
            "verifications", "requirement_links__requirement", "attachment_links__attachment",
        ).order_by("pk"))
        now = timezone.now()
        for item in versions:
            before = version_snapshot(item)
            item.deleted_at = now
            item.updated_by_user_id = actor_id(request)
            item.save(update_fields=["deleted_at", "updated_by_user_id", "updated_at"])
            record_audit_change(request, object_type="version", object_id=item.pk, action="delete",
                                summary=item.version_label, before=before)
        for item in branches:
            before = branch_snapshot(item)
            item.deleted_at = now
            item.save(update_fields=["deleted_at", "updated_at"])
            record_audit_change(request, object_type="version_branch", object_id=item.pk, action="delete",
                                summary=item.name, before=before)
        from ..attachments.retention import VersionAttachmentRetentionService
        VersionAttachmentRetentionService.reconcile()
        return {"ok": True, "deleted": True, "mainBranchId" if is_main else "branchId": branch.pk,
                "deletedBranchCount": len(branches), "deletedVersionCount": len(versions)}

    @classmethod
    def _relations(cls, version, data, request):
        product_context = {"request": request}
        software_ids = data.pop("softwareDefectIds", None)
        if software_ids is not None:
            from ..software_defects.models import SoftwareDefect
            from ..software_defects.scopes import software_defect_matches_product
            from ..access.permission_service import scope_software_defect_queryset
            requested = set(software_ids)
            links = VersionRequirement.objects.filter(version_log=version, software_defect__isnull=False)
            existing = set(links.values_list("software_defect_id", flat=True))
            additions = requested - existing
            defects = list(scope_software_defect_queryset(raw_request(request), SoftwareDefect.objects.select_for_update().filter(pk__in=additions, deleted_at__isnull=True).order_by("pk")))
            if len(defects) != len(additions) or any(not software_defect_matches_product(item, version.branch, context=product_context) for item in defects):
                raise DomainError("关联软件需求不存在或产品范围不匹配", code="INVALID_VERSION_REQUIREMENTS", status_code=409)
            links.exclude(software_defect_id__in=requested).delete()
            for defect in defects:
                VersionRequirement.objects.create(version_log=version, software_defect=defect, relation_type="包含", created_by_user_id=actor_id(request))
        requirement_ids = data.pop("requirementIds", None)
        if requirement_ids is None:
            return
        requested_ids = list(dict.fromkeys(requirement_ids))
        existing_ids = set(
            VersionRequirement.objects.filter(version_log=version).values_list("requirement_id", flat=True)
        )
        new_requirement_ids = set(requested_ids) - existing_ids
        requirements = {
            item.pk: item
            for item in DevelopmentRequirement.objects.select_for_update().filter(
                pk__in=new_requirement_ids,
                deleted_at__isnull=True,
            )
        }
        if len(requirements) != len(new_requirement_ids):
            raise DomainError("关联硬件需求不存在或已删除", code="INVALID_VERSION_REQUIREMENTS")
        for requirement_id in new_requirement_ids:
            requirement = requirements[requirement_id]
            from ..requirements.scopes import requirement_matches_product

            if not requirement_matches_product(requirement, version.branch, context=product_context):
                raise DomainError(
                    "只能关联当前产品范围内的硬件需求",
                    code="VERSION_REQUIREMENT_PRODUCT_MISMATCH",
                    status_code=409,
                )

        VersionRequirement.objects.filter(version_log=version, requirement__isnull=False).exclude(
            requirement_id__in=requested_ids,
        ).delete()
        for requirement_id in requested_ids:
            if requirement_id in existing_ids:
                continue
            VersionRequirement.objects.create(
                version_log=version,
                requirement=requirements[requirement_id],
                relation_type="包含",
                created_by_user_id=actor_id(request),
            )

    @classmethod
    @transaction.atomic
    def create(cls, *, data, request):
        branch_id = data.pop("branch_id", None)
        relation_data = {key: data.pop(key) for key in ("requirementIds", "softwareDefectIds") if key in data}
        if not branch_id:
            raise DomainError("请选择版本线", code="VERSION_BRANCH_REQUIRED")
        branch = lock_branch(branch_id)
        check_material_area(branch.material_area, getattr(request, "data", {}))
        require_branch_write(request, branch)
        cls._ensure_active(branch)
        cls._ensure_product_mutable(branch)
        if branch.branch_type == VersionBranch.TYPE_FROZEN:
            raise DomainError(
                "不迭代分支不能新增版本",
                code="VERSION_BRANCH_FROZEN",
                status_code=409,
            )

        version_label = cls._version_label(data.get("version_label"))
        if VersionLog.objects.filter(branch=branch, version_label=version_label).exists():
            raise DomainError(
                "当前版本线下已存在相同版本号",
                code="VERSION_LABEL_EXISTS",
                status_code=409,
            )
        data["version_label"] = version_label
        data["branch"] = branch
        data["version_type"] = (
            VersionLog.TYPE_MAIN
            if branch.branch_type == VersionBranch.TYPE_MAIN
            else VersionLog.TYPE_BRANCH
        )
        data.setdefault("log_no", public_no("V"))
        data["created_by_user_id"] = actor_id(request)
        data["updated_by_user_id"] = actor_id(request)
        data.setdefault("author_name_snapshot", actor_name(request))
        try:
            with transaction.atomic():
                version = VersionLog.objects.create(**data)
        except IntegrityError as exc:
            raise DomainError(
                "当前版本线下已存在相同版本号",
                code="VERSION_LABEL_EXISTS",
                status_code=409,
            ) from exc
        cls._relations(version, relation_data, request)
        record_audit_change(
            request,
            object_type="version",
            object_id=version.pk,
            action="create",
            summary=version.version_label,
            after=version_snapshot(version),
        )
        from ..attachments.retention import VersionAttachmentRetentionService

        VersionAttachmentRetentionService.reconcile()
        return version

    @classmethod
    @transaction.atomic
    def update(cls, *, version, data, request):
        from .verification import VersionVerificationService

        version = VersionVerificationService.lock(version.pk)
        branch = version.branch
        check_material_area(branch.material_area, getattr(request, "data", {}))
        require_branch_write(request, branch)
        cls._ensure_active(branch)
        cls._ensure_product_mutable(branch)
        if branch.branch_type == VersionBranch.TYPE_FROZEN:
            raise DomainError(
                "不迭代分支不能维护版本",
                code="VERSION_BRANCH_FROZEN",
                status_code=409,
            )
        if "branch_id" in data and data.pop("branch_id") != version.branch_id:
            raise DomainError(
                "版本创建后不能切换版本线",
                code="VERSION_BRANCH_IMMUTABLE",
                status_code=409,
            )

        before = version_snapshot(version)
        relation_data = {key: data.pop(key) for key in ("requirementIds", "softwareDefectIds") if key in data}
        if "version_label" in data:
            data["version_label"] = cls._version_label(data["version_label"])
            if VersionLog.objects.filter(
                branch=branch,
                version_label=data["version_label"],
            ).exclude(pk=version.pk).exists():
                raise DomainError(
                    "当前版本线下已存在相同版本号",
                    code="VERSION_LABEL_EXISTS",
                    status_code=409,
                )
        data["version_type"] = (
            VersionLog.TYPE_MAIN
            if branch.branch_type == VersionBranch.TYPE_MAIN
            else VersionLog.TYPE_BRANCH
        )
        version.updated_by_user_id = actor_id(request)
        for key, value in data.items():
            setattr(version, key, value)
        try:
            with transaction.atomic():
                version.save()
        except IntegrityError as exc:
            raise DomainError(
                "当前版本线下已存在相同版本号",
                code="VERSION_LABEL_EXISTS",
                status_code=409,
            ) from exc
        cls._relations(version, relation_data, request)
        after = version_snapshot(version)
        requirements_changed = {item["id"] for item in before["requirements"]} != {item["id"] for item in after["requirements"]}
        if requirements_changed or any(before[key] != after[key] for key in ("initialRequirement", "updates")):
            VersionVerificationService.reset_locked(version, request=request)
        record_audit_change(
            request,
            object_type="version",
            object_id=version.pk,
            action="update",
            summary=version.version_label,
            before=before,
            after=version_snapshot(version),
        )
        from ..attachments.retention import VersionAttachmentRetentionService

        VersionAttachmentRetentionService.reconcile()
        return version

    @classmethod
    @transaction.atomic
    def delete(cls, *, version, request):
        from .verification import VersionVerificationService

        version = VersionVerificationService.lock(version.pk)
        require_branch_write(request, version.branch)
        cls._ensure_active(version.branch)
        cls._ensure_product_mutable(version.branch)
        if version.based_branches.filter(deleted_at__isnull=True).exists():
            raise DomainError(
                "该版本是其他版本线的来源，不能删除",
                code="VERSION_IS_BRANCH_BASE",
                status_code=409,
            )
        before = version_snapshot(version)
        version.deleted_at = timezone.now()
        version.updated_by_user_id = actor_id(request)
        version.save(update_fields=["deleted_at", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request,
            object_type="version",
            object_id=version.pk,
            action="delete",
            summary=version.version_label,
            before=before,
        )
        from ..attachments.retention import VersionAttachmentRetentionService

        VersionAttachmentRetentionService.reconcile()
