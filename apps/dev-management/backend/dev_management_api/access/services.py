from __future__ import annotations

from django.db import transaction

from .models import AppConfigurationRevision, AppUserPreference
from ..shared.exceptions import DomainError
from ..shared.integrations.org_client import get_auth_organization_snapshot
from ..shared.services import actor_context
from .permission_service import list_app_permission_rules, replace_app_permission_rules
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import permission_rules_snapshot


class AccessService:
    configuration_key = "permissions"

    @classmethod
    def snapshot(cls):
        with transaction.atomic():
            revision, _ = AppConfigurationRevision.objects.select_for_update().get_or_create(
                key=cls.configuration_key,
            )
            items = list_app_permission_rules()
            return {"items": items, "revision": str(revision.revision)}

    @classmethod
    def replace(
        cls,
        *,
        items,
        actor_user_id: str,
        request,
        expected_revision: str,
        expected_org_revision: int,
    ):
        departments, employees, org_revision = get_auth_organization_snapshot()
        if expected_org_revision != org_revision:
            raise DomainError("组织架构已发生变化，请刷新后重试", code="ORG_REVISION_CONFLICT", status_code=409)
        with transaction.atomic():
            state, _ = AppConfigurationRevision.objects.select_for_update().get_or_create(
                key=cls.configuration_key,
            )
            if str(state.revision) != str(expected_revision):
                raise DomainError("权限配置已发生变化，请刷新后重试", code="REVISION_CONFLICT", status_code=409)
            before = permission_rules_snapshot(list_app_permission_rules())
            saved = replace_app_permission_rules(
                items,
                departments=departments,
                employees=employees,
                actor_user_id=actor_user_id,
            )
            state.revision += 1
            state.save(update_fields=["revision", "updated_at"])
            record_audit_change(
                request,
                object_type="permission_configuration",
                object_id=cls.configuration_key,
                action="replace",
                summary=f"{len(saved)} 条权限规则",
                before=before,
                after=permission_rules_snapshot(saved),
            )
            return {"items": saved, "revision": str(state.revision), "orgRevision": org_revision}


class CanvasPreferenceService:
    @staticmethod
    def user_id(request) -> str:
        context = actor_context(request)
        return context["actor_user_id"] or context["subject_user_id"]

    @staticmethod
    def values(preference: AppUserPreference) -> dict:
        return {
            "backgroundGray": preference.canvas_background_gray,
            "showGrid": preference.canvas_grid_enabled,
        }

    @classmethod
    def snapshot(cls, request) -> dict:
        preference, _created = AppUserPreference.objects.get_or_create(user_id=cls.user_id(request))
        return {
            "revision": str(preference.revision),
            "canvasAppearance": cls.values(preference),
            "updatedAt": preference.updated_at.isoformat() if preference.updated_at else "",
        }

    @classmethod
    @transaction.atomic
    def update(cls, *, values: dict, expected_revision: str, request) -> dict:
        preference, _created = AppUserPreference.objects.select_for_update().get_or_create(
            user_id=cls.user_id(request),
        )
        if str(preference.revision) != str(expected_revision):
            raise DomainError("画板偏好已发生变化，请刷新后重试", code="REVISION_CONFLICT", status_code=409)

        background_gray = int(values["backgroundGray"])
        show_grid = bool(values["showGrid"])
        if (
            preference.canvas_background_gray != background_gray
            or preference.canvas_grid_enabled != show_grid
        ):
            preference.canvas_background_gray = background_gray
            preference.canvas_grid_enabled = show_grid
            preference.revision += 1
            preference.save(update_fields=[
                "canvas_background_gray",
                "canvas_grid_enabled",
                "revision",
                "updated_at",
            ])
        return cls.snapshot(request)


class RequirementTreePreferenceService:
    @classmethod
    def values(cls, preference):
        saved = preference.requirement_tree_settings or {}
        return {
            kind: {
                "pruneAfterFilter": saved.get(kind, {}).get("pruneAfterFilter", True),
                "expandAfterFilter": saved.get(kind, {}).get("expandAfterFilter", True),
                "selectDefaultStages": saved.get(kind, {}).get("selectDefaultStages", False),
            }
            for kind in ("hardware", "software")
        }

    @classmethod
    def snapshot(cls, request):
        preference, _ = AppUserPreference.objects.get_or_create(user_id=CanvasPreferenceService.user_id(request))
        return {"revision": str(preference.revision), "requirementTreeSettings": cls.values(preference)}

    @classmethod
    @transaction.atomic
    def update(cls, *, kind, values, expected_revision, request):
        preference, _ = AppUserPreference.objects.select_for_update().get_or_create(user_id=CanvasPreferenceService.user_id(request))
        if str(preference.revision) != str(expected_revision):
            raise DomainError("用户偏好已发生变化，请重试", code="REVISION_CONFLICT", status_code=409)
        settings = cls.values(preference)
        next_settings = {**settings[kind], **values}
        if settings[kind] != next_settings:
            settings[kind] = next_settings
            preference.requirement_tree_settings = settings
            preference.revision += 1
            preference.save(update_fields=["requirement_tree_settings", "revision", "updated_at"])
        return {"revision": str(preference.revision), "requirementTreeSettings": cls.values(preference)}
