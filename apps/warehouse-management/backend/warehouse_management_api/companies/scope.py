from django.db import models, connection

from ..application.errors import DomainError

# Roots store company once; children and inventory facts derive it via these paths.
PATHS = {
    "procurementmaterialbinding": "connection", "procurementsourcebinding": "connection",
    "procurementoutbox": "connection", "procurementreadfact": "connection", "procurementreadsnapshot": "connection",
    "procurementreadsnapshotrow": "snapshot",
    "procurementfinishedinbound": "connection", "procurementproductionbinding": "connection",
    "outsourcedfeedingline": "outsourced_order",
    "salesdeliverypushline": "delivery_push",
    "outsourcedorderline": "outsourced_order", "purchasereturnline": "purchase_return", "purchasereturnevent": "purchase_return",
    "warehouselocation": "warehouse", "materialcompanyprofile": "company",
    "barcodelabelwarehousescope": "barcode_label", "purchaseorderline": "purchase_order",
    "purchaseorderwarehousescope": "purchase_order", "productionoutputline": "production_task",
    "productionfeedingline": "production_task", "salesrequestline": "sales_request",
    "salesrequestapproval": "sales_request",
    "inventorybalance": "warehouse", "inventoryledgerentry": "warehouse",
    "inventoryadjustmentline": "adjustment", "initialstockimportrow": "import_job",
    "inboundorderline": "inbound_order", "inboundputawayassignment": "inbound_order",
    "inboundorderevent": "inbound_order", "outboundorderline": "outbound_order",
    "outboundorderevent": "outbound_order", "productionrequisitionline": "requisition",
    "productionrequisitionevent": "requisition", "transferorderline": "transfer_order",
    "transferorderevent": "transfer_order", "inventorycountline": "inventory_count",
    "inventorycountevent": "inventory_count",
}


def company_path(model):
    if model._meta.model_name == "warehousecompany":
        return "pk"
    if any(f.name == "company" for f in model._meta.fields):
        return "company_id"
    relation = PATHS.get(model._meta.model_name)
    if relation:
        return relation + "__" + company_path(model._meta.get_field(relation).related_model)
    return None


def company_of(instance):
    if instance is None:
        return None
    if instance._meta.model_name == "warehousecompany":
        return instance
    if hasattr(instance, "company_id"):
        return instance.company if instance.company_id else None
    relation = PATHS.get(instance._meta.model_name)
    return company_of(getattr(instance, relation, None)) if relation else None


def get_company(value, *, required=False, active=False, lock=False):
    from warehouse_management_api.companies.models import WarehouseCompany
    if value in (None, "", "all"):
        if required:
            raise DomainError("请先选择具体公司", code="COMPANY_REQUIRED")
        return None
    try:
        ident = int(value)
        if ident < 1 or ident >= 2**63:
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        raise DomainError("公司 ID 无效", code="INVALID_COMPANY") from None
    if lock:
        from ..master_data.categories.numbering import lock_catalog
        lock_catalog()
    query = WarehouseCompany.objects.select_for_update() if lock else WarehouseCompany.objects
    company = query.filter(pk=ident).first()
    if company is None:
        raise DomainError("公司不存在", code="INVALID_COMPANY")
    if active and company.status != "启用":
        raise DomainError("公司已停用，历史可查，不能办理业务", code="COMPANY_INACTIVE", status_code=409)
    return company


def scope_queryset(query, value):
    company = get_company(value)
    if company and query.model._meta.model_name == 'transferorder':
        return query.filter(models.Q(company_id=company.pk) | models.Q(to_warehouse__company_id=company.pk))
    path = company_path(query.model)
    return query.filter(**{path: company.pk}) if company and path else query


def assert_same_company(*instances, active=True):
    companies = [company_of(instance) for instance in instances if instance is not None]
    companies = [c for c in companies if c is not None]
    ids = {c.pk for c in companies}
    if len(ids) > 1:
        raise DomainError("单据、来源、物料和仓库必须属于同一公司", code="COMPANY_MISMATCH")
    if active and companies:
        # Re-read status, including for cached relations. Business transactions
        # hold this row until commit, so disabling cannot race a stock write.
        return get_company(companies[0].pk, active=True, lock=connection.in_atomic_block)
    return companies[0] if companies else None


def validate_ownership(instance):
    if instance._meta.model_name in ('transferorder', 'transferorderline', 'inventoryledgerentry'):
        from ..operations.transfer_scope import validate_transfer_ownership, validate_transfer_ledger
        if validate_transfer_ownership(instance) or validate_transfer_ledger(instance):
            return
    relations = []
    for field in instance._meta.fields:
        if isinstance(field, models.ForeignKey) and field.name != "company" and getattr(instance, field.attname, None):
            if company_path(field.related_model):
                relations.append(getattr(instance, field.name))
    company = assert_same_company(*relations, active=False)
    if hasattr(instance, "company_id") and not instance.company_id:
        if company is None:
            raise DomainError("记录必须明确所属公司", code="COMPANY_REQUIRED")
        instance.company = company
    company = assert_same_company(instance, *relations)
    if instance.pk and not instance._state.adding:
        previous = type(instance).objects.filter(pk=instance.pk).first()
        if previous and company_of(previous) and company and company_of(previous).pk != company.pk:
            raise DomainError("记录所属公司创建后不能修改", code="COMPANY_IMMUTABLE")


def validate_payload_company(payload, instance=None, *, required=False):
    value = payload.get("companyId", payload.get("company_id"))
    if instance is not None and instance._meta.model_name == 'transferorder':
        from ..operations.transfer_scope import transfer_scope
        return transfer_scope(instance, value)
    company = get_company(value, required=required, active=True, lock=connection.in_atomic_block)
    assert_same_company(company, instance)
    return company or company_of(instance)
