import { purchaseFor,taskFor,requireValue,log } from '../command-helpers.js';
import { executionTargets } from '../execution.js';
import { preparationPartRows } from '../preparation.js';
import { roleName } from '../constants.js';
export function canReviseQuantity(state,purchase) {
 return Boolean(purchase&&['pending','approved'].includes(purchase.status)&&['admin','supervisor','purchaser'].includes(state.context.role)&&!Number(purchase.outsourcingProgress?.completedQty)&&!Number(purchase.received)&&!purchase.warehouseDocument);
}
export function reviseContractQuantity(state,payload) {
 const purchase=purchaseFor(state,payload.purchaseId);
 requireValue(canReviseQuantity(state,purchase),'当前合同已更新或已开始执行，请重新查看。');
 requireValue(purchase.quantity===payload.expectedQuantity&&purchase.generated?.version===payload.expectedVersion,'数量或合同状态已更新，请关闭后重新确认。');
 const task=taskFor(state,purchase.taskId),product=task.products.find(p=>p.id===purchase.productId),target=product&&executionTargets(state,task,product).find(t=>t.id===(purchase.splitId||''));
 requireValue(target,'合同对应的产品已不存在。');
 const action=purchase.contractKind==='outsourcing'?'车间生产':'零部件采购';
 const part=preparationPartRows(state,task,product,target,action).find(p=>p.code===purchase.code),quantity=part?.suggestedQty;
 requireValue(quantity>0&&quantity===payload.quantity&&quantity!==purchase.quantity,'建议数量已变化，请重新核对。');
 const old=purchase.quantity;Object.assign(purchase,{quantity,status:'draft',submittedVersion:null,submittedBy:'',approvalNote:''});
 purchase.history||=[];purchase.history.unshift({id:crypto.randomUUID(),action:'调整合同数量',by:roleName(state.context.role),time:new Date().toISOString(),version:purchase.generated?.version||0,note:`数量 ${old} → ${quantity}；按 BOM＋额外备库调整，原审批失效，需重新生成并提交。`});
 log(task,state,`${purchase.number} 合同数量 ${old} → ${quantity}；原审批失效，请重新生成并提交。`,{nodeId:'purchase',purchaseId:purchase.id});
 return {purchaseId:purchase.id};
}
