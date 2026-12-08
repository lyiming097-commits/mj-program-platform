import { moneyText, moneyUnits, multiplyMoney } from '../money.js';
import { inventoryHandoff,preparationPartRows,preparationCompletion,preparationActionRule } from '../preparation.js';
import { canPurchase,roleName,today } from '../constants.js';
import { taskFor,requireValue,positive,validDate,log } from '../command-helpers.js';
import { executionTargets } from '../execution.js';
export function saveInventoryCall(state,payload){
 const task=taskFor(state,payload.taskId);requireValue((canPurchase(state.context.role))&&task.receivedAt,'请先接收任务，并由采购人员登记。');requireValue(task.stage!=='completed','已完成任务不能重复调用。');
 const product=task.products.find(p=>p.id===payload.productId);requireValue(product,'产品明细已变化，请重新打开。');const source=executionTargets(state,task,product).find(t=>t.id===(payload.splitId||''));requireValue(source,'拆分产品已变化，请重新打开。');
 requireValue(preparationActionRule(product,source,'库存调用').canOpen,preparationActionRule(product,source,'库存调用').reason);
 const requested=Number(source.finished?.inventory?.requested||0),remaining=source.total-requested;
 requireValue(payload.expectedRequested===requested,'库存调用数量已变化，请重新核对。');requireValue(positive(payload.quantity)&&Number.isSafeInteger(Number(payload.quantity))&&Number(payload.quantity)<=remaining,'本次库存调用数量须为不超过剩余数量的正整数。','quantity');requireValue(validDate(payload.date),'请填写调用登记时间。','date');requireValue(payload.owner?.trim(),'请填写库存调用经办人。','owner');
 product.execution ||= {targets:executionTargets(state,task,product)};const target=product.execution.targets.find(t=>t.id===(payload.splitId||''));
 let detail=target.actions.find(a=>a.stepId==='purchase'&&a.action==='库存调用');if(!detail){detail={stepId:'purchase',action:'库存调用',actionRecords:[]};target.actions.push(detail);}
 const next=requested+Number(payload.quantity);Object.assign(detail,{inventoryCallQty:next,completedQty:next,totalQty:source.total,owner:payload.owner.trim(),orderDate:payload.date,note:payload.note||'',savedAt:new Date().toISOString(),done:Boolean(payload.done),requiredDate:payload.date,actualDate:payload.done?payload.date:'',quantityUnit:product.unit});requireValue(!payload.done||next>=source.total,'当前仍有数量未调用，不能判定库存调用完毕。','done');detail.actionRecords||=[];detail.actionRecords.push({quantity:Number(payload.quantity),completedQty:next,remainingQty:source.total-next,by:payload.owner.trim(),time:new Date().toISOString(),note:payload.note||''});target.finished.inventory={...target.finished.inventory,requested:next};
 const shortage=Math.max(0,source.total-next+Number(detail.warehouseRejectedQty||0));
 target.requiredActions=shortage?['库存调用',...['成品采购','零部件采购','车间生产'].filter(action=>preparationActionRule(product,target,action).available)]:['库存调用'];
 detail.files=payload.files||detail.files||[];
 log(task,state,`${product.name} 库存调用：本次 ${payload.quantity}${product.unit}，累计 ${next}${product.unit}，等待仓库接收。`,{nodeId:'purchase'});return {taskId:task.id};
}

export function remindInventoryWarehouse(state,payload){
 const {task,product,target}=writableTarget(state,payload);
 const detail=target.actions.find(a=>a.stepId==='purchase'&&a.action==='库存调用');requireValue(detail,'请先登记库存调用。');
 const record={time:new Date().toISOString(),by:roleName(state.context.role),status:'pending'};
 detail.warehouseReminders=[...(detail.warehouseReminders||[]),record];
 log(task,state,`${product.name} 库存调用已催仓库处理：请检验成品并办理合格入库、出库发货。`,{nodeId:'purchase',type:'warehouse-inventory-reminder'});return {taskId:task.id};
}
function writableTarget(state,payload){
 const task=taskFor(state,payload.taskId);requireValue((canPurchase(state.context.role))&&task.receivedAt,'请先接收任务，并由采购人员登记。');requireValue(task.stage!=='completed','已完成任务不能重复登记。');
 const product=task.products.find(p=>p.id===payload.productId);requireValue(product,'产品明细已变化，请重新打开。');
 product.execution||={targets:executionTargets(state,task,product)};
 const target=product.execution.targets.find(t=>t.id===(payload.splitId||''));requireValue(target,'拆分产品已变化，请重新打开。');return {task,product,target};
}
export function savePreparation(state,payload){
 const {task,product,target}=writableTarget(state,payload);
 requireValue(['成品采购','零部件采购','车间生产'].includes(payload.action),'请选择备料操作。');
 const rule=preparationActionRule(product,target,payload.action);requireValue(rule.canOpen,rule.reason);
 const handoff=inventoryHandoff(target,product);requireValue(!handoff.requested||handoff.shortage>0,'库存调用已覆盖产品需求，无需重复采购或生产。');
 requireValue(payload.owner?.trim(),'请填写经办人。','owner');
 const previous=target.actions.find(a=>a.stepId==='purchase'&&a.action===payload.action)||{};
 const completion=preparationCompletion(state,task,product,target,payload.action);
 if(payload.done&&!previous.done&&payload.action!=='车间生产')requireValue(completion.ready,'仍有物料未全部合格入库，不能确认采购完毕。','done');
 const detail={...previous,stepId:'purchase',action:payload.action,owner:payload.owner.trim(),note:payload.note||'',savedAt:new Date().toISOString(),files:payload.files||previous.files||[],done:Boolean(payload.done),arrivalDone:completion.arrived};
 if(payload.action==='成品采购'){
  const purchase=state.purchases.find(p=>p.taskId===task.id&&p.productId===product.id&&(p.splitId||'')===(target.id||'')&&p.code===target.code);
  if(purchase&&['pending','approved','ordered'].includes(purchase.status))requireValue(payload.itemName===purchase.name&&Number(payload.purchaseQty)===purchase.quantity&&payload.supplier===purchase.supplier&&moneyText(payload.unitPrice)===moneyText(purchase.price)&&payload.arrivalDate===purchase.due&&payload.quantityUnit===purchase.unit,'已提交合同的采购信息已锁定，不能在到货登记中修改。');
  requireValue(payload.itemName?.trim(),'请填写成品名称。','itemName');requireValue(positive(payload.purchaseQty),'请输入有效采购数量。','purchaseQty');requireValue(payload.supplier?.trim(),'请填写采购单位。','supplier');requireValue(moneyUnits(payload.unitPrice)>=0n&&String(payload.unitPrice).trim()!=='','请输入有效采购单价。','unitPrice');requireValue(validDate(payload.arrivalDate),'请填写要求到货时间。','arrivalDate');
  Object.assign(detail,{itemName:payload.itemName.trim(),purchaseQty:Number(payload.purchaseQty),totalQty:Number(payload.purchaseQty),quantityUnit:payload.quantityUnit||product.unit,supplier:payload.supplier.trim(),unitPrice:moneyText(payload.unitPrice),amount:multiplyMoney(payload.purchaseQty,payload.unitPrice),arrivalDate:payload.arrivalDate});
 }else{
  const original=preparationPartRows(state,task,product,target,payload.action);
  requireValue(Array.isArray(payload.parts)&&payload.parts.length,'当前产品没有可登记的BOM明细。');
  const parts=payload.parts.map(part=>{
   const source=original.find(p=>p.code===part.code);requireValue(source,'BOM物料已变化，请重新打开。');
   requireValue(Number.isSafeInteger(Number(part.reserveQty))&&Number(part.reserveQty)>=0,'备库数量须为非负整数。',`reserve:${part.code}`);
   if(source.locked){requireValue(Number(part.reserveQty)===source.reserveQty,'合同已提交或生产已开始，执行数量已锁定。',`reserve:${part.code}`);
    if(payload.action==='零部件采购')requireValue(part.supplier===source.supplier&&moneyText(part.unitPrice||'0')===moneyText(source.unitPrice||'0')&&part.arrivalDate===source.arrivalDate&&part.selected===source.selected,'已提交合同的采购信息已锁定，不能在到货登记中修改。');
   }
   const suggestedQty=Math.round((source.bomQty+Number(part.reserveQty))*1e4)/1e4,executionQty=source.locked?source.executionQty:suggestedQty;
   const next={...source,selected:part.selected!==false,quantityPlan:{bomQty:source.bomQty,reserveQty:Number(part.reserveQty),availableQty:source.availableQty,suggestedQty,executionQty,locked:source.locked,unit:source.unit},supplier:part.supplier||'',unitPrice:part.unitPrice===''?'':moneyText(part.unitPrice),arrivalDate:part.arrivalDate||'',stockCovered:!source.locked&&executionQty===0};
   if(payload.action==='零部件采购'){
    if(next.selected&&executionQty>0){requireValue(next.supplier.trim(),'请填写采购单位。',`supplier:${part.code}`);requireValue(next.unitPrice!==''&&moneyUnits(next.unitPrice)>=0n,'请填写有效采购单价。',`price:${part.code}`);requireValue(validDate(next.arrivalDate),'请填写要求到货时间。',`arrival:${part.code}`);}
    Object.assign(next,{purchaseQty:executionQty,quantityUnit:source.unit,amount:multiplyMoney(executionQty,next.unitPrice||'0')});
   }else Object.assign(next,{demandQty:executionQty,demandUnit:source.unit});
   return next;
  });
  detail[payload.action==='车间生产'?'selectedParts':'parts']=parts;detail.done=payload.action==='车间生产'?parts.filter(p=>p.selected!==false).length>0&&parts.filter(p=>p.selected!==false).every(p=>p.stockCovered||p.productionDone||p.handoffDone):Boolean(payload.done);
  for(const part of parts){const purchase=state.purchases.find(p=>p.id===part.purchaseId);if(purchase&&!part.locked&&purchase.quantity!==part.quantityPlan.executionQty){purchase.quantity=part.quantityPlan.executionQty;purchase.status='draft';purchase.history||=[];purchase.history.unshift({id:crypto.randomUUID(),time:new Date().toISOString(),by:roleName(state.context.role),action:'调整BOM及备库数量',note:'数量已变化，请重新生成合同。'});}}
 }
 if(!target.actions.includes(previous))target.actions.push(detail);else Object.assign(previous,detail);
 log(task,state,`${product.name} 保存${payload.action}执行登记。`,{nodeId:'purchase'});return {taskId:task.id};
}
