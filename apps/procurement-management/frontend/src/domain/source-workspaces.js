import { scopedTasks,kitSummary,materialRows } from './selectors.js';
import { serverInventoryWorkspace } from '../data/server/source-workspace.js';
import { isDirectPurchase } from './direct-purchase.js';
const cols=entries=>entries.map(([key,label,width=150])=>({key,label,width}));
const sourceTasks=state=>scopedTasks(state).filter(t=>!isDirectPurchase(t)&&(t.sourcingOnly||!t.prototypeRevision));
const sum=(rows,key)=>Number(rows.reduce((n,r)=>n+Number(r[key]||0),0).toFixed(4));
export function sourceWorkspace(state,page){
 const tasks=sourceTasks(state),materials=materialRows(state);
 if(state.server&&page==='inventoryMerge')return serverInventoryWorkspace(state,materials);
 if(page==='inventoryMerge'){
  const groups=new Map();for(const line of materials){const key=`${line.code}|${line.name}`;if(!groups.has(key))groups.set(key,{...line,id:key,demand:0,stockA:0,stockB:0,occupied:0,pending:0,available:0,shortage:0,suggested:0,taskIds:[]});const row=groups.get(key);for(const k of ['demand','stockA','stockB','occupied','pending','available','shortage'])row[k]+=line[k];row.suggested+=['内产','委外'].includes(line.attribute)?0:line.shortage;if(!row.taskIds.includes(line.task.id))row.taskIds.push(line.task.id);}
  const rows=[...groups.values()].map(r=>({...r,taskText:r.taskIds.join('、')})).sort((a,b)=>b.shortage-a.shortage);
  return {title:'合并库存',description:'按统一物料编码汇总两个账套库存，采购判断使用可用库存，不直接使用账面库存。',hint:'可用库存 = 账套A库存 + 账套B库存 - 已占用 - 待检冻结；合并查看仅用于采购判断，不代表财务账务合并。',rows,columns:cols([['code','物料编码'],['name','物料名称',220],['attribute','属性',90],['demand','需求',100],['stockA','迈杰教育',110],['stockB','宝诺智能',110],['occupied','已占用',100],['pending','待检',90],['available','可用库存',115],['shortage','缺料',100],['suggested','建议采购',110],['taskText','关联订单',300]]),metrics:[['库存物料',rows.length],['缺料物料',rows.filter(r=>r.shortage>0).length],['可用库存合计',sum(rows,'available')],['缺料数量合计',sum(rows,'shortage')]]};
 }
 if(page==='technicalEvaluation'){
  const rows=technicalRows(state);return {title:'技术评估',description:'没有有效 BOM、定制产品、研发样机、内产件、委外加工先进入技术确认，再回到拆料和采购执行。',rows,columns:cols([['taskText','任务来源',230],['source','来源单号',230],['materials','需评估物料',280],['reason','评估原因',180],['output','建议输出',260],['status','状态'],['owner','负责人']]),metrics:[['技术评估任务',rows.length],['待评估',rows.filter(r=>r.status==='待技术评估').length],['涉及内产',rows.filter(r=>r.attributes.includes('内产')).length],['涉及委外',rows.filter(r=>r.attributes.includes('委外')).length]]};
 }
 const rows=tasks.flatMap(task=>{
  const feedback=(task.productionFeedback||[]).map(row=>({...row,number:row.id,source:`${task.source?.number||task.id} · ${task.name}`,name:`${row.code} · ${row.name}`,taskId:task.id,quantityValue:row.quantity,quantity:`${row.quantity} ${row.unit}`}));
  const documents=task.documents.filter(d=>d.type==='production').flatMap(doc=>doc.lines.map(line=>({id:`${doc.id}|${line.id}`,number:doc.id,source:task.source?.number||task.id,name:`${line.code} ${line.name}`,quantityValue:line.quantity,quantity:`${line.quantity} ${line.unit}`,workshop:line.workshop||'待指定',warehouse:line.warehouse||'待指定',next:line.next||'待确认',status:line.handoffDone?'已交接':line.productionDone?'生产完成':line.completedQty>0?'生产中':doc.status,taskId:task.id})));
  return [...feedback,...documents];
 });
 return {title:'生产任务',description:'内产材料不走采购合同，直接下发生产任务单；半成品入库后，在不同车间继续生产组装。',rows,columns:cols([['number','生产任务单',220],['source','销售任务单',200],['name','内产材料',260],['quantity','需求数量',130],['workshop','生产车间'],['warehouse','半成品入库'],['next','后续组装',200],['status','状态',160]]),metrics:[['生产任务单',rows.length],['生产中',rows.filter(r=>r.status==='生产中').length],['半成品入库',rows.filter(r=>r.status.includes('入库')).length],['涉及车间',new Set(rows.map(r=>r.workshop).filter(w=>w!=='待指定')).size]]};
}
function technicalRows(state){return sourceTasks(state).flatMap(t=>{
 const lines=materialRows(state,t.id).filter(l=>t.technicalReview?.materialCodes?.includes(l.code)||!t.prototypeRevision&&(l.product.custom||l.bomPending||['内产','委外'].includes(l.attribute)));if(!lines.length)return [];
 const attributes=[...new Set(lines.map(l=>l.attribute))];return [{id:t.id,taskId:t.id,taskText:`${t.id} · ${t.name}`,source:`${t.sourceType} · ${t.source?.number||t.id}`,materials:lines.map(l=>`${l.code} ${l.name}`).join('；'),reason:attributes.join(' / ')||'BOM待确认',attributes,output:attributes.includes('委外')?'技术图纸、工艺要求、检验标准':'有效BOM、物料属性、默认车间/供应商',status:t.technicalReview?.status||'待技术评估',owner:t.technicalReview?.owner||t.requester||'技术负责人'}];
});}
