"""Only append missing screenshot defaults; retain existing config, order, versions and timestamps."""
from django.db import migrations
from django.db.models import Max


FIELDS = [
    {
        "key": "sourceApprovalFlag",
        "label": "来源审核标志",
        "sourceKey": "sourceApprovalFlag",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceClosedFlag",
        "label": "来源关闭标志",
        "sourceKey": "sourceClosedFlag",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceVoidFlag",
        "label": "来源作废标志",
        "sourceKey": "sourceVoidFlag",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourcePostedFlag",
        "label": "来源记账标志",
        "sourceKey": "sourcePostedFlag",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceRedBlue",
        "label": "来源红蓝字",
        "sourceKey": "sourceRedBlue",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceApprovedByName",
        "label": "来源审核人",
        "sourceKey": "sourceApprovedByName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceApprovedAt",
        "label": "来源审核日期",
        "sourceKey": "sourceApprovedAt",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceDocumentStatus",
        "label": "来源单据状态",
        "sourceKey": "sourceDocumentStatus",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceExecutionStatus",
        "label": "执行状态",
        "sourceKey": "sourceExecutionStatus",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceRequisitionStatus",
        "label": "领料标志",
        "sourceKey": "sourceRequisitionStatus",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "releasedDate",
        "label": "下达日期",
        "sourceKey": "releasedDate",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "releasedByName",
        "label": "下达人",
        "sourceKey": "releasedByName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "closedDate",
        "label": "结案日期",
        "sourceKey": "closedDate",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "closedByName",
        "label": "关闭人",
        "sourceKey": "closedByName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "createdByName",
        "label": "本系统制单人",
        "sourceKey": "createdByName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceCreatedByName",
        "label": "来源制单人",
        "sourceKey": "sourceCreatedByName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "buyerName",
        "label": "采购经办",
        "sourceKey": "buyerName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "departmentName",
        "label": "部门",
        "sourceKey": "departmentName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "salespersonName",
        "label": "业务员",
        "sourceKey": "salespersonName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "custodianName",
        "label": "保管",
        "sourceKey": "custodianName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "acceptorName",
        "label": "验收",
        "sourceKey": "acceptorName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "issuerName",
        "label": "发料",
        "sourceKey": "issuerName",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "documentCategory",
        "label": "入出库类型",
        "sourceKey": "documentCategory",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "summary",
        "label": "摘要",
        "sourceKey": "summary",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "purpose",
        "label": "用途",
        "sourceKey": "purpose",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "salesMethod",
        "label": "销售方式",
        "sourceKey": "salesMethod",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "outsourcedType",
        "label": "委外类型",
        "sourceKey": "outsourcedType",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourcePrintCount",
        "label": "来源打印次数",
        "sourceKey": "sourcePrintCount",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "printCount",
        "label": "本系统打印发起次数",
        "sourceKey": "printCount",
        "description": "Excel截图字段；单据级，只读展示",
        "enabled": True
    },
    {
        "key": "warehouseReviewer",
        "label": "仓库审核人",
        "sourceKey": "warehouseReviewer",
        "description": "Excel截图字段；单据级，只读展示",
        "enabled": True
    },
    {
        "key": "warehouseReviewedAt",
        "label": "仓库审核日期",
        "sourceKey": "warehouseReviewedAt",
        "description": "Excel截图字段；单据级，只读展示",
        "enabled": True
    },
    {
        "key": "warehouseReviewFlag",
        "label": "本系统审核标志",
        "sourceKey": "warehouseReviewFlag",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "stockPosted",
        "label": "本系统记账标志",
        "sourceKey": "stockPosted",
        "description": "Excel截图字段；单据级，按真实值查询",
        "enabled": True
    },
    {
        "key": "postedByName",
        "label": "本系统记账人",
        "sourceKey": "postedByName",
        "description": "Excel截图字段；单据级，只读展示",
        "enabled": True
    },
    {
        "key": "unitPrice",
        "label": "原单单价",
        "sourceKey": "unitPrice",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "taxInclusiveUnitPrice",
        "label": "原单实际含税单价",
        "sourceKey": "taxInclusiveUnitPrice",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "priceTaxTotal",
        "label": "原单价税合计",
        "sourceKey": "priceTaxTotal",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceUnitPrice",
        "label": "来源单价快照",
        "sourceKey": "sourceUnitPrice",
        "description": "Excel截图字段；明细级，只读展示",
        "enabled": True
    },
    {
        "key": "sourceAmount",
        "label": "原单金额快照",
        "sourceKey": "sourceAmount",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourceTaxInclusiveUnitPrice",
        "label": "原单含税单价快照",
        "sourceKey": "sourceTaxInclusiveUnitPrice",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "sourcePriceTaxTotal",
        "label": "原单价税合计快照",
        "sourceKey": "sourcePriceTaxTotal",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "projectName",
        "label": "工程项目",
        "sourceKey": "projectName",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "costObjectCode",
        "label": "成本对象代码",
        "sourceKey": "costObjectCode",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "costObjectName",
        "label": "成本对象",
        "sourceKey": "costObjectName",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "productCode",
        "label": "产品代码",
        "sourceKey": "productCode",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "productName",
        "label": "产品名称",
        "sourceKey": "productName",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "productSpecification",
        "label": "产品规格型号",
        "sourceKey": "productSpecification",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "auxiliaryAttribute",
        "label": "辅助属性",
        "sourceKey": "auxiliaryAttribute",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "auxiliaryUnit",
        "label": "辅助单位",
        "sourceKey": "auxiliaryUnit",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "conversionRate",
        "label": "换算率（快照）",
        "sourceKey": "conversionRate",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "auxiliaryQuantity",
        "label": "辅助数量（快照）",
        "sourceKey": "auxiliaryQuantity",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "plannedUnitPrice",
        "label": "计划单价（快照）",
        "sourceKey": "plannedUnitPrice",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "plannedAmount",
        "label": "计划价金额（快照）",
        "sourceKey": "plannedAmount",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "planningMode",
        "label": "计划模式",
        "sourceKey": "planningMode",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "planningTrackingNo",
        "label": "计划跟踪号",
        "sourceKey": "planningTrackingNo",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "lineNote",
        "label": "明细备注",
        "sourceKey": "lineNote",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "componentType",
        "label": "子项类型",
        "sourceKey": "componentType",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "unitDosage",
        "label": "单位用量",
        "sourceKey": "unitDosage",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "standardDosage",
        "label": "标准用量",
        "sourceKey": "standardDosage",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "lossRate",
        "label": "损耗率",
        "sourceKey": "lossRate",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "scrapQuantity",
        "label": "损耗数量",
        "sourceKey": "scrapQuantity",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "plannedIssueDate",
        "label": "计划发料日期",
        "sourceKey": "plannedIssueDate",
        "description": "Excel截图字段；明细级，按真实值查询",
        "enabled": True
    },
    {
        "key": "unitCost",
        "label": "库存单位成本",
        "sourceKey": "unitCost",
        "description": "Excel截图字段；明细级，只读展示",
        "enabled": True
    },
    {
        "key": "costAmount",
        "label": "本次已记账库存成本",
        "sourceKey": "costAmount",
        "description": "Excel截图字段；明细级，只读展示",
        "enabled": True
    },
    {
        "key": "receivedQuantity",
        "label": "累计已记账数量",
        "sourceKey": "receivedQuantity",
        "description": "Excel截图字段；明细级，只读展示",
        "enabled": True
    },
    {
        "key": "pendingQuantity",
        "label": "待办理数量",
        "sourceKey": "pendingQuantity",
        "description": "Excel截图字段；明细级，只读展示",
        "enabled": True
    },
    {
        "key": "remainingQuantity",
        "label": "剩余可登记数量",
        "sourceKey": "remainingQuantity",
        "description": "Excel截图字段；明细级，只读展示",
        "enabled": True
    }
]


def fill_missing(apps, schema_editor):
    Company = apps.get_model('warehouse_companies', 'WarehouseCompany')
    Field = apps.get_model('warehouse_configuration', 'MovementListField')
    alias = schema_editor.connection.alias
    for company_id in Company.objects.using(alias).values_list('pk', flat=True):
        position = Field.objects.using(alias).filter(company_id=company_id).aggregate(value=Max('sort_order'))['value'] or 0
        for row in FIELDS:
            if Field.objects.using(alias).filter(company_id=company_id, field_key=row['key']).exists():
                continue
            position += 1
            Field.objects.using(alias).create(company_id=company_id, field_key=row['key'], label=row['label'],
                source_key=row['sourceKey'], description=row['description'], enabled=row['enabled'], sort_order=position)


class Migration(migrations.Migration):
    dependencies = [('warehouse_configuration', '0001_initial')]
    operations = [migrations.RunPython(fill_missing, migrations.RunPython.noop)]
