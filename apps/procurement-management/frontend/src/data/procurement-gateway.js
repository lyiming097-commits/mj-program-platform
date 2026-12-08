import { commandLedger, operationState } from '../domain/operation-ledger.js';
import { taskResponsibilityReason, receiptOwnProductsReason, receiptPurchaserReason } from '../domain/task-responsibility.js';
import { canApprove } from '../domain/access.js';
import { lazyResources } from './server/lazy-resources.js';
import { productReceived, receiptSelection } from '../domain/intake.js';
import { API,integrationError,unsupported } from './server/common.js';
import { demandInput } from './server/tasks.js';
import { purchaseInput, contractDraftInput, purchaseDocumentInput } from './server/purchases.js';
import { confirmBom } from './server/bom-commands.js';
import { dispatchWarehouse,updateWarehouseReturn } from './server/warehouse-collaboration.js';
import { synchronizeWarehouse } from './server/warehouse-sync.js';
import { createRemindersGateway } from './reminders-gateway.js';
import { loadPreparationRefresh, loadPreparationPurchase } from './server/preparation-refresh.js';
import { loadCommandRefresh, loadTaskRefresh } from './server/command-refresh.js';
import { enabledLedgers, validLedgerScope } from '../domain/ledger-context.js';
import { prePurchaseRegistrationReason } from '../domain/prepurchase.js';
import { purchaseApprovalInbox } from './purchase-approval-inbox.js';
import { moneyUnits, unitsText } from '../domain/money.js';

function legacyFlowMoney(state, input) {
 if (state.server.access?.features?.taskFlowMoneyPrecision6 === true) return input;
 const normalize = (row, field) => {
  if (row[field] == null) return row;
  let units;
  try { units = moneyUnits(row[field]); } catch { return row; }
  if (units % 100n !== 0n) {
   throw Object.assign(new Error('五至六位小数金额需要配套更新后端，已保留填写内容。'), {
    status: 409, code: 'TASK_FLOW_MONEY_PRECISION_BACKEND_REQUIRED',
   });
  }
  return /\.\d{5,}$/.test(String(row[field]).trim()) ? { ...row, [field]: unitsText(units).slice(0, -2) } : row;
 };
 let result = normalize(normalize(input, 'unitPrice'), 'unitCost');
 if (Array.isArray(result.items)) result = { ...result, items: result.items.map(row => normalize(row, 'unitPrice')) };
 return result;
}

const operationId = () => crypto.randomUUID();
const commandBody = (body = {}, expectedVersion) => ({
  ...body,
  operationId: body.operationId || operationId(),
  ...(expectedVersion == null ? {} : { expectedVersion: Number(expectedVersion) }),
});
const versionBody = (body = {}, expectedVersion) => ({
  ...body,
  ...(expectedVersion == null ? {} : { expectedVersion: Number(expectedVersion) }),
});

// URLSearchParams produces an ASCII request target. Budget the encoded request
// line below Gunicorn's 4094-byte limit, reserving space for later page numbers.
function* warehouseSummaryBatches(ids) {
 const params = batch => ({itemIds:batch.join(','),page:1,pageSize:100});
 const fits = batch => `GET ${API}/inventory/warehouse-summary?${new URLSearchParams({...params(batch),page:Number.MAX_SAFE_INTEGER})} HTTP/1.1`.length <= 3500;
 let batch=[];
 for(const id of ids){
  if(!fits([...batch,id])){
   if(batch.length)yield params(batch);
   batch=[];
   if(!fits([id]))throw new Error('库存物料查询参数过长，请核对物料标识。');
  }
  batch.push(id);
 }
 if(batch.length)yield params(batch);
}

/** Real API boundary. Injectable transport is used by integration tests only. */
export function createProcurementGateway(api){
 const reminders=createRemindersGateway(api);
 const get=(path,params,requestOptions)=>api.get(`${API}/${path}`,params,requestOptions);
 const post=(path,body,requestOptions)=>api.post(`${API}/${path}`,body,requestOptions);
 const put=(path,body)=>api.put(`${API}/${path}`,body);
 async function list(path,params={}){
  const read=async page=>{
   const result=await get(path,{...params,page,pageSize:100});
   if(!Array.isArray(result.items))throw new Error(`接口 ${path} 返回格式不正确`);
   return result;
  };
  const first=await read(1),totalPages=Number(first.totalPages||1),pages=[first.items];
  let nextPage=2;
  const worker=async()=>{
   while(nextPage<=totalPages){
    const page=nextPage++;
    pages[page-1]=(await read(page)).items;
   }
  };
  await Promise.all(Array.from({length:Math.min(4,Math.max(0,totalPages-1))},worker));
  return pages.flat();
 }
 const scoped=lazyResources(get,list);
 async function bootstrap(){
  let data;
  try{data=await get('bootstrap');}
  catch(error){if(error.status===404)throw Object.assign(new Error('采购启动接口尚未更新，请完成后端更新后重试。'),{status:404});throw error;}
  if(!data.session||!data.access||!Array.isArray(data.ledgers)||!Array.isArray(data.preferences))throw new Error('采购启动接口尚未更新，请完成后端更新后重试。');
  return data;
 }
 async function load(seed){
  const data=seed||await bootstrap(),{access,ledgers,preferences}=data;
  if(!access.roles?.length)throw Object.assign(new Error('尚未分配采购业务岗位，请由应用管理员在权限设置中配置。'),{status:403});
  return {access,ledgers:enabledLedgers(ledgers),preferences,people:{employees:[],departments:[]},
   series:[],items:[],suppliers:[],profiles:[],demands:[],tasks:[],purchases:[],policies:[],production:[],warehouseSync:[],snapshots:[],
   previews:{},previewStates:{},previewErrors:{},warehouseSummary:[],warehouseCompanies:[],warehouseSummaryAsOf:'',warehouseSummaryError:''};
 }
 async function searchItems(params={}){
  return get('catalogs/items',{enabled:true,page:1,pageSize:20,...params});
 }
 async function exportWorkbench(params){
  if(!api.raw)throw new Error('导出接口未配置。');
  const response=await api.raw(`${API}/workbench/export`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(params)});
  return response.blob();
 }
 async function loadFull(){
  try{
   const access=await get('access/me');
   if(!access.roles?.length)throw Object.assign(new Error('尚未分配采购业务岗位，请由应用管理员在权限设置中配置。'),{integration:true,status:403});
   const resources={ledgers:'catalogs/ledgers',series:'catalogs/series',items:'catalogs/items',suppliers:'catalogs/suppliers',profiles:'catalogs/supplier-profiles',demands:'demands',tasks:'tasks',purchases:'purchases',policies:'inventory/policies',production:'production-tasks',preferences:'workbench/preferences',warehouseSync:'warehouse-sync'};
   const canReadInventory=access.roles.some(role=>['admin','supervisor','purchaser'].includes(role));
   const warehouse=async()=>{
    if(!canReadInventory)return {warehouseSummary:[],warehouseCompanies:[],warehouseSummaryAsOf:'',warehouseSummaryError:''};
    try{const result=await get('inventory/warehouse-companies');if(!Array.isArray(result.companies))throw new Error('仓储汇总响应无效');return {warehouseSummary:[],warehouseSummaryComplete:false,warehouseCompanies:result.companies||[],warehouseSummaryAsOf:result.asOf,warehouseSummaryError:''};}
    catch(error){return {warehouseSummary:[],warehouseCompanies:[],warehouseSummaryAsOf:'',warehouseSummaryError:error.message||'全公司仓储库存读取失败，请刷新后重试。'};}
   };
   const [entries,stock,people,runs]=await Promise.all([
    Promise.all(Object.entries(resources).map(async([key,path])=>[key,!canReadInventory&&key==='policies'?[]:await list(path)])),
    warehouse(),get('access/people'),list('bom-runs',{projection:'workbench'}),
   ]);
   const data={...Object.fromEntries(entries),snapshots:[],...stock,access,people,previews:{},previewStates:{},previewErrors:{},previewWarnings:[]};
   // Loading existing runs is read-only. Authorized POST previews may synchronize material master data.
   for(const run of runs.sort((a,b)=>a.runNo-b.runNo))data.previews[run.taskProductId]=run;
   data.ledgers=enabledLedgers(data.ledgers);data.items=data.items.filter(i=>i.enabled);
   if(canReadInventory){
    const ids=[...new Set(Object.values(data.previews).flatMap(run=>run.lines.map(line=>line.itemId)).filter(Boolean))];
    for(const params of warehouseSummaryBatches(ids)){
     const first=await get('inventory/warehouse-summary',params);data.warehouseSummary.push(...first.items);
     for(let page=2;page<=first.totalPages;page++)data.warehouseSummary.push(...(await get('inventory/warehouse-summary',{...params,page})).items);
    }
   }
   return data;
  }catch(error){throw integrationError(error);}
 }
 async function loadBomPreviews(state,taskId){
  const task=state.tasks.find(row=>row.id===taskId);
  const result={taskId,previews:{},states:{},errors:{}};
  if(!task||task.executionMode==='direct_purchase'||task.server?.executionMode==='direct_purchase')return result;
  const products=(task.products||[]).filter(product=>product.executionMode!=='direct_purchase');
  if(!task.receivedAt){
   products.forEach(product=>{result.states[product.id]='blocked';});
   return result;
  }
  const access=state.server?.access||{};
  const roles=state.context?.roles||access.roles||[];
  if(!roles.some(role=>['admin','supervisor','purchaser'].includes(role))){
   products.forEach(product=>{result.states[product.id]='denied';});
   return result;
  }
  const pending=products.slice();
  const worker=async()=>{while(pending.length){
   const product=pending.shift();
   if(!productReceived(task,product)){result.states[product.id]='blocked';continue;}
   try{
    const response=await post('bom-runs/preview',{taskProductId:product.id,expectedVersion:task.server?.version??task.version});
    if(!response?.item||response.item.taskId!==task.id||typeof response.item.sourceSignature!=='string'||typeof response.item.canConfirm!=='boolean'||!response.item.source||!Array.isArray(response.item.lines))throw new Error('BOM 预览接口返回格式不正确');
    result.previews[product.id]=response.item;
    result.states[product.id]='ready';
   }catch(error){
    result.states[product.id]='error';
    result.errors[product.id]=error.message||'BOM 预览加载失败';
   }
  }};
  await Promise.all(Array.from({length:Math.min(4,pending.length)},worker));
  result.itemsChanged=Object.values(result.previews).some(preview=>preview.materialSync?.status==='ready');
  return result;
 }
 async function command(state,kind,p={}){
  if((['review','approvePurchase','reviewInvoice'].includes(kind)||kind==='transitionPaymentRequest'&&['accept','return'].includes(p.action))&&!canApprove(state))throw Object.assign(new Error('需要应用管理员或采购主管审批权限'),{status:403});
  if(['review','receive','saveDirectPurchase','savePreparation','splitBom'].includes(kind)&&taskResponsibilityReason(state))throw Object.assign(new Error(taskResponsibilityReason(state)),{status:409,code:'TASK_RESPONSIBILITY_BACKEND_REQUIRED'});
  if(kind==='savePreparation'&&['parts','零部件采购'].includes(p.action)&&p.prePurchase&&prePurchaseRegistrationReason(state))throw Object.assign(new Error(prePurchaseRegistrationReason(state)),{status:409,code:'PRE_PURCHASE_BACKEND_REQUIRED'});
  if(kind==='receive'&&receiptOwnProductsReason(state))throw Object.assign(new Error(receiptOwnProductsReason(state)),{status:409,code:'RECEIPT_OWN_PRODUCTS_BACKEND_REQUIRED'});
   if(p.taskId&&!state.tasks.some(row=>row.id===p.taskId)){
     const task=(await get(`tasks/${p.taskId}`)).item;
     state={...state,tasks:[...state.tasks,{id:task.id,accountId:task.ledgerId,server:task}]};
    }
    const source=p.requestId?`settlement/requests/${p.requestId}`:p.invoiceId?`settlement/invoices/${p.invoiceId}`:p.expenseId?`settlement/expenses/${p.expenseId}`:'';
    const record=source?(await get(source)).item:null;
    if(record&&p.ledgerId&&p.ledgerId!==record.ledgerId)throw new Error('不能修改已有单据的公司账套。');
    state=operationState(state,commandLedger(state,kind,record?{...p,ledgerId:record.ledgerId}:p));
  try{
   let result;
   if(kind==='saveAssemblyCompletionInbound'){
    const {taskId,...input}=p;
    return (await post(`tasks/${taskId}/flow/assembly-completion-inbound`,commandBody(legacyFlowMoney(state,input),input.expectedVersion))).item;
   }
   if(kind==='updatePreparation'){
    // ledgerId selects the desktop operation context; the task owns its ledger.
    // It is not a writable field in the historical registration command.
    const {taskId,ledgerId,...input}=p;
    return (await post(`tasks/${taskId}/flow/preparation-update`,commandBody(input,input.expectedVersion))).item;
   }
   if(kind==='saveFlowExpense'){
    const {taskId,...input}=p;
    return (await post(`tasks/${taskId}/flow/expense`,commandBody(input,input.expectedVersion))).item;
   }
   if(['toggleTechnical','savePreparation','saveInventoryCall','saveFinishedInbound','confirmExpenseRegistration','reopenExpenseRegistration','confirmNoExternalPurchase'].includes(kind)){
    const taskId=p.taskId;
    const action=({toggleTechnical:'technical',savePreparation:'preparation',saveInventoryCall:'preparation',saveFinishedInbound:'finished-inbound',confirmExpenseRegistration:'expense-confirmation',reopenExpenseRegistration:'expense-confirmation',confirmNoExternalPurchase:'no-external-purchase'})[kind];
    const payload=kind==='toggleTechnical'
      ? {productId:p.productId,splitKey:p.splitKey||'',field:p.field,value:Boolean(p.value)}
      : ['savePreparation','saveInventoryCall','saveFinishedInbound'].includes(kind) ? {productId:p.productId,splitKey:p.splitId||p.splitKey||'',action:['saveInventoryCall','saveFinishedInbound'].includes(kind)?'stock':({库存调用:'stock',成品采购:'finished',零部件采购:'parts',车间生产:'production'})[p.action]||p.action,quantity:String(p.quantity||p.purchaseQty||1),reserveQuantity:String(p.reserveQuantity||0),registeredDate:p.date||p.registeredDate||new Date().toISOString().slice(0,10),handlerUserId:p.handlerUserId||p.ownerUserId||p.owner||state.context.userId,supplierProfileId:p.supplierProfileId||state.server.profiles.find(profile=>state.server.suppliers.find(supplier=>supplier.id===profile.supplierId)?.name===p.supplier)?.id||null,unitPrice:String(p.unitPrice||0),requiredDate:p.arrivalDate||p.requiredDate||null,note:p.note||'',runId:p.runId||null,runVersion:p.runVersion?Number(p.runVersion):null,items:p.items||[],purchaseOrderMode:p.purchaseOrderMode||'separate'}
      : {confirmed:kind==='confirmNoExternalPurchase'?Boolean(p.confirmed):kind==='confirmExpenseRegistration'};
    if(kind==='savePreparation'&&payload.action==='production'){
      payload.preOutsource=Boolean(p.preOutsource);
      if(payload.preOutsource&&payload.items.every(row=>row.action==='outsource'))for(const key of ['registeredDate','handlerUserId','note'])delete payload[key];
    }
    if(kind==='savePreparation'&&payload.action==='parts'){
      payload.prePurchase=Boolean(p.prePurchase);
      if(payload.prePurchase)for(const key of ['registeredDate','handlerUserId','note'])delete payload[key];
    }
    if(['savePreparation','saveInventoryCall'].includes(kind)&&(p.completed!=null||p.done!=null))payload.completed=Boolean(p.completed??p.done);
    if(['savePreparation','saveInventoryCall'].includes(kind)) {
      payload.inventorySignature=p.inventorySignature||'';
      payload.warehouseIds=p.warehouseIds||[];
    }
    if(kind==='saveFinishedInbound') {
      payload.warehouseId=p.warehouseId;
      payload.unitCost=p.unitCost;
      payload.zeroCostConfirmed=Boolean(p.zeroCostConfirmed);
    }
    const body = kind==='savePreparation'||kind==='saveFinishedInbound' ? legacyFlowMoney(state,payload) : payload;
    return (await post(`tasks/${taskId}/flow/${action}`,commandBody({...body,...(p.operationId?{operationId:p.operationId}:{})},p.expectedVersion||state.tasks.find(row=>row.id===taskId)?.server?.version))).item;
   }
   if(kind==='saveUrge'||kind==='completeUrge'){
    const reminder=await (kind==='saveUrge'?reminders.create(p,state.context.account):reminders.complete(p,state.context.account));
    return {reminderId:reminder.id};
   }
   if(kind==='saveDirectPurchase'){
    const {taskId,...input}=p;
    return (await post(`tasks/${taskId}/flow/direct-purchase`,commandBody(legacyFlowMoney(state,input),input.expectedVersion))).item;
   }
   if(kind==='saveDemand'){
    const task=state.tasks.find(t=>t.id===p.id),doc=task?.server.demand;
    if(task&&!doc?.id)throw new Error('此来源单不能在采购系统内修改。');
    result=(await (doc?put(`demands/${doc.id}`,{...demandInput(p,state),expectedVersion:p.expectedVersion}):post('demands',demandInput(p,state)))).item;
    return {taskId:result.taskIds[0],taskIds:result.taskIds,demandId:result.id};
   }
   if(['review','receive','requestSourceChange'].includes(kind)){
    const operation=({review:'review',receive:'receive',requestSourceChange:'source-change'})[kind],base={expectedVersion:p.expectedVersion,sourceSignature:p.expectedSignature,operationId:p.operationId || operationId()};
    if(kind==='receive'){
     const task=state.tasks.find(row=>row.id===p.taskId);
     const {productIds,reassignments}=receiptSelection(task,p);
     const compatibility=receiptPurchaserReason(state);
     if(reassignments.length&&compatibility)throw Object.assign(new Error(compatibility),{status:409,code:'RECEIPT_PURCHASER_BACKEND_REQUIRED'});
     const response=await post(`tasks/${p.taskId}/receive`,{...base,productIds,note:p.note||'',...(reassignments.length?{reassignments}:{})});
     return {taskId:p.taskId,task:response.item,reassignedProductIds:reassignments.map(row=>row.productId)};
    }
    const input=kind==='review'
     ? {...base,decision:p.decision,note:p.note||'',...(p.decision==='return'?{issues:p.issues||[]}: {assignments:p.assignments.map(a=>({productId:a.productId,purchaserUserId:a.purchaser,...(a.supply?{supply:a.supply}:{})}))})}
     : {...base,note:p.note,issues:p.issues||[]};
    const response=await post(`tasks/${p.taskId}/${operation}`,input);
    return {taskId:p.taskId,decision:p.decision,task:response.item};
   }
   if(kind==='splitBom')return confirmBom(state,p,post);
   if(kind==='dispatchPurchases')return dispatchWarehouse(state,p,post);
   if(kind==='updateReturn')return updateWarehouseReturn(state,p,post);
   if(kind==='savePurchaseOrder'){
    const outsourcing=p.contractKind==='outsourcing'||p.server?.kind==='outsource';
    const feature=outsourcing?'separateOutsourceDocumentEditing':'separatePurchaseDocumentEditing';
    if(!state.server.access?.features?.[feature])throw new Error(`${outsourcing?'委外单':'采购单'}独立编辑需配套后端发布后才能保存，输入已保留。`);
    if(!p.server?.id)throw new Error('请重新读取正式采购单后编辑。');
    await put(`purchases/${p.server.id}/document`,purchaseDocumentInput(p));
    return {purchaseId:p.id};
   }
   if(['savePurchase','savePurchaseContract','saveAndGeneratePurchase','savePurchasePlan'].includes(kind)){
    if(kind==='savePurchasePlan')throw new Error('请通过采购合同草稿创建真实采购计划。');
    if(p.attachments?.length)throw new Error('合同附件尚未接入上传，请移除本地附件后再保存。');
    if(p.taskId&&!p.server)throw new Error('任务采购请先在 BOM 拆料中生成草稿，再打开对应采购合同。');
    const order=p.server;
    const outsourcing=p.contractKind==='outsourcing'||order?.kind==='outsource';
    const feature=outsourcing?'separateOutsourceDocumentEditing':'separatePurchaseDocumentEditing';
    if(order&&outsourcing&&!state.server.access?.features?.[feature])throw new Error('委外合同独立编辑需配套后端发布后才能保存，输入已保留。');
    result=(await (order&&state.server.access?.features?.[feature]&&(outsourcing||kind==='savePurchaseContract')
     ?put(`purchases/${order.id}/contract-draft`,contractDraftInput(p,state))
     :order?put(`purchases/${order.id}`,purchaseInput(p,state)):post('purchases',purchaseInput(p,state)))).item;
    if(kind==='saveAndGeneratePurchase'){
     try{result=(await post(`purchases/${result.id}/generate-contract`,{expectedVersion:result.version})).item;}
     catch(error){const failure=integrationError(error);throw Object.assign(new Error(`合同草稿已保存，但生成失败：${failure.message}。请刷新后重新生成。`),{integration:true,partial:true,fields:failure.fields});}
    }
    return {purchaseId:p.server?.lineId||result.lines[0].id,purchase:result};
   }
   if(kind==='createPaymentRequest'){
    const input=commandBody({ledgerId:state.context.account,kind:'goods',scenario:p.scenario||'payable',purchaseOrderId:p.purchaseOrderId||null,supplierId:p.supplierId||'',supplierName:p.supplierName||'',payeeName:p.payeeName||'',bankName:p.bankName||'',bankAccount:p.bankAccount||'',amount:String(p.amount),expectedPaymentDate:p.expectedPaymentDate,paymentMethod:p.paymentMethod||'银行转账',settlementText:p.settlementText||'',note:p.note||'',lines:[{purchaseOrderId:p.purchaseOrderId,amount:String(p.amount)}]});
    return (await post('settlement/requests',input)).item;
   }
   if(kind==='transitionPaymentRequest'){
    const input=commandBody({action:p.action,reason:p.reason||''},p.expectedVersion);
    return (await post(`settlement/requests/${p.requestId}/transition`,input)).item;
   }
   if(kind==='registerPayment'){
    const input=commandBody({amount:String(p.amount),paymentDate:p.paymentDate,paymentMethod:p.paymentMethod||'银行转账',bankVoucher:p.bankVoucher,note:p.note||'',lines:p.lines||[]},p.expectedVersion);
    return (await post(`settlement/requests/${p.requestId}/transactions`,input)).item;
   }
   if(kind==='createInvoice'){
    const input=commandBody({ledgerId:state.context.account,invoiceNumber:p.invoiceNumber,invoiceCode:p.invoiceCode||'',issuerSupplierId:p.issuerSupplierId||null,issuerName:p.issuerName,issuerTaxNumber:p.issuerTaxNumber||'',invoiceType:p.invoiceType||'增值税专用发票',invoiceDate:p.invoiceDate,purpose:p.purpose||'goods',totalAmount:String(p.totalAmount),taxRate:p.taxRate===''||p.taxRate==null?null:String(p.taxRate),baseAmount:p.baseAmount===''||p.baseAmount==null?null:String(p.baseAmount),taxAmount:p.taxAmount===''||p.taxAmount==null?null:String(p.taxAmount),entryMode:'manual',note:p.note||''});
    return (await post('settlement/invoices',input)).item;
   }
   if(kind==='allocateInvoice'){
    const input=commandBody({invoiceId:p.invoiceId,purchaseOrderId:p.purchaseOrderId||null,purchaseOrderLineId:p.purchaseOrderLineId||null,contractVersionId:p.contractVersionId||null,expenseId:p.expenseId||null,amount:String(p.amount)},p.expectedVersion);
    return (await post(`settlement/invoices/${p.invoiceId}/allocations`,input)).item;
   }
   if(kind==='reviewInvoice'){
    const input=commandBody({result:p.result,reason:p.reason||''},p.expectedVersion);
    return (await post(`settlement/invoices/${p.invoiceId}/review`,input)).item;
   }
   if(kind==='createExpense'){
    const input=commandBody({ledgerId:state.context.account,number:p.number||'',category:p.category,issuerName:p.issuerName,payeeName:p.payeeName,amount:String(p.amount),registeredDate:p.registeredDate,serviceSupplierId:p.serviceSupplierId||null,payeeSupplierId:p.payeeSupplierId||null,bankName:p.bankName||'',bankAccount:p.bankAccount||'',settlementText:p.settlementText||'',paymentMethod:p.paymentMethod||'银行转账',invoiceLater:Boolean(p.invoiceLater),invoiceLaterReason:p.invoiceLaterReason||'',invoiceDueDate:p.invoiceDueDate||null,invoiceOwnerUserId:p.invoiceOwnerUserId||'',note:p.note||''});
    return (await post('settlement/expenses',input)).item;
   }
   if(kind==='allocateExpense'){
    const input=commandBody(p.items?{items:p.items}:{expenseId:p.expenseId,purchaseOrderId:p.purchaseOrderId||null,taskId:p.taskId||null,amount:String(p.amount)},p.expectedVersion);
    return (await post(`settlement/expenses/${p.expenseId}/allocations`,input)).item;
   }
   if(kind==='saveNodeRecord'){
    const input=versionBody({nodeId:p.nodeId,kind:p.kind||'note',note:p.note||p.text||'',resultObject:p.resultObject||{},attachmentIds:p.attachmentIds||[],...(p.operationId?{operationId:p.operationId}:{})},p.expectedVersion||state.tasks.find(row=>row.id===p.taskId)?.server?.version);
    return (await post(`tasks/${p.taskId}/node-records`,input)).item;
   }
   if(kind==='saveExecutionOperation'){
    const input=versionBody({ownerUserId:p.ownerUserId||'',resultObject:p.resultObject||null,status:p.status,note:p.note||''},p.expectedVersion);
    return (await put(`tasks/${p.taskId}/execution-operations/${p.operationId}`,input)).item;
   }
   if(kind==='archiveTask'){
    const input=versionBody({...(p.operationId?{operationId:p.operationId}:{}),archiveVersion:p.archiveVersion||null,checklist:p.checklist||[],conclusion:p.conclusion||'',status:p.status||'processing',attachmentIds:p.attachmentIds||[]},p.expectedVersion||state.tasks.find(row=>row.id===p.taskId)?.server?.version);
    return (await post(`tasks/${p.taskId}/archive`,input)).item;
   }
   if(kind==='uploadExecutionAttachment'){
    if(!api.upload)throw new Error('附件上传接口未配置。');
    const form=new FormData();
    form.append('objectType',p.objectType);
    form.append('objectId',p.objectId);
    form.append('expectedVersion',String(p.expectedVersion||1));
    form.append('file',p.file,p.file.name);
    return await api.upload(`${API}/attachments/`,form);
   }
   const purchase=state.purchases.find(row=>row.id===p.purchaseId),order=purchase?.server;
   if(order&&['generatePurchase','submitPurchase','approvePurchase','orderPurchase','followPurchase','returnPurchase'].includes(kind)){
    const operation=({generatePurchase:'generate-contract',submitPurchase:'submit',approvePurchase:'review',orderPurchase:'order',followPurchase:'followups',returnPurchase:'returns'})[kind];
    let input={expectedVersion:p.expectedVersion||order.version};
    if(['submitPurchase','approvePurchase','orderPurchase'].includes(kind))input.contractId=p.expectedContractId||order.generatedContractId;
    if(kind==='approvePurchase')Object.assign(input,{decision:p.decision,note:p.note||''});
    if(kind==='followPurchase')Object.assign(input,{orderLineId:order.lineId,expectedArrivalDate:p.expectedDate||null,nextFollowupDate:p.nextFollowDate||null,delayReason:p.delayReason||'',note:p.note||''});
    if(kind==='returnPurchase')Object.assign(input,{orderLineId:order.lineId,quantity:String(p.quantity),reason:p.note,issueDescription:p.note});
    const response=await post(`purchases/${order.id}/${operation}`,input);
    return {purchaseId:purchase.id,...(kind==='returnPurchase'?{}:{purchase:response.item})};
   }
   if(kind==='stockSettings'){
    const item=p.id?.startsWith('warehouse:')?(await get(`inventory/warehouse-summary/materials/${encodeURIComponent(p.id.slice(10))}`,{ledgerId:state.context.account})).item:state.inventory.find(i=>i.id===p.id&&i.accountId===state.context.account);
    if(!item)throw new Error('库存物品不存在，请刷新。');
    const input={ledgerId:state.context.account,itemId:item.itemId,targetQuantity:p.target===''?null:String(p.target),replenishmentDays:Number(p.cycle),dailyConsumption:String(p.daily),defaultSupply:p.supply};
    const response=item.server?await put(`inventory/policies/${item.server.id}`,{...input,expectedVersion:p.expectedVersion}):await post('inventory/policies',input);
    return {policy:response.item};
   }
   unsupported();
  }catch(error){
   const failure=integrationError(error);
   if(['savePurchaseOrder','savePurchaseContract'].includes(kind)&&error.status===409&&(error.code||error.data?.code)==='VERSION_CONFLICT'){
    failure.message=`${kind==='savePurchaseOrder'?(p.contractKind==='outsourcing'?'委外单':'采购单'):'合同'}已被其他人修改，输入已保留。请重新加载并核对后再保存。`;
   }
   throw failure;
  }
 }
 async function preferences(state,patch){
  if(Object.keys(patch).some(k=>!['context','table'].includes(k)))unsupported();
  if(patch.context&&Object.keys(patch.context).some(key=>key!=='account'))throw new Error('仅支持切换账套；业务身份与权限由服务器确定。');
  const context={...state.context,...patch.context};
  if(!validLedgerScope(state.server.ledgers,context.account))throw new Error('账套不存在或已停用。');
  const saved=(await put('workbench/preferences',{workspace:'purchase-tasks',expectedVersion:state.server.preference?.version||0,configuration:{ledgerId:context.account==='all'?null:context.account,table:patch.table??state.table}})).item;
  return {...state,context,table:saved.configuration.table,server:{...state.server,preference:saved}};
 }
 async function loadBusinessSettings(ledgerId){
  return ledgerId&&ledgerId!=='all'?get('settings/business',{ledgerId,projection:'context'}):get('settings/global',{projection:'context'});
 }
 async function loadSettings(scope,ledgerId){
  return get('settings/global');
 }
 async function saveSettings(scope,ledgerId,payload){
  return put('settings/global',payload);
 }
 async function loadExecutionDetail(taskId,ledgerId,{scope,signal}={}){
  if(!taskId)throw new Error('缺少采购任务编号。');
  const params=ledgerId&&ledgerId!=='all'?{ledgerId}:{};
  const path=`tasks/${taskId}/execution-detail`;
  if(scope){
   // The shared client omits empty parameter values. Here an explicit empty
   // splitKey selects the unsplit product and is required by the API.
   const query=new URLSearchParams({...params,projection:'preparation',productId:scope.productId,splitKey:scope.splitKey||''});
   const result=await get(`${path}?${query}`,undefined,{signal});
   const item=result?.item;
   if(item?.projection!=='preparation'||item.task?.id!==taskId||item.productId!==scope.productId
      ||item.splitKey!==scope.splitKey||!item.taskFlow?.taskVersion)throw new Error('备料详情接口返回的范围不完整。');
   return item;
  }
  const result=await get(path,params,{signal});
  if(!result?.item?.nodes||result.item.nodes.length!==10)throw new Error('执行详情接口返回的节点结构不完整。');
  return result.item;
  }
 async function loadPreparationRun(runId,ledgerId,signal){
  const params={projection:'workbench',...(ledgerId&&ledgerId!=='all'?{ledgerId}:{})};
  const result=await get(`bom-runs/${runId}`,params,{signal});
  if(result?.item?.id!==runId||!Array.isArray(result.item.lines))throw new Error('拆料快照读取不完整。');
  return result.item;
 }
 return {bootstrap,load,loadFull,searchItems,queryPurchaseApprovals:purchaseApprovalInbox(get,list),
  requestCommerceRefresh:options=>post('commerce-integration/refresh',{},options),
  commerceRefreshStatus:(generation,options)=>get(`commerce-integration/refresh/${encodeURIComponent(generation)}`,null,options),
  contractPrefill:id=>get(`purchases/${id}/contract-prefill`),
  taskOptions:params=>get('tasks/options',params),
  queryPurchaseFollowup:params=>post('purchase-followup/query',params),
  purchaseFollowupOptions:params=>post('purchase-followup/filter-options',params),
  exportPurchaseFollowup:async params=>{const response=await api.raw(`${API}/purchase-followup/export`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(params)});return response.blob();},
  queryStock:params=>get('inventory/warehouse-summary',{page:1,pageSize:20,...params}),
  stockDetail:(id,ledgerId)=>get(`inventory/warehouse-summary/materials/${encodeURIComponent(id.replace('warehouse:',''))}`,{ledgerId}),
  refreshStock:()=>post('inventory/warehouse-summary/refresh',{}),
  exportStock:async params=>{const response=await api.raw(`${API}/inventory/warehouse-summary/export?${new URLSearchParams(params)}`);return response.blob();},
  queryWorkbench:params=>post('workbench/query',params),filterOptions:params=>post('workbench/filter-options',params),exportWorkbench,loadReferences:scoped.references,loadTaskContext:scoped.task,loadPurchaseContext:scoped.purchase,loadInventory:scoped.inventory,loadBusinessSettings,loadSettings,saveSettings,loadBomPreviews,loadExecutionDetail,loadPreparationRun,command,preferences,
  loadCommandRefresh:(state,kind,payload,result)=>loadCommandRefresh(get,state,kind,payload,result),
  loadTaskRefresh:(state,taskId,options)=>loadTaskRefresh(get,state,taskId,options,list),
  loadPreparationPurchase:(result,runLineId)=>loadPreparationPurchase(get,result,runLineId),
  loadPreparationRefresh:(state,payload,result,knownPurchases)=>loadPreparationRefresh(get,list,state,payload,result,knownPurchases),
  syncWarehouse:(ledgerId,options)=>synchronizeWarehouse(get,post,ledgerId,options)};
}
