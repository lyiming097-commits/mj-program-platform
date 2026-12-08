import { itemFields,personName } from './common.js';
import { prototypePurchaseView } from './prototype-view.js';
import { contractSignature } from '../../domain/contracts.js';
import { contractLines, contractLineNote } from '../../domain/contract-document-lines.js';
import { projectReturn } from './warehouse-collaboration.js';
import { warehouseDifference,warehouseSum } from './warehouse-decimals.js';

export const headerMap={date:'signedDate',address:'deliveryAddress',contact:'buyerContact',quality:'qualityTerms',settlement:'settlementTerms',transport:'deliveryTerms',remark1:'priceTerms',remark2:'quantityTerms',remark3:'confidentialityTerms',buyerAgent:'buyerAgent',buyerApproval:'buyerApproval',supplierFax:'supplierFax',supplierPhone:'supplierPhone',supplierAgent:'supplierAgent'};
for(const key of ['packaging','acceptance','companyAddress','companyPhone','companyFax','companyEmail','buyerAddress','buyerBank','buyerAccount','buyerTax','supplierAddress','supplierBank','supplierAccount','supplierTax'])headerMap[key]=key;
export function projectPurchases(data){
 return data.purchases.filter(order=>order.status!=='merged').flatMap(order=>order.lines.map(line=>{
  const supplier=order.header.supplierSnapshot||data.suppliers.find(s=>s.id===data.profiles.find(p=>p.id===order.supplierProfileId)?.supplierId)||{};
  const allocation=order.allocations.find(a=>a.orderLineId===line.id),fact=line.warehouse,follow=order.followups.filter(f=>f.orderLineId===line.id).at(-1);
  const settlement=order.header.settlementSnapshot||{};
  const p={...itemFields(line),id:line.id,number:order.number,contractNumber:order.contractNumber??order.number,purchaseOrderNumber:order.purchaseOrderNumber||order.number,accountId:order.ledgerId,status:order.status,taskId:allocation?.taskId||'',productId:allocation?.taskProductId||'',documentId:order.id,documentLineId:line.id,
   contractKind:order.kind==='outsource'?'outsourcing':'purchase',buyerCompany:order.header.buyerSubject||'',supplier:supplier.name||'',buyerUserId:order.buyerUserId,buyer:personName(data,order.buyerUserId),approver:personName(data,order.approverUserId),due:line.requiredDate||(order.lines.length===1?order.requiredDate:'')||'',expectedDate:follow?.expectedArrivalDate||'',nextFollowDate:follow?.nextFollowupDate||'',delayReason:follow?.delayReason||'',note:order.note||'',itemRemark:contractLineNote(order,line),
   purpose:({task:'任务采购',stock:'滚动备库',independent:'独立采购'})[order.purpose],category:'物料',received:Number(fact?.receivedQuantity||0),stored:Number(fact?.qualifiedQuantity||0),abnormalQty:Number(fact?.abnormalQuantity||0),pendingInspection:order.kind==='outsource'?0:Math.max(0,Number(fact?.receivedQuantity||0)-Number(fact?.inspectedQuantity||0)),actualDate:(fact?.sourceSnapshot?.documents||[]).filter(d=>d.active!==false&&Number(d.receivedQuantity)>0).map(d=>d.documentDate).filter(Boolean).sort().at(-1)||'',warehouseAsOf:fact?.asOf||'',inspection:fact?.status||'',attachments:[],
   buyerBank:order.header.buyerBank||'',buyerAccount:order.header.buyerAccount||'',buyerTax:order.header.buyerTax||'',supplierBank:settlement.bankName||'',supplierAccount:settlement.bankAccount||'',supplierTax:supplier.taxNumber||'',
   returns:order.returns.filter(r=>r.orderLineId===line.id).map(projectReturn),allocations:order.allocations.filter(a=>a.orderLineId===line.id).map(a=>({...a,productId:a.taskProductId,quantity:a.quantity})),server:{...order,lineTimeliness:line.timeliness,lineId:line.id},
  };
  for(const [key,field] of Object.entries(headerMap))p[key]=order.header[field]||'';
  p.history=(order.reviews||[]).filter(review=>review.reviewedAt).map(review=>({
    id:review.id, action:review.status==='approved'?'采购审批通过':'采购审批退回',
    by:review.reviewedByUserId?personName(data,review.reviewedByUserId):'未记录实际审批人',
    note:review.reason, time:review.reviewedAt,
  }));
  const contract=order.contracts.find(c=>c.id===order.generatedContractId);
  if(contract)p.generated={id:contract.id,version:contract.versionNo,signature:contractSignature(p)};
  const publication=order.warehousePublication,released=publication?.lineIds?.includes(line.id);
  p.collaboration=publication?{...publication,released}:null;
  p.warehouseFacts=fact?.sourceSnapshot||null;
  if(fact)p.warehouseExact={received:fact.receivedQuantity,stored:fact.qualifiedQuantity,abnormalQty:fact.abnormalQuantity,pendingInspection:order.kind==='outsource'?'0.000000':warehouseDifference(fact.receivedQuantity,fact.inspectedQuantity),remaining:warehouseDifference(warehouseSum([line.quantity,fact.sourceSnapshot?.returnedPostedQuantity||0,fact.sourceSnapshot?.returnedUnpostedQuantity||0]),fact.receivedQuantity)};
  p.inspectionApplicable=order.kind!=='outsource';
  p.qualityAccepted=fact?.sourceSnapshot?.acceptedQuantity||'0.000000';
  p.actualPosted=fact?.sourceSnapshot?.postedQuantity||fact?.qualifiedQuantity||'0.000000';
  if(released)p.warehouseDocument={number:order.number,dispatchVersion:publication.publicationVersion};
  return prototypePurchaseView(p,order);
 }));
}

function purchaseLine(p,original){
 return { ...(original?{id:original.id}:{}),itemId:p.itemId||original?.itemId||null,itemCode:p.code||'',itemName:p.name,model:p.model||'',brand:p.brand||'',unit:p.unit,quantity:String(p.quantity),unitPrice:String(p.price??0),requestedDueDate:p.due||null,note:p.itemRemark||'',dispositionId:original?.dispositionId||null,extraStockQuantity:String(original?.extraStockQuantity||'0')};
}
export function purchaseInput(draft,state){
 const order=draft.server,header={};
 // Only user-editable fields go back; company and supplier snapshots remain authoritative.
 for(const field of ['buyerAddress','supplierContact','supplierAddress','otherTerms','templateKey'])if(order?.header[field]!==undefined)header[field]=order.header[field];
 for(const [key,field] of Object.entries(headerMap))header[field]=draft[key]||'';
 const lines=order?order.lines.map(line=>line.id===order.lineId?purchaseLine(draft,line):purchaseLine(draft.contractLines?.find(row=>row.id===line.id)||{...itemFields(line),due:line.requiredDate||'',itemRemark:line.note},line)):[purchaseLine(draft)];
 return {ledgerId:state.context.account,kind:draft.contractKind==='outsourcing'?'outsource':'purchase',purpose:({'任务采购':'task','滚动备库':'stock','独立采购':'independent'})[draft.purpose],supplierProfileId:draft.supplier||null,buyerUserId:draft.buyer||'',approverUserId:draft.approver||'',requiredDate:order?.lines.length>1?(lines.map(line=>line.requestedDueDate).filter(Boolean).sort()[0]||null):(draft.due||null),note:draft.note||'',header,lines,...(order?{expectedVersion:draft.expectedVersion}: {})};
}

export function contractDraftInput(draft,state){
 const {header}=purchaseInput(draft,state);
 const notes=state.server?.access?.features?.contractLineRemarksEditing===true
  ? {lineNotes:contractLines(draft).map(row=>({id:row.id,note:row.itemRemark||''}))} : {};
 return {expectedVersion:draft.expectedVersion,approverUserId:draft.approver||'',header,...notes};
}

export function purchaseDocumentInput(draft){
 return {expectedVersion:draft.expectedVersion,supplierProfileId:draft.supplier,buyerUserId:draft.buyer,
  note:draft.note||'',lines:draft.orderLines.map(row=>({id:row.id,unitPrice:String(row.price),requestedDueDate:row.due,note:row.note||''}))};
}
