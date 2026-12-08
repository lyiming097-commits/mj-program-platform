"""Explicit source preparation; directory/product calls happen before row locks."""
import copy
import os
from decimal import Decimal
from urllib.parse import urlencode
from django.db import transaction
from django.utils import timezone
from ..domain.sales_records import SalesOrderRecord
from ..services.order_stage_access import can_enter_order
from .models import ProcurementPreparation
from .protocol import BridgeError, require, obj, text, quantity, business_date, digest, validate_payload
from .transport import call, credentials, exchange


def actor(request):
    user=str(getattr(request,'auth_user_id','') or '')
    who=str(getattr(request,'auth_actor_user_id','') or user)
    require(bool(user),'请先登录','UNAUTHENTICATED',401)
    return {'userId':user,'actorUserId':who,'isProxy':user!=who}


def order_for(request, order_id, *, write=False, lock=False):
    query=SalesOrderRecord.objects.select_for_update() if lock else SalesOrderRecord.objects
    order=query.filter(pk=order_id).first()
    require(order is not None,'订单不存在','SOURCE_NOT_FOUND',404)
    # Existing contract workspace is visible to authenticated App users. Write
    # scope is the responsible commercial user or the App administrator.
    actor(request)
    from ..services.order_stage_access import stage_access
    from ..api.sales_records import _can_edit_order
    _,roles=stage_access(request)
    require(bool(roles) and (_can_edit_order(request,order) or 'manager' in roles), '订单不存在或当前账号无权访问', 'ORDER_FORBIDDEN',403)
    if write: require(can_enter_order(request,order),'当前账号无权发布本订单采购需求','ORDER_FORBIDDEN',403)
    return order


def revision(order, expected):
    require(expected==order.updated_at.isoformat(),'订单已变化，请保留输入并重新核对','VERSION_CONFLICT',409)


def requested_due_date(row, delivery_date):
    return str(row.get('requestedDueDate') or delivery_date or '')


def source_rows(order):
    from ..api.sales_records import _details, _stored_split_product_lines, _materialize_contract_fallback_rows
    details = _details(order)
    rows=_materialize_contract_fallback_rows(_stored_split_product_lines(order),details)
    delivery_date = (details.get('delivery') or {}).get('date')
    parents={line.crm_product_line_id or str(line.pk):line for line in order.lines.all()}
    result=[]
    for row in rows:
        parent_id=str(row.get('sourceContractLineId') or '')
        require(parent_id in parents,'存在未关联合同产品的拆单行，请先核实来源','SOURCE_LINE_ORPHAN',409,line=str(row.get('id','')))
        parent=parents[parent_id]
        amount=parent.quantity if row.get('isContractFallback') else row.get('quantity')
        # Legacy saved split JSON has three-decimal numbers. Freeze its stored
        # decimal representation; the V1 wire and edits use strings exclusively.
        amount=quantity(str(amount))
        result.append({'sourceLineId':str(row['id']),'sourceContractLineId':parent_id,
            'itemCode':str(row.get('kingdeeCode') or row.get('productCode') or ''),
            'itemName':str(row.get('productName') or row.get('label') or ''),
            'unit':str(row.get('unit') or ''),'quantity':amount,
            'perUnitQuantity':quantity(str(row['perUnitQuantity']),'perUnitQuantity') if row.get('perUnitQuantity') is not None else None,
            'isCustom':row.get('isCustom') if type(row.get('isCustom')) is bool else (parent.customization_type=='custom' if parent.customization_type in ('standard','custom') else None),
            'requestedDueDate':requested_due_date(row, delivery_date),
            'model':str(row.get('specModel') or ''),'note':str(row.get('remark') or row.get('otherNote') or '')})
    return result


def company(subject_id):
    base=os.getenv('AUTH_DIRECTORY_INTERNAL_URL','http://auth-backend:8000/api/internal/directory').rstrip('/')
    value=exchange(base+'/company-entities/profiles/get',data={'id':subject_id},headers=credentials()).get('item')
    require(isinstance(value,dict) and str(value.get('id'))==subject_id and value.get('enabled',True) and not value.get('deletedAt'),
            '请选用有效的平台公司主体','COMPANY_SUBJECT_INVALID',409)
    return value


def catalog(params):
    allowed={k:v for k,v in params.items() if k in {'q','ids','codes','page','pageSize'}}
    return call('catalog-products?'+urlencode(allowed))


def validate_people(ids):
    from ..org_client import get_auth_organization_snapshot
    _,employees,_=get_auth_organization_snapshot()
    from ..permissions import _employee_directory
    valid=set(_employee_directory(employees))
    require(set(ids)<=valid,'申请人、业务员或商务不在有效人员目录中','EMPLOYEE_INVALID',409)


def build_preparation(request, order, data):
    obj(data,['documentDate','requesterUserId','companySubjectId','packagingMethod','warrantyPeriod','note','lines','attachments'])
    business_date(data['documentDate'],'documentDate')
    for key,limit in (('requesterUserId',64),('companySubjectId',128),('packagingMethod',255),('warrantyPeriod',100),('note',10000)):
        text(data[key],key,limit,empty=key in ('packagingMethod','warrantyPeriod','note'))
    subject=company(data['companySubjectId'])
    if order.crm_company_entity_id!=data['companySubjectId']:
        # Legacy IDs may only map through the current CRM directory and matching
        # registered tax identity, never by label or browser-supplied snapshots.
        if getattr(request,'_procurement_background',False):
            # Reuse only mapping evidence verified by the foreground service;
            # a worker must not invent a user token or trust browser snapshots.
            saved=ProcurementPreparation.objects.filter(order=order).first()
            evidence=saved.data.get('companyMapping',{}) if saved else {}
            require(evidence.get('sourceCompanyId')==order.crm_company_entity_id and
                evidence.get('companySubjectId')==data['companySubjectId'],
                '请先在采购资料中核实并保存平台公司主体映射','COMPANY_SUBJECT_INVALID',409)
            tax=str(evidence.get('taxNumber') or '').strip().upper()
        else:
            from ..api.sales_records import _crm_reference_json
            entities=_crm_reference_json(request,'company-entities').get('items',[])
            legacy=next((r for r in entities if str(r.get('id'))==order.crm_company_entity_id),{})
            tax=str(legacy.get('taxNumber') or '').strip().upper()
        require(bool(tax) and tax==str(subject.get('taxNumber') or '').strip().upper(),
                '旧公司主体须与平台主体的税号一致，请先核实公司目录','COMPANY_SUBJECT_INVALID',409)
    validate_people([data['requesterUserId'],order.owner_user_id,order.business_user_id])
    require(isinstance(data['lines'],list) and len(data['lines'])<=500,'执行行超过500条','PAYLOAD_TOO_LARGE',413)
    sources={row['sourceLineId']:row for row in source_rows(order)}
    require(all(isinstance(row,dict) for row in data['lines']),'执行行须为对象')
    require({row.get('sourceLineId') for row in data['lines']}==sources.keys() and len(data['lines'])==len(sources),'请逐行维护当前拆单结果','VERSION_CONFLICT',409)
    product_ids=[]
    for row in data['lines']:
        obj(row,['sourceLineId','requiresProcurement'],['productArchiveId','productArchiveRevision','requestedDueDate','isCustom',
            'customizationContent','materialAttribute','salesType','shippingMethod','labelContent','note','productMatch'])
        require(type(row['requiresProcurement']) is bool,'请明确是否需要采购')
        if row['requiresProcurement']:
            business_date(row.get('requestedDueDate'),'requestedDueDate')
            product_ids.append(str(row.get('productArchiveId','')))
    products={p['productArchiveId']:p for p in catalog({'ids':','.join(sorted(set(product_ids))),'pageSize':100})['items']} if product_ids else {}
    prepared=[]
    for row in data['lines']:
        source=sources[row['sourceLineId']]
        if not row['requiresProcurement']:
            prepared.append({'sourceLineId':row['sourceLineId'],'requiresProcurement':False}); continue
        product=products.get(str(row.get('productArchiveId')))
        require(product is not None,'请选择已同步的产品档案','PRODUCT_MAPPING_REQUIRED',409,line=row['sourceLineId'])
        require(row.get('productArchiveRevision')==product['productArchiveRevision'],'产品档案已变化，请重新核对','PRODUCT_CHANGED',409,line=row['sourceLineId'])
        confirmation=row.get('productMatch') or {}
        obj(confirmation,[],['explicitSelection','differencesConfirmed','quantityConfirmed','obsoleteConfirmed'])
        match={key:confirmation.get(key,False) for key in ('explicitSelection','differencesConfirmed','quantityConfirmed','obsoleteConfirmed')}
        require(not product['obsolete'] or match['obsoleteConfirmed'],'淘汰产品须明确确认','PRODUCT_MAPPING_REQUIRED',409)
        who=actor(request)
        match.update({'original':{k:source[k] for k in ('itemCode','itemName','unit','quantity')},
            'final':{**{k:product[k] for k in ('itemCode','itemName','unit')},'quantity':source['quantity']},
            'sourceProductRevision':product['productArchiveRevision'],'confirmedByUserId':who['userId'],
            'actorUserId':who['actorUserId'],'isProxy':who['isProxy'],'confirmedAt':timezone.now().isoformat()})
        prepared.append({'requiresProcurement':True,**{k:source[k] for k in ('sourceLineId','sourceContractLineId','quantity','perUnitQuantity')},
            **{k:product[k] for k in ('productArchiveId','productArchiveRevision','itemCode','itemName','unit','model','brand')},
            'requestedDueDate':row.get('requestedDueDate'),'isCustom':row.get('isCustom'),'productMatch':match,
            **{k:row.get(k,'') for k in ('customizationContent','materialAttribute','salesType','shippingMethod','labelContent','note')}})
    result=copy.deepcopy(data)
    result.update({'lines':prepared,'companyName':str(subject.get('companyName') or subject.get('name') or ''),
                   'sourceSignature':digest(list(sources.values())),
                   'companyMapping':{'sourceCompanyId':order.crm_company_entity_id,'companySubjectId':data['companySubjectId'],
                       'taxNumber':str(subject.get('taxNumber') or '').strip().upper()}})
    # An all-stock preparation is legal; publication will require withdrawal.
    if any(row['requiresProcurement'] for row in prepared): payload_from(order,result,[])
    return result


def payload_from(order, prepared, attachments):
    from ..api.sales_records import _details
    details=_details(order)
    require(prepared.get('sourceSignature')==digest(source_rows(order)),'拆单明细已变化，请重新核对采购资料','VERSION_CONFLICT',409)
    lines=[{k:v for k,v in row.items() if k!='requiresProcurement'} for row in prepared['lines'] if row['requiresProcurement']]
    require(bool(lines),'全部产品均无需采购，不能发布空任务；已发布的需求请撤回','EMPTY_PROCUREMENT_REQUIREMENT',409)
    for index,row in enumerate(lines,1):
        business_date(row.get('requestedDueDate'),'requestedDueDate')
        row['lineNo']=index
    payload={k:prepared[k] for k in ('documentDate','requesterUserId','companySubjectId','companyName','packagingMethod','warrantyPeriod','note')}
    payload.update({'title':order.project_name,'customerId':order.crm_customer_id,'customerName':order.customer_name,
        'projectName':order.project_name,'contractNumber':order.order_no,'salesUserId':order.owner_user_id,
        'businessUserId':order.business_user_id,'orderType':str(details.get('projectInfo',{}).get('orderType') or ''),
        'deliveryTerms':str(details.get('sectionOverrides',{}).get('section4') or details.get('delivery',{}).get('leadTimeText') or ''),
        'requestedDueDate':min(row['requestedDueDate'] for row in lines),'lines':lines,'attachments':attachments})
    return validate_payload(payload)


def save_preparation(request,order_id,data):
    obj(data,['expectedUpdatedAt','preparation'],['allowIncomplete'])
    order=order_for(request,order_id,write=True)
    require(not order.deleted_at and not order.archived_at and order.lifecycle not in ('cancelled','completed'),'订单已关闭，不能修改采购资料','ORDER_CLOSED',409)
    revision(order,data['expectedUpdatedAt'])
    if data.get('allowIncomplete') is True:
        from .automatic import validate_draft
        prepared=validate_draft(order,data['preparation'])
    else:
        prepared=build_preparation(request,order,data['preparation'])
    with transaction.atomic():
        order=order_for(request,order_id,write=True,lock=True)
        require(not order.deleted_at and not order.archived_at and order.lifecycle not in ('cancelled','completed'),'订单已关闭，不能修改采购资料','ORDER_CLOSED',409)
        revision(order,data['expectedUpdatedAt'])
        require(prepared['sourceSignature']==digest(source_rows(order)),'订单明细已变化','VERSION_CONFLICT',409)
        existing=order.procurement_releases.order_by('-revision').first()
        require(not existing or existing.company_subject_id==prepared['companySubjectId'],'已发布订单不能转公司','COMPANY_SUBJECT_FROZEN',409)
        row,_=ProcurementPreparation.objects.update_or_create(order=order,defaults={'data':prepared,'updated_by':actor(request)})
        from ..services.order_execution import execution_history
        execution_history(order,request,'save_procurement_preparation',{}, {'stage':'procurement','lineCount':len(prepared['lines'])})
        order.save(update_fields=['updated_at','execution_history'])
        from .automatic import enqueue
        enqueue(order,actor(request),reason='preparation')
    return row
