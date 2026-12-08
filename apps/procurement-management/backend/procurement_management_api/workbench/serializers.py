import json
from pathlib import Path
from rest_framework import serializers
from ..shared.serializers import StrictSerializer

FIELDS = json.loads((Path(__file__).parent / "data/progress-fields.json").read_text())
FIELD_KEYS = {x["key"] for x in FIELDS}


class RuleInput(StrictSerializer):
    field = serializers.ChoiceField(choices=sorted(FIELD_KEYS))
    op = serializers.ChoiceField(
        choices=[
            "eq",
            "neq",
            "contains",
            "empty",
            "notEmpty",
            "gt",
            "gte",
            "lt",
            "lte",
            "in",
        ]
    )
    value = serializers.JSONField(default="")


class SortInput(StrictSerializer):
    field = serializers.ChoiceField(choices=sorted(FIELD_KEYS))
    direction = serializers.ChoiceField(choices=["asc", "desc"])


class ViewConfig(StrictSerializer):
    columns = serializers.ListField(
        child=serializers.ChoiceField(choices=sorted(FIELD_KEYS)), max_length=len(FIELD_KEYS)
    )
    freeze = serializers.IntegerField(min_value=0, max_value=len(FIELD_KEYS), default=0)
    groups = serializers.ListField(
        child=serializers.ChoiceField(choices=sorted(FIELD_KEYS)),
        max_length=5,
        default=list,
    )
    rules = RuleInput(many=True, max_length=50, default=list)
    match = serializers.ChoiceField(choices=["all", "any"], default="all")
    sorts = SortInput(many=True, max_length=10, default=list)
    widths = serializers.DictField(
        child=serializers.IntegerField(min_value=60, max_value=1000), default=dict
    )

    def validate(self, attrs):
        if (
            len(set(attrs["columns"])) != len(attrs["columns"])
            or set(attrs["widths"]) - FIELD_KEYS
        ):
            raise serializers.ValidationError("列配置重复或字段不存在")
        if attrs["freeze"] > len(attrs["columns"]):
            raise serializers.ValidationError("冻结列数不能超过显示列数")
        return attrs


class ProgressViewInput(StrictSerializer):
    name = serializers.CharField(max_length=100)
    configuration = ViewConfig()


class ProgressViewUpdate(ProgressViewInput):
    expectedVersion = serializers.IntegerField(min_value=1)


class PreferenceConfig(StrictSerializer):
    table = serializers.JSONField(allow_null=True, default=None)

    def validate_table(self, value):
        if value is not None and (not isinstance(value, dict) or len(json.dumps(value)) > 100000):
            raise serializers.ValidationError("表格配置须为不超过 100 KB 的对象")
        return value

    view = serializers.ChoiceField(
        choices=["workflow", "progress", "plan", "stock"], default="progress"
    )
    ledgerId = serializers.UUIDField(allow_null=True, default=None)
    activeViewId = serializers.CharField(max_length=100, allow_blank=True, default="")
    query = serializers.CharField(max_length=1000, allow_blank=True, default="")


class PreferenceInput(StrictSerializer):
    workspace = serializers.ChoiceField(
        choices=[
            "purchase-tasks",
            "sources",
            "bom",
            "inventory",
            "technical",
            "production",
            "workshops",
        ]
    )
    expectedVersion = serializers.IntegerField(min_value=0)
    configuration = PreferenceConfig()
