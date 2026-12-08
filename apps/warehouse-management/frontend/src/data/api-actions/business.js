import { wrap, requireRow, warehouseId, materialId, locationId, quantity, operationKey } from "./common.js";
import { createSourceActions } from "./sources.js";
import { createTransferActions } from './transfers.js';
import { descriptionPayload } from '../finance/descriptions.js';

export function createBusinessActions(context) {
  const {state,api}=context;
  const keyed=async(name,payload,provided)=>{const key=operationKey(context,name,payload,provided);return {...await api.runCommand(name,{...payload,key}),_key:key};};
  const command=async(resource,row,action,data={})=>{const key=operationKey(context,`${resource}:${action}`,{id:row.backendId,...data});return {...await api.command(resource,row.backendId,action,{...data,companyId:row.companyId,key,version:row.version,revision:row.revision}),_key:key};};
  const actions={...createSourceActions(context),...createTransferActions(context),
    lockStock:wrap(context,async(id)=>{const row=requireRow(state.stock,id,"库存");return keyed(row.status==="已锁定" ? "unlockStock" : "lockStock",{id:row.backendId,companyId:row.companyId,lockedQuantity:row.onHand});},"stock"),
    adjustStock:wrap(context,async(input)=>keyed("adjustStock",{companyId:requireRow(state.stock,input.stockId,"库存").companyId,balanceId:requireRow(state.stock,input.stockId,"库存").backendId,quantityDelta:quantity(input.quantity),zeroCostConfirmed:input.zeroCostConfirmed,reason:input.reason,date:state.meta.businessDate}),"stock"),
    createManualMovement:(input)=>wrap(context,async(input)=>{
      const outgoing=input.kind==="outbound";
      const payload={zeroCostConfirmed:input.zeroCostConfirmed,key:input.key || operationKey(context,'manualMovement',input),companyId:state.meta.companyId,warehouseId:warehouseId(state,input.warehouse),date:input.date,ownerName:input.owner,sourceDisplay:input.source || "",sourceDocumentId:input.source || "",note:input.note || "",partyName:input.party || "",targetName:input.target || input.party || "",inboundType:input.type,outboundType:input.type,...descriptionPayload(input),
        lines:(input.items||[]).map((entry)=>({...descriptionPayload(entry,true),...(outgoing ? {balanceId:entry.stockId,quantity:quantity(entry.quantity)} : {materialId:materialId(state,entry.materialId),quantity:quantity(entry.quantity),locationId:entry.location ? locationId(state,input.warehouse,entry.location) : null,batchNo:entry.batch,unitCost:entry.unitCost})}))};
      return {...await api.create(`operations/${outgoing ? "outbound" : "inbound"}`,payload),_recordKind:outgoing ? "outbound" : "inbound"};
    },input.kind==="outbound" ? "outbound" : "inbound")(input),
    prepareSalesShipment:wrap(context,async(id,lines)=>{const row=requireRow(state.outbound,id,"销售出库单");return command("outbound",row,"prepare",{lines});},"outbound"),
    createCount:wrap(context,async(input)=>{
      return api.create("operations/counts",{companyId:state.meta.companyId,warehouseId:warehouseId(state,input.warehouse),date:input.planDate || state.meta.businessDate,scopeDescription:input.scope || "全部库存",ownerName:input.owner,note:input.note || "",...(input.balanceIds === undefined ? {} : {balanceIds:input.balanceIds})});
    },"count"),
    advanceCount:wrap(context,async(id,confirmation={})=>{const row=requireRow(state.counts,id,"盘点任务");return command("counts",row,row.status==="待开始" ? "start" : "confirm",confirmation);},"count"),
    saveCountedQuantity:wrap(context,async(id,lines)=>{const row=requireRow(state.counts,id,"盘点任务");return command("counts",row,"record",{lines});},"count"),
    advanceMovement:(kind,id,confirmation={})=>wrap(context,async(recordId)=>{
      const row=requireRow(kind==="inbound" ? state.inbound : state.outbound,recordId,"单据");
      if(kind==="inbound" && row.status==="草稿")return command("inbound",row,"verify-arrival",{lines:row.items.map((entry)=>({id:entry.id,actualQuantity:quantity(entry.registeredQuantity ?? entry.quantity)}))});
      return command(kind,row,kind==="inbound" ? "post" : row.status==="待审核" ? "approve" : ["待拣货","待出库"].includes(row.status) ? "post" : "archive",confirmation);
    },kind)(id),
    verifyArrival:wrap(context,async(id,input)=>{
      const row=requireRow(state.inbound,id,"入库单");
      return command("inbound",row,"verify-arrival",{note:input.note || "",lines:row.items.map((entry)=>({id:entry.id,actualQuantity:quantity(input.quantities[entry.id]),batchNo:input.batches?.[entry.id] || entry.batch}))});
    },"inbound"),
    assignPutaway:wrap(context,async(id,input)=>{
      const row=requireRow(state.inbound,id,"入库单");
      return command("inbound",row,"putaway",{assigneeName:input.owner,lines:row.items.filter((entry)=>Number(row.purchaseOrderId && row.workflowVersion>=2 ? entry.acceptedQuantity : entry.quantity)>0).map((entry)=>({id:entry.id,locationId:locationId(state,row.warehouseId,input.locations[entry.id])}))});
    },"inbound"),
  };
  return actions;
}
