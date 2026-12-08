import { compareMoney, moneyUnits } from '../money.js';
import { canReview, canPurchase, roleName, today, ROLES } from "../constants.js";
import { requireValue, validDate, positive, nonnegative, receipt, log, taskFor, purchaseFor } from "../command-helpers.js";
import { contractGroups, contractDefaults, contractAmount, contractSignature, isContractCurrent } from "../contracts.js";
import { validateOutsourcingSource } from './outsourcing.js';
import { returnAction } from "./returns.js";

export function validateContract(state,purchase) {
  for(const [,fields] of contractGroups(purchase)) for(const [key,label,required] of fields) if(required) requireValue(String(purchase[key]??'').trim(),`请填写${label}。`,key);
  if(purchase.contractKind==='outsourcing')validateOutsourcingSource(state,purchase);
  requireValue(validDate(purchase.date),'请选择有效签订日期。','date');
  requireValue(validDate(purchase.due)&&purchase.due>=purchase.date,'交货日期不能早于签订日期。','due');
  requireValue(/^\d+(?:\.\d{1,4})?$/.test(String(purchase.quantity))&&Number(purchase.quantity)<=999999999,'请输入最多四位小数且不超过999999999的普通数字。','quantity');
  requireValue(moneyUnits(purchase.price)<=moneyUnits('999999999'),'请输入最多六位小数且不超过999999999的普通数字。','price');
  requireValue(positive(purchase.quantity),'采购数量必须大于0。','quantity');
  requireValue(compareMoney(contractAmount(purchase.quantity,purchase.price),'999999999999.999999')<=0,'合同金额超出范围。','price');
  requireValue(!state.purchases.some(p=>p.id!==purchase.id&&p.number===purchase.number),'合同编号已被使用，请更换编号。','number');
}
function history(purchase,state,action,note='') {
  purchase.history ||= [];
  const entry={id:crypto.randomUUID(),action,note,by:roleName(state.context.role),time:new Date().toISOString(),version:purchase.generated?.version};
  purchase.history.unshift(entry);
  log(state.tasks.find(t=>t.id===purchase.taskId),state,`${action}：${purchase.number||purchase.id}${note?'；'+note:''}`,{id:entry.id,purchaseId:purchase.id});
}
export function savePurchase(state,p) {
  requireValue(canPurchase(state.context.role),'当前角色不能编辑采购单。');
  const linked=p.documentId&&p.documentLineId?state.purchases.find(v=>v.taskId===p.taskId&&v.documentId===p.documentId&&v.documentLineId===p.documentLineId):p.taskId&&p.productId&&p.sourceAction?state.purchases.find(v=>v.taskId===p.taskId&&v.productId===p.productId&&(v.splitId||'')===(p.splitId||'')&&v.code===p.code&&(v.contractKind==='outsourcing')===(p.contractKind==='outsourcing')):null;
  const existing=p.id?purchaseFor(state,p.id):linked;
  requireValue(!linked||!p.id||linked.id===p.id,'该拆料明细已有采购单，请打开原采购单继续办理。','documentLineId');
  requireValue(!existing||['draft','returned'].includes(existing.status),'已提交的采购单不能直接修改。');
  requireValue(!existing||(existing.contractKind==='outsourcing')===(p.contractKind==='outsourcing'),'合同类型不可修改。');
  requireValue(p.taskId||p.purpose!=='任务采购','请选择关联采购任务。','taskId');
  if(p.taskId) {
    const task=taskFor(state,p.taskId);
    requireValue(task.receivedAt,'请先接收关联采购任务。','taskId');
    if(p.documentId)requireValue(task.documents.some(d=>d.id===p.documentId&&d.lines.some(l=>l.id===p.documentLineId)),'拆料明细已变化，请重新选择。','documentLineId');
  }
  requireValue(p.name?.trim(),'请填写采购货品名称。','name');
  requireValue(positive(p.quantity),'采购数量必须大于0。','quantity');
  requireValue(nonnegative(p.price),'采购单价不能小于0。','price');
  if(p.contractKind==='outsourcing')validateOutsourcingSource(state,p);
  const id=existing?.id||receipt(state,'CG');
  const next=contractDefaults({...p,id,number:p.number||existing?.number||id,accountId:state.context.account,status:'draft',
    received:existing?.received||0,abnormalQty:existing?.abnormalQty||0,inspection:existing?.inspection||'待验货',
    quantity:Number(p.quantity),price:String(p.price),expectedDate:p.expectedDate??p.due,
    returns:existing?.returns||[],history:existing?.history||[],generated:existing?.generated||null});
  // A posted draft cannot be forged through fields submitted by the editor.
  next.submittedVersion=existing?.submittedVersion;
  if(existing) Object.assign(existing,next); else state.purchases.unshift(next);
  history(existing||next,state,'保存采购合同草稿');
  return {purchaseId:id};
}
export function purchaseAction(state,kind,p) {
  const purchase=purchaseFor(state,p.purchaseId), actor=roleName(state.context.role);
  requireValue(purchase.contractKind!=='outsourcing'||!['followPurchase','returnPurchase','updateReturn','linkPurchase'].includes(kind),'委外加工请通过委外合同和加工完成记录办理。');
  const actions={generatePurchase:'生成合同',submitPurchase:'提交采购审批',approvePurchase:'处理采购审批',orderPurchase:'确认下单',followPurchase:'更新到货跟进',returnPurchase:'申请退货',updateReturn:'更新退货进展',linkPurchase:'调整采购关联'};
  if(kind==='approvePurchase') {
    requireValue(purchase.status==='pending','只有待审批采购单可以审批。');
    requireValue(canReview(state.context.role),'需要应用管理员或采购主管审批权限。');
    requireValue(isContractCurrent(purchase)&&purchase.submittedVersion===purchase.generated.version,'合同版本不一致，请退回后重新提交。');
    requireValue(['approve','return'].includes(p.decision),'请选择审批处理结果。');
    if(p.decision==='return')requireValue(p.note?.trim(),'请填写退回原因。','note');
    purchase.status=p.decision==='return'?'returned':'approved'; purchase.approvalNote=p.note||'';
  } else {
    requireValue(canPurchase(state.context.role),'当前角色不能操作采购单。');
    if(kind==='generatePurchase') {
      requireValue(['draft','returned'].includes(purchase.status),'只能生成草稿或退回的合同。');
      validateContract(state,purchase);
      if(!isContractCurrent(purchase)) purchase.generated={version:(purchase.generated?.version||0)+1,signature:contractSignature(purchase),data:Object.fromEntries(contractGroups(purchase).flatMap(([,f])=>f.filter(([, , ,type])=>type!=='computed').map(([k])=>[k,purchase[k]??'']))),time:new Date().toISOString()};
    } else if(kind==='submitPurchase') {
      requireValue(['draft','returned'].includes(purchase.status),'只有草稿或退回记录可以提交。');
      validateContract(state,purchase);
      requireValue(isContractCurrent(purchase),'请先生成当前版本合同，再提交审批。');
      requireValue(ROLES.filter(r=>['admin','supervisor','purchaser'].includes(r.value)).some(r=>r.name===purchase.buyer),'请选择采购人员。','buyer');
      requireValue(ROLES.filter(r=>['admin','supervisor'].includes(r.value)).some(r=>r.name===purchase.approver),'请选择审批人。','approver');
      Object.assign(purchase,{status:'pending',submittedVersion:purchase.generated.version,submittedBy:actor});
    } else if(kind==='orderPurchase') {
      requireValue(purchase.status==='approved','采购审批通过后才能确认下单。');

      requireValue(isContractCurrent(purchase) && purchase.submittedVersion===purchase.generated.version,'合同版本已变化，请重新审批。');
      Object.assign(purchase,{status:'ordered',orderedAt:new Date().toISOString(),orderDate:today()});
    } else if(kind==='followPurchase') {
      requireValue(purchase.status==='ordered','采购下单后才能登记到货跟进。');
      requireValue(!p.expectedDate||validDate(p.expectedDate),'请选择有效预计到货日期。','expectedDate');
      requireValue(!p.nextFollowDate||validDate(p.nextFollowDate),'请选择有效下次跟进日期。','nextFollowDate');
      const expected=p.expectedDate||'';
      const original=purchase.due||'';
      const delayed=Boolean(original && ((purchase.received<purchase.quantity && (original<today()||purchase.expectedDate>original)) || expected>original));
      requireValue(!delayed||String(p.delayReason||'').trim(),'请填写延期原因，便于后续跟进。','delayReason');
      requireValue((p.delayReason||'').length<=1000&&(p.note||'').length<=2000&&(p.nextAction||'').length<=1000,'延期原因或备注过长。','note');
      Object.assign(purchase,{expectedDate:p.expectedDate||'',nextFollowDate:p.nextFollowDate||'',delayReason:p.delayReason||'',note:p.note||'',nextAction:p.nextAction||''});
    } else if(kind==='linkPurchase') {
      requireValue(['任务采购','滚动备库','独立采购'].includes(p.purpose),'请选择采购用途。','purpose');
      const allocations=p.allocations||[];
      requireValue(p.purpose!=='任务采购'||allocations.length,'任务采购请至少关联一个任务。','allocations');
      requireValue(new Set(allocations.map(a=>a.taskId)).size===allocations.length,'关联任务不能重复。','allocations');
      for(const a of allocations){requireValue(taskFor(state,a.taskId).receivedAt,'请先接收关联采购任务。','allocations');requireValue(positive(a.quantity),'关联数量必须大于0。','allocations');}
      requireValue(allocations.reduce((s,a)=>s+Number(a.quantity),0)<=purchase.quantity,'分配数量不能超过采购数量。','allocations');
      Object.assign(purchase,{purpose:p.purpose,allocations,taskId:allocations[0]?.taskId||''});
    } else returnAction(state,purchase,kind,p);
  }
  history(purchase,state,actions[kind],p.note||'');
  return {purchaseId:purchase.id};
}
export function syncPurchaseDocuments(state) {
  for(const task of state.tasks)for(const doc of task.documents.filter(d=>d.type!=='production')){
    const linked=state.purchases.filter(p=>p.taskId===task.id&&p.documentId===doc.id);
    if(linked.length){doc.purchaseIds=linked.map(p=>p.id);doc.status=linked.every(p=>p.status==='ordered')?'关联采购已下单':linked.some(p=>['pending','approved'].includes(p.status))?'关联采购待审批':'关联采购草稿';}
  }
}
