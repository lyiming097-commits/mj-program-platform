"""Apply content ACL to audit snapshots, including unlinked/purged files."""
from django.db.models import Q

from ..versions.main_access import branch_kinds, main_access, is_system_admin
from ..versions.models import VersionLog
from ..attachments.models import VersionAttachment, DevelopmentMaterialWorkspace, DevelopmentMaterialFolder, DevelopmentMaterialAttachment
from .models import AuditLog


def scope_audits(request, queryset):
    kinds = branch_kinds(request)
    access = main_access(request)
    blocked_workspaces = set(DevelopmentMaterialWorkspace.objects.filter(definition__isnull=False).exclude(
        definition_id__in=[key for key, flags in access.items() if flags.get("read")]).values_list("pk", flat=True))
    blocked_folders = set(DevelopmentMaterialFolder.objects.filter(workspace_id__in=blocked_workspaces).values_list("pk", flat=True))
    blocked_branches = {identity for identity, kind in kinds.items()
                        if kind and not access.get(kind, {}).get("read", False)}
    versions = dict(VersionLog.objects.values_list("pk", "branch_id"))
    blocked_versions = {identity for identity, branch in versions.items() if branch in blocked_branches}
    blocked_attachments = {str(identity) for identity in VersionAttachment.objects.filter(
        version_log_id__in=blocked_versions, attachment_id__isnull=False,
    ).values_list("attachment_id", flat=True)}
    blocked_attachments.update(str(value) for value in DevelopmentMaterialAttachment.objects.filter(workspace_id__in=blocked_workspaces).values_list("attachment_id", flat=True))
    # Link-change snapshots retain the IDs after unlinking or physical file cleanup.
    hidden_audits = set()
    for event in AuditLog.objects.filter(object_type__in=("attachment", "version", "version_branch")).values(
        "pk", "object_type", "object_id", "before_values", "after_values",
    ).iterator():
        hidden = False
        for snapshot in (event["before_values"], event["after_values"]):
            if not isinstance(snapshot, dict):
                continue
            branch = snapshot.get("branch")
            if event["object_type"] == "version" and isinstance(branch, dict):
                hidden |= branch.get("id") in blocked_branches
            for link in snapshot.get("links", []):
                if isinstance(link, dict) and link.get("type") == "version":
                    identity = link.get("id")
                    if identity not in versions or identity in blocked_versions:
                        blocked_attachments.add(event["object_id"])
                        hidden = True
        if hidden:
            hidden_audits.add(event["pk"])

    def contains_blocked_attachment(value):
        if isinstance(value, list):
            return any(contains_blocked_attachment(item) for item in value)
        if not isinstance(value, dict):
            return False
        # File-manager and migration snapshots identify shared content explicitly;
        # their record IDs refer to associations, not to the Attachment itself.
        if str(value.get("attachmentId")) in blocked_attachments:
            return True
        if value.get("collectionId") in blocked_workspaces or value.get("workspaceId") in blocked_workspaces:
            return True
        if value.get("definitionId") and not access.get(value["definitionId"], {}).get("read", False):
            return True
        attachments = value.get("attachments", [])
        if isinstance(attachments, list) and any(
            isinstance(item, dict) and str(item.get("id")) in blocked_attachments for item in attachments
        ):
            return True
        return any(contains_blocked_attachment(item) for item in value.values() if isinstance(item, (list, dict)))

    # Other business snapshots can contain the names of shared protected files.
    for event in queryset.values("pk", "object_type", "before_values", "after_values").iterator():
        if event["object_type"] == "material_definition":
            continue  # Configuration metadata is authorized separately below.
        if contains_blocked_attachment(event["before_values"]) or contains_blocked_attachment(event["after_values"]):
            hidden_audits.add(event["pk"])
    from ..access.permission_service import scope_project_queryset
    from ..projects.models import DevelopmentProject, ProjectWeeklyReport
    visible_projects = scope_project_queryset(request, DevelopmentProject.objects.filter(deleted_at__isnull=True))
    visible_reports = [str(identity) for identity in ProjectWeeklyReport.objects.filter(project__in=visible_projects).values_list("pk", flat=True)]
    queryset = queryset.exclude(Q(object_type="project_weekly_report") & ~Q(object_id__in=visible_reports))
    from ..projects.models import ProjectComment
    visible_comments = [str(identity) for identity in ProjectComment.objects.filter(project__in=visible_projects).values_list("pk", flat=True)]
    queryset = queryset.exclude(Q(object_type="project_comment") & ~Q(object_id__in=visible_comments))
    result = queryset.exclude(
        Q(object_type="version_branch", object_id__in=[str(value) for value in blocked_branches])
        | Q(object_type="version", object_id__in=[str(value) for value in blocked_versions])
        | Q(object_type="attachment", object_id__in=blocked_attachments)
        | Q(pk__in=hidden_audits)
        | (Q(object_type="version_branch") & ~Q(object_id__in=[str(value) for value in kinds]))
        | (Q(object_type="version") & ~Q(object_id__in=[str(value) for value in versions]))
        | Q(object_type__in=("material_collection", "development_material_file"), object_id__in=[str(value) for value in blocked_workspaces])
        | Q(object_type="development_material_folder", object_id__in=[str(value) for value in blocked_folders])
    )
    if not any(flags.get("manage") for flags in access.values()) and not is_system_admin(request):
        result = result.exclude(object_type="material_definition")
    if not is_system_admin(request):
        configurable = [kind for kind, flags in access.items() if flags["manage"]]
        if configurable:
            configurable.append("default_mains")
        result = result.exclude(Q(object_type="version_main_permission") & ~Q(object_id__in=configurable))
    return result
