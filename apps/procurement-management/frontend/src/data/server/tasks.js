import { validateDirectDemand } from '../../domain/direct-purchase.js';
import { reviewHistory } from '../../domain/intake.js';
import { itemFields,personName } from './common.js';
import { prototypeTaskView } from './prototype-view.js';

export function projectTasks(data){
 return data.tasks.map(raw=>{
  const source=data.demands.find(d=>d.id===raw.sources[0]?.id)||raw.sources[0]||{};
  const review=raw.reviews.at(-1);
  const task={id:raw.id,executionMode:raw.executionMode||'product_flow',number:raw.number,accountId:raw.ledgerId,name:raw.title,customer:source.customerName||'',
   sourceType:({sales:'销售任务单',internal:'内部需求单',stock:'备库需求',purchase:'采购需求单'})[source.kind]||'内部需求单',
   source:{recognition:source.sourceSnapshot?.recognition,supplements:source.sourceSnapshot?.supplements||[],evidenceLines:source.sourceSnapshot?.lines||[],id:source.id,type:source.kind,number:source.number||raw.number,title:source.title,date:source.documentDate,customer:source.customerName||'',contract:source.contractNumber,project:source.projectName,packaging:source.packagingMethod,orderType:source.orderType,warranty:source.warrantyPeriod,sales:personName(data,source.salesUserId),maker:source.requesterName||personName(data,source.requesterUserId),attachments:source.attachments||[],lines:source.lines||[],note:source.note,purchaseRequest:{materialType:source.materialType,intendedSupplier:source.intendedSupplier,requestedBuyer:personName(data,source.requestedBuyerUserId),detailMode:source.detailMode,detailRemark:source.detailRemark,template:source.detailTemplateKey,templateSnapshot:source.detailTemplateSnapshot}},
   requester:source.requesterName||personName(data,source.requesterUserId),department:source.departmentName||'',demandType:source.demandType||'',note:source.note||raw.note||'',due:raw.requiredDeliveryDate||source.requestedDueDate||'',sales:personName(data,source.salesUserId),date:source.documentDate||raw.createdAt?.slice(0,10),
   products:raw.products.map(p=>{const line=source.lines?.find(row=>row.lineNo===p.lineNo)||{};return {...itemFields(p),executionMode:p.executionMode||line.executionMode||raw.executionMode||'product_flow',entrySource:line.entrySource||'catalog',code:line.itemCode||p.itemCode,name:line.itemName||p.itemName,model:line.model||p.model,unit:line.unit||p.unit,brand:line.brand||p.brand,quantity:line.quantity||p.quantity,due:line.requestedDueDate||p.requiredDate,category:line.materialAttribute||itemFields(p).category,price:line.unitPrice??'',salesType:line.salesType||'',shippingMethod:line.shippingMethod||'',labelContent:line.labelContent||'',customizationContent:line.customizationContent||'',requirement:line.customizationContent||line.note||p.note||'',custom:line.salesType?line.salesType.includes('定制'):!!p.isCustom,purchaserUserId:raw.assignments.find(a=>a.taskProductId===p.id)?.purchaserUserId||'',purchaser:personName(data,raw.assignments.find(a=>a.taskProductId===p.id)?.purchaserUserId),productSeries:data.series.find(s=>s.id===p.seriesId)?.name||'',serverSeries:{series:data.series.find(s=>s.id===p.seriesId)?.name||'未分配系列',seriesId:p.seriesId||'',owner:personName(data,raw.intakeSeries?.find(s=>s.seriesId===p.seriesId)?.defaultPurchaserUserId),source:'server'},bom:[]};}),
   receivedAt:raw.receivedAt,receivedBy:personName(data,raw.receivedByUserId),receiveNote:raw.receivedNote||'',confirmedDate:raw.confirmedDeliveryDate||'',stage:raw.status==='completed'?'completed':raw.receivedAt?'purchase':'review',cancelled:raw.status==='cancelled',documents:[],activity:[],splitActions:{},
   review:{status:review?.status||'pending',signature:review?.sourceSignature||'',note:review?.reason||'',by:personName(data,review?.reviewerUserId),at:review?.reviewedAt,assignments:raw.assignments.map(a=>({productId:a.taskProductId,purchaser:personName(data,a.purchaserUserId)}))},
   reviewHistory:reviewHistory(raw,data.people.employees),sourceChanges:raw.sourceChanges,server:{...raw,demand:source},
  };
  return prototypeTaskView(task,raw);
 });
}

export function demandInput(draft,state){
 validateDirectDemand(draft);
 const products=draft.kind==='purchase'&&draft.detailMode==='remark'?[]:draft.products;
 return {
  ...(!draft.unifiedLines&&!products.some(p=>p.executionMode)?{executionMode:draft.executionMode||'product_flow'}:{}),...(!draft.id&&draft.submissionId?{submissionId:draft.submissionId}:{}),ledgerId:state.context.account,kind:draft.kind,title:draft.name,
  requesterUserId:draft.requester,handlerUserId:draft.handlerUserId||'',
  departmentId:draft.department||'',requestedDueDate:draft.due,demandType:draft.demandType||'',
  ...(draft.materialType?{materialType:draft.materialType}:{}),
  intendedSupplier:draft.intendedSupplier||'',requestedBuyerUserId:draft.requestedBuyer||'',
  detailMode:draft.kind==='purchase'?draft.detailMode:'table',detailTemplateKey:draft.template||'standard',
  detailRemark:draft.detailRemark||'',customerName:draft.customer||'',note:draft.note||'',
  correctionNote:draft.correctionNote||'',duplicateStockConfirmed:!!draft.duplicateConfirmed,
  relatedTaskId:draft.relatedOrderId||null,
  lines:products.map(p=>({
   // Older sources can retain product-flow text lines without a catalog ID.
   // A read-model default must not opt those lines into new catalog validation.
   ...((draft.unifiedLines||p.executionMode)&&!(draft.id&&!p.itemId&&p.executionMode==='product_flow')
    ?{executionMode:p.executionMode||draft.executionMode||'product_flow',entrySource:p.entrySource||'catalog'}:{}),
   itemId:p.itemId||null,itemCode:p.code||'',itemName:p.name,model:p.model||'',brand:p.brand||'',unit:p.unit,
   quantity:String(p.quantity),unitPrice:p.price===''?null:String(p.price??0),requestedDueDate:p.due||draft.due,
   preferredSupplierId:p.preferredSupplierId||null,supply:p.supply||'buy',
   itemCategory:({'成品':'finished','半成品':'semi_finished','物料':'material'})[p.stockCategory]||'material',
   note:p.requirement||'',isCustom:!!p.custom,
   customRequirements:{...p.customRequirements,...(p.supplierContact!==undefined?{supplierContact:p.supplierContact}:{})},
  })),
 };
}
