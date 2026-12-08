import {wrap,requireRow,warehouseId,locationId,quantity,operationKey} from './common.js';
import {transferNextAction} from '../operationFlow.js';
import {descriptionPayload} from '../finance/descriptions.js';

export function transferPayload(state,input) {
  const target=input.toWarehouseRecord || requireRow(state.warehouses,input.to,'调入仓库');
  const companyId=input.toCompanyId || state.meta.companyId; 
  if(target.id!==input.to || target.companyId!==companyId)throw new Error('调入仓库与目标公司不一致'); 
  const cross=companyId!==state.meta.companyId; 
  return {companyId:state.meta.companyId,toCompanyId:companyId,fromWarehouseId:warehouseId(state,input.from), 
     toWarehouseId:target.backendId||target.id,date:input.date,ownerName:input.owner,note:input.note||'', 
    sourceDisplay:input.source||'',...descriptionPayload(input),lines:(input.items||[]).map(entry=>{ 
      const stock=requireRow(state.stock,entry.stockId,'来源库存'); 
      if(entry.toMaterialId && entry.toMaterialId!==stock.materialId)throw new Error('调拨必须沿用来源的全局物料');
      if(cross && (!entry.toLocationRecord || entry.toLocationRecord.id!==entry.toLocation || entry.toLocationRecord.warehouseId!==input.to))throw new Error('请选择调入仓库所属的库位');
      return {sourceBalanceId:entry.stockId,quantity:quantity(entry.quantity),
        toLocationId:cross?entry.toLocation:locationId(state,input.to,entry.toLocation),
        toMaterialId:stock.materialId,...descriptionPayload(entry,true)};
    })};
}

export function createTransferActions(context) {
  const {state,api}=context;
  return {
    createTransfer:wrap(context,async input=>api.create('operations/transfers',{
      ...transferPayload(state,input),key:input.key||operationKey(context,'createTransfer',input)}),'transfer'),
    advanceTransfer:wrap(context,async (id,confirmation={})=>{
      const row=requireRow(state.transfers,id,'调拨单'),next=transferNextAction(row);
      if(!next)throw new Error(row.disabledReason||'当前调拨已无可办理操作');
      const key=operationKey(context,`transfers:${next.action}`,{id:row.backendId,companyId:state.meta.companyId,...confirmation});
      return {...await api.command('transfers',row.backendId,next.action,{...confirmation,companyId:state.meta.companyId,key,version:row.version}),_key:key};
    },'transfer'),
  };
}
