import {quantityText,quantityUnits} from '../../utils/quantities.js';
import {descriptionPayload} from '../finance/descriptions.js';

export const newBatchLine = () => ({clientKey:crypto.randomUUID(),id:'',feedingLineId:'',materialId:'',code:'',name:'',unit:'',balanceId:'',quantity:'1',toLocationId:'',toMaterialId:''});

export function newBatchGroup(type,state,ordinal=1) {
  const warehouses=state.warehouses.filter(row=>row.status==='在用');
  return {clientKey:crypto.randomUUID(),number:`新建单据 ${ordinal}`,ordinal,id:'',version:'',taskId:'',
    warehouseId:warehouses[0]?.id||'',fromWarehouseId:warehouses[0]?.id||'',toWarehouseId:warehouses[1]?.id||'',
    toCompanyId:state.meta.companyId,toWarehouseRecord:warehouses[1]||null,
    date:state.meta.businessDate,ownerName:'',receiverName:'',targetName:'',note:'',confirmed:false,
    lines:[newBatchLine()]};
}

export function candidateBatchDraft(candidate,type,stage,state) {
  const record=candidate.record;
  const raw=type==='production'&&stage==='create'?record.feedingLines:record.lines;
  return {...newBatchGroup(type,state),id:stage==='create'?'':candidate.id,version:candidate.version,
    number:candidate.number,snapshot:record,taskId:record.productionTaskId || (type==='production'?record.id:''),
    warehouseId:record.warehouseId || state.warehouses.find(row=>row.status==='在用')?.id || '',
    fromWarehouseId:record.fromWarehouseId||'',toWarehouseId:record.toWarehouseId||'',
    fromCompanyId:record.companyId,toCompanyId:record.toCompanyId||record.companyId,
    date:record.documentDate||record.requisitionDate||record.plannedDate||state.meta.businessDate,
    receiverName:record.receiverName||'',targetName:record.targetName||'',ownerName:record.ownerName||'',note:record.note||'',
    lines:(raw||[]).filter(line=>!(type==='production'&&stage==='create')||quantityUnits(line.progress?.remaining)>0n).map(line=>({
      clientKey:crypto.randomUUID(),id:stage==='create'?'':line.id,feedingLineId:line.feedingLineId||(type==='production'?line.id:''),
      materialId:line.materialId,code:line.materialCode,name:line.materialName,specification:line.specification,unit:line.unit,
      balanceId:line.balanceId||line.sourceBalanceId||'',toLocationId:line.toLocationId||'',
      toMaterialId:line.toMaterialId,toMaterialCode:line.toMaterialCode,toMaterialName:line.toMaterialName,toBatchNo:line.toBatchNo,
      fromLocationCode:line.fromLocationCode,toLocationCode:line.toLocationCode,
      unitCost:line.unitCost??line.sourceUnitCost,batchNo:line.batchNo||'',locationId:line.locationId||line.fromLocationId||'',
      quantity:line.quantity||line.requestedQuantity||line.progress?.remaining||'0',
      preparedQuantity:line.preparedQuantity??line.progress?.remaining??'0',actualIssuedQuantity:line.actualIssuedQuantity||'0',
      remainingQuantity:line.remainingQuantity??line.progress?.remaining??quantityText(quantityUnits(line.requestedQuantity||'0')-quantityUnits(line.actualIssuedQuantity||'0')),
      actualQuantity:quantityText(quantityUnits(line.preparedQuantity??'0')-quantityUnits(line.actualIssuedQuantity??'0')),
      unissuedReason:line.unissuedReason||'',
    }))};
}

export function buildOutboundBatch(type,stage,groups) {
  return {type,stage,key:crypto.randomUUID(),items:groups.map(group=>{
    const identity={key:crypto.randomUUID(),...(stage==='create'?{clientKey:group.clientKey}:{id:group.id}),...(group.version?{version:group.version}:{})};
    const header={date:group.date,ownerName:group.ownerName||undefined,note:group.note,...(stage==='create'&&['other','transfer'].includes(type)?{sourceDisplay:group.sourceDisplay||''}:{}),...descriptionPayload(group)};
    if(type==='production'&&['create','save'].includes(stage))return {...identity,...header,
      taskId:group.taskId,warehouseId:group.warehouseId,receiverName:group.receiverName,
      lines:group.lines.map(line=>({...(line.id?{id:line.id}:{}),feedingLineId:line.feedingLineId,
        ...(line.balanceId?{balanceId:line.balanceId}:{}),preparedQuantity:line.preparedQuantity,unissuedReason:line.unissuedReason||''}))};
    if(type==='production'&&stage==='post')return {...identity,receiverName:group.receiverName,
      lines:group.lines.map(line=>({id:line.id,actualQuantity:line.actualQuantity,unissuedReason:line.unissuedReason||''}))};
    if(type==='sales'&&stage==='prepare')return {...identity,lines:group.lines.map(line=>({id:line.id,balanceId:line.balanceId}))};
    if(type==='other'&&stage==='create')return {...identity,...header,warehouseId:group.warehouseId,targetName:group.targetName,
      receiverName:group.receiverName,lines:group.lines.map(line=>({balanceId:line.balanceId,quantity:line.quantity,...descriptionPayload(line,true)}))};
    if(type==='transfer'&&stage==='create')return {...identity,...header,fromWarehouseId:group.fromWarehouseId,toWarehouseId:group.toWarehouseId,toCompanyId:group.toCompanyId,
      lines:group.lines.map(line=>({sourceBalanceId:line.balanceId,toLocationId:line.toLocationId,...(line.toMaterialId?{toMaterialId:line.toMaterialId}:{}),quantity:line.quantity,...descriptionPayload(line,true)}))};
    return identity;
  })};
}
