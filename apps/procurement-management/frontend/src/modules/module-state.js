import { roleName } from '../domain/constants.js';
import { mergeWorkshopExecution } from './workshop-execution.js';
import { addProductionDocumentDetails,productionDocuments,mergeProductionDocumentExecution } from './workshop-orders.js';
import { executionTargets } from '../domain/execution.js';

/** Adapters between the original module records and the existing task domain. */
export const moduleRoles = [
  {value:'buyer',label:'采购员：张敏'}, {value:'leader',label:'采购主管：李强'},
  {value:'warehouse',label:'仓库：周工'}, {value:'finance',label:'财务：王会计'}, {value:'manager',label:'管理人员：陈总'},
];
export const accountToPrototype = id => id === 'bn' ? 'baonuo' : id;
export const accountFromPrototype = id => id === 'baonuo' ? 'bn' : id;
const copy=value=>structuredClone(value);
export function financialRows(state) {
  const rows=new Map();
  for(const task of state.tasks.filter(task=>!task.sourcingOnly)) {
    for(const contract of task.closeout?.contracts||[]) {
      const key=contract.key||contract.id||contract.number;
      rows.set(key,{rowKey:`contract:${key}`,sourceKey:key,orderId:task.id,sourceOrderNo:task.id,contractNumber:contract.number||key,name:contract.name||task.name,supplier:contract.supplier,buyer:contract.buyer||'',total:Number(contract.amount||0),accountSetId:accountToPrototype(task.accountId),canApply:!!contract.approved,blockedReason:'采购单尚未审批通过',arrival:contract.arrival||'待仓库回传',arrived:false,qualifiedAmount:0,settlement:'按合格入库付款',sourceType:'integrated-purchase',due:task.due});
    }
  }
  for(const purchase of state.purchases.filter(purchase=>!purchase.sample)) {
    const key=purchase.sourceKey||purchase.id,quantity=Number(purchase.quantity)||0,price=Number(purchase.price)||0;
    const task=state.tasks.find(task=>task.id===purchase.taskId),existing=[...rows.entries()].find(([,row])=>row.contractNumber===(purchase.number||purchase.id));
    if(existing&&existing[0]!==key)rows.delete(existing[0]);
    rows.set(key,{...(existing?.[1]||{}),rowKey:`contract:${key}`,sourceKey:key,orderId:purchase.taskId||'',sourceOrderNo:purchase.taskId||'',contractNumber:purchase.number||purchase.id,name:purchase.name,supplier:purchase.supplier,buyer:purchase.buyer||'',total:Number(purchase.amount??quantity*price),quantity,unit:purchase.unit,unitPrice:price,model:purchase.model,productCode:purchase.code,agreementApproved:['approved','ordered'].includes(purchase.status),createdAt:purchase.date||purchase.createdAt,arrivalAmount:Math.round(price*Number(purchase.stored||0)*100)/100,inboundDate:purchase.storedAt||purchase.actualDate||'',accountSetId:accountToPrototype(purchase.accountId||task?.accountId||'mj'),canApply:['approved','ordered'].includes(purchase.status)&&purchase.buyer===roleName(state.context.role)&&task?.stage!=='completed',blockedReason:'采购单尚未审批通过',arrival:purchase.inspection||'待到货',arrived:Number(purchase.stored)>0,quality:purchase.abnormalQty?'fail':Number(purchase.stored)>0?'pass':'',qualifiedQuantity:Number(purchase.stored||0),qualifiedAmount:Math.round(Number(purchase.stored||0)*price*100)/100,settlement:purchase.settlement||purchase.paymentTerms||'按合格入库付款',sourceType:'integrated-purchase',due:purchase.due,contractVersion:purchase.generatedSignature||purchase.contractVersion||'',supplierAccount:purchase.supplierAccount||'',supplierBank:purchase.supplierBank||'',lines:[purchase]});
  }
  return [...rows.values()];
}
export function createFinanceBridge(getState,navigate) {
  return {
    mjPurchasePaymentRows:()=>financialRows(getState()),
    mjPurchasePaymentTaskExamples:()=>[],
    mjPurchasePaymentOrigin:id=>{const task=getState().tasks.find(task=>task.id===id);return task?{sourceOrderNo:task.id,sourceOrderName:task.name,sourceCustomer:task.customer,sourceSales:task.requester,accountSetId:accountToPrototype(task.accountId)}:{};},
    mjPurchasePaymentSource:key=>financialRows(getState()).find(row=>row.sourceKey===key),
    mjProcurementCloseoutContext:id=>{const task=getState().tasks.find(task=>task.id===id);if(!task)throw new Error('未找到关联采购任务。');return {orderId:id,orderNo:id,name:task.name,accountSetId:accountToPrototype(task.accountId),contracts:financialRows(getState()).filter(row=>row.orderId===id).map(row=>({...row,key:row.sourceKey,number:row.contractNumber,amount:row.total,approved:row.canApply})),canRegister:true};},
    mjSettlementReturns:key=>{const purchase=getState().purchases.find(p=>(p.sourceKey||p.id)===key);return (purchase?.returns||[]).filter(r=>!r.cancelledAt&&r.status!=='cancelled'&&r.planResolution?.closedAt&&r.planResolution.method==='退货退款').map(r=>({...copy(r),quantity:Number(r.quantity),expectedAmount:Math.round(Number(r.quantity||0)*Number(purchase.price||0)*100)/100}));},
    render:()=>{},
    openTask:(id,node)=>navigate(`/procurement-management/?view=workflow&task=${encodeURIComponent(id)}${node?'&node='+encodeURIComponent(node):''}`),
  };
}
export function toWorkshopOrders(state, originals=[]) {
  return state.tasks.filter(task=>(!task.sourcingOnly||productionDocuments(task).length)&&!task.cancelled).map(task=>{
    const raw={...copy(originals.find(order=>order.id===task.id)||{}),...copy(task)};
    raw.accountSetId=accountToPrototype(task.accountId);raw.stage=task.stage==='completed'?'done':task.sourcingOnly||!task.prototypeRevision?(task.receivedAt?'running':'pool'):task.prototypeStage||task.stage;raw.shipDate=task.due;
    raw.records=copy(task.records||[]);
    raw.products=task.products.map(product=>{
      const p={...copy(product),custom:copy(product.customDetails||{}),quantity:`${product.quantity} ${product.unit||'件'}`};
      const targets=product.execution?.targets||[];
      const main=targets.find(target=>!target.id);if(main)p.stageActionDetails=copy(main.actions||[]);
      for(const split of p.splitPlan?.items||p.splitItems||[]) {const target=targets.find(t=>t.id===split.id);if(target)split.stageActionDetails=copy(target.actions||[]);}
      addProductionDocumentDetails(task,p,state);
      return p;
    });
    return raw;
  });
}
export function mergeModuleSnapshot(current,family,snapshot) {
  const state=copy(current);state.modules={...state.modules,[family]:copy(snapshot)};
  if(family==='workshop')for(const raw of snapshot.data.orders||[]) {
    const task=state.tasks.find(task=>task.id===raw.id);if(!task)continue;
    for(const product of task.products) {
      const changed=raw.products.find(p=>p.id===product.id);if(!changed)continue;
      if(!product.execution?.targets?.length)product.execution={...product.execution,targets:executionTargets(state,task,product)};
      product.stageActionDetails=copy(changed.stageActionDetails||[]);
      for(const key of ['stepIndex','logistics','stageStepDetails','reworkActive','shipmentComplete'])if(changed[key]!==undefined)product[key]=copy(changed[key]);
      for(const target of product.execution?.targets||[]) {
        const source=target.id?(changed.splitPlan?.items||changed.splitItems||[]).find(s=>s.id===target.id):changed;
        if(source?.stageActionDetails)target.actions=copy(source.stageActionDetails);
      }
      mergeWorkshopExecution(product,snapshot.execution?.[task.id]?.[product.id]);
    }
    task.records=copy(raw.records||task.records);
    if(raw.stageActualDates)task.stageActualDates=copy(raw.stageActualDates);
    if(raw.warehouseLink)task.warehouseLink=copy(raw.warehouseLink);
    if(raw.assemblyTaskSheets)task.assemblyTaskSheets=copy(raw.assemblyTaskSheets);
    mergeProductionDocumentExecution(task);
  }
  if(family==='procurement') {
    for(const ticket of snapshot.data.procurementTaskTickets||[]) {
      const task=state.tasks.find(task=>task.id===(ticket._sourceTaskId||ticket.orderId));
      if(!task)continue;
      task.urges ||= [];const index=task.urges.findIndex(r=>r.id===ticket.id);
      const updated=copy(ticket);delete updated._sourceTaskId;
      const before=task.urges[index];
      if(!before||before.status!==updated.status){
        const completed=updated.status==='done';
        task.activity ||= [];
        task.activity.unshift({id:`urge:${updated.id}:${completed?'done':'open'}`,time:completed?updated.completedAt:updated.createdAt,by:completed?updated.to:updated.from,nodeId:updated.stepId,
          text:completed?`${updated.to} 已办结 ${updated.id}：${updated.completedNote||updated.content}`:`${updated.from} 向 ${updated.to} 发起催办：${updated.content}`});
      }
      if(index<0)task.urges.push(updated);else task.urges[index]=updated;
    }
    for(const [taskId,closeout] of Object.entries(snapshot.closeout||{})) {
      const task=state.tasks.find(task=>task.id===taskId);if(task)task.closeout={...task.closeout,...copy(closeout)};
    }
  }
  return state;
}
