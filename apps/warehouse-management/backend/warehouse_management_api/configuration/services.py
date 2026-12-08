from django.db import transaction, IntegrityError

from ..inventory.locking import lock_command
from warehouse_management_api.access.models import AppConfigurationRevision
from warehouse_management_api.configuration.models import DashboardWidget, InventoryQueryField, MovementListField, WarehouseParameter
from ..application.projections import record_values
from ..application.validation import validate_resource
from ..application.contracts import assert_version
from ..application.errors import DomainError
from .catalog import MOVEMENT_SOURCES, DEFAULTS, AGING_RULE_NAMES, supported_parameter
from ..companies.scope import get_company

RESOURCES={"inventory-query-fields":InventoryQueryField,"movement-list-fields":MovementListField,"dashboard-widgets":DashboardWidget,"parameters":WarehouseParameter}


@transaction.atomic
def configuration_snapshot(resource, company_id=None):
    if resource not in RESOURCES:
        raise DomainError("配置类别不存在",code="NOT_FOUND",status_code=404)
    company=get_company(company_id)
    if company is None:
        from .display_defaults import display_defaults
        return {"ok":True,"companyId":"all","revision":None,"readOnly":True,"items":display_defaults(resource)}
    key=f"configuration:{company.pk}:{resource}"
    lock_command("configuration_resource",key)
    state=AppConfigurationRevision.objects.filter(key=key).first()
    rows = RESOURCES[resource].objects.filter(company=company)
    if resource == 'parameters':
        rows = rows.filter(module_key='agingRules', name__in=AGING_RULE_NAMES)
    return {"ok":True,"companyId":str(company.pk),"revision":str(state.revision if state else 1),"items":[record_values(row) for row in rows.order_by("sort_order","pk")]}


@transaction.atomic
def save_configuration(resource,payload,*,actor,pk=None,delete=False):
    if resource == 'inventory-query-fields':
        raise DomainError('库存查询条件配置已停用', code='METHOD_NOT_ALLOWED', status_code=405)
    company=get_company(payload.get("companyId"),required=True,active=True,lock=True)
    key=f"configuration:{company.pk}:{resource}"
    lock_command("configuration_resource",key)
    if resource not in RESOURCES or not isinstance(payload,dict):
        raise DomainError("配置请求无效",code="INVALID_CONFIGURATION")
    state,_=AppConfigurationRevision.objects.select_for_update().get_or_create(key=key,defaults={"revision":1})
    assert_version(str(state.revision),payload.get("revision"))
    model=RESOURCES[resource]
    instance=model.objects.select_for_update().filter(pk=pk).first() if pk else None
    if pk and instance is None:
        raise DomainError("配置记录不存在",code="NOT_FOUND",status_code=404)
    if instance:
        if instance.company_id != company.pk:
            raise DomainError("配置不属于所选公司", code="COMPANY_MISMATCH")
        assert_version(instance.updated_at.isoformat(),payload.get("version"))
    data={key:value for key,value in payload.items() if key not in ("revision",)}
    if resource == 'parameters':
        if instance and not supported_parameter(instance.module_key, instance.name):
            raise DomainError('配置项已停用', code='NOT_FOUND', status_code=404)
        module = data.get('moduleKey', getattr(instance, 'module_key', ''))
        name = data.get('name', getattr(instance, 'name', ''))
        if not supported_parameter(module, name):
            raise DomainError('仅支持三项库龄阈值配置', code='INVALID_CONFIGURATION')
    if delete:
        builtin_keys={row["key"] for row in DEFAULTS.get("movementListFields",[])}
        if instance is None:
            raise DomainError("需要配置记录",code="INVALID_CONFIGURATION")
        if getattr(instance,"field_key",None) in builtin_keys:
            instance.enabled=False
            instance.save(update_fields=["enabled","updated_at"])
        elif getattr(instance,"is_builtin",False):
            instance.status="停用"
            instance.save(update_fields=["status","updated_at"])
        else:
            instance.delete()
    else:
        allowed=MOVEMENT_SOURCES if resource=="movement-list-fields" else None
        source=data.get("sourceKey",data.get("source_key",getattr(instance,"source_key",None)))
        if allowed is not None and source not in allowed:
            raise DomainError("字段数据源不合法",code="INVALID_FIELD_SOURCE")
        serializer=validate_resource(model,data,instance=instance)
        try:
            with transaction.atomic():
                instance=serializer.save()
        except IntegrityError:
            raise DomainError("配置键重复或数值错误",code="CONSTRAINT_CONFLICT",status_code=409) from None
    state.revision+=1
    state.save(update_fields=["revision","updated_at"])
    result=configuration_snapshot(resource,company.pk)
    if instance and not delete:
        result["item"]=record_values(instance)
    return result


@transaction.atomic
def configuration_command(resource,action,payload,*,actor):
    company=get_company(payload.get("companyId"),required=True,active=True,lock=True)
    if resource not in ("movement-list-fields",) and not (resource=='dashboard-widgets' and action=='reorder'):
        raise DomainError("此类配置不支持批量命令",code="INVALID_OPERATION")
    key=f"configuration:{company.pk}:{resource}"
    lock_command("configuration_resource",key)
    state,_=AppConfigurationRevision.objects.select_for_update().get_or_create(key=key,defaults={"revision":1})
    assert_version(str(state.revision),payload.get("revision"))
    model=RESOURCES[resource]
    if action=="reorder":
        try: ids=[int(value) for value in payload["ids"]]
        except (KeyError,ValueError,TypeError): raise DomainError("排序 ID 无效",code="INVALID_CONFIGURATION") from None
        current=set(model.objects.filter(company=company).values_list("pk",flat=True))
        if len(ids)!=len(set(ids)) or set(ids)!=current:
            raise DomainError("排序必须包含每个配置字段且不能重复",code="REVISION_CONFLICT",status_code=409)
        for position,ident in enumerate(ids,1):
            model.objects.filter(pk=ident).update(sort_order=position)
    elif action=="reset":
        defaults=DEFAULTS["movementListFields"]
        for position,row in enumerate(defaults,1):
            values={"label":row["label"],"source_key":row["sourceKey"],"description":row["description"],"enabled":row["enabled"],"sort_order":position}
            model.objects.update_or_create(company=company,field_key=row["key"],defaults=values)
    else:raise DomainError("配置命令不存在",code="INVALID_OPERATION")
    state.revision+=1
    state.save(update_fields=["revision","updated_at"])
    return configuration_snapshot(resource,company.pk)
