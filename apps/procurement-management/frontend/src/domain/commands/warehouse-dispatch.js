/** Local dispatch and callback behavior copied from V2.3's final inventory override. */
import { purchaseFor,taskFor,requireValue,log } from '../command-helpers.js';
import { canPurchase,roleName,today } from '../constants.js';
import { isContractCurrent } from '../contracts.js';
import { executionTargets } from '../execution.js';

export function dispatchPurchases(state,payload){
 requireValue(canPurchase(state.context.role),'当前角色不能下推仓库。');
 const ids=payload.purchaseIds||[payload.purchaseId];
 requireValue(ids.length&&new Set(ids).size===ids.length,'请先选择要下推的采购单，同一批单据不能重复。');
 for(const id of ids){
  const purchase=purchaseFor(state,id),task=taskFor(state,purchase.taskId);
  requireValue(purchase.contractKind!=='outsourcing','委外合同无需下推仓库，请下载合同后线下发送给加工商。');
  requireValue(purchase.status==='ordered','采购审批通过并确认下单后才能下推仓库。');
  requireValue(purchase.sample||isContractCurrent(purchase),'合同版本已变化，请重新核对。');
  const product=task.products.find(item=>item.id===purchase.productId);
  requireValue(product,'采购单尚未关联产品明细。');
  const kind=purchase.sourceAction==='零部件采购'?'purchase':purchase.code===product.code?'finished':'purchase';
  task.warehouseLink||={documents:[]};
  requireValue(!task.warehouseLink.documents.some(doc=>doc.purchaseId===id&&doc.feedback?.status!=='rejected'),'该单据已下推，请查看仓库回执，避免重复下推。');
  const old=task.warehouseLink.documents.find(doc=>doc.purchaseId===id),time=new Date().toISOString();
  const doc={id:old?.id||`WK-${crypto.randomUUID()}`,kind,purchaseId:id,sourceKey:JSON.stringify([task.id,product.id,purchase.splitId||'',purchase.code]),sourceVersion:purchase.generated?.version||1,dispatchVersion:(old?.dispatchVersion||0)+1,number:purchase.number,orderId:task.id,customer:task.customer,productId:product.id,productName:product.name,splitId:purchase.splitId||'',code:purchase.code,name:purchase.name,model:purchase.model,quantity:purchase.quantity,unit:purchase.unit,supplier:purchase.supplier,unitPrice:purchase.price,requiredDate:purchase.due,purchaser:purchase.buyer,operations:['采购入库'],createdAt:time,createdBy:roleName(state.context.role),note:payload.note?.trim()||'',feedback:null};
  task.warehouseLink.documents=task.warehouseLink.documents.filter(item=>item.id!==doc.id).concat(doc);
  log(task,state,`${doc.number} 已下推仓库，待仓库接收。`,{nodeId:'purchase',purchaseId:id});
  // The final prototype automatically returns a normal receipt for task purchases only.
  // Standalone plan entries remain pending; warehouse values are never user editable.
  if(!purchase.planStandalone){
   doc.feedback={version:1,status:'completed',quality:'pass',receivedQty:doc.quantity,storedQty:doc.quantity,abnormalQty:0,warehouseNo:`TEST-RK-${doc.number}-${doc.dispatchVersion}`,handler:'仓库（模拟回执）',reportedAt:time,expectedArrival:today(),actualArrival:today(),note:'测试回执：下推后模拟全部到货、检验合格并完成入库，供后续流程测试。',movements:[]};
   Object.assign(purchase,{received:doc.quantity,stored:doc.quantity,pendingInspection:0,abnormalQty:0,inspection:'检验合格',actualDate:today(),warehouseDocument:structuredClone(doc),warehouseNote:doc.feedback.note});
   product.execution||={targets:executionTargets(state,task,product)};
   const target=product.execution.targets.find(item=>item.id===(purchase.splitId||''));
   requireValue(target,'拆分产品已变化，请重新打开。');
   const action=kind==='finished'?'成品采购':'零部件采购';
   let detail=target.actions.find(item=>item.stepId==='purchase'&&item.action===action);
   if(!detail){detail={stepId:'purchase',action,parts:[],done:false};target.actions.push(detail);}
   let part=detail;
   if(kind==='purchase'){
    part=(detail.parts||=[]).find(item=>item.code===purchase.code);
    if(!part){part={code:purchase.code,name:purchase.name,selected:true,purchaseQty:purchase.quantity,quantityUnit:purchase.unit,supplier:purchase.supplier,unitPrice:purchase.price,arrivalDate:purchase.due};detail.parts.push(part);}
   }
   Object.assign(part,{completedQty:doc.quantity,actualArrivalAt:today(),remainingQty:0,arrivalDone:true,warehouseDocumentId:doc.id,purchaseOrderNumber:doc.number});
   const record={time,by:doc.feedback.handler,quantity:doc.quantity,quantityUnit:doc.unit,completedQty:doc.quantity,remainingQty:0,actualArrivalAt:today(),conclusion:'合格',note:doc.feedback.note,warehouseNo:doc.feedback.warehouseNo,purchaseOrderNumber:doc.number,warehouseDocumentId:doc.id,receiptVersion:1};
   const field=kind==='finished'?'arrivalRecords':'actionRecords';part[field]=[...(part[field]||[]).filter(item=>item.warehouseDocumentId!==doc.id),record];
   detail.arrivalDone=(kind==='finished'?[part]:detail.parts.filter(item=>item.selected!==false)).every(item=>Number(item.completedQty||0)>=Number(item.purchaseQty||0));
   log(task,state,`${doc.number} 仓库回执：仓库已办结，合格。`,{nodeId:'purchase',purchaseId:id});
  }else purchase.warehouseDocument=structuredClone(doc);
 }
 return {purchaseId:ids.length===1?ids[0]:undefined};
}
