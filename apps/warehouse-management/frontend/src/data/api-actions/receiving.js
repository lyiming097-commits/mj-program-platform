import {wrap,requireRow,quantity,operationKey,warehouseId,locationId} from "./common.js";
import {createBatchInboundActions} from './batchInbound.js';
export function createReceivingActions(context){
  const {api,state}=context;
  const command=async(resource,id,action,payload)=>{
    const body={...payload,companyId:state.meta.companyId};
    const key=operationKey(context,`${resource}:${id}:${action}`,body);
    return {...await api.command(resource,id,action,{...body,key}),_key:key};
  };
  return {
    ...createBatchInboundActions(context),
    consumeOutsourced:wrap(context,async(id,input)=>command("inbound",id,"consumption",input),"inbound"),
    createReturnReceipt:wrap(context,async(input)=>api.create("operations/inbound",{companyId:state.meta.companyId,key:input.key,inboundType:"退料入库",zeroCostConfirmed:input.zeroCostConfirmed,warehouseId:input.warehouse,date:input.date,ownerName:input.ownerName,note:input.note,lines:input.lines}),"inbound"),
    createPurchaseReceipts:wrap(context,async(input)=>api.create("operations/purchase-orders/batch-receive",{
      companyId:state.meta.companyId,zeroCostConfirmed:input.zeroCostConfirmed,
      orders:input.orders.map(order=>({
        orderId:order.orderId,key:order.key,revision:order.revision,date:input.date,ownerName:input.ownerName,note:input.note||"",
        lines:order.lines.filter(line=>line.selected).map(line=>({
          lineId:line.lineId,quantity:quantity(line.quantity),unitCost:line.unitCost,
          warehouseId:warehouseId(state,line.warehouse),locationId:locationId(state,line.warehouse,line.location),
        })),
      })),
    }),"inbound"),
    inspectReceipt:wrap(context,async(id,input)=>{const row=requireRow(state.inbound,id);return api.command("inbound",row.backendId,"quality",{companyId:state.meta.companyId,key:input.key || operationKey(context,`quality:${id}`,input),version:input.version ?? row.version,note:input.note||"",lines:input.lines.map(line=>({id:line.id,actualQuantity:quantity(line.actualQuantity),acceptedQuantity:quantity(line.acceptedQuantity),rejectedQuantity:quantity(line.rejectedQuantity),note:line.note||""}))});},"inbound"),
    inspectReceipts:wrap(context,async(input)=>api.create("operations/inbound/batch-quality",{...(Array.isArray(input)?{receipts:input}:input),companyId:state.meta.companyId}),"inbound"),
    createPurchaseReturn:wrap(context,async(input)=>{const body={...input,companyId:state.meta.companyId};const key=operationKey(context,"purchaseReturn",body,input.key);return {...await api.create("operations/purchase-returns",{...body,key}),_key:key};},"purchaseReturn"),
    advancePurchaseReturn:wrap(context,async(id)=>{const row=requireRow(state.purchaseReturns,id);return command("purchase-returns",row.backendId,row.status==="待下推"?"handoff":"confirm-return",{version:row.version});},"purchaseReturn"),
  };
}
