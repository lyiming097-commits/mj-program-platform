import { formatDecimal } from './stock-quantity.js';
/** Readonly quality, warehouse and shipment tables from the prototype's final visibility panel. */
import { executionTargets,productVisibility } from './execution.js';
const quantity=(value,unit='')=>`${formatDecimal(value, '0')} ${unit}`.trim();
const quality=value=>({pass:'合格',bad:'质量异常',damaged:'损坏'})[value]||'未回传';
export function taskObservations(state,task,productId){
 const products=task.products.filter(product=>!productId||product.id===productId);
 const summary=[],materials=[],inspections=[],inbound=[],shipments=[];
 for(const product of products){
  const targets=executionTargets(state,task,product),visibility=productVisibility(state,task,product);
  summary.push({id:product.id,name:product.name,...visibility});
  for(const target of targets){
   for(const [index,material]of target.materials.entries())materials.push({...material,id:`${product.id}|${target.id}|${index}`,product:product.name,purchaseOrderNumber:material.purchaseOrderNumber||'',arrival:`${quantity(material.arrived,material.unit)} / ${quantity(material.quantity,material.unit)}`,inspection:material.quality==='pass'?'检验合格':['bad','damaged'].includes(material.quality)?'检验异常':material.arrived?'已到待检':'待到货',qualityLabel:quality(material.quality)==='未回传'?'待检验':quality(material.quality),affectedText:quantity(material.affected,material.unit),storedText:quantity(material.stored,material.unit),warehouseNo:material.warehouseDoc?.feedback?.warehouseNo||'等待仓库回传',note:material.warehouseNote||material.warehouseDoc?.feedback?.note||''});
   for(const detail of target.actions.filter(detail=>detail.stepId==='quality'&&detail.action==='检验')){
    const latest=new Map();
    for(const [index,record]of (detail.actionRecords||[]).entries())if(!record.deliverySourceStepId||record.deliverySourceStepId==='assembly')latest.set(record.assemblyRecordIndex===undefined?`record:${index}`:`${record.deliverySourceKey||'assembly'}:${record.assemblyRecordIndex}`,record);
    for(const [key,record]of latest)inspections.push({...record,id:`${product.id}|${target.id}|${key}`,product:target.name||product.name,byTime:`${record.by||''} ${record.time||''}`.trim()});
   }
   for(const [index,detail]of target.actions.filter(detail=>detail.stepId==='warehouse'&&detail.action==='入库').entries())inbound.push({id:`action:${product.id}|${target.id}|${index}`,product:product.name,warehouse:detail.warehouse||'',quantityValue:detail.completedQty,quantity:quantity(detail.completedQty,detail.quantityUnit||product.unit),quality:detail.conclusion||'',date:detail.actualDate||detail.savedAt||''});
  }
  const original=product.execution?.visibility?.sources?.docs||[];
  const current=(task.warehouseLink?.documents||[]).filter(doc=>doc.productId===product.id&&['finished','production'].includes(doc.kind));
  const documents=new Map([...original,...current].map(doc=>[doc.id||doc.sourceKey||doc.number,doc]));
  for(const [key,doc]of documents)inbound.push({id:`doc:${key}`,product:product.name,warehouse:doc.feedback?.warehouseNo||'等待仓库回传',quantityValue:doc.feedback?.storedQty,quantity:quantity(doc.feedback?.storedQty,doc.unit),quality:quality(doc.feedback?.quality),date:doc.feedback?.actualArrival||doc.feedback?.reportedAt||''});
  for(const [index,record]of (product.execution?.shipments||product.shipments||product.shipmentRecords||[]).entries())shipments.push({id:record.id||`${product.id}|${index}`,product:product.name,quantityValue:record.quantity??record.amount,quantity:quantity(record.quantity??record.amount,record.quantityUnit||product.unit),tracking:`${record.carrier||''} ${record.trackingNo||''}`.trim(),date:record.shippedAt||'',status:record.status==='closed'?'客户已签收':'已发货 / 待签收'});
 }
 return {summary,materials,inspections,inbound,shipments};
}
