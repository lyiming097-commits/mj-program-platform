from django.core.management.base import BaseCommand
from warehouse_management_api.configuration.catalog import seed_configuration
from warehouse_management_api.companies.commands import command_company


class Command(BaseCommand):
    help="幂等初始化原型已有的仓储参数和显示字段，不覆盖用户配置。"

    def add_arguments(self,parser):
        parser.add_argument("--company",default="mj")

    def handle(self,*args,**options):
        seed_configuration(company=command_company(options["company"]))
        self.stdout.write("仓储配置已初始化")
