from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID


SENSITIVE_KEY_PARTS = (
    "authorization",
    "cookie",
    "password",
    "secret",
    "storagekey",
    "token",
)


def _is_sensitive_key(key) -> bool:
    normalized = "".join(character for character in str(key or "").lower() if character.isalnum())
    return any(part in normalized for part in SENSITIVE_KEY_PARTS)


def normalize_audit_value(value):
    if isinstance(value, dict):
        return {
            str(key): "[已隐藏]" if _is_sensitive_key(key) else normalize_audit_value(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [normalize_audit_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return [normalize_audit_value(item) for item in sorted(value, key=lambda item: str(item))]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _ref(identifier, label="", **extra):
    if not identifier:
        return None
    result = {"id": identifier, "label": str(label or identifier)}
    result.update({key: value for key, value in extra.items() if value not in (None, "")})
    return result


def _refs(rows):
    return [item for item in rows if item is not None]


def _custom_path(node):
    if node is None:
        return []
    from ..catalogs.custom_product_service import custom_node_path_payload

    return custom_node_path_payload(node)


def requirement_snapshot(item) -> dict:
    from ..requirements.development_periods import format_development_period

    custom_node = getattr(item, "custom_scope_node", None)
    return normalize_audit_value({
        "requirementNo": item.requirement_no,
        "title": item.title,
        "customer": _ref(item.customer_external_id, item.customer_name_snapshot),
        "productArchiveId": item.product_archive_id,
        "productSource": item.product_source,
        "customTreeId": custom_node.tree_id if custom_node is not None else None,
        "customScopeNodeId": item.custom_scope_node_id,
        "productPath": _custom_path(custom_node),
        "productScopeLevel": item.product_scope_level,
        "productDomain": item.product_domain_name,
        "productCategoryA": item.product_category_a_name,
        "productCategoryB": item.product_category_b_name,
        "levelFour": item.product_level_four_name,
        "product": _ref(
            item.product_archive_id or item.custom_scope_node_id,
            item.product_name_snapshot,
            kingdeeCode=item.product_kingdee_code_snapshot,
        ),
        "requirementType": item.source,
        "owner": _ref(item.owner_user_id, item.owner_name_snapshot),
        "priority": item.priority,
        "stage": item.stage,
        "rejectionReason": item.rejection_reason,
        "score": item.score,
        "valueScore": item.value_score,
        "effortScore": item.effort_score,
        "riskScore": item.risk_score,
        "createdDate": item.created_date,
        "targetDate": item.target_date,
        "developmentMonth": format_development_period(
            item.development_year,
            item.development_month,
        ),
        "summary": item.summary,
        "acceptanceCriteria": item.acceptance_criteria,
        "extension": item.extension,
        "attachments": _refs(
            _ref(link.attachment_id, link.attachment.original_name)
            for link in item.attachment_links.select_related("attachment").order_by("sort_order", "id")
            if link.attachment.deleted_at is None
        ),
        "projects": _refs(
            _ref(
                link.project_id,
                link.project.name,
                number=link.project.project_no,
                manual=True,
                inherited=False,
                conversion=link.is_conversion,
            )
            for link in item.project_links.select_related("project").order_by("id")
            if link.project.deleted_at is None
        ),
    })


def software_defect_snapshot(item) -> dict:
    from ..requirements.development_periods import format_development_period

    node = getattr(item, "custom_scope_node", None)
    if item.product_source == "archive":
        product_path = [
            {"kind": kind, "name": name, **({"id": item.product_archive_id} if kind == "product" else {})}
            for kind, name in (
                ("productDomain", item.product_domain_name),
                ("categoryA", item.product_category_a_name),
                ("categoryB", item.product_category_b_name),
                ("product", item.product_name_snapshot),
            )
            if str(name or "").strip() and (kind != "product" or item.product_archive_id)
        ]
    else:
        product_path = _custom_path(node)
    return normalize_audit_value({
        "defectNo": item.defect_no,
        "title": item.title,
        "customer": _ref(item.customer_external_id, item.customer_name_snapshot),
        "productSource": item.product_source,
        "productArchiveId": item.product_archive_id,
        "customTreeId": node.tree_id if node is not None else None,
        "customScopeNodeId": item.custom_scope_node_id,
        "productPath": product_path,
        "productScopeLevel": item.product_scope_level,
        "productDomain": item.product_domain_name,
        "productCategoryA": item.product_category_a_name,
        "productCategoryB": item.product_category_b_name,
        "product": _ref(
            item.product_archive_id or item.custom_scope_node_id,
            item.product_name_snapshot or getattr(node, "name", ""),
            kingdeeCode=item.product_kingdee_code_snapshot or getattr(node, "internal_code", ""),
        ),
        "defectType": item.defect_type,
        "owner": _ref(item.owner_user_id, item.owner_name_snapshot),
        "priority": item.priority,
        "stage": item.stage,
        "score": item.score,
        "valueScore": item.value_score,
        "effortScore": item.effort_score,
        "riskScore": item.risk_score,
        "createdDate": item.created_date,
        "targetDate": item.target_date,
        "developmentMonth": format_development_period(
            item.development_year, item.development_month,
        ),
        "summary": item.summary,
        "acceptanceCriteria": item.acceptance_criteria,
        "extension": item.extension,
        "attachments": _refs(
            _ref(link.attachment_id, link.attachment.original_name)
            for link in item.attachment_links.select_related("attachment").order_by("sort_order", "id")
            if link.attachment.deleted_at is None
        ),
        "projects": _refs(
            _ref(
                link.project_id,
                link.project.name,
                number=link.project.project_no,
                manual=True,
                inherited=False,
                conversion=link.is_conversion,
            )
            for link in item.project_links.select_related("project").order_by("id")
            if link.project.deleted_at is None
        ),
    })


def stage_snapshot(stage) -> dict:
    return normalize_audit_value({
        "stageKey": stage.stage_key,
        "name": stage.name,
        "sequenceNo": stage.sequence_no,
        "lifecyclePeriod": stage.lifecycle_period,
        "estimatedDays": stage.estimated_days,
        "owner": _ref(stage.owner_user_id, stage.owner_name_snapshot),
        "status": stage.status,
        "gateStatus": stage.gate_status,
        "gateNote": stage.gate_note,
        "plannedStartDate": stage.planned_start_date,
        "plannedDueDate": stage.planned_due_date,
        "plannedDueManual": stage.planned_due_manual,
        "actualStartDate": stage.actual_start_date,
        "actualEndDate": stage.actual_end_date,
    })


def output_snapshot(output) -> dict:
    return normalize_audit_value({
        "project": _ref(
            output.project_stage.project_id,
            output.project_stage.project.name,
            number=output.project_stage.project.project_no,
        ),
        "stage": _ref(output.project_stage_id, output.project_stage.name),
        "outputKey": output.output_key,
        "name": output.name,
        "sortOrder": output.sort_order,
        "required": output.is_required,
        "result": output.result_text,
        "submittedByUserId": output.submitted_by_user_id,
        "submittedAt": output.submitted_at,
        "attachments": _refs(
            _ref(link.attachment_id, link.attachment.original_name)
            for link in output.attachment_links.select_related("attachment").order_by("sort_order", "id")
            if link.attachment.deleted_at is None
        ),
        "links": [
            {
                "id": link.pk,
                "name": link.name,
                "url": link.url,
                "sortOrder": link.sort_order,
            }
            for link in output.links.order_by("sort_order", "id")
        ],
    })


def project_snapshot(project) -> dict:
    from ..projects.products import project_products_payload
    stages = list(project.stages.order_by("sequence_no", "id"))
    custom_product = getattr(project, "custom_product", None)
    return normalize_audit_value({
        "projectNo": project.project_no,
        "name": project.name,
        "projectType": project.project_type,
        "template": _ref(project.template_id, getattr(project.template, "template_key", ""), revision=project.template_revision),
        "customer": _ref(project.customer_external_id, project.customer_name_snapshot),
        "productArchiveId": project.product_archive_id,
        "products": project_products_payload(project),
        "productSource": project.product_source,
        "customTreeId": custom_product.tree_id if custom_product is not None else None,
        "customProductId": project.custom_product_id,
        "productPath": _custom_path(custom_product),
        "productDomain": project.product_domain_name,
        "productCategoryA": project.product_category_a_name,
        "productCategoryB": project.product_category_b_name,
        "product": _ref(
            project.product_archive_id or project.custom_product_id,
            project.product_name_snapshot,
            kingdeeCode=project.product_kingdee_code_snapshot,
        ),
        "owner": _ref(project.owner_user_id, project.owner_name_snapshot),
        "status": project.status,
        "currentStage": _ref(project.current_stage_id, getattr(project.current_stage, "name", "")),
        "progress": project.progress,
        "risk": project.risk_level,
        "startDate": project.start_date,
        "dueDate": project.due_date,
        "summary": project.summary,
        "extension": project.extension,
        "participants": _refs(
            _ref(row.user_id, row.user_name_snapshot, owner=row.user_id == project.owner_user_id)
            for row in project.participants.order_by("created_at", "id")
        ),
        "requirements": _refs(
            _ref(
                link.requirement_id,
                link.requirement.title,
                number=link.requirement.requirement_no,
                relation=link.relation_type,
                manual=True,
                inherited=False,
                conversion=link.is_conversion,
            )
            for link in project.requirement_links.select_related("requirement").order_by("id")
        ),
        "softwareDefects": _refs(
            _ref(
                link.software_defect_id,
                link.software_defect.title,
                number=link.software_defect.defect_no,
                relation=link.relation_type,
                manual=True,
                inherited=False,
                conversion=link.is_conversion,
            )
            for link in project.software_defect_links.select_related("software_defect").order_by("id")
        ),
        "stages": [
            {"id": stage.pk, **stage_snapshot(stage)}
            for stage in stages
        ],
    })


def task_snapshot(task) -> dict:
    return normalize_audit_value({
        "taskNo": task.task_no,
        "taskGroupId": task.task_group_id,
        "project": _ref(task.project_id, task.project.name, number=task.project.project_no),
        "stage": _ref(task.project_stage_id, task.project_stage.name),
        "templateKey": task.template_key,
        "name": task.name,
        "description": task.description,
        "detail": task.detail_content,
        "fixed": task.is_fixed,
        "sortOrder": task.sort_order,
        "assignee": _ref(task.assignee_user_id, task.assignee_name_snapshot, departmentId=task.assignee_department_id),
        "status": task.status,
        "risk": task.risk_level,
        "progress": task.progress_text,
        "dueDate": task.due_date,
        "completedAt": task.completed_at,
        "completedByUserId": task.completed_by_user_id,
        "extension": task.extension,
        "requirements": _refs(
            _ref((link.requirement or link.software_defect).pk, (link.requirement or link.software_defect).title,
                 number=link.requirement.requirement_no if link.requirement_id else link.software_defect.defect_no,
                 kind="hardware" if link.requirement_id else "software", relation=link.relation_type)
            for link in task.requirement_links.select_related("requirement", "software_defect").order_by("id")
        ),
        "attachments": _refs(
            _ref(link.attachment_id, link.attachment.original_name)
            for link in task.attachment_links.select_related("attachment").order_by("sort_order", "id")
            if link.attachment.deleted_at is None
        ),
    })


def template_snapshot(template) -> dict:
    stages = []
    for stage in template.stages.prefetch_related("tasks", "outputs").order_by("sequence_no", "id"):
        stages.append({
            "id": stage.pk,
            "stageKey": stage.stage_key,
            "name": stage.name,
            "sequenceNo": stage.sequence_no,
            "lifecyclePeriod": stage.lifecycle_period,
            "estimatedDays": stage.estimated_days,
            "active": stage.is_active,
            "tasks": [
                {
                    "id": task.pk,
                    "taskKey": task.task_key,
                    "name": task.name,
                    "description": task.description,
                    "fixed": task.is_fixed,
                    "sortOrder": task.sort_order,
                }
                for task in stage.tasks.order_by("sort_order", "id")
            ],
            "outputs": [
                {
                    "id": output.pk,
                    "outputKey": output.output_key,
                    "name": output.name,
                    "required": output.is_required,
                    "sortOrder": output.sort_order,
                }
                for output in stage.outputs.order_by("sort_order", "id")
            ],
        })
    return normalize_audit_value({
        "templateKey": template.template_key,
        "projectType": template.project_type,
        "revision": template.revision,
        "description": template.description,
        "active": template.is_active,
        "stages": stages,
    })


def branch_snapshot(branch) -> dict:
    custom_product = getattr(branch, "custom_product", None)
    return normalize_audit_value({
        "materialArea": branch.material_area,
        "branchNo": branch.branch_no,
        "deletedAt": branch.deleted_at,
        "name": branch.name,
        "branchType": branch.branch_type,
        "productArchiveId": branch.product_archive_id,
        "productSource": branch.product_source,
        "customTreeId": custom_product.tree_id if custom_product is not None else None,
        "customProductId": branch.custom_product_id,
        "productPath": _custom_path(custom_product),
        "productDomain": branch.product_domain_name,
        "productCategoryA": branch.product_category_a_name,
        "productCategoryB": branch.product_category_b_name,
        "product": _ref(
            branch.product_archive_id or branch.custom_product_id,
            branch.product_name_snapshot,
            kingdeeCode=branch.product_kingdee_code_snapshot,
        ),
        "parentBranch": _ref(branch.parent_branch_id, getattr(branch.parent_branch, "name", "")),
        "baseVersion": _ref(branch.base_version_id, getattr(branch.base_version, "version_label", "")),
        "status": branch.status,
    })


def version_snapshot(version) -> dict:
    from ..versions.verification import verification_values

    branch = version.branch if version.branch_id and version.branch else None
    return normalize_audit_value({
        "verifications": verification_values(version),
        "verificationRevision": version.verification_revision,
        "materialArea": branch.material_area if branch else None,
        "logNo": version.log_no,
        "branch": _ref(version.branch_id, getattr(version.branch, "name", "")),
        "versionType": version.version_type,
        "version": version.version_label,
        "author": version.author_name_snapshot,
        "releaseDate": version.release_date,
        "customer": _ref(version.customer_external_id, version.customer_name_snapshot),
        "initialRequirement": version.initial_requirement,
        "updates": version.updates,
        "productArchiveId": getattr(branch, "product_archive_id", None),
        "productSource": getattr(branch, "product_source", None),
        "customTreeId": (
            branch.custom_product.tree_id
            if branch is not None and branch.custom_product_id else None
        ),
        "customProductId": getattr(branch, "custom_product_id", None),
        "productDomain": getattr(branch, "product_domain_name", ""),
        "productCategoryA": getattr(branch, "product_category_a_name", ""),
        "productCategoryB": getattr(branch, "product_category_b_name", ""),
        "product": _ref(
            getattr(branch, "product_archive_id", None) or getattr(branch, "custom_product_id", None),
            getattr(branch, "product_name_snapshot", ""),
            kingdeeCode=getattr(branch, "product_kingdee_code_snapshot", ""),
        ),
        "requirements": _refs(
            _ref(
                (link.requirement or link.software_defect).pk,
                (link.requirement or link.software_defect).title,
                number=link.requirement.requirement_no if link.requirement_id else link.software_defect.defect_no,
                kind="hardware" if link.requirement_id else "software",
                relation=link.relation_type,
                manual=True,
                inherited=False,
            )
            for link in version.requirement_links.select_related("requirement", "software_defect").order_by("id")
        ),
        "attachments": _refs(
            _ref(link.attachment_id, link.attachment.original_name)
            for link in version.attachment_links.select_related("attachment").order_by("sort_order", "id")
            if link.attachment is not None and link.attachment.deleted_at is None
        ),
    })


def attachment_snapshot(attachment) -> dict:
    links = []
    links.extend(
        _ref(link.requirement_id, link.requirement.title, type="requirement", number=link.requirement.requirement_no)
        for link in attachment.requirement_links.select_related("requirement").order_by("id")
    )
    links.extend(
        _ref(
            link.software_defect_id,
            link.software_defect.title,
            type="softwareDefect",
            number=link.software_defect.defect_no,
        )
        for link in attachment.software_defect_links.select_related("software_defect").order_by("id")
    )
    links.extend(
        _ref(link.task_id, link.task.name, type="task", number=link.task.task_no)
        for link in attachment.task_links.select_related("task").order_by("id")
    )
    links.extend(
        _ref(link.stage_output_id, link.stage_output.name, type="stageOutput")
        for link in attachment.stage_output_links.select_related("stage_output").order_by("id")
    )
    links.extend(
        _ref(
            link.version_log_id,
            link.version_log.version_label,
            type="version",
            number=link.version_log.log_no,
        )
        for link in attachment.version_links.select_related("version_log").order_by("id")
    )
    links.extend(
        _ref(link.folder_id or link.workspace_id, link.folder.name if link.folder_id else (link.workspace.name or link.workspace.product_key), type="developmentMaterialFolder" if link.folder_id else "developmentMaterialRoot", materialArea=link.workspace.material_area, collectionId=link.workspace_id)
        for link in attachment.development_material_links.select_related("folder").order_by("id")
    )
    return normalize_audit_value({
        "attachmentNo": attachment.attachment_no,
        "name": attachment.original_name,
        "contentType": attachment.content_type,
        "sizeBytes": attachment.size_bytes,
        "category": attachment.category,
        "uploadedByUserId": attachment.uploaded_by_user_id,
        "metadata": attachment.metadata,
        "links": _refs(links),
    })


def permission_rules_snapshot(items) -> dict:
    return normalize_audit_value({
        "rules": [
            {
                "permission": item.get("permissionCode") or item.get("permission") or "",
                "scopeType": item.get("scopeType") or "",
                "target": _ref(item.get("targetId"), item.get("targetName") or item.get("targetNameSnapshot") or ""),
                "sortOrder": item.get("sortOrder", 0),
            }
            for item in items or []
        ],
    })
