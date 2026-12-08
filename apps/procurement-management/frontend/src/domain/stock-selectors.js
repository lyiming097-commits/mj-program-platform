import { canViewAllReserves } from './access.js';
import { executionTargets } from './execution.js';
import { round, today } from "./constants.js";
import { scopedTasks, reviewStatus } from "./task-status.js";
import { purchaseShare } from './purchase-links.js';

const activeProduction = document => !/草稿|待确认|取消|撤销/.test(document.status || '草稿');

export function inventoryRows(state) {
 if(state.server)return state.inventory.filter(i=>state.context.account==='all'||i.accountId===state.context.account);
 const demands=stockDemandRows(state), items=structuredClone(state.inventory);
 // Receipts for a new reserve item create the same zero-opening ledger row as the prototype.
 for(const demand of demands.filter(d=>!d.task.cancelled&&d.stored>0))if(!items.some(item=>item.code===demand.code&&item.unit===demand.unit))items.push({id:`reserve-item:${demand.code}|${demand.unit}`,code:demand.code,name:demand.name,unit:demand.unit,category:demand.category,stock:{},occupied:0,safety:0,target:0,hasTarget:false,cycle:0,daily:0});
 return items.map(item=>{
  const matches=demands.filter(d=>d.code===item.code&&d.unit===item.unit);
  const receipts=new Map();for(const demand of matches.filter(d=>!d.task.cancelled))for(const receipt of demand.receipts||[])receipts.set(`${demand.id}|${receipt.id}`,receipt);
  const posted=item.reserveReceipts||{};
  const newlyStored=[...receipts.entries()].reduce((sum,[id,receipt])=>sum+Math.max(0,Number(receipt.quantity||0)-Number(posted[id]||0)),0);
  const onHand=(state.context.account==='all'?Object.values(item.stock).reduce((sum,qty)=>sum+Number(qty||0),0):Number(item.stock[state.context.account]||0))+newlyStored;
  const available=Math.max(0,round(onHand-Number(item.occupied||0)));
  const end=new Date(Date.parse(today())+Number(item.cycle||0)*86400000).toISOString().slice(0,10);
  const open=matches.filter(d=>!d.task.cancelled&&d.arranged>d.stored),incomingFor=d=>Math.max(0,d.arranged-d.stored);
  const inTransit=open.filter(d=>d.supply==='buy').reduce((sum,d)=>sum+incomingFor(d),0),productionIncoming=open.filter(d=>d.supply==='make').reduce((sum,d)=>sum+incomingFor(d),0);
  const incoming=open.filter(d=>d.expected&&d.expected>=today()&&d.expected<=end&&!d.abnormal).reduce((sum,d)=>sum+incomingFor(d),0);
  const pending=matches.filter(d=>!d.task.cancelled&&['待审批','退回修改','待接单','待安排'].includes(d.status)).reduce((sum,d)=>sum+d.remaining,0);
  const projected=round(available+incoming-Number(item.cycle||0)*Number(item.daily||0)),gap=Math.max(0,round(item.safety-projected));
  const low=available<item.safety,risk=item.cycle>0&&projected<item.safety,high=item.hasTarget!==false&&item.target>0&&available>item.target;
  return {...item,onHand,qualified:onHand,available,inTransit,productionIncoming,incoming,pending,projected,gap,suggested:Math.ceil(Math.max(0,item.target-projected)),low,risk,high,daysLeft:item.daily>0?Math.floor(available/item.daily):null,status:low?'低于安全线':risk?'周期内有缺口':high?'库存偏高':'库存正常'};
 }).sort((a,b)=>Number(b.low)-Number(a.low)||Number(b.risk)-Number(a.risk)||a.available-b.available);
}

function demandLines(state, demand, task) {
  if (!task) return [];
  const supply = new Map();
  const keyOf = item => JSON.stringify([item.code, item.unit]);
  const add = (item, arranged, stored, abnormal = false, due = '') => {
    const key = keyOf(item), current = supply.get(key) || {arranged:0, stored:0, abnormal:false, expected:'', receipts:[]};
    current.arranged += arranged;
    current.stored += stored;
    current.abnormal ||= abnormal;current.expected ||= item.expectedDate||item.due||due;
    if(stored>0)current.receipts.push({id:item.id||item.code,number:item.number||item.id||task.id,quantity:stored,date:item.actualDate||''});
    supply.set(key, current);
  };
  for (const purchase of state.purchases.filter(p => p.status === 'ordered' && p.accountId === task.accountId)) {
    const share = purchaseShare(purchase, task.id);
    if (share) add(purchase, share.quantity, share.stored, purchase.abnormalQty > 0);
  }
  for (const document of task.documents.filter(d => d.type === 'production' && activeProduction(d))) {
    for (const line of document.lines) add({...line,id:`${document.id||task.id}:${line.id||line.code}`}, Number(line.quantity), Number(line.stored || 0), line.abnormalQty > 0,document.expectedDate||task.due);
  }
  return task.products.map(product => {
    const quantity = Number(product.quantity), pool = supply.get(keyOf(product));
    // One receipt/allocation can satisfy only one unit of demand, including duplicate item lines.
    const arranged = Math.min(quantity, pool?.arranged || 0), stored = Math.min(quantity, pool?.stored || 0);
    let leftStored=stored;const receipts=(pool?.receipts||[]).map(receipt=>{const quantity=Math.min(leftStored,receipt.quantity);leftStored-=quantity;receipt.quantity-=quantity;return {...receipt,quantity};}).filter(receipt=>receipt.quantity>0);
    if (pool) { pool.arranged -= arranged; pool.stored -= stored; }
    const status = task.cancelled ? '已撤销'
      : stored >= quantity ? '已入库'
      : !task.receivedAt ? ({pending:'待审批', returned:'退回修改', approved:'待接单'})[reviewStatus(task)]
      : stored > 0 ? '部分入库' : arranged > 0 ? '执行中' : '待安排';
    return {
      ...demand,
      id:`${demand.id}|${product.id}`,
      demandId:demand.id, taskId:task.id, task, product,
      name:product.name, code:product.code, unit:product.unit || '件',
      category:product.stockCategory || (['成品','半成品','物料'].includes(product.category) ? product.category : '成品'),
      supply:product.supply || (product.category === '自制' ? 'make' : 'buy'),
      sourceKind: demand.source || (task.relatedOrderId ? 'task-extra' : 'manual'),
      source:task.relatedOrderId ? `任务额外备库 · ${task.relatedOrderId}` : demand.source === 'business' ? '商务主动申请' : '采购主动备库',
      due:product.due || task.due, requester:task.requester, buyer:product.purchaser || '未分配',
      quantity, arranged:task.cancelled ? 0 : round(arranged), stored:round(stored),
      remaining:task.cancelled ? 0 : round(Math.max(0, quantity - stored)),
      abnormal:(pool?.abnormal), expected:pool?.expected||product.due||task.due,receipts,
      late:!task.cancelled && stored < quantity && (product.due || task.due) < today(),
      status,
    };
  });
}

export function stockDemandRows(state) {
  const rows = state.stockDemands.filter(d => state.context.account === 'all' || d.accountId === state.context.account)
    .flatMap(d => demandLines(state, d, state.tasks.find(t => t.id === d.taskId))).concat(taskReserveRows(state),planStockRows(state));
  return !state.server || canViewAllReserves(state) ? rows : rows.filter(row => stockDemandOwner(state,row) === state.context.userId);
}

export function stockDemandOwner(state,row) {
  if (row.id?.startsWith('plan:')) return row.purchase?.buyerUserId || row.purchase?.server?.buyerUserId || '';
  const runs=Object.values(state.server?.previews||{});
  const sources=runs.flatMap(run=>run.prePurchases||[]).filter(source=>source.taskId===row.taskId && source.taskProductId===row.product?.id && source.itemSnapshot?.itemCode===row.code && source.itemSnapshot?.unit===row.unit);
  if(sources.length) {
    const owners=[...new Set(sources.map(source=>source.purchaserUserId).filter(Boolean))];
    return owners.length===1?owners[0]:'';
  }
  if(row.sourceKind==='task-extra' && row.supply==='buy' && state.server?.access?.features?.reserveReadScope) return row.purchase?.buyerUserId || row.purchase?.server?.buyerUserId || '';
  const assignment=row.task?.server?.assignments?.find(value=>value.taskProductId===row.product?.id);
  return assignment?.purchaserUserId || row.product?.purchaserUserId || (!assignment && row.task?.server?.demand?.kind==='stock'?row.task.server.demand.requesterUserId:'') || '';
}

export function stockDemandProgress(state, task) {
  if (!task) return {status:'未关联', lines:[]};
  const lines = demandLines(state, {id:task.id}, task);
  const complete = lines.length > 0 && lines.every(l => l.status === '已入库');
  const status = task.cancelled ? '已撤销' : complete ? '已入库' : !task.receivedAt ? lines[0]?.status
    : lines.some(l => l.stored > 0) ? '部分入库' : lines.some(l => l.arranged > 0) ? '执行中' : '待安排';
  // Different products/units have no meaningful combined quantity.
  const sameItem = new Set(lines.map(l => JSON.stringify([l.code,l.unit]))).size === 1;
  return {status, lines, quantity:sameItem ? lines.reduce((s,l) => s+l.quantity,0) : null,
    arranged:sameItem ? lines.reduce((s,l) => s+l.arranged,0) : null,
    stored:sameItem ? lines.reduce((s,l) => s+l.stored,0) : null};
}

/** Quantity planning adds reserves to the original order; BOM use is satisfied first. */
function taskReserveRows(state){
 return scopedTasks(state).flatMap(task=>task.products.flatMap(product=>executionTargets(state,task,product).flatMap(target=>target.actions.filter(d=>d.stepId==='purchase'&&['零部件采购','车间生产'].includes(d.action)).flatMap(detail=>((detail.action==='车间生产'?detail.selectedParts:detail.parts)||[]).filter(part=>Number(part.quantityPlan?.reserveQty)>0).map(part=>{
  const plan=part.quantityPlan,quantity=Number(plan.reserveQty),bomQty=Number(plan.bomQty),supply=detail.action==='车间生产'?'make':'buy';
  const purchase=state.purchases.find(p=>p.taskId===task.id&&p.productId===product.id&&(p.splitId||'')===(target.id||'')&&p.code===part.code);
  const docs=(task.warehouseLink?.documents||[]).filter(d=>d.productId===product.id&&(d.splitId||'')===(target.id||'')&&d.code===part.code&&d.kind===(supply==='make'?'production':'purchase'));
  const receipts=docs.map(doc=>{const feedback=doc.feedback||{},stored=supply==='make'?Math.min(Number(feedback.storedQty||0),(feedback.movements||[]).filter(m=>m.type==='receipt'&&m.code===part.code).reduce((sum,m)=>sum+Number(m.quantity||0),0)):Math.min(Number(feedback.storedQty||0),Math.max(0,Number(feedback.receivedQty||0)-Number(feedback.abnormalQty||0)));return {id:doc.id,number:doc.number,quantity:Math.min(quantity,Math.max(0,stored-bomQty)),date:feedback.actualArrival||''};});
  if(purchase?.stored>0&&!docs.length)receipts.push({id:purchase.id,number:purchase.warehouseDocument?.number||purchase.number,quantity:Math.min(quantity,Math.max(0,Number(purchase.stored)-bomQty)),date:purchase.actualDate});
  const arranged=(supply==='buy'?purchase?.status==='ordered'||docs.length:detail.savedAt||detail.orderDate||part.completedQty||part.productionDone||docs.length)?quantity:0;
  const stored=Math.min(quantity,receipts.reduce((n,r)=>n+r.quantity,0)),due=part.arrivalDate||detail.expectedDate||product.due||task.due;
  const status=task.cancelled?'已撤销':stored>=quantity?'已入库':!task.receivedAt?({pending:'待审批',returned:'退回修改',approved:'待接单'})[reviewStatus(task)]:stored?'部分入库':arranged?'执行中':'待安排';
  return {purchase,id:`reserve:${task.id}|${product.id}|${target.id}|${detail.action}|${part.code}`,demandId:task.id,taskId:task.id,task,product,name:part.name,code:part.code,unit:plan.unit||part.demandUnit||part.quantityUnit||part.unit||'件',category:supply==='make'?'半成品':'物料',supply,sourceKind:'task-extra',source:'任务额外备库',quantity,bomQty,executionQty:plan.executionQty,arranged:task.cancelled?0:arranged,stored,remaining:Math.max(0,quantity-stored),due,expected:docs[0]?.feedback?.expectedArrival||purchase?.expectedDate||due,requester:detail.owner||task.requester,buyer:purchase?.buyer||product.purchaser||'未分配',relatedOrderId:task.id,note:part.note||detail.note||'',status,late:!task.cancelled&&stored<quantity&&due<today(),abnormal:purchase?.abnormalQty>0||docs.some(d=>d.feedback?.abnormalQty>0),receipts};
 })))));
}
function planStockRows(state){return state.purchases.filter(p=>p.planStandalone&&p.purpose==='滚动备库'&&(state.context.account==='all'||p.accountId===state.context.account)).map(p=>{
 const task=state.tasks.find(t=>t.id===p.taskId);if(!task)return null;
 const quantity=Number(p.quantity),stored=Number(p.stored||0),arranged=p.status==='ordered'?quantity:0;
 return {purchase:p,id:`plan:${p.id}`,demandId:task.id,taskId:task.id,task,product:task.products[0],name:p.name,code:p.code,unit:p.unit,category:p.category,supply:'buy',sourceKind:'manual',source:'采购主动备库',quantity,arranged,stored,remaining:Math.max(0,quantity-stored),due:p.due,expected:p.expectedDate||p.due,requester:task.requester,buyer:p.buyer,status:stored>=quantity?'已入库':stored?'部分入库':arranged?'执行中':'待安排',late:stored<quantity&&p.due<today(),abnormal:p.abnormalQty>0,receipts:stored?[{id:p.id,number:p.number,quantity:stored,date:p.actualDate}]:[]};
 }).filter(Boolean);}
