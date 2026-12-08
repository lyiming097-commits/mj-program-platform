"""Validated public input for the read-only list query family."""
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from rest_framework import serializers
from ..shared.serializers import StrictSerializer
from ..shared.errors import require
from .list_workflow import TABS
from .serializers import FIELDS

WORKFLOW_FIELDS = dict(zip(
    ["taskId", "customer", "code", "name", "quantity", "category", "due", "buyer", "delivery", "arrival", "materialQuality", "finishedInbound", "finishedQuality", "shipping", "stageLabel", "executionPercent", "operation", "view"],
    ["订单编号", "客户", "产品编码", "产品名称", "订单数量", "产品类型", "要求交期", "采购负责人", "交期状态", "物料到货", "物料质量", "成品入库", "成品质量", "客户发货", "当前节点", "执行进度", "当前操作", "查看"]))
WORKFLOW_FIELDS.update(demandType="需求类型", executionLabel="办理类型", ledgerName="公司账套", ledgerId="公司账套标识")


class ListQueryInput(StrictSerializer):
    mode = serializers.ChoiceField(choices=["workflow", "progress"], default="progress")
    ledgerId = serializers.UUIDField(allow_null=True, default=None)
    page = serializers.IntegerField(min_value=1, default=1)
    pageSize = serializers.ChoiceField(choices=[20, 50, 100], default=20)
    workflowTab = serializers.ChoiceField(choices=[key for key, _ in TABS], default="all")
    workflowGrouping = serializers.ChoiceField(choices=["", "owner_product"], default="", allow_blank=True)
    q = serializers.CharField(max_length=1000, allow_blank=True, default="")
    filters = serializers.JSONField(default=dict)
    table = serializers.JSONField(default=dict)
    viewId = serializers.CharField(max_length=100, allow_blank=True, default="")
    # Accept old clients without retaining device-dependent business behavior.
    desktop = serializers.BooleanField(default=True, write_only=True)
    timeZone = serializers.CharField(max_length=100,default="Asia/Shanghai")
    field = serializers.CharField(max_length=100, allow_blank=True, default="")
    optionQuery = serializers.CharField(max_length=1000, allow_blank=True, default="")
    optionPage = serializers.IntegerField(min_value=1, default=1)
    columns = serializers.ListField(child=serializers.CharField(max_length=100), max_length=200, default=list)

    def validate(self, attrs):
        attrs.pop("desktop", None)
        require(not attrs["workflowGrouping"] or (
            attrs["mode"] == "workflow" and attrs["workflowTab"] in {"pending", "purchase"}
        ), "负责人产品分组仅支持桌面待接收、备料中节点")
        try:
            ZoneInfo(attrs["timeZone"])
        except (ZoneInfoNotFoundError,ValueError):
            raise serializers.ValidationError({"timeZone":"显示时区无效"})
        for key in ["filters", "table"]:
            if not isinstance(attrs[key], dict) or len(json.dumps(attrs[key])) > 100000:
                raise serializers.ValidationError({key: "配置须为不超过 100 KB 的对象"})
        table = attrs["table"]
        custom = table.get("customFields", [])
        require(isinstance(custom, list) and len(custom) <= 100, "自定义字段配置无效")
        attrs["definitions"] = {row["key"]: row for row in FIELDS}
        for row in custom:
            require(isinstance(row, dict) and re.fullmatch(r"custom_[a-zA-Z0-9_]+", str(row.get("key", ""))) and row.get("type") in ["text", "number", "date", "select", "person"], "自定义字段配置无效")
            attrs["definitions"][row["key"]] = {**row, "label": str(row.get("label") or row["key"])}
        allowed = set(attrs["definitions"]) | set(WORKFLOW_FIELDS) | {"sales"}
        require(set(attrs["filters"]) <= allowed, "筛选字段不存在")
        require(not attrs["field"] or attrs["field"] in allowed, "候选字段不存在")
        require(set(attrs["columns"]) <= allowed, "导出字段不存在")
        require(isinstance(table.get("labels",{}),dict),"字段标题配置无效")
        require(all(isinstance(value,str) and len(value)<=200 for value in table.get("labels",{}).values()),"字段标题无效")
        views = table.get("views", [])
        require(isinstance(views, list) and len(views) <= 200, "视图配置无效")
        for view in views:
            require(isinstance(view, dict) and isinstance(view.get("id",""),str), "视图配置无效")
            rules, sorts, groups = view.get("rules", []), view.get("sorts", []), view.get("groups", [])
            require(isinstance(rules, list) and len(rules) <= 50 and isinstance(sorts, list) and len(sorts) <= 10 and isinstance(groups, list) and len(groups) <= 5, "筛选或排序规则过多")
            require(all(isinstance(r, dict) and isinstance(r.get("field"),str) and r["field"] in allowed and r.get("op") in ["contains", "notContains", "in", "eq", "neq", "empty", "notEmpty", "gt", "lt", "gte", "lte"] for r in rules), "筛选规则无效")
            require(all(isinstance(s, dict) and isinstance(s.get("field"),str) and s["field"] in allowed and s.get("direction") in ["asc", "desc"] for s in sorts) and all(isinstance(key, str) and key in allowed for key in groups), "排序或分组规则无效")
            require(isinstance(view.get("columnFilters", {}), dict) and set(view.get("columnFilters", {})) <= allowed, "表头条件无效")
            require(view.get("match", "all") in ["all", "any"], "条件组合无效")
        return attrs
