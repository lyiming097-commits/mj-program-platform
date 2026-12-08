from django.db import models


class BusinessSetting(models.Model):
    VALUE_TYPE_CHOICES = [
        ("list", "选项列表"),
        ("number", "数值"),
        ("object", "结构化配置"),
        ("text", "文本"),
    ]

    key = models.CharField(max_length=80, primary_key=True)
    group = models.CharField(max_length=48)
    label = models.CharField(max_length=128)
    value_type = models.CharField(max_length=16, choices=VALUE_TYPE_CHOICES)
    value = models.JSONField(default=dict)
    description = models.CharField(max_length=500, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    updated_by = models.CharField(max_length=128, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_business_settings"
        ordering = ["group", "sort_order", "key"]
        indexes = [models.Index(fields=["group", "sort_order"], name="idx_setting_group_order")]
