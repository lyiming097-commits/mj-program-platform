from django.db import models


class Department(models.Model):
    code = models.CharField(max_length=64, primary_key=True)
    name = models.CharField(max_length=255)
    pinyin = models.CharField(max_length=255, blank=True)
    pinyin_initials = models.CharField(max_length=255, blank=True)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children",
    )
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ("code",)
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(parent=models.F("code")),
                name="hr_department_parent_not_self",
            ),
        ]


class Employee(models.Model):
    ACTIVE = "在职"
    FORMER = "离职"
    STATUS_CHOICES = [(ACTIVE, ACTIVE), (FORMER, FORMER)]

    staff_id = models.CharField(max_length=64, primary_key=True)
    name = models.CharField(max_length=255)
    pinyin = models.CharField(max_length=255, blank=True)
    pinyin_initials = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=8, choices=STATUS_CHOICES, default=ACTIVE)

    class Meta:
        ordering = ("name", "staff_id")


class DepartmentMembership(models.Model):
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="memberships")
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="memberships")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("department", "employee"), name="hr_department_member_unique"),
        ]


class DepartmentManager(models.Model):
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="manager_assignments")
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="manager_assignments")
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("department_id", "sort_order", "employee_id")
        constraints = [
            models.UniqueConstraint(fields=("department", "employee"), name="hr_department_manager_unique"),
        ]


class InitialDirectoryImport(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    source_revision = models.PositiveBigIntegerField()
    snapshot_sha256 = models.CharField(max_length=64)
    imported_at = models.DateTimeField(auto_now_add=True)
