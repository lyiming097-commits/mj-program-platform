import { taskFor,requireValue,log } from '../command-helpers.js';
import { technicalReadiness } from '../technical-readiness.js';
export function toggleTechnical(state,payload){
 requireValue(['admin','supervisor','purchaser'].includes(state.context.role),'当前角色不能更新技术准备状态。');
 requireValue(['drawing','bom'].includes(payload.kind),'请选择图纸或BOM状态。');
 const task=taskFor(state,payload.taskId),product=task.products.find(product=>product.id===payload.productId);
 requireValue(product,'产品已更新，请刷新后重试。');
 requireValue(!payload.splitId,'只能更新当前产品的技术状态。');
 const previous=technicalReadiness(task,product,null,payload.kind);
 product[payload.kind+'Status']=previous.next;
 log(task,state,`${product.name} ${previous.field}：${previous.label} → ${previous.next}。`,{nodeId:'purchase'});
 return {taskId:task.id};
}
