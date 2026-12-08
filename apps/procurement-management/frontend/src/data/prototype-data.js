import runtime from './prototype-seed.json' with {type:'json'};
import { sourceSignature } from '../domain/task-status.js';
const copy=value=>structuredClone(value);
const alias=id=>({purchase_invoice:'invoice',purchase_payment:'payment'})[id]||id;
export function prototypeTasks(input=runtime){
 return input.tasks.map(({order,source,products,nodes,closeout,workflow})=>{
  const task={...copy(order),accountId:order.accountSetId==='bn'?'bn':'mj',prototypeStage:order.stage,prototypeRevision:1,prototypeWorkflow:copy(workflow||{}),
   source:copy(source),sourceType:source.type==='internal'?'内部采购需求':'销售任务单',date:source.date||'',due:order.shipDate||'',
   department:order.department|| (source.type==='internal'?'内部需求':'销售部'),demandType:source.type==='internal'?'内部需求':'销售订单',requester:source.sales||order.sales||'',buyer:order.procurementTask?.assignee||order.owner||'',
   stage:order.stage==='done'?'completed':order.stage==='pool'?'review':'purchase',
   receivedAt:order.stage==='pool'?'':nodes.find(n=>n.id==='pending')?.actual||order.procurementTask?.receivedAt||source.date||'已接收',
   confirmedDate:order.procurementTask?.confirmedDate||'',
   products:order.products.map(raw=>{
    const item=source.items.find(i=>i.id===raw.id)||{},facts=products.find(i=>i.id===raw.id);
    return {...copy(raw),code:raw.code||item.code||'',model:raw.model||item.model||'',quantity:Number(item.quantity)||Number.parseFloat(raw.quantity)||0,unit:item.unit||'件',
     customDetails:copy(raw.custom||{}),purchaseIdentity:copy(facts?.purchaseIdentity||{}),custom:raw.type==='custom'||raw.type==='定制',category:raw.materialNature||(facts?.own?'自制':'外购'),ownProduct:(facts?.own),
     due:item.due||raw.dueDate||order.shipDate||'',price:order.contract?.lines?.find(l=>l.id===`line-${raw.id}`)?.salePrice||0,
     bom:(facts?.bom||[]).map(l=>({...copy(l),baseQty:l.usage,attribute:l.workshops?.length||l.shop&&l.shop!=='无'?'内产':'外采'})),
     execution:{ratios:copy(facts?.ratios||{}),targets:copy(facts?.targets||[]),shipments:copy(facts?.shippingRecords||[]),shipped:facts?.shipped||0,visibility:copy(facts?.visibility||{})},
     progressSnapshot:copy(input.progress.find(r=>r.taskId===order.id&&r.productId===raw.id)?.data||{})};
   }),review:{status:'pending',note:''},splitActions:{},documents:[],activity:copy(order.records||[]),closeout:copy(closeout),
   executionSchedule:Object.fromEntries(nodes.map(n=>[n.id,{...copy(n.schedule),actual:n.actual,percent:n.percent,status:n.status}])),
   nodeDeadlines:Object.fromEntries(nodes.map(n=>[n.id,n.schedule.deadline])),nodeDates:Object.fromEntries(nodes.map(n=>[n.id,n.actual])),
   workflow:{activeNodes:[],archiveReady:!!order.procurementCloseout?.archivedAt},note:source.note||order.note||''};
  if(order.procurementIntakeApproval){const r=order.procurementIntakeApproval;task.review={...copy(r),note:r.reason||r.note||'',signature:r.status==='approved'?sourceSignature(task):'',at:r.reviewedAt||'',by:r.reviewedBy||''};}
  return task;
 });
}
export function prototypeInventory(input=runtime){return input.inventory.map(row=>({id:row.items[0].id,code:row.code,name:row.name,unit:row.unit,category:row.category==='finished'?'成品':row.category==='semi'?'半成品':'物料',model:row.items[0].model||'',stock:{mj:row.stock,bn:0},occupied:row.reserved,pending:0,safety:row.safety,target:row.target,hasTarget:row.hasTarget,cycle:row.leadDays,daily:row.dailyUse,supply:row.category==='finished'?'buy':'make',warehouse:row.items[0].warehouse,prototypeRevision:1}));}
export function prototypePurchases(input=runtime){return input.purchases.map(row=>({...copy(row),id:row.purchaseOrderNumber||row.id,number:row.purchaseOrderNumber||row.id,accountId:'mj',price:row.price||0,received:row.arrived,pendingInspection:row.pending,abnormalQty:row.affected||0,due:row.original||row.required,expectedDate:row.expected||'',actualDate:row.actual||'',date:row.required||'',delayReason:row.reason||'',note:row.follow?.note||'',taskLabel:row.task||'',status:'ordered',purpose:({task:'任务采购',stock:'滚动备库',independent:'独立采购'})[row.purpose]||row.purpose,inspection:row.affected?row.quality==='damaged'?'到货损坏':'质量异常':row.pending?'待验货':row.stored?'检验合格':'待到货',returns:row.returns.map(r=>({...copy(r),status:r.cancelledAt?'cancelled':r.planResolution?.closedAt?'completed':r.logistics?.shippedAt?'shipped':'pending',history:r.history||[]})),attachments:[],prototypeRevision:1}));}
export function prototypeBoms(tasks=prototypeTasks()){return Object.fromEntries(tasks.flatMap(t=>t.products.filter(p=>p.code&&p.bom.length).map(p=>[p.code,copy(p.bom)])));}
export const prototypeReferenceDate=runtime.referenceDate;

export const procurementHistory=structuredClone(runtime.history);
export const prototypeUrges=()=>structuredClone(runtime.urges);
