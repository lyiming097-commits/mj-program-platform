import { taskFor,requireValue,validDate,log } from '../command-helpers.js';
import { productFieldSignature,productFieldLabels,customFields } from '../product-details.js';

export function saveProductField(state,payload) {
 const task=taskFor(state,payload.taskId),product=task.products.find(product=>product.id===payload.productId);
 requireValue(product&&task.receivedAt,'产品明细不存在或任务尚未接收。');
 requireValue(productFieldSignature(product)===payload.expectedSignature,'产品信息已修改，请重新打开后核对。');
 requireValue(productFieldLabels[payload.field],'请选择产品字段。');
 if(payload.field==='brand'){
  product.ownProduct=Boolean(payload.ownProduct);product.source=product.ownProduct?'自有产品库':'外购供应商';product.category=product.ownProduct?'自制':'外购';
  const target=product.execution?.targets?.find(row=>!row.id);
  if(target){target.own=product.ownProduct;target.requiredActions=product.ownProduct?['零部件采购','车间生产']:['成品采购'];}
 }else if(payload.field==='due'){
  requireValue(validDate(payload.due),'请填写有效交期。','due');requireValue(['急','不急'].includes(payload.urgentStatus),'请选择急缓状态。','urgentStatus');
  product.due=payload.due;product.dueDate=payload.due;product.urgentStatus=payload.urgentStatus;
 }else if(payload.field==='custom'){
  requireValue(['standard','custom'].includes(payload.mode),'请选择标准属性。','mode');
  const details={...product.customDetails,...payload.custom};
  requireValue(payload.mode==='standard'||customFields.some(([key])=>String(details[key]||'').trim())||details.notes?.trim()||details.files?.length,'选择定制后，需要填写至少一项定制要求或上传附件。','custom');
  product.custom=payload.mode==='custom';product.type=product.custom?'custom':'standard';product.customDetails=structuredClone(details);
 }else if(payload.field==='delivery')product.deliveryRemark=String(payload.deliveryRemark||'').trim();
 else if(payload.field==='remark'){product.remark=String(payload.remark||'').trim();product.note='';}
 log(task,state,`修改${productFieldLabels[payload.field]}：${product.name}。`,{stepId:'pending',type:'operation'});
 return {taskId:task.id};
}
