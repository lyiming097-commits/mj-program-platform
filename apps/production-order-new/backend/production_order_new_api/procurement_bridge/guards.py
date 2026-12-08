"""Published facts cannot drift silently; stage and finance writes remain independent."""
from django.db.models.signals import pre_save, pre_delete
from django.dispatch import receiver
from ..domain.sales_records import SalesOrderRecord,SalesOrderLine
from ..services import DomainError
from .models import ProcurementRelease, ProcurementProjection


def protected(order_id):
    last=ProcurementRelease.objects.filter(order_id=order_id).order_by('-revision').first()
    if not last:return False
    if last.action!='upsert':
        projection=ProcurementProjection.objects.filter(order_id=order_id).first()
        response=projection.receipt if projection else {}
        return not (response.get('releaseId')==str(last.pk) and response.get('status') in ('withdrawn','cancelled'))
    return not last.order.procurement_returns.filter(status__in=['open','resubmitted']).exists()


def effective_details(data):
    data=data if isinstance(data,dict) else {}
    products=data.get('productLines')
    products=products if isinstance(products,list) else []
    sections=data.get('sectionOverrides')
    sections=sections if isinstance(sections,dict) else {}
    project=data.get('projectInfo')
    project=project if isinstance(project,dict) else {}
    fields=('id','productId','kingdeeCode','productName','specModel','unit','quantity','customizationType','otherNote','remark')
    return {'products':[{k:r.get(k) for k in fields} for r in products if isinstance(r,dict)],
        'delivery':data.get('delivery'),'deliveryTerms':sections.get('section4'),
        'orderType':project.get('orderType')}


@receiver(pre_save,sender=SalesOrderRecord,dispatch_uid='commerce-procurement-order-guard')
def order_guard(sender,instance,raw=False,**kwargs):
    if raw or instance._state.adding or getattr(instance,'_procurement_cancellation',False):return
    old=sender.objects.filter(pk=instance.pk).first()
    if not old:return
    has_release=ProcurementRelease.objects.filter(order=old).exists()
    if has_release and (old.deleted_at!=instance.deleted_at or old.lifecycle!='cancelled' and instance.lifecycle=='cancelled'):
        raise DomainError('订单已有采购发布记录，请通过正式撤回或取消流程处理',code='PROCUREMENT_FORMAL_CHANGE_REQUIRED',status=409)
    fields=('project_name','customer_name','crm_customer_id','crm_company_entity_id','owner_user_id','business_user_id','split_product_lines')
    changed=any(getattr(old,key)!=getattr(instance,key) for key in fields) or effective_details(old.details)!=effective_details(instance.details)
    if changed and protected(instance.pk):
        raise DomainError('采购需求已正式发布；请先撤回并确认采购未执行，或按采购退回要求修正后重新提交',code='PROCUREMENT_FORMAL_CHANGE_REQUIRED',status=409)
    if has_release and old.crm_company_entity_id!=instance.crm_company_entity_id:
        raise DomainError('已发布采购需求不能跨公司变更主体',code='COMPANY_SUBJECT_FROZEN',status=409)


@receiver(pre_delete,sender=SalesOrderRecord,dispatch_uid='commerce-procurement-delete-guard')
def delete_guard(sender,instance,**kwargs):
    if ProcurementRelease.objects.filter(order=instance).exists():
        raise DomainError('已发布订单须保留历史，不能物理删除',code='PROCUREMENT_FORMAL_CHANGE_REQUIRED',status=409)


@receiver(pre_save,sender=SalesOrderLine,dispatch_uid='commerce-procurement-line-guard')
def line_guard(sender,instance,raw=False,**kwargs):
    if raw or not protected(instance.order_id):return
    old=sender.objects.filter(pk=instance.pk).first()
    fields=('crm_product_line_id','product_name','kingdee_code','unit','quantity','customization_type')
    if not old or any(getattr(old,key)!=getattr(instance,key) for key in fields):
        raise DomainError('采购需求已发布，请先正式撤回或按采购退回修正',code='PROCUREMENT_FORMAL_CHANGE_REQUIRED',status=409)


@receiver(pre_delete,sender=SalesOrderLine,dispatch_uid='commerce-procurement-line-delete-guard')
def line_delete_guard(sender,instance,**kwargs):
    if protected(instance.order_id):
        raise DomainError('采购需求已发布，不能删除来源行',code='PROCUREMENT_FORMAL_CHANGE_REQUIRED',status=409)


from django.db.models.signals import post_save


@receiver(post_save,sender=SalesOrderRecord,dispatch_uid='commerce-procurement-auto-invalidation')
def auto_invalidation(sender,instance,raw=False,**kwargs):
    if raw or getattr(instance,'_procurement_auto_preparation',False):return
    from .automatic import observe_order
    observe_order(instance)


from django.db.models.signals import post_delete
from ..domain.sales_records import SalesRecordAttachment


@receiver(post_save,sender=SalesRecordAttachment,dispatch_uid='commerce-procurement-file-invalidation')
@receiver(post_delete,sender=SalesRecordAttachment,dispatch_uid='commerce-procurement-file-delete-invalidation')
def auto_file_invalidation(sender,instance,raw=False,**kwargs):
    if raw or not instance.order_id:return
    order=SalesOrderRecord.objects.filter(pk=instance.order_id).first()
    if order:
        from .automatic import observe_order
        observe_order(order)
