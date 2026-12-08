import re
from django.db import models

from ..application.errors import DomainError


class WarehouseCompany(models.Model):
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    short_name = models.CharField(max_length=128, blank=True)
    status = models.CharField(max_length=16, default="启用", choices=[("启用", "启用"), ("停用", "停用")])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "warehouse_companies"

    def save(self, *args, **kwargs):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.code):
            raise DomainError("公司编码只允许字母、数字、下划线及短横线", code="INVALID_COMPANY")
        if not self.name.strip():
            raise DomainError("公司名称不能为空", code="INVALID_COMPANY")
        if self.pk and type(self).objects.filter(pk=self.pk).exclude(code=self.code).exists():
            raise DomainError("公司编码创建后不能修改", code="COMPANY_CODE_IMMUTABLE")
        if self.status not in ("启用", "停用"):
            raise DomainError("公司启停状态无效", code="INVALID_COMPANY")
        return super().save(*args, **kwargs)


class CompanyRelated(models.Model):
    """Validate ownership at the domain write boundary, including internal services."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        from .scope import validate_ownership
        validate_ownership(self)
        return super().save(*args, **kwargs)


class CompanyOwned(CompanyRelated):
    company = models.ForeignKey(WarehouseCompany, on_delete=models.PROTECT)

    class Meta:
        abstract = True
