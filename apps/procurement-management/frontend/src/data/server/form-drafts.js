import { formatDecimal } from '../../domain/stock-quantity.js';
import { moneyInputText } from '../../domain/money.js';
import { businessSettings } from '../../domain/business-settings.js';
import { initialIntakeAssignments, initialReceiptAssignments, pendingReceiptIds } from '../../domain/intake.js';
import { today } from '../../domain/constants.js';
import { headerMap } from './purchases.js';
import { contractSignature } from '../../domain/contracts.js';
import { contractLineNote } from '../../domain/contract-document-lines.js';
import { dispatchDraft } from './warehouse-collaboration.js';
import { reminderDraft } from './reminder-drafts.js';
import { returnLogisticsDraft,returnMethod } from '../../domain/return-logistics.js';

/** Freeze optimistic concurrency tokens when the editor opens. */
export function serverFormDraft(form,state){
 if(['urge','completeUrge'].includes(form.kind))return reminderDraft(form,state);
 const task=state.tasks.find(t=>t.id===form.taskId),purchase=state.purchases.find(p=>p.id===form.purchaseId);
 if(form.kind==='demand'){
  const doc=task?.server.demand,stock=state.inventory.find(i=>i.id===form.stockId);
  if(doc)return {id:task.id,executionMode:doc.executionMode||'product_flow',kind:doc.kind,name:doc.title,requester:doc.requesterUserId,handlerUserId:doc.handlerUserId,department:doc.departmentId,customer:doc.customerName,demandType:doc.demandType,materialType:doc.materialType,detailMode:doc.detailMode,detailRemark:doc.detailRemark,template:doc.detailTemplateKey,templateSnapshot:doc.detailTemplateSnapshot,requestedBuyer:doc.requestedBuyerUserId,intendedSupplier:doc.intendedSupplier,due:doc.requestedDueDate,relatedOrderId:doc.relatedTaskId,duplicateConfirmed:false,note:doc.note,products:doc.lines.map(l=>({...l,code:l.itemCode,name:l.itemName,quantity:formatDecimal(l.quantity, ''),price:moneyInputText(l.unitPrice),due:l.requestedDueDate||doc.requestedDueDate,custom:l.isCustom,requirement:l.note,supplierContact:l.customRequirements?.supplierContact||'',stockCategory:({finished:'成品',semi_finished:'半成品',material:'物料'})[l.itemCategory]})),correctionNote:'',expectedVersion:doc.version};
  const settings=businessSettings(state);
  return {executionMode:'product_flow',submissionId:crypto.randomUUID(),kind:form.demandKind||(stock?'stock':'internal'),name:stock?`${stock.name}备库需求`:'',requester:state.context.userId,handlerUserId:'',department:'',customer:'',demandType:settings.demandTypes[0]||'',materialType:settings.orderTypes[0]||'',detailMode:form.demandKind==='purchase'?settings.defaultDetailMode:'table',detailRemark:'',template:settings.templates[0]?.id||'',requestedBuyer:'',intendedSupplier:'',due:today(),relatedOrderId:'',duplicateConfirmed:false,note:'',products:stock?[{...stock,quantity:String(form.suggested||1),price:'0',due:today(),stockCategory:stock.category}]:[]};
 }
 if(['review','receive','requestSourceChange'].includes(form.kind))return {operationId:crypto.randomUUID(),issues:[],taskId:task?.id,productIds:pendingReceiptIds(task,state.context.userId),note:'',decision:'approve',expectedSignature:task?.server.sourceSignature,expectedVersion:task?.server.version,assignments:form.kind==='receive'?initialReceiptAssignments(task):initialIntakeAssignments(task)};
 if(form.kind==='preparation'){
  const product=task?.products.find(row=>row.id===form.productId);
  return {taskId:task?.id,productId:product?.id,splitId:form.splitId||'',action:form.action||'成品采购',itemName:product?.name||'',purchaseQty:String(product?.quantity||1),quantityUnit:product?.unit||'件',supplier:'',supplierProfileId:'',unitPrice:'0',arrivalDate:task?.due||today(),owner:state.context.userId,note:'',done:false,parts:[],files:[],completion:{ready:false}};
 }
 if(form.kind==='inventoryCall'){
  const product=task?.products.find(row=>row.id===form.productId);
  return {taskId:task?.id,productId:product?.id,splitId:form.splitId||'',productName:product?.name||'',code:product?.code||'',unit:product?.unit||'件',total:product?.quantity||0,requested:0,done:false,actionRecords:[],handoff:{},files:[],quantity:'',owner:state.context.userId,date:today(),note:''};
 }
 if(form.kind==='purchaseOrder'&&purchase){
  const order=purchase.server;
  return {id:purchase.id,number:order.number,contractKind:purchase.contractKind,ledgerId:order.ledgerId,expectedVersion:order.version,
   supplier:order.supplierProfileId||'',buyer:order.buyerUserId,note:order.note||'',
   server:{id:order.id,lineId:purchase.id,ledgerId:order.ledgerId,kind:order.kind},
   orderLines:order.lines.map(row=>({id:row.id,itemId:row.itemId,code:row.itemCode,name:row.itemName,model:row.model,
    quantity:formatDecimal(row.quantity, ''),unit:row.unit,price:moneyInputText(row.unitPrice),due:row.requiredDate||order.requiredDate||'',note:row.note||''}))};
 }
 if(form.kind==='purchase'){
  if(purchase){const draft={...structuredClone(purchase),supplier:purchase.server.supplierProfileId||'',buyer:purchase.server.buyerUserId,approver:purchase.server.approverUserId,expectedVersion:purchase.server.version,displaySupplier:purchase.supplier};
   const currentLine=purchase.server.lines.find(line=>line.id===purchase.server.lineId);
   if(currentLine)Object.assign(draft,{itemRemark:contractLineNote(purchase.server,currentLine),quantity:formatDecimal(currentLine.quantity, ''),price:moneyInputText(currentLine.unitPrice)});
   if(purchase.server.lines.length>1)draft.contractLines=purchase.server.lines.map(line=>({id:line.id,itemId:line.itemId,code:line.itemCode,name:line.itemName,model:line.model,brand:line.brand,unit:line.unit,quantity:formatDecimal(line.quantity, ''),price:moneyInputText(line.unitPrice),due:line.requiredDate||'',itemRemark:contractLineNote(purchase.server,line)}));
   if(draft.generated)draft.generated.signature=contractSignature(draft);return draft;}
  const draft={purpose:'独立采购',category:'物料',contractKind:form.contractKind||'purchase',number:'由服务器生成',date:today(),buyerCompany:state.server.ledgers.find(l=>l.id===state.context.account)?.name||'',buyer:state.context.roles.some(role=>['admin','supervisor','purchaser'].includes(role))?state.context.userId:'',approver:'',supplier:'',name:'',code:'',model:'',unit:'件',quantity:'1',price:'0',due:today(),attachments:[],allocations:[],note:''};
  for(const key of Object.keys(headerMap))if(!(key in draft))draft[key]='';
  return draft;
 }
 if(['purchaseReview','follow','return'].includes(form.kind))return {purchaseId:purchase?.id,decision:'approve',expectedVersion:purchase?.server.version,expectedContractId:purchase?.server.generatedContractId,expectedDate:purchase?.expectedDate||purchase?.due||'',nextFollowDate:purchase?.nextFollowDate||'',delayReason:purchase?.delayReason||'',quantity:formatDecimal(purchase?.server.lines.find(l=>l.id===purchase.id)?.returnAvailable, '0'),note:''};
 if(form.kind==='warehouseDispatch')return dispatchDraft(state,form);
 if(form.kind==='returnUpdate'){
  const request=purchase?.returns.find(row=>row.id===form.returnId);
  return {purchaseId:purchase?.id,returnId:form.returnId,action:form.action||'cancel',
   expectedVersion:request?.server.version,note:request?.resolution?.note||'',
   ...returnLogisticsDraft(request),method:returnMethod(request?.resolution?.method)||'退货退款',close:false};
 }
 if(form.kind==='stockSettings'){
  const item=state.inventory.find(i=>i.id===form.stockId);return {...structuredClone(item),expectedVersion:item?.server?.version};
 }
 return null;
}
