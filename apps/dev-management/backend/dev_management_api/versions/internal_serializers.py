"""Restricted read projections for the Product Archive service."""

from django.urls import reverse
from rest_framework import serializers

from .models import VersionBranch, VersionLog
from .verification import verification_values


class InternalBranchSerializer(serializers.ModelSerializer):
    mainKind = serializers.CharField(source="default_main_kind", read_only=True)
    branchNo = serializers.CharField(source="branch_no", read_only=True)
    branchType = serializers.CharField(source="branch_type", read_only=True)
    parentBranchId = serializers.IntegerField(source="parent_branch_id", read_only=True)
    baseVersionId = serializers.IntegerField(source="base_version_id", read_only=True)
    versionCount = serializers.IntegerField(source="version_count", read_only=True)

    class Meta:
        model = VersionBranch
        fields = (
            "id", "branchNo", "name", "branchType", "parentBranchId",
            "baseVersionId", "status", "versionCount", "mainKind",
        )
        read_only_fields = fields


class InternalVersionSerializer(serializers.ModelSerializer):
    logNo = serializers.CharField(source="log_no", read_only=True)
    branchId = serializers.IntegerField(source="branch_id", read_only=True)
    versionType = serializers.CharField(source="version_type", read_only=True)
    version = serializers.CharField(source="version_label", read_only=True)
    author = serializers.CharField(source="author_name_snapshot", read_only=True)
    releaseDate = serializers.DateField(source="release_date", read_only=True)
    initialRequirement = serializers.CharField(source="initial_requirement", read_only=True)
    verifications = serializers.SerializerMethodField()
    verificationRevision = serializers.IntegerField(source="verification_revision", read_only=True)
    attachments = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)

    class Meta:
        model = VersionLog
        fields = (
            "id", "logNo", "branchId", "versionType", "version", "author",
            "releaseDate", "initialRequirement", "updates", "verifications",
            "verificationRevision", "attachments", "createdAt", "updatedAt",
        )
        read_only_fields = fields

    def get_verifications(self, obj):
        return verification_values(obj)

    def get_attachments(self, obj):
        result = []
        for link in obj.available_attachment_links:
            attachment = link.attachment
            route_args = {
                "product_archive_id": obj.branch.product_archive_id,
                "version_id": obj.pk,
                "attachment_id": attachment.pk,
            }
            result.append({
                "id": attachment.pk,
                "name": attachment.original_name,
                "contentType": attachment.content_type,
                "size": attachment.size_bytes,
                "category": attachment.category,
                "uploadedAt": serializers.DateTimeField().to_representation(attachment.uploaded_at),
                "previewUrl": reverse("internal-product-version-attachment-preview", kwargs=route_args),
                "downloadUrl": reverse("internal-product-version-attachment-download", kwargs=route_args),
            })
        return result
