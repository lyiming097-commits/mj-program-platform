import { wrap, requireRow, warehouseId, locationId, quantity, operationKey } from "./common.js";
import { activeProductionRequisition, feedingDemandProgress, productionFeedingEligibility } from "../productionFeedingEligibility.js";

export function requisitionPayload(context,input) {
  const {state}=context;
  const task=requireRow(state.productionTasks,input.taskId,"生产任务");
  const existing=input.id ? requireRow(state.productionRequisitions,input.id,"领料单") : null;
  return {companyId:task.companyId,taskId:task.backendId, id:existing?.backendId,warehouseId:warehouseId(state,input.warehouse),date:input.date,receiverName:input.receiver || "",ownerName:input.owner,note:input.note || "",revision:input.revision ?? existing?.revision,
    lines:(input.lines||[]).map((line)=>({id:line.id,feedingLineId:line.feedingLineId,balanceId:line.stockId || null,requestedQuantity:quantity(line.quantity),preparedQuantity:quantity(line.preparedQuantity || 0),actualQuantity:quantity(line.actualQuantity || 0),unissuedReason:line.unissuedReason || ""}))};
}

export function createSourceActions(context) {
  const {state,api}=context;
  function requireFeeding(input, action) {
    const requisition=requireRow(state.productionRequisitions,input.id,"领料单");
    const task=requireRow(state.productionTasks,input.taskId || requisition.taskId,"生产任务");
    const eligibility=productionFeedingEligibility(state,task,{requisition,action});
    if(!eligibility.canWork)throw new Error(eligibility.disabledReason);
  }
  const transition=(action)=>wrap(context,async(input)=>{
    requireFeeding(input,action);
    return api.command("requisitions",input.id,action,{companyId:state.meta.companyId,version:String(input.revision)});
  },"requisition");
  const run=async(name,payload,provided)=>{
    const key=operationKey(context,name,payload,provided);
    return {...await api.runCommand(name,{...payload,key}),_key:key};
  };
  const actions={
    createPurchaseReceipt:wrap(context,async(input)=>{
      const order=requireRow(state.purchaseOrders,input.orderId,"采购订单");
      const payload={zeroCostConfirmed:input.zeroCostConfirmed,companyId:order.companyId,orderId:order.backendId,...(input.revision != null ? {revision:input.revision} : {}),date:input.date,ownerName:input.owner,note:input.note || "",lines:(input.lines||[]).filter((entry)=>entry.selected!==false).map((entry)=>{
        const warehouse=entry.warehouse || input.warehouse;
        return {lineId:entry.lineId,warehouseId:warehouseId(state,warehouse),locationId:locationId(state,warehouse,entry.location || input.location),quantity:quantity(entry.quantity),unitCost:entry.unitCost};
      })};
      return run("purchaseReceipt",payload,input.submissionToken || input.key);
    },"inbound"),
    createOutsourcedReceipt:wrap(context,async(input)=>{
      const order=requireRow(state.outsourcedOrders,input.orderId,"委外订单");
      return run("outsourcedReceipt",{zeroCostConfirmed:input.zeroCostConfirmed,companyId:order.companyId,orderId:order.backendId,...(input.revision != null ? {revision:input.revision} : {}),date:input.date,ownerName:input.owner,note:input.note||"",lines:(input.lines||[]).filter(line=>line.selected!==false).map(line=>({lineId:line.lineId,warehouseId:warehouseId(state,line.warehouse),locationId:locationId(state,line.warehouse,line.location),quantity:quantity(line.quantity),unitCost:line.unitCost,batchNo:line.batch||""}))},input.submissionToken||input.key);
    },"inbound"),
    createProductionReceipt:wrap(context,async(input)=>{
      const task=requireRow(state.productionTasks,input.sourceId || input.taskId,"生产任务");
      const items=(input.items||[]).filter(entry=>entry.selected!==false);
      const warehouse=items[0]?.warehouse??input.warehouse;
      const location=items[0]?.location??input.location;
      return run("productionReceipt",{zeroCostConfirmed:input.zeroCostConfirmed,companyId:task.companyId,taskId:task.backendId,...(input.revision != null ? {revision:input.revision} : {}),warehouseId:warehouseId(state,warehouse),locationId:locationId(state,warehouse,location),date:input.date,ownerName:input.owner,note:input.note || "",lines:items.map((entry)=>({lineId:entry.lineId || entry.sourceLineId,warehouseId:warehouseId(state,entry.warehouse??input.warehouse),locationId:locationId(state,entry.warehouse??input.warehouse,entry.location??input.location),quantity:quantity(entry.quantity),unitCost:entry.unitCost}))},input.submissionToken || input.key);
    },"inbound"),
    createSalesShipment:wrap(context,async(input)=>{
      const request=requireRow(state.salesRequests,input.sourceId || input.requestId,"销售申请");
      return run("salesShipment",{companyId:request.companyId,requestId:request.backendId,pushId:input.pushId},input.submissionToken || input.key);
    },"outbound"),
    createProductionRequisition:wrap(context,async(input)=>{
      const task=requireRow(state.productionTasks,input.taskId,"生产任务");
      const existing=activeProductionRequisition(state,task.id);
      const eligibility=productionFeedingEligibility(state,task,{requisition:existing,lineIds:input.lineIds || []});
      if(!eligibility.canWork)throw new Error(eligibility.disabledReason);
      if(existing)return api.detail("operations/requisitions",existing.backendId);
      const ids=new Set(input.lineIds || []);
      const chosen=(task.feedingLines||[]).filter((line)=>ids.has(line.id));
      const warehouse=input.warehouse || state.warehouses.find((wh)=>wh.status==="在用" && state.stock.some((stock)=>stock.warehouseId===wh.id && chosen.some((line)=>line.materialId===stock.materialId)))?.id || state.warehouses[0]?.id;
      const payload={companyId:task.companyId,taskId:task.backendId,warehouseId:warehouseId(state,warehouse),date:input.date || state.meta.businessDate,ownerName:input.owner,receiverName:input.receiver || "",lines:chosen.map((line)=>({feedingLineId:line.id,balanceId:state.stock.find((row)=>row.warehouseId===warehouse && row.materialId===line.materialId)?.backendId || null,quantity:quantity(feedingDemandProgress(state,task,line).remaining)}))};
      return api.create("operations/requisitions",payload);
    },"requisition"),
    saveProductionRequisition:wrap(context,async(input)=>{
      requireFeeding(input,"save");
      const payload=requisitionPayload(context,input);
      return api.patch("operations/requisitions",payload.id,payload);
    },"requisition"),
    prepareProductionRequisition:transition("prepare"),
    deferProductionRequisition:transition("defer"),
    reopenProductionRequisition:transition("reopen"),
    postProductionRequisition:wrap(context,async(input)=>{
      requireFeeding(input,"post");
      const payload=requisitionPayload(context,input);
      const key=operationKey(context,"requisitionPost",payload,input.submissionToken || input.key);
      return {...await api.runCommand("requisitionPost",{...payload,key}),_key:key};
    },"requisition"),
  };
  // Compatibility entry creates a draft only; actual posting belongs to the prepared requisition flow.
  actions.createProductionIssue=async(input)=>{
    const task=requireRow(state.productionTasks,input.sourceId || input.taskId,"生产任务");
    return actions.createProductionRequisition({taskId:task.id,lineIds:(input.items||[]).map(entry=>entry.lineId || entry.sourceLineId),warehouse:input.warehouse,date:input.date,receiver:input.receiver || input.owner});
  };
  return actions;
}
