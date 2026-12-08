import { moneyUnits } from './money.js';
export const isDirectPurchase=task=>(task?.executionMode||task?.server?.executionMode)==='direct_purchase';

export const defaultLineMode=item=>item.kind==='material'?'direct_purchase':'product_flow';
export const executionModeLabel=mode=>({product_flow:'产品需求',direct_purchase:'辅料直接采购',mixed:'混合需求'})[mode]||'产品需求';
export const hasDirectPurchase=task=>['direct_purchase','mixed'].includes(task?.executionMode||task?.server?.executionMode);

export function validateDirectDemand(draft){
 if(!draft.unifiedLines&&draft.executionMode!=='direct_purchase'&&!(draft.products||[]).some(row=>row.executionMode==='direct_purchase'))return;
 const fields={};
 if(!draft.products.length)fields.products='至少填写一条辅料明细';
 draft.products.forEach((row,index)=>{
  if(row.entrySource==='manual'&&row.executionMode!=='direct_purchase')fields[`products.${index}.executionMode`]='手填辅料仅支持直接采购';
  for(const [key,label] of [['name','物料名称'],['unit','单位'],['due','期望到货日期']])if(!String(row[key]||'').trim())fields[`products.${index}.${key}`]=`请填写${label}`;
  if(!row.quantity||!Number.isFinite(Number(row.quantity))||Number(row.quantity)<=0)fields[`products.${index}.quantity`]='数量须大于零';
  if(row.price!==''&&row.price!=null){try{moneyUnits(row.price,{maxIntegerDigits:16});}catch(cause){fields[`products.${index}.price`]=cause.message;}}
 });
 if(Object.keys(fields).length)throw Object.assign(new Error('请补齐辅料采购明细'),{fields,integration:true});
}
