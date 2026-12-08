import { today } from './constants.js';
export const productDetailColumns = [['identity','产品信息',280],['brand','品牌属性',100],['standard','标准属性',100],['deliveryDate','交期信息',130],['delivery','交付说明',260],['remark','备注',220]].map(([key,label,width])=>({key,label,width}));
export const productFieldLabels={brand:'品牌属性',custom:'定制内容',due:'交期信息',delivery:'交付说明',remark:'备注'};
export const customFields=[['size','尺寸定制要求'],['color','颜色定制要求'],['function','功能定制要求'],['packaging','包装定制要求'],['logo','logo定制要求'],['other','其他定制要求']];
export function productReturnInfo(product) {
 const details=Array.isArray(product.stageActionDetails)?product.stageActionDetails:[],current=product.stepIndex||0;
 const returned=details.slice().reverse().find(detail=>(detail.returnedFrom||detail.returnReason||detail.reworkRecords?.length)&&!detail.reworkResolvedAt&&current<5);
 const records=returned?.reworkRecords||[],active=product.reworkActive&&current<5;
 const text=records.at(-1)?.text||returned?.returnReason||(active&&/退回|返工|退货/.test(product.logistics||'')?product.logistics:'')||(active?'返工产品，重新处理或重新送检中。':'');
 return text?{text,label:product.returnBadgeLabel||(/退货/.test(text)?'退货':'返工')}:null;
}
export function productDetailRow(product) {
 const details=product.customDetails||{},days=Math.round((Date.parse(product.due)-Date.parse(today()))/86400000);
 const urgent=product.urgentStatus||(days<=3&&Number(product.stepIndex||0)<6?'急':'不急');
 return {...product,returnInfo:productReturnInfo(product),identity:`${product.name} · ${product.quantity} ${product.unit}`,brand:product.ownProduct?'自有':'外购',standard:product.custom?'定制':'标准',deliveryDate:`${product.due?`${Number(product.due.slice(5,7))}月${Number(product.due.slice(8,10))}日`:'未设交期'}，${urgent}`,
  delivery:[product.requirement,details.packaging?`包装要求：${details.packaging}`:'',details.acceptance?`验收标准：${details.acceptance}`:''].filter(Boolean).join('；')||'暂无交付说明',remark:[product.remark,product.note].filter(Boolean).join('；')||'暂无备注'};
}
export const productFieldSignature=product=>JSON.stringify([product.ownProduct,product.category,product.custom,product.customDetails,product.due,product.urgentStatus,product.requirement,product.remark,product.note,product.deliveryRemark]);
export function productFieldDraft(task,product,field) {
 const details=structuredClone(product.customDetails||{});
 return {taskId:task.id,productId:product.id,field,expectedSignature:productFieldSignature(product),name:product.name,ownProduct:Boolean(product.ownProduct),mode:product.custom?'custom':'standard',due:product.due,urgentStatus:product.urgentStatus||(productDetailRow(product).deliveryDate.endsWith('，急')?'急':'不急'),custom:{...details,size:details.size||details.dimension||'',function:details.function||details.functional||details.feature||'',other:details.other||details.grade||details.acceptance||'',files:details.files||[],confirmFiles:details.confirmFiles||[]},remark:product.remark||product.note||'',deliveryRemark:product.deliveryRemark||'',requirement:product.requirement||''};
}
