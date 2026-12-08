import { productReceived } from './intake.js';
import {serverNodeRatio,serverVisibility} from '../data/server/execution.js';
/** Procurement execution formulas ported from dd-flexible-workflow-script in V2.3. */
import { today } from './constants.js';
import { executionSchedule } from './execution-schedule.js';
import { reviewStatus } from './task-status.js';
export const PROCUREMENT_NODES = [['pending','任务接收'],['purchase','备料'],['assembly','装配'],['quality','检验'],['warehouse','入库'],['shipping','出库'],['expense','辅费登记'],['invoice','发票'],['payment','付款'],['archive','归档']];
const n = value => Math.max(0,Number(value)||0);
const clamp = value => Math.max(0,Math.min(1,Number(value)||0));
const average = values => values.length ? values.reduce((s,v)=>s+v,0)/values.length : 0;
export const ratioPercent = ratio => ratio >= 1 ? 100 : Math.min(99,Math.round(ratio*100));
const passed = value => ['pass','合格','检验合格','通过'].includes(value);
const dateOnly = value => /^\d{4}-\d{2}-\d{2}/.test(value||'')?value.slice(0,10):'';
const actionOf = (target,action,step='purchase') => target.actions?.find(d=>d.stepId===step&&d.action===action);
export function productPurchases(state,task,product) {
 const documentIds = new Set((task.documents||[]).filter(d=>d.lines.some(l=>l.productId===product.id)).map(d=>d.purchaseId).filter(Boolean));
 const materialCodes=new Set((product.bom||state.boms?.[product.code]||[]).map(l=>l.code));
 return (state.purchases||[]).filter(p=>{
  if(!(p.taskId===task.id||p.allocations?.some(a=>a.taskId===task.id)))return false;
  if(p.productId)return p.productId===product.id;
  if(documentIds.has(p.id))return true;
  if(!p.code||!(p.code===product.code||materialCodes.has(p.code)))return false;
  const candidates=task.products.filter(item=>item.code===p.code||(item.bom||state.boms?.[item.code]||[]).some(line=>line.code===p.code));
  return candidates.length===1&&candidates[0].id===product.id;
 });
}
export function executionTargets(state,task,product) {
 const raw=product.execution?.targets;
 const targets=raw?.length?structuredClone(raw):[{id:'',code:product.code,total:n(product.quantity),own:product.ownProduct??product.category==='自制',requiredActions:product.category==='自制'?['零部件采购','车间生产']:['成品采购'],actions:[],materials:[],finished:{total:n(product.quantity),assembled:0,qualified:0,stored:0,arrived:0,inventory:{requested:0,accepted:0}}}];
 if(!raw?.length&&product.stockCategory&&!['finished','成品'].includes(product.stockCategory)&&!targets[0].own)targets[0].requiredActions=['零部件采购'];
 const purchases=productPurchases(state,task,product);
 for(const target of targets){
  target.code ||= product.code || product.purchaseIdentity?.code || product.id;
  target.name ||= product.name;
  target.actions||=[];target.materials||=[];
  for(const purchase of purchases.filter(p=>(p.splitId||'')===(target.id||''))){
   if(purchase.contractKind==='outsourcing'){
    target.productionParts||=[];
    let part=target.productionParts.find(part=>part.code===purchase.code);
    if(!part){part={code:purchase.code};target.productionParts.push(part);}
    part.outsourceProgress=structuredClone(purchase.outsourcingProgress||{completedQty:0});
    continue;
   }
   const existing=target.materials.find(m=>m.code===purchase.code&&m.unit===purchase.unit);
   const material={code:purchase.code,name:purchase.name,unit:purchase.unit,quantity:n(purchase.quantity),arrived:n(purchase.received),stored:n(purchase.stored),qualified:Math.max(0,n(purchase.received)-n(purchase.abnormalQty)-n(purchase.pendingInspection)),quality:n(purchase.abnormalQty)?'bad':purchase.pendingInspection>0?'':purchase.stored>0?'pass':'',affected:n(purchase.abnormalQty),issue:n(purchase.abnormalQty)>0,warehouseDoc:purchase.warehouseDocument||null,purchaseOrderNumber:purchase.number||purchase.id};
   if(existing)Object.assign(existing,material);else target.materials.push(material);
   if(purchase.code===target.code&&purchase.unit===product.unit){
    const inventory=target.finished?.inventory||{},accepted=n(inventory.accepted);
    target.finished={...target.finished,total:target.total,arrived:Math.min(target.total,accepted+material.arrived+n(target.finished.assembled)),qualified:Math.min(target.total,accepted+material.qualified),stored:Math.min(target.total,accepted+material.stored),issues:material.issue,doc:purchase.warehouseDocument||target.finished.doc};
    let detail=actionOf(target,'成品采购');if(!detail){detail={stepId:'purchase',action:'成品采购',totalQty:target.total};target.actions.push(detail);}
    detail.completedQty=Math.min(material.qualified,material.stored);detail.done=detail.completedQty>=target.total;
   }
  }
 }
 return targets;
}
function partRatio(target,part,action,detail){
 const total=n(action==='车间生产'?part.demandQty:part.purchaseQty);
 if(part.stockCovered||part.notRequired&&!total)return 1;
 let completed=n(part.completedQty);
 if(action==='零部件采购'){
  const material=target.materials.find(m=>m.code===part.code||!part.code&&m.name===part.name);
  if(material?.warehouseDoc)completed=Math.min(n(material.qualified),n(material.stored));
  else if(part.arrivalDone||detail.done)completed=Math.max(completed,total);
  else completed=passed(part.quality||part.purchaseInspection||part.inspection)?Math.min(completed,n(part.storedQty)):0;
 }else if(part.outsourced)completed=n(target.productionParts?.find(p=>p.code===part.code)?.outsourceProgress?.completedQty);
 else if(part.productionDone||part.handoffDone||detail.done)completed=Math.max(completed,total);
 return total?clamp(completed/total):0;
}
function purchaseActionRatio(target,action){
 const detail=actionOf(target,action);if(!detail)return 0;
 if(action==='库存调用'){const inventory=target.finished?.inventory||{};return inventory.requested?clamp(n(inventory.accepted)/n(inventory.requested)):0;}
 if(action==='成品采购'){
  const doc=target.finished?.doc,total=n(detail.totalQty||detail.purchaseQty||target.total),feedback=doc?.feedback;
  if(doc)return total&&passed(feedback?.quality)?clamp(Math.min(n(feedback.receivedQty)-n(feedback.abnormalQty),n(feedback.storedQty))/total):0;
  return detail.done||detail.arrivalDone?1:clamp(n(detail.completedQty||detail.actualArrivalQty)/(total||Infinity));
 }
 const parts=(action==='车间生产'?detail.selectedParts:detail.parts)||[];
 return parts.length?average(parts.filter(p=>p.selected!==false).map(p=>partRatio(target,p,action,detail))):detail.done?1:0;
}
export function targetNodeRatio(target,id,product){
 const total=n(target.total),finished=target.finished||{};
 if(id==='purchase')return product.stockCategory&&product.ownProduct&&Array.isArray(product.stockComponentBom)&&!product.stockComponentBom.length?1:average((target.requiredActions||[]).map(action=>purchaseActionRatio(target,action)));
 if(id==='assembly'){const required=Math.max(0,total-n(finished.inventory?.requested));return !target.own||!required?1:clamp(n(finished.assembled)/required);}
 if(id==='quality'||id==='warehouse'){
  const fullInventory=n(finished.inventory?.requested)>=total;
  const materials=target.materials.filter(m=>m.code!=='FINISHED'&&(!fullInventory||m.warehouseDoc||m.arrived>0));
  return average([...materials.map(m=>n(m.quantity)?clamp((id==='quality'?n(m.qualified):Math.min(n(m.qualified),n(m.stored)))/n(m.quantity)):1),total?clamp((id==='quality'?n(finished.qualified):n(finished.stored))/total):0]);
 }
 return 0;
}
export function productNodeRatio(state,task,product,id){
 if(state.server)return serverNodeRatio(task,id,product);
 if(task.stage==='completed')return 1;
 if(id==='pending')return task.receivedAt&&Number(product.stepIndex??product.step??1)>0?1:0;
 if(['purchase','assembly','quality','warehouse'].includes(id))return average(executionTargets(state,task,product).map(t=>targetNodeRatio(t,id,product)));
 if(id==='shipping')return clamp(n(product.execution?.shipped??product.shippedQuantity)/(n(product.quantity)||Infinity));
 if(id==='expense')return task.closeout?.expenseDone?1:0;
 if(id==='invoice')return task.closeout?.invoiceDone?1:0;
 if(id==='payment')return task.closeout?.paymentDone?1:0;
 if(id==='archive')return task.procurementCloseout?.archivedAt||task.archiveAt?1:0;
 return 0;
}
export function productNodeState(state,task,product,id){
 if(state.server)return serverNodeRatio(task,id,product)>=1?'done':serverNodeRatio(task,id,product)>0||id==='purchase'&&productReceived(task,product)?'current':'pending';
 const ratio=productNodeRatio(state,task,product,id);if(ratio>=1)return 'done';
 const targets=executionTargets(state,task,product);
 if(ratio>0||targets.some(t=>t.actions?.some(d=>d.stepId===id&&!d.inactive&&(d.savedAt||d.done||d.actionRecords?.length||d.note))))return 'current';
 if(id==='purchase'&&task.receivedAt)return 'current';
 if(id==='assembly'&&targets.some(t=>t.kit?.remaining>0))return 'current';
 return 'pending';
}
export function executionProgress(state,task,product=null){
 const products=product?[product]:task.products||[];
 return ratioPercent(average(PROCUREMENT_NODES.map(([id])=>average(products.map(p=>productNodeRatio(state,task,p,id))))));
}
export function executionNodes(state,task,product=null){
 const products=product?[product]:task.products||[];
 const nodes=PROCUREMENT_NODES.map(([id,label],index)=>{
  const states=products.map(p=>productNodeState(state,task,p,id)),ratio=average(products.map(p=>productNodeRatio(state,task,p,id)));
  const stateId=states.length&&states.every(s=>s==='done')?'done':states.some(s=>s!=='pending')?'current':'pending';
  const original=task.executionSchedule?.[id]||{};
  const actual=dateOnly(task.nodeDates?.[id]||original.actual||(id==='pending'?task.receivedAt:''));
  return {id,label,status:stateId==='done'?'已完成':stateId==='current'?'进行中':id==='pending'&&reviewStatus(task)==='approved'?'待接收':'待回传',state:stateId,percent:ratioPercent(ratio),productPercent:ratioPercent(ratio),date:stateId==='done'?actual:'',records:(task.activity||[]).filter(r=>(r.nodeId||r.stepId)===id),detail:stateId==='pending'?'暂无关联记录，等待回传':''};
 });
 const review=reviewStatus(task);
 return [{id:'review',label:'接单审批',state:['approved','received'].includes(review)?'done':'pending',axisStatusLabel:['approved','received'].includes(review)?'审批通过':review==='returned'?'退回修改':'待接单审批',axisTimingLabel:['approved','received'].includes(review)?'已完成':'接单前审核',axisTimingNote:'',axisScheduleText:task.review?.at?.slice(5,10)||'待审批',axisScheduleDelta:['approved','received'].includes(review)?'通过':'--',status:review==='received'||review==='approved'?'已完成':review==='returned'?'已退回修改':'待审批',percent:['approved','received'].includes(review)?100:0,date:task.review?.at||'',records:task.reviewHistory||[]},...nodes.map((node,index)=>state.server?node:{...node,...executionSchedule(task,node,index,nodes)})];
}
export function productVisibility(state,task,product){
 if(state.server)return serverVisibility(state,task,product);
 const targets=executionTargets(state,task,product),materials=targets.flatMap(t=>t.materials).filter(m=>m.code!=='FINISHED');
 const count=materials.length,arrived=materials.filter(m=>m.arrived>=m.quantity&&m.quantity>0).length,any=materials.some(m=>m.arrived>0);
 const issues=materials.filter(m=>m.issue||['bad','damaged'].includes(m.quality)),pending=materials.filter(m=>m.arrived>0&&!m.quality);
 const arrival=!task.receivedAt?'待接收':!count?'无外采物料':arrived===count?'全部到货':any?'部分到货':'未到货';
 const materialQuality=!task.receivedAt?'待接收':!count?'无需外采检验':issues.length?issues.some(m=>m.quality==='damaged')?'物料损坏':'质量异常':arrived===count&&materials.every(m=>m.quality==='pass')?'全部合格':pending.length?'待检验':materials.some(m=>m.quality==='pass')?'部分合格':'待到货检验';
 const late=materials.filter(m=>m.quantity>m.arrived&&m.required&&m.required<today());
 const arrivalDetail=!task.receivedAt||!count?'':`${arrived}/${count} 项到齐${late.length?` · ${late.length} 项已延期`:''}`;
 const qualityDetail=issues.length?issues.map(m=>`${m.name}${m.affected?` ${m.affected} ${m.unit}`:''}`).join('；'):pending.length?`${pending.length} 项到货待检`:'';
 const totals=targets.map(t=>t.finished||{}),total=targets.reduce((s,t)=>s+n(t.total),0),stored=totals.reduce((s,t)=>s+n(t.stored),0),qualified=totals.reduce((s,t)=>s+n(t.qualified),0);
 const reference=product.execution?.visibility||{};
 const shippingRatio=productNodeRatio(state,task,product,'shipping');
 return {arrival,materialQuality,arrivalDetail,qualityDetail,materialStorage:!count?'无需物料入库':materials.every(m=>m.stored>=m.quantity&&m.quality==='pass')?'物料已入库':materials.some(m=>m.stored>0)?'物料部分入库':'物料未入库',finishedInbound:total&&stored>=total?'成品已入库':stored?'成品部分入库':'成品未入库',finishedQuality:totals.some(t=>t.issues)?'成品质量异常':total&&qualified>=total?'成品合格':qualified?'成品部分合格':totals.some(t=>t.arrived)?'成品待检验':'待成品完工',shipping:reference.shipping?.label&&shippingRatio===clamp(n(product.execution?.shipped)/(n(product.quantity)||Infinity))?reference.shipping.label:shippingRatio>=1?'已发货给客户':shippingRatio>0?'部分发货':'未发货',materials,finished:totals,total,stored,qualified};
}
