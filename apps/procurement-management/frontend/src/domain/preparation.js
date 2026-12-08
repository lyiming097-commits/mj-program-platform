import { partCommercialDefaults } from './supplier-history.js';
import { executionTargets } from './execution.js';
import { today } from './constants.js';
import { isOutsourcedPart,completedOutsourcing,outsourcingStatus } from './outsourcing.js';
import { workshopProgressFor } from './workshop-production.js';
const started=detail=>Boolean(detail&&(detail.savedAt||detail.actionRecords?.length||detail.done||detail.note||detail.files?.length));
export function preparationActionRule(product,target,action){
 const detail=target.actions.find(row=>row.stepId==='purchase'&&row.action===action);
 const hasWorkshop=(product.bom||[]).some(item=>item.workshops?.length||item.shop&&item.shop!=='无');
 let available=action==='库存调用'?!product.stockCategory:action==='成品采购'?!target.own:action==='零部件采购'?target.own:target.own&&hasWorkshop;
 if(product.stockCategory&&!['finished','成品'].includes(product.stockCategory)){
  if(product.ownProduct&&Array.isArray(product.stockComponentBom)&&!product.stockComponentBom.length)available=false;
  if(!product.ownProduct){if(action==='零部件采购')available=true;if(action==='成品采购')available=false;}
 }
 let reason=available?'':'该产品 BOM 未配置此项操作';
 const inventory=target.actions.find(row=>row.stepId==='purchase'&&row.action==='库存调用');
 const nonInventory=target.actions.some(row=>row.stepId==='purchase'&&row.action!=='库存调用'&&started(row));
 if(!reason&&action==='库存调用'&&nonInventory&&!started(detail))reason='该产品已登记采购或生产，不能再选择库存调用。';
 if(!reason&&action!=='库存调用'&&started(inventory)&&inventoryHandoff(target,product).shortage<=0&&!started(detail))reason='该产品已登记库存调用，不能再登记采购或生产。';
 return {available,started:started(detail),reason,canOpen:!reason||started(detail)};
}
export function preparationTargets(state,task){
 return task.products.flatMap(product=>executionTargets(state,task,product).map(target=>({
  ...target,handoff:inventoryHandoff(target,product),id:`${product.id}|${target.id}`,splitId:target.id,product,
  name:target.name||product.name,
  actionSummaries:['库存调用','成品采购','零部件采购','车间生产'].map(action=>{
   const detail=target.actions.find(d=>d.stepId==='purchase'&&d.action===action);
   const applicable=target.requiredActions?.includes(action)||Boolean(detail)||action==='库存调用';
   const parts=(action==='车间生产'?detail?.selectedParts:detail?.parts)||[];
   return {action,detail,parts,applicable,status:detail?.done?'已完成':detail?.savedAt||parts.length?'进行中':'未登记'};
  })
 })));
}

export function inventoryHandoff(target,product){
 const detail=target.actions?.find(a=>a.stepId==='purchase'&&a.action==='库存调用');
 const requested=Number(detail?.completedQty||detail?.inventoryCallQty||target.finished?.inventory?.requested||0);
 const accepted=Number(detail?.warehouseAcceptedQty??target.finished?.inventory?.accepted??0),rejected=Number(detail?.warehouseRejectedQty||0),received=Number(detail?.warehouseReceivedQty||0),quarantined=Number(detail?.warehouseQuarantinedQty||0);
 const shortage=Math.max(0,target.total-requested+rejected),shipped=Number(product.execution?.shipped||product.shippedQuantity||0);
 const inspection=!detail?'未调用':quarantined?`待检 ${quarantined}`:accepted>=Math.max(0,requested-rejected)?requested<target.total?`已入库 · 仍缺 ${Math.max(0,target.total-requested)}`:'已检验入库':accepted||rejected?`已入库 ${accepted} · 不合格 ${rejected}`:'已调用 · 待仓库检验';
 const outbound=!accepted?'待入库':shipped>=accepted?'已出库发货':shipped>0?`已出库 ${shipped} · 待发 ${Math.max(0,accepted-shipped)}`:'已入库 · 待出库发货';
 return {requested,accepted,rejected,received,quarantined,shortage,inspection,outbound,reminders:detail?.warehouseReminders||[]};
}
export function preparationCompletion(state,task,product,target,action){
 const detail=target.actions.find(row=>row.stepId==='purchase'&&row.action===action)||{};
 const parts=action==='成品采购'?[{code:target.code,selected:true}]:preparationPartRows(state,task,product,target,action).filter(part=>part.selected);
 const receipts=parts.map(part=>{
  const purchase=state.purchases.find(row=>row.taskId===task.id&&row.productId===product.id&&(row.splitId||'')===(target.id||'')&&row.code===part.code);
  const doc=purchase?.warehouseDocument;
  return {code:part.code,purchaseId:purchase?.id,ready:purchase?.status==='ordered'&&doc?.feedback?.quality==='pass'&&doc.feedback.storedQty>=purchase.quantity,arrived:purchase?.received>=purchase?.quantity,feedback:doc?.feedback};
 });
 return {ready:receipts.length>0&&receipts.every(row=>row.ready),arrived:receipts.length>0&&receipts.every(row=>row.arrived),receipts,done:Boolean(detail.done)};
}
export function preparationPartRows(state,task,product,target,action){
 const detail=target.actions.find(a=>a.stepId==='purchase'&&a.action===action)||{};
 const saved=(action==='车间生产'?detail.selectedParts:detail.parts)||[];
 const catalog=product.bom?.length?product.bom:state.boms[product.code]||[];
 const bom=action==='零部件采购'&&!target.own?[{code:target.code||product.code,name:product.name,model:product.model,unit:product.unit,baseQty:1}]:catalog;
 const codes=new Set(bom.map(b=>b.code));
 const materials=[...bom,...saved.filter(p=>!codes.has(p.code))];
 return materials.map(item=>{
  const part=saved.find(p=>p.code===item.code)||{},unit=part.quantityUnit||part.demandUnit||item.unit||product.unit;
  const bomQty=Math.round(target.total*Number(item.baseQty??item.usage??1)*1e4)/1e4;
  const commercial=partCommercialDefaults(item,part,state.supplierHistory);
  const reserveQty=Number(part.quantityPlan?.reserveQty||0),suggestedQty=Math.round((bomQty+reserveQty)*1e4)/1e4;
  const outsourced=action==='车间生产'&&isOutsourcedPart(item);
  const purchase=state.purchases.find(p=>p.taskId===task.id&&p.productId===product.id&&(p.splitId||'')===(target.id||'')&&p.code===item.code&&(p.contractKind==='outsourcing')===outsourced);
  const workshopProgress=action==='车间生产'&&!outsourced?workshopProgressFor(item,part,detail,product,Number(part.demandQty??suggestedQty)):{};
  const flows=Object.values(workshopProgress),productionDone=flows.length>0&&flows.every(flow=>flow.done);
  const productionCompleted=flows.length?Math.min(...flows.map(flow=>Number(flow.completedQty||0))):0;
  const locked=Boolean(purchase&&['pending','approved','ordered'].includes(purchase.status)||Number(part.completedQty)||part.productionDone||part.handoffDone||productionDone||productionCompleted||flows.some(flow=>flow.records.length));
  const executionQty=locked?Number(purchase?.quantity??(action==='车间生产'?part.demandQty:part.purchaseQty)??suggestedQty):suggestedQty;
  const inventory=state.inventory.filter(i=>i.code===item.code&&i.unit===unit);
  const availableQty=inventory.reduce((sum,i)=>sum+Math.max(0,Number(i.stock?.[task.accountId]||0)-Number(i.occupied||0)-Number(i.externalReserved||0)),0);
  const completedQty=outsourced&&purchase?Math.min(executionQty,completedOutsourcing(purchase)):Math.max(Number(part.completedQty||0),productionCompleted);
  return {...structuredClone(item),...structuredClone(part),id:item.code,unit,selected:part.selected??(action==='车间生产'||!target.own),code:item.code,name:part.name||item.name,bomQty,reserveQty,suggestedQty,executionQty,availableQty,locked,purchaseId:purchase?.id||'',supplierCandidates:commercial.candidates,supplier:purchase?.supplier??commercial.supplier,unitPrice:purchase?.price??commercial.price,arrivalDate:purchase?.due||part.arrivalDate||new Date(Date.parse(today())+7*86400000).toISOString().slice(0,10),completedQty,remainingQty:Math.max(0,executionQty-completedQty),outsourced,outsourcingStatus:outsourced?outsourcingStatus(purchase):'',workshops:item.workshops||[],workshopProgress:action==='车间生产'?workshopProgress:structuredClone(part.workshopProgress||{}),...(productionDone?{productionDone:true}:{}),custom:product.custom};
 });
}
