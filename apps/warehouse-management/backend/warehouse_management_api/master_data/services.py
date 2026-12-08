from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError

from warehouse_management_api.master_data.models import BarcodeLabel, BarcodeRule, Material, MaterialCompanyProfile, MaterialTreeRelation, Warehouse, WarehouseLocation
from ..application.contracts import assert_version
from ..application.errors import DomainError
from ..application.validation import validate_resource
from ..companies.models import WarehouseCompany
from ..companies.scope import assert_same_company, get_company, validate_payload_company


def has_references(instance):
    return any(relation.related_model.objects.filter(**{relation.field.name:instance}).exists() for relation in instance._meta.related_objects)


def save_resource(model, payload, *, pk=None):
    if model in (Material, MaterialTreeRelation):
        raise DomainError("物料由产品档案统一维护", code="METHOD_NOT_ALLOWED", status_code=405)
    try:
        with transaction.atomic():
            instance = model.objects.filter(pk=pk).first() if pk else None
            if pk and instance is None:
                raise DomainError("记录不存在", code="NOT_FOUND", status_code=404)
            if instance is not None:
                if model is not WarehouseCompany:
                    assert_same_company(instance)
                instance = model.objects.select_for_update().get(pk=pk)
                assert_version(instance.updated_at.isoformat(), payload.get("version"))
            serializer = validate_resource(model, payload, instance=instance)
            values = serializer.validated_data
            if model is Warehouse:
                from .warehouse_manager import validate_warehouse_manager
                validate_warehouse_manager(values, instance=instance)
            if instance and model is WarehouseLocation and values.get("warehouse",instance.warehouse)!=instance.warehouse and has_references(instance):
                raise DomainError("已被业务引用的库位不能更换仓库",code="LOCATION_IN_USE",status_code=409)
            for field in ("code","name"):
                if field in values and not str(values[field]).strip():raise DomainError("名称和编码不能为空",code="INVALID_FIELD")
            if model is MaterialCompanyProfile:
                if instance and values.get('material', instance.material) != instance.material:
                    raise DomainError('公司物料配置不能更换物料', code='MATERIAL_IMMUTABLE')
                profile_company = values.get('company', instance.company if instance else None)
                default_warehouse = values.get('default_warehouse', instance.default_warehouse if instance else None)
                if default_warehouse and default_warehouse.status != '在用':
                    raise DomainError('默认仓库必须处于在用状态', code='WAREHOUSE_INACTIVE')
                if profile_company and default_warehouse and default_warehouse.company_id != profile_company.pk:
                    raise DomainError('默认仓库必须属于当前公司', code='COMPANY_MISMATCH')
            saved = serializer.save()
            if model is WarehouseCompany and instance is None:
                from ..configuration.catalog import seed_configuration
                seed_configuration(company=saved)
            return saved
    except IntegrityError:
        raise DomainError("编码、关系或数值违反唯一/范围约束", code="CONSTRAINT_CONFLICT", status_code=409) from None


@transaction.atomic
def delete_resource(model, pk, *, payload=None):
    if model in (Material, MaterialTreeRelation):
        raise DomainError("物料由产品档案统一维护", code="METHOD_NOT_ALLOWED", status_code=405)
    instance = model.objects.filter(pk=pk).first()
    if instance is None:
        raise DomainError("记录不存在", code="NOT_FOUND", status_code=404)
    if model is WarehouseCompany:
        instance = get_company(pk, required=True, lock=True)
        from ..configuration.services import RESOURCES
        from warehouse_management_api.access.models import AppConfigurationRevision
        config_models=set(RESOURCES.values())
        if any(relation.related_model not in config_models and relation.related_model.objects.filter(**{relation.field.name:instance}).exists() for relation in instance._meta.related_objects):
            raise DomainError("公司已有资料或业务引用，只能停用",code="RESOURCE_IN_USE",status_code=409)
        for config_model in config_models:config_model.objects.filter(company=instance).delete()
        AppConfigurationRevision.objects.filter(key__startswith=f"configuration:{instance.pk}:").delete()
        instance.delete()
        return
    assert_same_company(instance)
    validate_payload_company(payload or {}, instance)
    instance = model.objects.select_for_update().get(pk=pk)
    if model is BarcodeRule and BarcodeLabel.objects.filter(company=instance.company,barcode_type=instance.barcode_type).exists():
        raise DomainError("条码规则已有标签或打印记录，不能删除",code="RESOURCE_IN_USE",status_code=409)
    try:
        with transaction.atomic():
            instance.delete()
    except ProtectedError:
        raise DomainError("记录已被业务引用，不能删除", code="RESOURCE_IN_USE", status_code=409) from None
