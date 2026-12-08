import { moneyText, compareMoney } from '../money.js';
import { canPurchase,today,roleName,BUYERS } from '../constants.js';
import { requireValue,validDate,positive,nonnegative,receipt,taskFor,log } from '../command-helpers.js';
import { savePurchase } from './purchases.js';
export function savePurchasePlan(state,p){
 requireValue(canPurchase(state.context.role),'当前角色不可新增采购。');
 for(const [key,label] of [['name','货品名称'],['unit','单位'],['supplier','供应商']])requireValue(p[key]?.trim(),`请填写${label}。`,key);
 requireValue(positive(p.quantity)&&Number(p.quantity)<=1e8,'请输入有效采购数量。','quantity');
 requireValue(nonnegative(p.price)&&compareMoney(p.price,'100000000')<=0,'请输入有效采购单价。','price');
 requireValue(validDate(p.due),'请填写有效到货日期。','due');
 requireValue(!p.expectedDate||validDate(p.expectedDate),'请填写有效预计到货日期。','expectedDate');
 requireValue(['任务采购','滚动备库','独立采购'].includes(p.purpose),'请选择采购用途。','purpose');
 requireValue(['物料','半成品','成品'].includes(p.category),'请选择货品类别。','category');
 requireValue(BUYERS.includes(p.buyer),'请选择采购负责人。','buyer');
 const allocations=p.purpose==='任务采购'?(p.allocations||[]):[];
 if(p.purpose==='任务采购')requireValue(allocations.length,'请关联大任务单。','allocations');
 requireValue(new Set(allocations.map(a=>a.taskId)).size===allocations.length,'同一任务请合并填写。','allocations');
 for(const allocation of allocations){taskFor(state,allocation.taskId);requireValue(positive(allocation.quantity),'请输入有效分配数量。','allocations');}
 requireValue(allocations.reduce((s,a)=>s+Number(a.quantity),0)<=Number(p.quantity),'任务分配数量不能超过采购数量。','allocations');
 const id=receipt(state,'MJ-INCG'),productId=`${id}-P1`,stamp=new Date().toISOString(),code=p.code?.trim()||receipt(state,'CG-ITEM');
 const task={id,name:`${p.purpose} · ${p.name.trim()}`,accountId:state.context.account,sourceType:'内部采购需求',source:{title:'内部采购需求单',type:'internal',number:id,maker:roleName(state.context.role),sales:roleName(state.context.role),date:today(),note:p.note||''},date:today(),customer:'内部需求',requester:roleName(state.context.role),sales:roleName(state.context.role),department:'采购部',demandType:p.purpose,buyer:p.buyer,due:p.due,stage:'purchase',receivedAt:stamp,receivedBy:roleName(state.context.role),review:{status:'received'},documents:[],splitActions:{},activity:[],procurementPlanStandalone:true,
  products:[{id:productId,code,name:p.name.trim(),model:p.model||'',unit:p.unit.trim(),quantity:Number(p.quantity),price:moneyText(p.price),category:'外购',ownProduct:false,stepIndex:1,due:p.due,requirement:p.note||''}]};
 state.tasks.unshift(task);
 const result=savePurchase(state,{...p,code,taskId:id,productId,allocations,quantity:Number(p.quantity),price:moneyText(p.price),date:today(),due:p.due,expectedDate:p.expectedDate||p.due});
 const purchase=state.purchases.find(v=>v.id===result.purchaseId);purchase.planStandalone=true;
 log(task,state,`新增采购计划 ${purchase.number}：${p.name} ${p.quantity} ${p.unit}`);
 return result;
}
