export const API = '/api/procurement-management';
export const category = value => ({finished:'成品',semi_finished:'半成品',material:'物料'})[value] || '物料';
export const supplyLabel = value => ({buy:'外购',make:'自制',outsource:'外协',pending:'待确认办理方式'})[value] || '外购';
export const personName = (data,id) => data.people.employees.find(p=>p.userId===id)?.name || id || '';
export const itemFields = row => ({...row,code:row.itemCode||row.code||'',name:row.itemName||row.name||'',price:row.unitPrice??'',due:row.requestedDueDate||row.requiredDate||'',custom:!!row.isCustom,requirement:row.note||'',category:supplyLabel(row.supply||row.defaultSupply),stockCategory:category(row.itemCategory||row.kind)});

export function integrationError(error) {
  if(error.integration) return error;
  const fields={};
  const names={title:'name',requesterUserId:'requester',departmentId:'department',requestedDueDate:'due',confirmedDeliveryDate:'confirmedDate',buyerUserId:'buyer',approverUserId:'approver',supplierProfileId:'supplier',lines:'products',itemName:'name',itemCode:'code',unitPrice:'price'};
  function collect(value,path=[]){
    if(Array.isArray(value)&&value.every(x=>typeof x==='string')) { fields[path.map(k=>names[k]||k).join('.')]=value.join('；'); return; }
    if(value&&typeof value==='object')for(const [k,v] of Object.entries(value)){
      if(!path.length&&['reservationCommandId','reservationStatus','reservationRetryAllowed'].includes(k))continue;
      collect(v,[...path,k]);
    }
    else if(typeof value==='string')fields[path.map(k=>names[k]||k).join('.')]=value;
  }
  collect(error.data?.detail);
  const materialError=/^(MATERIAL_|SOURCE_MATERIAL_|BOM_MATERIAL_|INVALID_SOURCE_MATERIAL|INVALID_MATERIAL_SUPPLY|PRODUCT_ARCHIVE_|STALE_MATERIAL_)/.test(error.code||error.data?.code||'');
  const message=error.status===409&&!materialError&&['VERSION_CONFLICT','REVISION_CONFLICT','SETTINGS_REVISION_CONFLICT'].includes(error.code||error.data?.code)?'采购设置已被其他人修改。草稿已保留，请重新加载并核对后再提交。':error.message||'接口请求失败，请重试。';
  return Object.assign(new Error([message,...Object.values(fields)].filter(Boolean).join('；'),{cause:error}),{fields,status:error.status,code:error.code,data:error.data,integration:true});
}

export function unsupported(){ throw new Error('此操作尚未接入后端，本次未保存。'); }
