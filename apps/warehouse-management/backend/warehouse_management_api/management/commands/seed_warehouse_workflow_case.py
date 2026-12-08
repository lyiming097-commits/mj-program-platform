import json
from django.core.management.base import BaseCommand,CommandError
from warehouse_management_api.acceptance.workflow_case import initialize_workflow_case
from warehouse_management_api.acceptance.receiving_case import initialize_receiving_case
from warehouse_management_api.acceptance.finance_case import initialize_finance_case
from warehouse_management_api.acceptance.batch_case import initialize_batch_case
from warehouse_management_api.acceptance.all_inbound_batch_case import initialize_all_inbound_batch_case
from warehouse_management_api.acceptance.source_admission_case import initialize_admission_case, withdraw_admission_case
from warehouse_management_api.application.actor import Actor
from warehouse_management_api.application.errors import DomainError
from warehouse_management_api.companies.commands import command_company


class Command(BaseCommand):
    help='预览单个原型流程验收案例；--apply 显式追加，不修改已有案例'
    def add_arguments(self,parser):
        parser.add_argument('--case-id',required=True)
        parser.add_argument('--company',default='mj')
        parser.add_argument('--apply',action='store_true')
        parser.add_argument('--receiving-alignment',action='store_true',help='仅初始化逐行入库位置和来源办理条件验收案例')
        parser.add_argument('--finance-fields',action='store_true',help='初始化 Excel 字段与只读库存报表的独立验收数据')
        parser.add_argument('--batch-operations',action='store_true',help='仅初始化有明确标识的批量收货、质检及库存选择验收案例')
        parser.add_argument('--all-inbound-batches',action='store_true',help='追加五类批量入库及真实领料退料验收来源')
        parser.add_argument('--unapproved-sales',action='store_true',help='初始化一条有历史下推但当前审批未通过的销售来源')
        parser.add_argument('--source-admission',action='store_true',help='初始化来源准入与历史保留验收案例')
        parser.add_argument('--withdraw-admission',action='store_true',help='仅撤回本 case-id 的 live 验收来源，默认预览')
    def handle(self,*args,**options):
        try:
            actor=Actor('warehouse-local-acceptance','本地验收','warehouse-local-acceptance','本地验收')
            if sum(bool(options[key]) for key in ('finance_fields','receiving_alignment', 'batch_operations', 'all_inbound_batches', 'source_admission', 'withdraw_admission', 'unapproved_sales')) > 1:
                raise CommandError('一次只能选择一种验收案例')
            initialize=(initialize_finance_case if options['finance_fields'] else withdraw_admission_case if options['withdraw_admission'] else initialize_admission_case if options['source_admission']
                        else initialize_all_inbound_batch_case if options['all_inbound_batches'] else initialize_batch_case if options['batch_operations'] else initialize_receiving_case if options['receiving_alignment'] else initialize_workflow_case)
            result=initialize(command_company(options['company']),actor,options['case_id'],apply=options['apply'],unapproved_sales=options['unapproved_sales']) if options['unapproved_sales'] else initialize(command_company(options['company']),actor,options['case_id'],apply=options['apply'])
        except DomainError as exc:raise CommandError(f'{exc.code}: {exc.message}') from exc
        self.stdout.write(json.dumps(result,ensure_ascii=False))
