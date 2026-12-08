from rest_framework import serializers

from .models import ProjectLifecyclePeriod, ProjectTemplate


class TemplateTaskSerializer(serializers.Serializer):
    taskKey = serializers.CharField(source="task_key", max_length=64)
    name = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True)
    isFixed = serializers.BooleanField(source="is_fixed", required=False, default=True)
    sortOrder = serializers.IntegerField(source="sort_order", required=False, min_value=0, default=0)


class TemplateOutputSerializer(serializers.Serializer):
    outputKey = serializers.CharField(source="output_key", max_length=64)
    name = serializers.CharField(max_length=255)
    isRequired = serializers.BooleanField(source="is_required", required=False, default=True)
    sortOrder = serializers.IntegerField(source="sort_order", required=False, min_value=0, default=0)


class TemplateStageSerializer(serializers.Serializer):
    stageKey = serializers.CharField(source="stage_key", max_length=64)
    name = serializers.CharField(max_length=128)
    sequenceNo = serializers.IntegerField(source="sequence_no", min_value=1)
    lifecyclePeriod = serializers.ChoiceField(
        source="lifecycle_period",
        choices=ProjectLifecyclePeriod.choices,
        required=False,
    )
    estimatedDays = serializers.IntegerField(source="estimated_days", min_value=0, required=False, default=14)
    isActive = serializers.BooleanField(source="is_active", required=False, default=True)
    tasks = TemplateTaskSerializer(many=True, required=False)
    outputs = TemplateOutputSerializer(many=True, required=False)


class TemplateSerializer(serializers.ModelSerializer):
    templateKey = serializers.CharField(source="template_key", max_length=64, required=False)
    projectType = serializers.CharField(source="project_type", max_length=64, required=False)
    isActive = serializers.BooleanField(source="is_active", required=False)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)
    stages = TemplateStageSerializer(many=True, required=False)
    expectedUpdatedAt = serializers.DateTimeField(source="expected_updated_at", required=False, write_only=True)

    class Meta:
        model = ProjectTemplate
        fields = ("id", "templateKey", "projectType", "revision", "description", "isActive", "stages", "createdAt", "updatedAt", "expectedUpdatedAt")
        read_only_fields = ("id", "createdAt", "updatedAt")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is None and "expected_updated_at" in attrs:
            raise serializers.ValidationError({"expectedUpdatedAt": "仅更新模板时可使用版本校验"})
        return attrs


class TemplateStageSummarySerializer(serializers.Serializer):
    stageKey = serializers.CharField(source="stage_key", read_only=True)
    name = serializers.CharField(read_only=True)
    sequenceNo = serializers.IntegerField(source="sequence_no", read_only=True)
    lifecyclePeriod = serializers.CharField(source="lifecycle_period", read_only=True)
    isActive = serializers.BooleanField(source="is_active", read_only=True)


class TemplateSummarySerializer(TemplateSerializer):
    stages = TemplateStageSummarySerializer(many=True, read_only=True)

    class Meta(TemplateSerializer.Meta):
        fields = ("id", "templateKey", "projectType", "revision", "isActive", "stages")
        read_only_fields = fields
