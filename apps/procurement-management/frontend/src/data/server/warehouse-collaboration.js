import { singleLedger } from '../../domain/operation-ledger.js';
import { warehouseDispatchReason } from '../../domain/warehouse-dispatch.js';

/** Procurement line IDs are UI IDs; publication commands group them by real order UUID. */
export function dispatchDraft(state, payload) {
 const ids=payload.purchaseIds||[payload.purchaseId];
 if(!ids.length||new Set(ids).size!==ids.length)throw new Error('请选择不重复的采购明细。');
 singleLedger(ids.map(id=>state.purchases.find(row=>row.id===id)));
 const grouped=new Map();
 for(const id of ids){
  const purchase=state.purchases.find(row=>row.id===id),order=purchase?.server;
  const reason=warehouseDispatchReason(state,id);
  if(reason)throw new Error(reason);
  if(!grouped.has(order.id))grouped.set(order.id,{orderId:order.id,expectedVersion:order.version,contractId:order.orderedContractId,lineIds:[]});
  grouped.get(order.id).lineIds.push(order.lineId);
 }
 return {key:crypto.randomUUID(),items:[...grouped.values()],purchaseId:payload.purchaseId,purchaseIds:ids,note:''};
}

export async function dispatchWarehouse(state, payload, post) {
 const draft=payload.items?payload:dispatchDraft(state,payload);
 await post('purchases/warehouse-dispatches',{key:draft.key,items:draft.items,note:draft.note||''});
 return {purchaseId:payload.purchaseId,purchaseOrderIds:draft.items.map(item=>item.orderId)};
}

export async function updateWarehouseReturn(state,payload,post){
 const purchase=state.purchases.find(row=>row.id===payload.purchaseId);
 const request=purchase?.returns.find(row=>row.id===payload.returnId)?.server;
 if(!request)throw new Error('退货申请不存在，请重新加载。');
 const base={expectedVersion:payload.expectedVersion||request.version};
 let operation,input;
 if(payload.action==='cancel'){
  if(request.warehouseReturnLineId)throw new Error('仓储退货依据不能从采购撤销，请在仓储查看原退货单。');
  operation='cancel';input={...base,note:payload.note||''};
 }else if(payload.action==='ship'){
  operation='logistics';input={...base,transport:({'物流寄回':'carrier','供应商上门取货':'supplier_pickup','自行送回':'self_delivery'})[payload.transportMode]||payload.transportMode,carrier:payload.carrier||'',
   trackingNumber:payload.tracking||'',handoverContact:payload.receiver||'',handoverPhone:payload.phone||'',
   returnAddress:payload.returnAddress||'',freightAmount:payload.freight===''?null:String(payload.freight??'0'),
   freightBearer:payload.freightPayer||'',logisticsNote:payload.logisticsNote||'',
   shippedAt:payload.shippedAt?`${payload.shippedAt}T00:00:00+08:00`:null};
 }else{
  const method=({'退货退款':'refund','退货补发':'resend','换货':'exchange','维修':'repair','折价接收':'discount_accept'})[payload.method];
  if(!method)throw new Error('请选择有效的供应商处理方式。');
  operation='resolutions';input={...base,method,note:payload.note||'',close:!!payload.close};
 }
 await post(`purchase-returns/${request.id}/${operation}`,input);
 return {purchaseId:purchase.id};
}

export function projectReturn(row){
 const last=row.resolutions?.at(-1),method=({'refund':'退货退款','resend':'退货补发','exchange':'换货','repair':'维修','discount_accept':'折价接收'})[last?.method];
 return {...row,status:({requested:'pending',cancelled:'cancelled',shipped:'shipped',processing:'processing',completed:'completed'})[row.status]||row.status,
  note:row.reason,problem:row.issueDescription,tracking:row.trackingNumber,
  logistics:{transportMode:({'carrier':'物流寄回','supplier_pickup':'供应商上门取货','self_delivery':'自行送回'})[row.transport]||row.transport,carrier:row.carrier,trackingNumber:row.trackingNumber,shippedAt:row.shippedAt,
   receiver:row.handoverContact,phone:row.handoverPhone,returnAddress:row.returnAddress,freight:row.freightAmount,
   freightPayer:row.freightBearer,logisticsNote:row.logisticsNote},
  resolution:last?{method,note:last.note,closedAt:last.closed?last.createdAt:null}:null,server:row};
}
