from django.urls import path

from .mall_internal_views import (
    mall_requirement_attachment_image,
    mall_requirement_attachments,
    mall_requirement_detail,
    mall_requirement_resubmit,
    mall_requirement_form_options,
    mall_requirement_metadata,
    mall_requirement_taxonomy,
    mall_requirement_status_records,
    mall_requirement_title_sequence,
    mall_requirements,
)


urlpatterns = [
    path("mall-requirements/taxonomy", mall_requirement_taxonomy, name="mall-requirement-taxonomy"),
    path("mall-requirements/metadata", mall_requirement_metadata, name="mall-requirement-metadata"),
    path(
        "mall-requirements/form-options",
        mall_requirement_form_options,
        name="mall-requirement-form-options",
    ),
    path(
        "mall-requirements/status-records",
        mall_requirement_status_records,
        name="mall-requirement-status-records",
    ),
    path(
        "mall-requirements/title-sequence",
        mall_requirement_title_sequence,
        name="mall-requirement-title-sequence",
    ),
    path("mall-requirements", mall_requirements, name="mall-requirements"),
    path(
        "mall-requirements/<int:requirement_id>/attachments",
        mall_requirement_attachments,
        name="mall-requirement-attachments",
    ),
    path(
        "mall-requirements/<int:requirement_id>/attachments/<int:attachment_id>/image",
        mall_requirement_attachment_image,
        name="mall-requirement-attachment-image",
    ),
    path("mall-requirements/<int:requirement_id>/resubmit", mall_requirement_resubmit, name="mall-requirement-resubmit"),
    path(
        "mall-requirements/<int:requirement_id>",
        mall_requirement_detail,
        name="mall-requirement-detail",
    ),
]
