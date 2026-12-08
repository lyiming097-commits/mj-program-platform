"""Local business contacts. These identities never represent login accounts."""
from __future__ import annotations

import re
import uuid

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from pypinyin import Style, lazy_pinyin
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ExternalPerson
from .permission_service import get_request_access_context, request_has_permission, request_can_use_assignment_directory
from ..shared.audit import record_audit_change
from ..shared.authentication import PlatformAuthentication, raw_request
from ..shared.exceptions import DomainError
from ..shared.pagination import DomainPagination
from ..shared.permissions import permission_class
from ..shared.services import actor_id


def is_external_person_id(value):
    return str(value or "").startswith("external:")


def visible_external_ids(request, *, assignment=False):
    """None means global access; scoped contacts come only from visible business."""
    request = raw_request(request)
    if request_has_permission(request, "project.edit"):
        return None
    if assignment and request_can_use_assignment_directory(request):
        return None
    from ..projects.models import DevelopmentProject, ProjectStage
    from ..requirements.models import DevelopmentRequirement
    from ..software_defects.models import SoftwareDefect
    from ..tasks.models import ProjectTask

    project_ids = get_request_access_context(request)["participantProjectIds"]
    sources = (
        (DevelopmentProject.objects.filter(pk__in=project_ids, deleted_at__isnull=True), "owner_user_id"),
        (ProjectStage.objects.filter(project_id__in=project_ids, project__deleted_at__isnull=True), "owner_user_id"),
        (ProjectTask.objects.filter(project_id__in=project_ids, project__deleted_at__isnull=True, deleted_at__isnull=True), "assignee_user_id"),
        (DevelopmentRequirement.objects.filter(deleted_at__isnull=True, project_links__project_id__in=project_ids, project_links__project__deleted_at__isnull=True), "owner_user_id"),
        (SoftwareDefect.objects.filter(deleted_at__isnull=True, project_links__project_id__in=project_ids, project_links__project__deleted_at__isnull=True), "owner_user_id"),
    )
    return {
        value for queryset, field in sources
        for value in queryset.filter(**{f"{field}__startswith": "external:"}).values_list(field, flat=True)
    }


def prepare_business_person(data, request, instance=None, *, id_field="owner_user_id", name_field="owner_name_snapshot"):
    """Call within the business transaction, after locking the business record.

    The contact lock serializes assignment with deletion. An unchanged binding
    keeps its historical snapshot, including when the contact has been deleted.
    """
    if id_field not in data and name_field not in data:
        return
    original_id = str(getattr(instance, id_field, "") or "")
    selected_id = str(data.get(id_field, original_id) or "").strip()
    if not is_external_person_id(selected_id):
        if instance is not None and selected_id == original_id and selected_id:
            data[name_field] = getattr(instance, name_field)
            return
        # Global managers retain the existing write contract. Newly enabled
        # project managers may assign only current identities from Auth.
        if selected_id and selected_id != original_id and not request_has_permission(raw_request(request), "project.edit"):
            from ..shared.integrations.org_client import get_auth_organization_snapshot, AuthOrgClientError
            try:
                _departments, employees, _revision = get_auth_organization_snapshot()
            except AuthOrgClientError as exc:
                raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status_code=exc.status_code) from exc
            employee = next((row for row in employees if str(row.get("userId") or "") == selected_id), None)
            if employee is None:
                raise DomainError("人员不存在、已离职或账号已停用，请重新选择", code="ASSIGNEE_UNAVAILABLE", status_code=409)
            data[name_field] = str(employee.get("rawName") or employee.get("name") or selected_id)
        return
    if instance is not None and selected_id == original_id:
        data[name_field] = getattr(instance, name_field)
        return
    try:
        person_id = uuid.UUID(selected_id.removeprefix("external:"))
    except ValueError as exc:
        raise DomainError("外部人员标识无效", code="INVALID_EXTERNAL_PERSON") from exc
    person = ExternalPerson.objects.select_for_update().filter(pk=person_id, deleted_at__isnull=True).first()
    allowed = visible_external_ids(request, assignment=True)
    if person is None or (allowed is not None and person.user_id not in allowed):
        raise DomainError("外部人员不存在、已删除或不在可见范围，请重新选择", code="EXTERNAL_PERSON_UNAVAILABLE", status_code=409)
    data[id_field] = person.user_id
    data[name_field] = person.name


def external_candidate(person):
    return {
        "userId": person.user_id, "name": person.name, "rawName": person.name,
        "isExternal": True, "departments": [],
        "pinyin": "".join(lazy_pinyin(person.name)),
        "pinyinInitials": "".join(lazy_pinyin(person.name, style=Style.FIRST_LETTER)),
    }


def external_candidates(request, *, assignment=False):
    people = ExternalPerson.objects.filter(deleted_at__isnull=True)
    allowed = visible_external_ids(request, assignment=assignment)
    if allowed is not None:
        people = people.filter(pk__in=[value.removeprefix("external:") for value in allowed])
    return [external_candidate(person) for person in people]


class ExternalPersonSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(max_length=64)
    userId = serializers.ReadOnlyField(source="user_id")
    pinyin = serializers.SerializerMethodField()
    pinyinInitials = serializers.SerializerMethodField()
    technicalResources = serializers.CharField(source="technical_resources", required=False, allow_blank=True, max_length=20000)
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)

    class Meta:
        model = ExternalPerson
        fields = ["id", "userId", "name", "phone", "technicalResources", "updatedAt", "pinyin", "pinyinInitials"]
        extra_kwargs = {"name": {"required": True}, "phone": {"required": True}}
        validators = []

    def validate_phone(self, value):
        phone = re.sub(r"[\s()-]", "", value)
        if not re.fullmatch(r"\+?[0-9]{5,32}", phone):
            raise serializers.ValidationError("请输入有效手机号（可含国际区号）")
        return phone

    def get_pinyin(self, obj):
        return "".join(lazy_pinyin(obj.name))

    def get_pinyinInitials(self, obj):
        return "".join(lazy_pinyin(obj.name, style=Style.FIRST_LETTER))


def person_snapshot(person):
    return {"name": person.name, "phone": person.phone, "technicalResources": person.technical_resources}


class ExternalPersonService:
    @staticmethod
    @transaction.atomic
    def save(*, data, request, person_id=None):
        person = ExternalPersonService.lock(person_id) if person_id else None
        before = person_snapshot(person) if person else {}
        creating = person is None
        person = person or ExternalPerson(created_by_user_id=actor_id(request))
        for key, value in data.items():
            setattr(person, key, value)
        person.updated_by_user_id = actor_id(request)
        try:
            with transaction.atomic():
                person.save()
        except IntegrityError as exc:
            if ExternalPerson.objects.filter(phone=person.phone, deleted_at__isnull=True).exclude(pk=person.pk).exists():
                raise DomainError("该手机号已被其他外部人员使用", code="EXTERNAL_PERSON_PHONE_EXISTS", status_code=409) from exc
            raise
        record_audit_change(request, object_type="external_person", object_id=person.pk,
                            action="create" if creating else "update", summary=person.name,
                            before=before, after=person_snapshot(person))
        return person

    @staticmethod
    def lock(person_id):
        person = ExternalPerson.objects.select_for_update().filter(pk=person_id, deleted_at__isnull=True).first()
        if person is None:
            raise DomainError("外部人员不存在或已删除", code="EXTERNAL_PERSON_NOT_FOUND", status_code=404)
        return person

    @staticmethod
    @transaction.atomic
    def delete(*, person_id, request):
        person = ExternalPersonService.lock(person_id)
        before = person_snapshot(person)
        person.deleted_at = timezone.now()
        person.deleted_by_user_id = person.updated_by_user_id = actor_id(request)
        person.save(update_fields=["deleted_at", "deleted_by_user_id", "updated_by_user_id", "updated_at"])
        record_audit_change(request, object_type="external_person", object_id=person.pk,
                            action="delete", summary=person.name, before=before)


class ExternalPeopleAPIView(APIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [permission_class("personnel.manage")]

    def get(self, request):
        queryset = ExternalPerson.objects.filter(deleted_at__isnull=True)
        search = str(request.query_params.get("search", "")).strip()
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(phone__icontains=search) | Q(technical_resources__icontains=search))
        pagination = DomainPagination()
        page = pagination.paginate_queryset(queryset, request, view=self)
        return pagination.get_paginated_response(ExternalPersonSerializer(page, many=True).data)

    def post(self, request):
        serializer = ExternalPersonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        person = ExternalPersonService.save(data=serializer.validated_data, request=request)
        return Response({"ok": True, "item": ExternalPersonSerializer(person).data}, status=201)


class ExternalPersonAPIView(ExternalPeopleAPIView):
    http_method_names = ["get", "patch", "delete", "head", "options"]
    def get(self, request, person_id):
        person = ExternalPerson.objects.filter(pk=person_id, deleted_at__isnull=True).first()
        if person is None:
            raise DomainError("外部人员不存在或已删除", code="EXTERNAL_PERSON_NOT_FOUND", status_code=404)
        return Response({"ok": True, "item": ExternalPersonSerializer(person).data})

    def patch(self, request, person_id):
        serializer = ExternalPersonSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        person = ExternalPersonService.save(data=serializer.validated_data, request=request, person_id=person_id)
        return Response({"ok": True, "item": ExternalPersonSerializer(person).data})

    def delete(self, request, person_id):
        ExternalPersonService.delete(person_id=person_id, request=request)
        return Response({"ok": True})
