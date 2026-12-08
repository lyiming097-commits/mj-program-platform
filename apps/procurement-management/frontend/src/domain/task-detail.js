import { executionNodes, productVisibility, executionTargets } from './execution.js';
export function taskNodeDetails(state,task,id,productId){
 const products=task.products.filter(p=>!productId||p.id===productId).map(product=>{
  const node=executionNodes(state,task,product).find(n=>n.id===id),visibility=productVisibility(state,task,product);
  return {id:product.id,name:product.name,code:product.code,quantityValue:product.quantity,quantity:`${product.quantity} ${product.unit}`,percent:node?.percent||0,status:node?.status||'待回传',date:node?.date||'',...visibility};
 });
 const materials=task.products.filter(p=>!productId||p.id===productId).flatMap(product=>executionTargets(state,task,product).flatMap(target=>target.materials.map((material,index)=>({...material,id:`${product.id}:${target.id}:${index}`,product:product.name,arrival:`${material.arrived||0} / ${material.quantity} ${material.unit}`,inspection:material.issue?'检验异常':material.quality==='pass'?'检验合格':material.arrived?'已到待检':'待到货',warehouseNo:material.warehouseDoc?.feedback?.warehouseNo||'等待仓库回传'}))));
 const records=task.products.filter(p=>!productId||p.id===productId).flatMap(product=>executionTargets(state,task,product).flatMap(target=>target.actions.filter(d=>d.stepId===id).flatMap(detail=>(detail.actionRecords?.length?detail.actionRecords:[detail]).map((r,index)=>({...r,id:`${product.id}:${target.id}:${detail.action}:${index}`,product:product.name,action:detail.action,quantity:r.quantity??r.completedQty??'',time:r.time||r.savedAt||'',by:r.by||r.owner||'',status:r.conclusion||(r.done?'已完成':'已登记')})))));
 return {products,materials,records};
}
