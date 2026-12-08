import { actionLabels } from './inventory.js';
import {scaled,decimal} from './decimals.js';
import {warehouseScaled} from './warehouse-decimals.js';

export async function confirmBom(state,p,post){
 const task=state.tasks.find(t=>t.id===p.taskId);
 if(!task?.receivedAt)throw new Error('请先接收任务。');
 let completed=0;
 try{
  for(const product of task.products){
   const preview=state.server.previews[product.id];
   if(state.server.previewStates?.[product.id]!=='ready'||!preview)throw new Error('BOM 预览尚未加载完成，请重试读取后再确认。');
   if(preview.canConfirm!==true)throw new Error(preview.blockingIssues?.[0]?.message||'产品档案 BOM 存在阻断问题，无法确认拆料。');
   const run=(await post('bom-runs',{...(state.server.access?.features?.partsCalculationProjection ? {projection:'workbench'} : {}),taskProductId:product.id,expectedVersion:p.expectedVersion||task.server.version})).item;
   if(run.sourceSignature!==preview.sourceSignature)throw Object.assign(new Error('BOM 或库存已发生变化，请刷新预览后重新确认。'),{status:409});
   const budgets=new Map();
   const items=run.lines.filter(line=>!run.lines.some(child=>child.parentLineId===line.id)).flatMap(line=>{
    const label=p.actions[`${product.id}:${line.lineNo}`]||actionLabels[line.suggestedAction],chosenAction=Object.keys(actionLabels).find(k=>actionLabels[k]===label),action=chosenAction==='transfer'?'reserve':chosenAction;
    const stocks=line.stockSnapshot.filter(row=>row.scope==='all-companies'&&row.allocatable);
    for(const stock of stocks)if(!budgets.has(stock.id))budgets.set(stock.id,warehouseScaled(stock.freeQuantity));
    const demand=scaled(line.quantity),available=stocks.reduce((sum,stock)=>sum+budgets.get(stock.id),0n),own=available<demand?available:demand;
    const useOwn=['transfer','purchase','production','outsource'].includes(action)&&own>0n;
    function entry(operation,quantity){
     const input={runLineId:line.id,action:operation,quantity:decimal(quantity),extraStockQuantity:'0'};
     if(['reserve','transfer'].includes(operation)){
      input.action='reserve';input.stockAllocations=[];
      let remaining=quantity;
      for(const stock of line.stockSnapshot.filter(row=>row.scope==='all-companies'&&row.allocatable)){
       if(!budgets.has(stock.id))budgets.set(stock.id,warehouseScaled(stock.freeQuantity));
       const free=budgets.get(stock.id),take=free<remaining?free:remaining;
       if(take>0n){input.stockAllocations.push({snapshotId:stock.id,quantity:decimal(take)});budgets.set(stock.id,free-take);remaining-=take;}
      }
      if(remaining>0n)throw new Error(`${line.itemName} 的全公司可分配库存已不足，请刷新后核对。`);
     }
     return input;
    }
    return [...(useOwn?[entry('reserve',own)]:[]),...(!useOwn||demand>own?[entry(action,useOwn?demand-own:demand)]:[])];
   });
   const result=(await post(`bom-runs/${run.id}/confirm`,{expectedVersion:run.version,items,note:''})).item;
   if(result?.reservationStatus&&result.reservationStatus!=='confirmed')throw Object.assign(new Error(`仓储预留尚未确认，请核对原命令 ${result.reservationCommandId}；后台将恢复处理，不能重复生成。`),{code:'RESERVATION_PENDING',status:409});
   completed++;
  }
  return {taskId:task.id};
 }catch(error){
  if(completed)throw Object.assign(new Error(`已完成 ${completed} 个产品的分流，后续失败：${error.message}。已保存的结果保留，请刷新后核对。`),{integration:true,partial:true});
  throw error;
 }
}
