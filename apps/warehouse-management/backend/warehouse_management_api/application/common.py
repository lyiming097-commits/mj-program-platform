from datetime import datetime, time
from django.utils import timezone

from ..application.contracts import parse_date
from ..application.errors import DomainError
from ..companies.scope import assert_same_company


def get_object(model,ident,*,lock=False):
    try:
        ident=int(ident)
        if ident<1 or ident>=2**63:raise ValueError()
    except (ValueError,TypeError,OverflowError):
        raise DomainError("记录 ID 格式错误",code="INVALID_ID") from None
    instance=model.objects.filter(pk=ident).first()
    if instance is None:raise DomainError("记录不存在",code="NOT_FOUND",status_code=404)
    if lock:
        from ..master_data.categories.numbering import lock_catalog
        lock_catalog()
        assert_same_company(instance)
        instance=model.objects.select_for_update(of=("self",)).get(pk=ident)
    return instance


def business_time(value=None):
    day=parse_date(value) if value else timezone.localdate()
    return timezone.make_aware(datetime.combine(day,time(hour=12)))


def creator(actor, payload=None):
    owner=str((payload or {}).get("ownerName") or actor.name).strip()
    if not owner or len(owner)>128:
        raise DomainError("负责人姓名必填且不能超过128字",code="INVALID_OWNER")
    return {"created_by_id":actor.user_id,"created_by_name":actor.name,
            "owner_user_id":actor.user_id if owner==actor.name else "","owner_name":owner}


def require_state(instance,states):
    if instance.status not in states:
        raise DomainError("当前状态不能执行此操作",code="INVALID_STATE",status_code=409)


def check_version(instance,version):
    from ..application.contracts import assert_version
    expected=version.isoformat() if isinstance(version,datetime) else version
    assert_version(instance.updated_at.isoformat(),expected)


def require_active(warehouse,material,location=None,*,allow_locked=False):
    assert_same_company(warehouse, material, location)
    from ..master_data.catalog_sync.readiness import require_usable
    require_usable(material)
    allowed=("在用","预警","锁定") if allow_locked else ("在用","预警")
    if warehouse.status!="在用" or material.status!="启用" or (location and (location.warehouse_id!=warehouse.pk or location.status not in allowed)):
        raise DomainError("仓库、物料或库位不可用于当前作业",code="RESOURCE_INACTIVE",status_code=409)


def record_event(model,relation,document,actor,text,*,before="",after="",event_type="status"):
    return model.objects.create(**{relation:document},event_type=event_type,from_status=before,to_status=after,occurred_at=timezone.now(),text=text,**actor.audit_fields())
