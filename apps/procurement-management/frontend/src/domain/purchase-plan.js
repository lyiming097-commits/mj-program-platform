import { today } from './constants.js';

/** V2.3 procurement-plan enrichment and filter rules. Warehouse facts remain read-only. */
export function purchasePlanFacts(p, date=today()) {
 const quantity=Number(p.quantity)||0,received=Number(p.received)||0,affected=Number(p.abnormalQty)||0;
 const stored=Number(p.stored??Math.max(0,received-affected-Number(p.pendingInspection||0)));
 const facts=p.warehouseFacts;
 const pendingInspection=facts?(p.inspectionApplicable===false?0:Math.max(0,received-Number(facts.inspectedQuantity||0))):Math.max(0,received-stored-affected);
 const returned=facts?Number(facts.returnedPostedQuantity||0)+Number(facts.returnedUnpostedQuantity||0):0;
 const remaining=Math.max(0,quantity-received+returned);
 const activeReturns=(p.returns||[]).filter(r=>r.status!=='cancelled'&&!r.cancelledAt);
 const openReturns=activeReturns.filter(r=>r.status!=='completed'&&!r.planResolution?.closedAt);
 const refunded=activeReturns.filter(r=>(r.status==='completed'||r.planResolution?.closedAt)&&['退货退款','退款'].includes(r.resolution?.method||r.planResolution?.method)).reduce((sum,r)=>sum+Number(r.quantity||0),0);
 const unresolved=Math.max(0,affected-refunded);
 const due=p.due||'',expectedDate=p.expectedDate||p.warehouseDocument?.feedback?.expectedArrival||due;
 const timing=p.server?.lineTimeliness;
 const late=remaining>0&&(timing?timing.status==='overdue':Boolean(due)&&due<date),predictedLate=remaining>0&&Boolean(due&&expectedDate)&&expectedDate>due;
 const todayExpected=remaining>0&&(due===date||expectedDate===date),todayActual=received>0&&p.actualDate===date;
 const done=!remaining&&!pendingInspection&&!unresolved&&!openReturns.length&&stored+refunded>=quantity;
 const daysLate=late?(timing?.overdueDays??Math.round((Date.parse(date)-Date.parse(due))/86400000)):0;
 const priority=unresolved?0:late?1:openReturns.length?2:todayExpected?3:pendingInspection?4:done?9:5;
 const arrivalStatus=done?(affected?'退货已处理':'合格入库'):unresolved?(p.quality==='damaged'?'货物损坏':'验货异常'):openReturns.length?'退货处理中':late?`延期 ${daysLate} 天`:predictedLate?'预计延期':timing?.status==='grace'?'宽限期':timing?.status==='dueSoon'?'临期':pendingInspection?'待验货':todayExpected?'今日应到':received?'部分到货':p.status==='draft'?'待制单':'待到货';
 return {remaining,pendingInspection,stored,refunded,unresolved,openReturns,expectedDate,late,predictedLate,delayed:late||predictedLate,todayExpected,todayActual,daysLate,done,priority,arrivalStatus};
}
export const PLAN_TABS=[['follow','待跟进'],['all','全部采购'],['todayExpected','今日应到'],['todayActual','今日实到'],['remaining','未到齐'],['delayed','延期关注'],['pendingInspection','待验货'],['inspection','验货异常'],['returns','退货处理'],['completed','已完成']];
export const PLAN_CARDS = [
 ['follow','待跟进','尚未完成的采购项'],
 ['all','全部采购','当前筛选范围的采购'],
 ['todayExpected','今日应到','今天还需跟进的到货'],
 ['todayActual','今日实到','仓库已确认到货'],
 ['remaining','尚未到齐','仍有未到数量的采购项'],
 ['delayed','延期关注','已延期及预计延期'],
 ['pendingInspection','待验货','已到货，等待仓库验货'],
 ['inspection','验货异常','损坏、不合格待处理'],
 ['returns','退货处理','退货与后续处理跟进'],
 ['completed','已完成','到货及后续处理已完成'],
];
export const OUTSOURCING_CARDS = [
 ['follow','待跟进','尚未完成的委外明细'],
 ['all','全部委外','当前筛选范围的委外明细'],
 ['todayExpected','今日应回','今天预计回库的加工件'],
 ['todayActual','今日实回','仓储确认今日实收'],
 ['remaining','尚未回齐','仍有未回数量的加工件'],
 ['delayed','延期关注','已延期及预计延期'],
 ['completed','已完成','回库及后续处理已完成'],
];
export const PLAN_GROUP_OPTIONS = [
 {value:'',label:'不分组'}, {value:'supplier',label:'按供应商'},
 {value:'taskId',label:'按关联任务'}, {value:'category',label:'按货品类别'},
];
export const PLAN_SORT_OPTIONS = [
 {value:'risk',label:'异常与延期优先'},
 {value:'expectedDate',label:'预计到货从近到远'},
 {value:'supplier',label:'按供应商'},
];
export function matchesPlanTab(p,id){return (({all:true,follow:!p.done,todayExpected:p.todayExpected,todayActual:p.todayActual,remaining:p.remaining>0,delayed:p.delayed,pendingInspection:p.pendingInspection>0,inspection:p.unresolved>0,returns:p.openReturns.length>0,completed:p.done})[id]);}
export function scopedPlanRows(rows,{scope='all',actor='',supplier='',purpose='',category='',query=''}={}){
 const q=query.trim().toLocaleLowerCase();
 return rows.filter(p=>(scope!=='mine'||p.buyer===actor)&&(!supplier||p.supplier===supplier)&&(!purpose||p.purpose===purpose)&&(!category||p.category===category)&&(!q||[p.id,p.name,p.code,p.model,p.supplier,p.buyer,p.number,p.delayReason,p.note,p.taskLabel,...(p.allocations||[]).map(a=>a.label||a.taskId)].join(' ').toLocaleLowerCase().includes(q)));
}
export function visiblePlanRows(rows,tab,sort='risk'){
 const arrival=(a,b)=>(a.expectedDate||'9999').localeCompare(b.expectedDate||'9999');
 return rows.filter(p=>matchesPlanTab(p,tab)).sort((a,b)=>sort==='expectedDate'?arrival(a,b)||a.priority-b.priority:sort==='supplier'?String(a.supplier||'').localeCompare(b.supplier||'','zh-CN')||a.priority-b.priority:a.priority-b.priority||arrival(a,b));
}

export function planRowDisplay(state,purchase) {
 if(purchase.taskLabels)return {percent:Math.min(100,Math.round((purchase.received||0)/Number(purchase.quantity)*100)),taskLabels:purchase.taskLabels,taskGroup:purchase.taskLabels.join(' / ')||'未关联任务',source:purchase.source,returnQuantity:(purchase.openReturns||[]).reduce((sum,r)=>sum+Number(r.quantity),0),deliveryRisk:purchase.deliveryRisk,followText:purchase.delayReason||purchase.note||(purchase.late||purchase.predictedLate?'待补充延期原因':'填写跟进备注')};
 const allocations=purchase.allocations||[],taskLabels=allocations.map(a=>a.label||state.tasks.find(t=>t.id===a.taskId)?.name||a.taskId).filter(Boolean);
 if(!taskLabels.length&&purchase.purpose==='任务采购'&&purchase.taskId){const task=state.tasks.find(t=>t.id===purchase.taskId);if(task)taskLabels.push(task.name);}
 if(!taskLabels.length&&purchase.server?.prototypeView&&purchase.taskLabel)taskLabels.push(purchase.taskLabel);
 const deadlines=allocations.map(a=>state.tasks.find(t=>t.id===a.taskId)?.confirmedDate||state.tasks.find(t=>t.id===a.taskId)?.due).filter(Boolean);
 const deadline=deadlines.sort()[0],expected=purchase.expectedDate||purchase.due;
 return {percent:Math.min(100,Math.round((purchase.received||0)/purchase.quantity*100)),taskLabels,taskGroup:taskLabels.join(' / ')||'未关联任务',
  source:purchase.source|| (purchase.planStandalone?'手动新增':'任务生成'),
  returnQuantity:(purchase.openReturns||[]).reduce((sum,r)=>sum+Number(r.quantity||0),0),
  deliveryRisk:Boolean(purchase.remaining&&deadline&&(expected?expected>deadline:today()>deadline)),
  followText:purchase.delayReason||purchase.note||(purchase.late||purchase.predictedLate?'待补充延期原因':'填写跟进备注')};
}
