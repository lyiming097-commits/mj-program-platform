from django.core.management.base import CommandError
from warehouse_management_api.companies.models import WarehouseCompany


def command_company(code):
    company=WarehouseCompany.objects.filter(code=code).first()
    if not company or company.status!="启用":
        raise CommandError("请指定已启用的公司编码 --company")
    return company
