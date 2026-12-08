import { taskFor,purchaseFor,requireValue,validDate,log } from '../command-helpers.js';
import { today,roleName } from '../constants.js';
import { executionTargets } from '../execution.js';
import { preparationPartRows } from '../preparation.js';
import { isOutsourcedPart,completedOutsourcing,outsourcingAccess } from '../outsourcing.js';

export function outsourcingSource(state,purchase) {
 const task=taskFor(state,purchase.taskId),product=task.products.find(p=>p.id===purchase.productId);
 requireValue(product,'委外合同对应的产品已不存在。');
 const target=executionTargets(state,task,product).find(t=>t.id===(purchase.splitId||''));
 requireValue(target,'委外合同对应的拆分产品已不存在。');
 const part=preparationPartRows(state,task,product,target,'车间生产').find(row=>row.code===purchase.code);
 requireValue(part&&isOutsourcedPart(part),'该零部件已配置内部车间，不能制作委外合同。');
 return {task,product,target,part};
}
export function validateOutsourcingSource(state,purchase) {
 const source=outsourcingSource(state,purchase);
 requireValue(Number(purchase.quantity)===Number(source.part.executionQty)&&purchase.unit===source.part.unit,'委外数量或单位与生产需求不一致，请同步委外数量后重新生成合同。','quantity');
 return source;
}
export function completeOutsourcing(state,payload) {
 const purchase=purchaseFor(state,payload.purchaseId);
 requireValue(purchase.contractKind==='outsourcing'&&purchase.status==='ordered','请先完成委外合同审批并确认下单。');
 requireValue(outsourcingAccess(state,purchase),'需要采购应用权限，且合同版本须与审批版本一致。');
 const previous=completedOutsourcing(purchase),remaining=Number(purchase.quantity)-previous;
 requireValue(payload.expectedCompleted===previous&&payload.expectedVersion===purchase.generated.version,'委外状态已更新，请关闭后重新确认。');
 const quantity=Number(payload.quantity);
 requireValue(Number.isSafeInteger(quantity)&&quantity>0&&quantity<=remaining,'本次加工完成数量须为正整数，且不能超过剩余数量。','quantity');
 requireValue(validDate(payload.date)&&payload.date<=today()&&payload.date>=(purchase.orderDate||purchase.date),'加工完成日期须在下单日期至今天之间。','date');
 const {task,product,target:source}=outsourcingSource(state,purchase),by=roleName(state.context.role),time=new Date().toISOString();
 const entry={id:crypto.randomUUID(),time:payload.date,registeredAt:time,by,quantity,note:String(payload.note||'').trim(),conclusion:'委外加工完成'};
 purchase.outsourcingProgress={completedQty:previous+quantity,completedAt:payload.date,completedBy:by,records:[...(purchase.outsourcingProgress?.records||[]),entry]};
 product.execution||={targets:executionTargets(state,task,product)};
 const target=product.execution.targets.find(t=>t.id===source.id);
 let detail=target.actions.find(a=>a.stepId==='purchase'&&a.action==='车间生产');
 if(!detail){detail={stepId:'purchase',action:'车间生产',selectedParts:[],done:false};target.actions.push(detail);}
 let part=(detail.selectedParts||=[]).find(p=>p.code===purchase.code);
 if(!part){part={code:purchase.code,name:purchase.name,demandQty:Number(purchase.quantity),demandUnit:purchase.unit,selected:true,actionRecords:[]};detail.selectedParts.push(part);}
 const total=Number(purchase.quantity),completed=previous+quantity,done=completed>=total;
 Object.assign(part,{outsourced:true,notRequired:false,purchaseId:purchase.id,contractKey:purchase.id,completedQty:completed,remainingQty:Math.max(0,total-completed),productionDone:done,handoffDone:done,handoffAt:done?payload.date:'',handoffBy:done?by:''});
 part.actionRecords=[...(part.actionRecords||[]),{...entry,outsourceCompletionId:entry.id}];
 if(!done)detail.done=false;
 purchase.history||=[];purchase.history.unshift({...entry,action:'加工完成',version:purchase.generated.version});
 log(task,state,`${purchase.name} 委外加工完成 ${quantity} ${purchase.unit}，累计 ${completed} ${purchase.unit}。`,{nodeId:'purchase',purchaseId:purchase.id});
 return {purchaseId:purchase.id,taskId:task.id};
}
