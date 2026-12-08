import { wrap, requireRow, warehouseId, quantity } from "./common.js";

const MASTER={company:["companies","companies"],warehouse:["warehouses","warehouses"],location:["locations","locations"],barcodeRule:["barcodeRules","barcode-rules"]};
const CONFIG=(group)=>{if(group!=="movement")throw new Error("仅支持出入库清单字段配置");return "movement-list-fields";};

export function createSettingsActions(context) {
  const {state,api}=context;
  const configRow=(group,key)=>requireRow(state.settings.movementListFields,key,"字段");
  const configWrite=(resource,row,data)=>api.patch(`configuration/${resource}`,row.backendId,{...data,companyId:state.meta.companyId,version:row.version,revision:state.configurationRevisions[resource]||"1"});
  const actions={
    saveMasterRecord:wrap(context,async(kind,input,originalId="")=>{
      const [collection,resource]=MASTER[kind] || [];
      if(!resource)throw new Error("未知基础资料类型");
      if(kind==='warehouse' && !String(input.managerUserId || '').trim())throw new Error('请从 Auth 人员名单选择负责人');
      const existing=originalId ? requireRow(state[collection],originalId,"基础资料") : null;
      const payload=kind==="company" ? {code:input.code,name:input.name,shortName:input.shortName || "",status:input.status} : kind==="warehouse" ? {code:input.code,name:input.name,warehouseType:input.type,locationDescription:input.location,capacity:quantity(input.capacity),managerUserId:input.managerUserId || '',managerName:input.manager,status:input.status}
        : kind==="location" ? {code:input.code,warehouseId:warehouseId(state,input.warehouse),zone:input.zone,category:input.category,carrier:input.carrier,allocationStrategy:input.strategy,smartFeatures:input.smart,pickingRoute:input.route,capacity:quantity(input.capacity),occupied:quantity(input.occupied),status:input.status}
        : {barcodeType:input.type,prefix:input.prefix,formatPattern:input.format,scene:input.scene,template:input.template,bindingRule:input.binding,status:input.status};
      if(!['company'].includes(kind))payload.companyId=existing?.companyId || state.meta.companyId;
      return existing ? api.patch(`master-data/${resource}`,existing.backendId,{...payload,version:existing.version}) : api.create(`master-data/${resource}`,payload);
    },"masterData",(kind)=>['company'].includes(kind)),
    toggleMasterStatus:wrap(context,async(kind,id)=>{
      const [collection,resource]=MASTER[kind];const row=requireRow(state[collection],id,"基础资料");
      return api.patch(`master-data/${resource}`,row.backendId,{...(!['company'].includes(kind) ? {companyId:state.meta.companyId} : {}),status:row.status==="停用" ? kind==="barcodeRule" || kind==="company" ? "启用" : "在用" : "停用",version:row.version});
    },"masterData",(kind)=>['company'].includes(kind)),
    deleteMasterRecord:wrap(context,async(kind,id)=>{const [collection,resource]=MASTER[kind];const row=requireRow(state[collection],id,"基础资料");return api.remove(`master-data/${resource}`,row.backendId,['company'].includes(kind) ? {} : {companyId:state.meta.companyId});},"masterData",(kind)=>['company'].includes(kind)),
    saveMaterialCompanyProfile:wrap(context,async(input)=>{
      const payload={companyId:state.meta.companyId,materialId:input.materialId,defaultWarehouseId:input.defaultWarehouse?warehouseId(state,input.defaultWarehouse):null};
      return input.id ? api.patch('master-data/material-company-profiles',input.id,{...payload,version:input.version})
        : api.create('master-data/material-company-profiles',payload);
    },'masterData'),
    saveConfigField:wrap(context,async(group,input,originalKey="")=>{
      const resource=CONFIG(group);const row=originalKey ? configRow(group,originalKey) : null;
      const payload={companyId:state.meta.companyId,fieldKey:input.key || `custom_${globalThis.crypto.randomUUID().slice(0,8)}`,label:input.label,sourceKey:input.sourceKey,description:input.description || "",enabled:input.enabled!==false,sortOrder:row?.order || state.settings.movementListFields.length+1,revision:state.configurationRevisions[resource]||"1"};
      return row ? configWrite(resource,row,payload) : api.create(`configuration/${resource}`,payload);
    },"configuration"),
    toggleConfigField:wrap(context,async(group,key)=>{const row=configRow(group,key);return configWrite(CONFIG(group),row,{enabled:!row.enabled});},"configuration"),
    deleteConfigField:wrap(context,async(group,key)=>{const resource=CONFIG(group),row=configRow(group,key);return api.remove(`configuration/${resource}`,row.backendId,{companyId:state.meta.companyId,revision:state.configurationRevisions[resource],version:row.version});},"configuration"),
    moveConfigField:wrap(context,async(group,key,direction)=>{
      const resource=CONFIG(group);const rows=[...state.settings.movementListFields].sort((a,b)=>a.order-b.order);
      const index=rows.findIndex((row)=>row.backendId===key),next=index+(direction==="up" || direction<0 ? -1 : 1);
      if(index<0 || next<0 || next>=rows.length)throw new Error("不能继续移动字段");
      [rows[index],rows[next]]=[rows[next],rows[index]];
      return api.create(`configuration/${resource}/reorder`,{companyId:state.meta.companyId,revision:state.configurationRevisions[resource],ids:rows.map((row)=>row.backendId)});
    },"configuration"),
    resetConfigFields:wrap(context,async(group)=>{const resource=CONFIG(group);return api.create(`configuration/${resource}/reset`,{companyId:state.meta.companyId,revision:state.configurationRevisions[resource]||"1"});},"configuration"),
    saveParameter:wrap(context,async(tab,input,originalName="")=>{
      const resource="parameters",row=originalName ? requireRow(state.settings.parameters[tab]||[],originalName,"参数") : null;
      const payload={companyId:state.meta.companyId,moduleKey:tab,name:input.name,scope:input.scope,value:input.value,status:input.status || "启用",icon:input.icon || "settings-2",sortOrder:row?.order || (state.settings.parameters[tab]?.length||0)+1,revision:state.configurationRevisions[resource]||"1"};
      return row ? configWrite(resource,row,payload) : api.create(`configuration/${resource}`,payload);
    },"configuration"),
    toggleParameter:wrap(context,async(tab,name)=>{const row=requireRow(state.settings.parameters[tab]||[],name,"参数");return configWrite("parameters",row,{status:row.status==="停用" ? "启用" : "停用"});},"configuration"),
    deleteParameter:wrap(context,async(tab,name)=>{const row=requireRow(state.settings.parameters[tab]||[],name,"参数");return api.remove("configuration/parameters",row.backendId,{companyId:state.meta.companyId,revision:state.configurationRevisions.parameters,version:row.version});},"configuration"),
    recordBarcodePrint:wrap(context,async(input)=>api.create("master-data/barcode-labels/printed",{companyId:input.companyId || state.meta.companyId,code:input.code,barcodeType:input.type,targetSnapshot:input.target,scene:input.scene}),"barcode"),
  };
  return actions;
}
