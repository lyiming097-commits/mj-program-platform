from django.db import models

from .orders import OrderProduct, ProductSplitItem, ProductionOrder


class UrgeTask(models.Model):
    STATUS_CHOICES = [("open", "待办"), ("done", "已办结"), ("cancelled", "已取消")]
    SOURCE_CHOICES = [("manual", "人工催办"), ("automatic", "系统提醒")]
    LEVEL_CHOICES = [("normal", "普通"), ("reminder", "到期提醒"), ("overdue", "重点催办")]

    ticket_no = models.CharField(max_length=64, primary_key=True)
    order = models.ForeignKey(ProductionOrder, related_name="urge_tasks", on_delete=models.CASCADE)
    product = models.ForeignKey(OrderProduct, null=True, blank=True, related_name="urge_tasks", on_delete=models.SET_NULL)
    step_id = models.CharField(max_length=16, choices=ProductionOrder.STEP_CHOICES)
    source = models.CharField(max_length=16, choices=SOURCE_CHOICES, default="manual")
    source_key = models.CharField(max_length=160, unique=True, null=True, blank=True)
    level = models.CharField(max_length=16, choices=LEVEL_CHOICES, default="normal")
    sender_id = models.CharField(max_length=64, blank=True, default="")
    sender = models.CharField(max_length=128)
    recipient_id = models.CharField(max_length=64, blank=True, default="")
    recipient = models.CharField(max_length=128)
    content = models.TextField()
    attachments = models.JSONField(default=list, blank=True)
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="open")
    completion_note = models.TextField(blank=True, default="")
    completed_by = models.CharField(max_length=128, blank=True, default="")
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_urge_tasks"
        ordering = ["status", "due_date", "-created_at"]
        indexes = [
            models.Index(fields=["recipient", "status"], name="idx_urge_recipient_status"),
            models.Index(fields=["sender", "status"], name="idx_urge_sender_status"),
        ]


class WorkshopTask(models.Model):
    WORKSHOP_CHOICES = [("sheet", "钣金"), ("wood", "木工"), ("assembly", "装配")]
    STATUS_CHOICES = [
        ("queued", "待排产"),
        ("in_progress", "生产中"),
        ("inspection", "待检验"),
        ("rework", "返工中"),
        ("completed", "已完成"),
        ("handoff", "已交接"),
        ("blocked", "设备故障"),
        ("cancelled", "已取消"),
    ]

    task_no = models.CharField(max_length=64, primary_key=True)
    derivation_key = models.CharField(max_length=180, unique=True, null=True, blank=True)
    # Production task sheets may be entered before an order or catalog product
    # exists. Existing order-derived tasks continue to populate both relations.
    order = models.ForeignKey(ProductionOrder, null=True, blank=True, related_name="workshop_tasks", on_delete=models.SET_NULL)
    product = models.ForeignKey(OrderProduct, null=True, blank=True, related_name="workshop_tasks", on_delete=models.SET_NULL)
    split_item = models.ForeignKey(ProductSplitItem, null=True, blank=True, related_name="workshop_tasks", on_delete=models.SET_NULL)
    workshop = models.CharField(max_length=16, choices=WORKSHOP_CHOICES)
    process_name = models.CharField(max_length=128)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="queued")
    priority = models.PositiveIntegerField(default=100)
    queue_position = models.PositiveIntegerField(default=0)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=1)
    completed_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    unit = models.CharField(max_length=24, default="件")
    standard_hours = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    planned_start = models.DateTimeField(null=True, blank=True)
    expected_finish = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    handed_off_at = models.DateTimeField(null=True, blank=True)
    owner = models.CharField(max_length=128, blank=True, default="")
    device = models.CharField(max_length=128, blank=True, default="")
    assembly_group = models.CharField(max_length=128, blank=True, default="")
    inspection_result = models.CharField(max_length=80, blank=True, default="")
    note = models.TextField(blank=True, default="")
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_workshop_tasks"
        ordering = ["workshop", "queue_position", "priority", "created_at"]
        indexes = [
            models.Index(fields=["workshop", "status", "queue_position"], name="idx_workshop_queue"),
            models.Index(fields=["expected_finish"], name="idx_workshop_finish"),
        ]


class WorkshopResource(models.Model):
    TYPE_CHOICES = [
        ("device", "设备"),
        ("group", "班组"),
        ("staff", "人员池"),
    ]

    resource_no = models.CharField(max_length=64, primary_key=True)
    workshop = models.CharField(max_length=16, choices=WorkshopTask.WORKSHOP_CHOICES)
    resource_type = models.CharField(max_length=16, choices=TYPE_CHOICES)
    name = models.CharField(max_length=128)
    capacity = models.PositiveIntegerField(default=1)
    daily_hours = models.DecimalField(max_digits=6, decimal_places=2, default=8)
    active = models.BooleanField(default=True)
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_workshop_resources"
        ordering = ["workshop", "resource_type", "name"]
        indexes = [models.Index(fields=["workshop", "resource_type", "active"], name="idx_ws_resource_active")]


class WorkshopReservation(models.Model):
    STATUS_CHOICES = [
        ("planned", "计划"),
        ("locked", "已锁定"),
        ("released", "已释放"),
        ("delayed", "故障顺延"),
    ]

    task = models.ForeignKey(WorkshopTask, related_name="reservations", on_delete=models.CASCADE)
    resource = models.ForeignKey(WorkshopResource, related_name="reservations", on_delete=models.PROTECT)
    planned_start = models.DateTimeField()
    planned_end = models.DateTimeField()
    hours = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    quantity = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="planned")
    locked_by = models.CharField(max_length=128, blank=True, default="")
    locked_at = models.DateTimeField(null=True, blank=True)
    released_at = models.DateTimeField(null=True, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_workshop_reservations"
        ordering = ["planned_start", "id"]
        indexes = [
            models.Index(fields=["resource", "status", "planned_start"], name="idx_ws_res_resource"),
            models.Index(fields=["task", "status"], name="idx_ws_res_task"),
        ]


class WorkshopFault(models.Model):
    resource = models.ForeignKey(WorkshopResource, related_name="faults", on_delete=models.PROTECT)
    reason = models.CharField(max_length=255)
    started_at = models.DateTimeField()
    recovered_at = models.DateTimeField(null=True, blank=True)
    recorded_by = models.CharField(max_length=128, blank=True, default="")
    recovery_note = models.TextField(blank=True, default="")
    impact_detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_workshop_faults"
        ordering = ["-started_at", "-id"]
        indexes = [models.Index(fields=["resource", "recovered_at"], name="idx_ws_fault_active")]
