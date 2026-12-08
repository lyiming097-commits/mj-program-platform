import { inventoryRows } from './stock-selectors.js';
import { finishedCommercialDefaults } from './supplier-history.js';
import { preparationPartRows,preparationCompletion,inventoryHandoff } from './preparation.js';
import { executionTargets } from './execution.js';
import { BUYERS, ROLES, today, roleName } from "./constants.js";
import { contractDefaults, returnAvailable } from "./contracts.js";
import { outsourcingDefaults } from './outsourcing-contract.js';
import { nextOutsourcingNumber,completedOutsourcing } from './outsourcing.js';
import { workshopNodeState,workshopSteps,workshopNames } from './workshop-production.js';
import { productFieldDraft } from './product-details.js';
import { returnLogisticsDraft, returnMethod } from "./return-logistics.js";
import { resolveProductSeries } from "./product-series.js";
import { sourceSignature } from "./selectors.js";
import { businessSettings } from './business-settings.js';
import { serverFormDraft } from '../data/server/form-drafts.js';
const clone = value => JSON.parse(JSON.stringify(value));
export function formDraft(form,state){
 if(state.server){const real=serverFormDraft(form,state);if(real)return real;}
 const settings=businessSettings(state);
 const task=state.tasks.find(t=>t.id===form.taskId),purchase=state.purchases.find(p=>p.id===form.purchaseId);
 if(form.kind==='productField'){const product=task?.products.find(product=>product.id===form.productId);return product?productFieldDraft(task,product,form.field):{};}
 if(form.kind==='demand'){
  const stock=inventoryRows(state).find(i=>i.id===form.stockId);
  if(task)return {detailMode:'table',materialType:'零部件',template:'standard',...clone(task),...clone(task.source?.purchaseRequest||{}),products:task.products.map(p=>({...clone(p),stockCategory:p.stockCategory||'成品',supply:p.supply||'buy'})),kind:task.sourceType==='备库需求'?'stock':task.sourceType==='采购需求单'?'purchase':'internal',requester:task.requester||task.sales,correctionNote:'',duplicateConfirmed:false,expectedSignature:sourceSignature(task)};
  return {kind:form.demandKind||(stock?'stock':'internal'),name:stock?`${stock.name}备库需求`:'',requester:roleName(state.context.role),department:'采购部',customer:'',demandType:state.server?(settings.demandTypes[0]||''):form.demandKind==='purchase'?(settings.demandTypes.includes('研发采购')?'研发采购':settings.demandTypes[0]):'库存补充',materialType:settings.orderTypes.includes('零部件')?'零部件':settings.orderTypes[0],detailMode:settings.defaultDetailMode,detailRemark:'',template:settings.templates[0]?.id||'standard',requestedBuyer:'',intendedSupplier:'',due:today(),relatedOrderId:'',duplicateConfirmed:false,note:stock?`库存预警备库：可用 ${stock.stock[state.context.account]||0}${stock.unit}，安全库存 ${stock.safety}${stock.unit}，目标库存 ${stock.target}${stock.unit}。`:'',products:stock?[{id:`draft-${stock.id}`,code:stock.code,name:stock.name,model:stock.model,unit:stock.unit,quantity:Math.max(1,form.suggested||1),price:0,due:today(),custom:false,stockCategory:stock.category,supply:stock.supply||'buy'}]:[]};
 }
 if(['review','receive','requestSourceChange'].includes(form.kind))return {taskId:task?.id,note:'',decision:'approve',confirmedDate:task?.confirmedDate||task?.due||today(),expectedSignature:task?sourceSignature(task):'',assignments:task?.products.map(p=>({productId:p.id,purchaser:p.purchaser||resolveProductSeries(p).owner}))||[]};
 if(form.kind==='preparation'){
  const product=task?.products.find(p=>p.id===form.productId),target=product&&executionTargets(state,task,product).find(t=>t.id===(form.splitId||''));
  const action=form.action||'零部件采购',saved=target?.actions.find(a=>a.stepId==='purchase'&&a.action===action)||{};
  const commercial=finishedCommercialDefaults(target?.name||product?.name||'',saved,state.supplierHistory);
  const linked=state.purchases.find(p=>p.taskId===task?.id&&p.productId===product?.id&&(p.splitId||'')===(form.splitId||'')&&p.code===target?.code);
  const locked=Boolean(linked&&['pending','approved','ordered'].includes(linked.status));
  return {...clone(saved),focusPart:form.focusPart||'',own:target?.own,code:target?.code,locked,completion:target?preparationCompletion(state,task,product,target,action):{ready:false},supplierCandidates:commercial.candidates,suggestedSupplier:commercial.suggestedSupplier,taskId:task?.id,productId:product?.id,splitId:form.splitId||'',action,itemName:linked?.name||saved.itemName||target?.name||product?.name||'',purchaseQty:linked?.quantity||saved.purchaseQty||target?.total||0,quantityUnit:linked?.unit||saved.quantityUnit||product?.unit||'件',supplier:linked?.supplier??commercial.supplier,unitPrice:linked?.price??saved.unitPrice??commercial.price,arrivalDate:linked?.due||saved.arrivalDate||new Date(Date.parse(today())+7*86400000).toISOString().slice(0,10),completedQty:saved.completedQty||0,storedQty:target?.finished?.stored||0,owner:saved.owner||roleName(state.context.role),note:saved.note||'',files:saved.files||[],parts:target?preparationPartRows(state,task,product,target,action):[]};
 }
 if(form.kind==='inventoryCall'){const product=task?.products.find(p=>p.id===form.productId),target=product&&executionTargets(state,task,product).find(t=>t.id===(form.splitId||''));return {taskId:task?.id,productId:product?.id,splitId:form.splitId||'',productName:product?.name,code:target?.code,unit:product?.unit,total:target?.total||0,requested:target?.finished?.inventory?.requested||0,accepted:target?.finished?.inventory?.accepted||0,expectedRequested:target?.finished?.inventory?.requested||0,done:false,actionRecords:target?.actions.find(a=>a.action==='库存调用')?.actionRecords||[],handoff:target?inventoryHandoff(target,product):{},files:target?.actions.find(a=>a.action==='库存调用')?.files||[],quantity:'',owner:roleName(state.context.role),date:today(),note:''};}
 if(form.kind==='workshopNode'){
  const product=task?.products.find(p=>p.id===form.productId),target=product&&executionTargets(state,task,product).find(t=>t.id===(form.splitId||''));
  const part=target&&preparationPartRows(state,task,product,target,'车间生产').find(part=>part.code===form.code),flow=part?.workshopProgress?.[form.workshopId]||{};
  return {taskId:task?.id,productId:product?.id,splitId:form.splitId||'',code:part?.code,workshopId:form.workshopId,nodeIndex:form.nodeIndex,name:part?.name,unit:part?.unit,demand:part?.executionQty||0,nodeName:workshopSteps(form.workshopId)[form.nodeIndex],workshopName:workshopNames[form.workshopId],...workshopNodeState(flow,part?.executionQty||0,form.workshopId,form.nodeIndex),quantity:'',note:form.nodeIndex===workshopSteps(form.workshopId).length-1?flow.note||'':'',expectedFlow:JSON.stringify(flow),records:clone(flow.records||[])};
 }
 if(form.kind==='purchasePlan')return {purpose:'任务采购',category:'物料',catalog:'',name:'',code:'',model:'',unit:'件',quantity:'',price:'',supplier:'',due:today(),buyer:BUYERS.includes(roleName(state.context.role))?roleName(state.context.role):BUYERS[0],expectedDate:'',note:'',allocations:[]};
 if(form.kind==='purchase'){
  if(purchase)return clone(purchase);
  const doc=task?.documents.find(d=>d.id===form.documentId),line=form.material||doc?.lines.find(l=>l.id===form.documentLineId)||doc?.lines[0]||task?.products.find(p=>p.id===form.productId)||task?.products[0];
  const linked=doc&&state.purchases.find(p=>p.documentId===doc.id&&p.documentLineId===line?.id);
  if(linked)return clone(linked);
  const data=contractDefaults({sourceAction:form.sourceAction||'',number:`CG-${today().replaceAll('-','')}-${String(state.sequence).padStart(3,'0')}`,taskId:task?.id||'',productId:form.productId||line?.productId||line?.id||'',splitId:form.splitId||'',name:line?.name||'',code:line?.code||'',model:line?.model||'',unit:line?.unit||'件',quantity:line?.quantity||1,price:line?.price||0,supplier:line?.supplier||'',buyer:task?(task.review?.assignments?.find(a=>a.productId===(form.productId||line?.productId||line?.id))?.purchaser||task.products.find(p=>p.id===(form.productId||line?.productId||line?.id))?.purchaser||''):roleName(state.context.role),due:line?.arrivalDate||task?.due||today(),expectedDate:line?.arrivalDate||task?.due||today(),purpose:task?'任务采购':'独立采购',note:'',attachments:[],documentId:doc?.id||'',documentLineId:doc?line?.id||'':''});
  data.approver=roleName('admin');
  if(form.sourceAction){data.contact=line?.contact||roleName(state.context.role);if(!task)data.buyer=ROLES.filter(r=>['admin','supervisor','purchaser'].includes(r.value)).some(r=>r.name===data.contact)?data.contact:roleName('purchaser');}
  return form.contractKind==='outsourcing'?{...outsourcingDefaults(data),number:nextOutsourcingNumber(state)}:data;
 }
 if(form.kind==='quantityRevision')return {purchaseId:purchase?.id,quantity:form.quantity,expectedQuantity:purchase?.quantity,expectedVersion:purchase?.generated?.version};
 if(form.kind==='outsourcingStatus')return {purchaseId:purchase?.id,quantity:Math.max(0,Number(purchase?.quantity||0)-completedOutsourcing(purchase)),date:today(),note:'手动确认加工完成',expectedCompleted:completedOutsourcing(purchase),expectedVersion:purchase?.generated?.version};
 if(form.kind==='follow')return {purchaseId:purchase?.id,expectedDate:purchase?.expectedDate??purchase?.due,nextFollowDate:purchase?.nextFollowDate||'',delayReason:purchase?.delayReason||'',note:purchase?.note||'',nextAction:purchase?.nextAction||''};
 if(form.kind==='purchaseReview')return {purchaseId:purchase?.id,decision:'approve',note:''};
 if(form.kind==='return')return {purchaseId:purchase?.id,quantity:purchase?returnAvailable(purchase):0,note:''};
 if(form.kind==='returnUpdate'){
  const request=purchase?.returns.find(item=>item.id===form.returnId);
  return {purchaseId:purchase?.id,returnId:form.returnId,action:form.action||'cancel',note:form.action==='complete'?request?.resolution?.note||'':'',...returnLogisticsDraft(request),method:returnMethod(request?.resolution?.method)||'退货退款',close:Boolean(request?.resolution?.closedAt)};
 }
 if(form.kind==='linkPurchase')return {purchaseId:purchase?.id,purpose:purchase?.purpose,allocations:clone(purchase?.allocations?.length?purchase.allocations:purchase?.taskId?[{taskId:purchase.taskId,quantity:purchase.quantity}]:[])};
 if(form.kind==='warehouseDispatch')return {purchaseId:purchase?.id,purchaseIds:form.purchaseIds,note:''};
 if(['urge','myUrges'].includes(form.kind))return {taskId:task?.id,nodeId:form.nodeId||'purchase',to:'',content:'',dueDate:'',files:[]};
 if(form.kind==='completeUrge'){const ticket=task?.urges?.find(t=>t.id===form.ticketId);return {...clone(ticket||{}),taskId:task?.id,ticketId:form.ticketId,note:''};}
 if(form.kind==='stockSettings')return {supply:'buy',...inventoryRows(state).find(i=>i.id===form.stockId)};
 if(form.kind==='cancelStock')return {id:form.demandId,note:''};
 return {};
}
export const FORM_TITLES={purchaseOrder:'编辑采购单',productField:'产品字段',workshopNode:'生产节点登记',quantityRevision:'确认调整合同数量？',warehouseDispatch:'下推到仓库',urge:'催办',myUrges:'我的催办',completeUrge:'办结确认',preparation:'备料执行登记',inventoryCall:'库存调用登记',purchasePlan:'新增采购计划',requestSourceChange:'退回来源单申请修改',linkPurchase:'调整采购关联',demand:'新增需求',review:'接单审批',receive:'接收采购任务',purchase:'采购合同草稿',purchaseReview:'采购审批',follow:'到货跟进',return:'申请退货',returnUpdate:'退货进展',stockSettings:'库存参数',cancelStock:'撤销备库需求'};
export const FORM_COMMANDS={purchaseOrder:'savePurchaseOrder',productField:'saveProductField',workshopNode:'saveWorkshopNode',quantityRevision:'reviseContractQuantity',warehouseDispatch:'dispatchPurchases',urge:'saveUrge',completeUrge:'completeUrge',preparation:'savePreparation',inventoryCall:'saveInventoryCall',purchasePlan:'savePurchasePlan',requestSourceChange:'requestSourceChange',linkPurchase:'linkPurchase',demand:'saveDemand',review:'review',receive:'receive',purchase:'savePurchase',purchaseReview:'approvePurchase',follow:'followPurchase',return:'returnPurchase',returnUpdate:'updateReturn',stockSettings:'stockSettings',cancelStock:'cancelStock'};
