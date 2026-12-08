import { productReceived } from '../../domain/intake.js';
export function serverNodeRatio(task,id,product){
 if(id==='pending')return product?Number(productReceived(task,product)):(task.server.receiptSummary?.total?task.server.receiptSummary.received/task.server.receiptSummary.total:Number(Boolean(task.receivedAt)));
 if(task.server.prototypeView){
  const source=task.server.prototypeView;
  const original=source?.products.find(p=>p.id===product?.prototypeId);
  if(original?.execution?.ratios?.[id]!=null)return Math.max(0,Math.min(1,Number(original.execution.ratios[id])));
  if(task.stage==='completed')return 1;
  return Math.max(0,Math.min(1,Number(original?.execution?.ratios?.[id]??task.executionSchedule?.[id]?.percent/100)||0));
 }
 const warehouse=task.server.products.find(x=>x.id===product?.id)?.warehouseFacts||[];
 if(id==='warehouse'||id==='shipping'){
  const fact=warehouse.find(x=>x.kind===(id==='warehouse'?'finished_receipt':'finished_issue'));
  if(fact&&Number(product.quantity)>0)return Math.max(0,Math.min(1,Number(fact.qualifiedQuantity)/Number(product.quantity)));
 }
 const facts=task.server.products.find(x=>x.id===product?.id)?.workshopFacts;
 if(facts?.ratios?.[id]!=null)return Math.max(0,Math.min(1,Number(facts.ratios[id])));
 return 0;
}
export function serverVisibility(state,task,product){
 if(task.server.prototypeView&&product.execution?.visibility){
  const view=product.execution.visibility;
  return {arrival:view.arrival?.label||'',materialQuality:view.materialQuality?.label||'',arrivalDetail:view.arrival?.detail||'',qualityDetail:view.materialQuality?.detail||'',materialStorage:view.materialStorage?.label||'',finishedInbound:view.storage?.label||'',finishedQuality:view.finishedQuality?.label||'',shipping:view.shipping?.label||'',materials:product.execution.targets?.flatMap(t=>t.materials)||[],finished:product.execution.targets?.map(t=>t.finished)||[],total:Number(product.quantity),stored:0,qualified:0};
 }
 const lines=state.purchases.filter(p=>p.allocations.some(a=>a.taskId===task.id&&a.taskProductId===product.id));
 const any=lines.some(p=>p.received>0),all=lines.length>0&&lines.every(p=>Number(p.received)>=Number(p.quantity));
 const bad=lines.some(p=>p.abnormalQty>0),pending=lines.some(p=>p.pendingInspection>0);
 const warehouse=task.server.products.find(x=>x.id===product?.id)?.warehouseFacts||[],receipt=warehouse.find(x=>x.kind==='finished_receipt'),issue=warehouse.find(x=>x.kind==='finished_issue');
 const inspected=lines.some(p=>p.inspectionApplicable!==false&&p.received>0&&!p.pendingInspection);
 return {arrival:all?'全部到货':any?'部分到货':lines.length?'未到货':'暂无采购回执',materialQuality:bad?'质量异常':pending?'待检验':inspected?'已有质检事实':'待回传',arrivalDetail:'以采购行仓库快照为准',qualityDetail:'',materialStorage:lines.some(p=>p.stored>0)?'已有物料入库':'待回传',finishedInbound:receipt?`已入库 ${receipt.qualifiedQuantity} ${product.unit}`:'待回传',finishedQuality:'待回传',shipping:issue?`已出库 ${issue.qualifiedQuantity} ${product.unit}`:'待回传',materials:[],finished:[],total:product.quantity,stored:receipt?.qualifiedQuantity||0,qualified:0};
}
