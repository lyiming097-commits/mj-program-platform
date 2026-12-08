
import { useProcurementResources } from './useProcurementResources.js';
import { projectInventory } from '../data/server/inventory.js';
import { computed,ref,shallowRef,watch } from 'vue';
import { createEmptyState } from '../data/procurement-state.js';
import { createProcurementGateway } from '../data/procurement-gateway.js';
import { serverState,replaceServerTask,removeServerTask,updateServerTaskVersion,replaceServerPurchase } from '../data/server/state.js';
import { integrationError } from '../data/server/common.js';
import {apiGet,apiPost,apiPut,apiUpload,apiFetchRaw} from '../api.js';
import { useProcurementToast } from './useProcurementToast.js';
import { warehouseSyncWarning } from '../data/server/warehouse-sync.js';
import { fromServerSnapshot } from '../domain/business-settings.js';
import { productReceived } from '../domain/intake.js';
import { applyPreparationRefresh, olderVersion } from '../data/server/preparation-refresh.js';
import { applyCommandRefresh } from '../data/server/command-refresh.js';
import { enabledLedgers, validLedgerScope } from '../domain/ledger-context.js';
import { followupRequest } from '../domain/purchase-followup-request.js';
import { STANDALONE_WORKSPACES } from '../domain/workspace-navigation.js';

function empty(){return {...createEmptyState(),context:{account:'',roles:[]},server:{ledgers:[],items:[],people:{employees:[],departments:[]},previews:{},previewStates:{},previewErrors:{},dataRevision:0,access:{roles:[]}}};}

export function useServerProcurement(identity, feedback = useProcurementToast()){
 
 const gateway=createProcurementGateway({get:apiGet,post:apiPost,put:apiPut,upload:apiUpload,raw:apiFetchRaw}),state=shallowRef(empty()),notice=ref(''),warning=ref(''),loadError=ref(''),loading=ref(false),busy=ref(false),ready=ref(false);
 let generation=0,contextGeneration=0,previewGeneration=0,dataRevision=0,settingsGeneration=0;
 const listRevision=ref(0),settingsLoading=ref(false),settingsError=ref('');
 let bootstrapSeed=null,settingsFlight=null,initialFollowup=null;
 function warmInitialFollowup(){
  initialFollowup=null;
  if(typeof window==='undefined'||!state.value.context.account)return;
  const {pathname,search}=window.location;
  const workspace=STANDALONE_WORKSPACES.find(item=>item.kind&&item.path===`${pathname.replace(/\/+$/,'')}/`);
  if(!workspace&&!( /^\/procurement-management\/?$/.test(pathname)&&new URLSearchParams(search).get('view')==='plan'))return;
  const kind=(workspace?.kind||(new URLSearchParams(search).get('planKind')==='outsource'?'outsource':'purchase'));
  if(kind!=='all'&&!state.value.server.access?.features?.purchaseFollowupKinds)return;
  const params=followupRequest(search,state.value.context.account,undefined,kind);
  const handoff={key:JSON.stringify(params),generation,contextGeneration,expires:Date.now()+1000,promise:gateway.queryPurchaseFollowup(params)};
  // A startup request has exactly one consumer; navigation and scope changes discard it.
  handoff.promise.catch(()=>{});initialFollowup=handoff;
 }
 function queryPurchaseFollowup(params){
  const handoff=initialFollowup;initialFollowup=null;
  if(handoff&&handoff.generation===generation&&handoff.contextGeneration===contextGeneration&&Date.now()<=handoff.expires&&handoff.key===JSON.stringify(params))return handoff.promise;
  return gateway.queryPurchaseFollowup(params);
 }
 function seedBootstrap(data,key){bootstrapSeed={data,key};}
 const warehouseWarning=computed(()=>warehouseSyncWarning(state.value));
 const resources=useProcurementResources({state,gateway,scope:()=>`${generation}:${contextGeneration}`});
 let purchaseRefreshSequence=0,summarySequence=0;
 const purchaseTaskRefreshes=new Map();
 const preparationRefreshes=new Map();
 async function queryWorkbench(params){
  const current=generation,currentContext=contextGeneration,account=state.value.context.account,request=++summarySequence;
  const result=await gateway.queryWorkbench(params);
  if(current===generation&&currentContext===contextGeneration&&request===summarySequence){
   state.value={...state.value,server:{...state.value.server,workbenchSummary:{...result.summary,ledgerId:account,intakePending:result.tabs.find(tab=>tab.id==='review')?.count}}};
  }
  return result;
 }
 async function reload({preserveAccount=false,bootstrapData}={}){
  const previousAccount=state.value.context.account;
  const current=++generation;initialFollowup=null;resources.resetResources();previewGeneration++;settingsGeneration++;loading.value=true;ready.value=false;settingsFlight=null;settingsLoading.value=false;settingsError.value='';warning.value='';loadError.value='';
  try {
   const data=await gateway.load(bootstrapData);
   if(current!==generation)return;
   const params=new URLSearchParams(typeof window!=='undefined'?window.location.search:'');
   const urlAccount=preserveAccount?previousAccount:params.has('ledgerId')?params.get('ledgerId'):undefined;
   const next=serverState(data,state.value,urlAccount);
   next.server.dataRevision=++dataRevision;next.server.previewStates={};next.server.previewErrors={};
   state.value=next;warmInitialFollowup();ready.value=true;
   // The list and ledger switcher become usable before optional settings.
   loading.value=false;
   void ensureBusinessSettings().catch(()=>{});
  }
  catch(error){if(current===generation){loadError.value=error.message||'账套加载失败，请稍后重试。';warning.value=loadError.value;ready.value=false;}}
  finally{if(current===generation)loading.value=false;}
 }
 async function refresh(){
  if(busy.value||loading.value)return;
  listRevision.value++;
  if(resources.fullResource.value.status==='ready')await resources.ensureFullData(true);
 }
 async function loadBomPreviews(taskId){
  const request=++previewGeneration,current=generation,currentContext=contextGeneration;
  const task=state.value.tasks.find(row=>row.id===taskId);
  if(!task||!state.value.server)return;
  const productIds=(task.products||[]).map(product=>product.id);
  const server=state.value.server;
  const states={...(server.previewStates||{})},errors={...(server.previewErrors||{})};
  task.products.forEach(product=>{states[product.id]=productReceived(task,product)?'loading':'blocked';delete errors[product.id];});
  state.value={...state.value,server:{...server,previewStates:states,previewErrors:errors}};
  if(!task.receivedAt||productIds.length===0)return;
  const account=state.value.context.account;
  const result=await gateway.loadBomPreviews(state.value,taskId);
  if(request!==previewGeneration||current!==generation||currentContext!==contextGeneration||account!==state.value.context.account)return;
  if(result.itemsChanged)await refreshItems();
  const latest=state.value.server;
  state.value={...state.value,server:{
   ...latest,
   ...(result.items?{items:result.items}:{}),
   previews:{...latest.previews,...result.previews},
   previewStates:{...latest.previewStates,...result.states},
   previewErrors:{...latest.previewErrors,...result.errors},
  }};
 }
 async function loadExecutionDetail(taskId,ledgerId=state.value.context.account,{scope,signal}={}){
  if(!ready.value)throw new Error('数据尚未加载成功，请先重试。');
  const current=generation,currentContext=contextGeneration,viewAccount=state.value.context.account;
  const [detail,run]=await Promise.all([
   gateway.loadExecutionDetail(taskId,ledgerId,{scope,signal}),
   scope?.runId?gateway.loadPreparationRun(scope.runId,ledgerId,signal):null,
  ]);
  if(signal?.aborted||current!==generation||currentContext!==contextGeneration||viewAccount!==state.value.context.account)
   throw new DOMException('读取范围已切换','AbortError');
  if(scope){
   const version=state.value.server.tasks.find(row=>row.id===taskId)?.version;
   if(olderVersion(detail.taskFlow.taskVersion,version))throw new Error('任务已有更新，请重新加载。');
   if(run&&(run.taskProductId!==scope.productId||(run.splitKey||'')!==scope.splitKey))throw new Error('拆料快照与刷新范围不符。');
   const server=state.value.server, previous=server.previews[scope.productId];
   if(run&&(!previous||!olderVersion(run.runNo,previous.runNo)&&
       (run.id!==previous.id||!olderVersion(run.version,previous.version)))){
    previewGeneration++;
    const errors={...server.previewErrors};
    delete errors[scope.productId];
    state.value={...state.value,server:{...server,previews:{...server.previews,[scope.productId]:run},
     previewStates:{...server.previewStates,[scope.productId]:'ready'},previewErrors:errors}};
   }
  }
  if(!signal?.aborted){
   const next=updateServerTaskVersion(state.value,taskId,detail.taskFlow?.taskVersion);
   if(next)state.value=next;
  }
  return detail;
 }
 async function refreshTask(taskId,options){
  const current=generation,currentContext=contextGeneration,account=state.value.context.account;
  const data=await gateway.loadTaskRefresh(state.value,taskId,options);
  if(current===generation&&currentContext===contextGeneration&&account===state.value.context.account)state.value=applyCommandRefresh(state.value,data);
 }
 function refreshPurchaseTasks(before,kind,payload,result,isCurrent){
  const previous=before.purchases.find(row=>row.id===payload.purchaseId)?.server;
  const ids=new Set([...(previous?.allocations||[]),...(result.purchase.allocations||[])].map(row=>row.taskId).filter(Boolean));
  if(!ids.size)return;
  const request=++purchaseRefreshSequence;
  ids.forEach(id=>purchaseTaskRefreshes.set(id,request));
  // The write response is authoritative. Linked task reads update the parent
  // in the background and must not keep contract actions disabled.
  void gateway.loadCommandRefresh(before,kind,payload,result).then(data=>{
   if(!isCurrent()||!data)return;
   const tasks=data.tasks.filter(task=>purchaseTaskRefreshes.get(task.id)===request);
   if(tasks.length)state.value=applyCommandRefresh(state.value,{...data,tasks,purchases:[]});
  }).catch(error=>{
   if(!isCurrent()||![...ids].some(id=>purchaseTaskRefreshes.get(id)===request))return;
   warning.value=`操作已保存；关联数据刷新失败，请点击刷新核对：${error.message}`;
   feedback.warning(warning.value);
  }).finally(()=>{
   ids.forEach(id=>{if(purchaseTaskRefreshes.get(id)===request)purchaseTaskRefreshes.delete(id);});
  });
 }
 async function searchItems(params){return gateway.searchItems(params);}
 async function refreshItems(ids=[]){
  state.value={...state.value,server:{...state.value.server,itemsRevision:(state.value.server.itemsRevision||0)+1}};
  if(!ids.length)return [];
  const current=generation,currentContext=contextGeneration;
  const result=await gateway.searchItems({ids:[...new Set(ids)].join(','),pageSize:100});
  if(current!==generation||currentContext!==contextGeneration)return [];
  const selected=new Set(ids),server=state.value.server;
  state.value={...state.value,server:{...server,items:[...server.items.filter(item=>!selected.has(item.id)),...result.items]}};
  return result.items;
 }
 async function refreshPreparation(payload,result,options,isCurrent,knownPurchases=[]){
  const request={};preparationRefreshes.set(payload.taskId,request);
  const active=()=>isCurrent()&&preparationRefreshes.get(payload.taskId)===request;
  try{
   const data=await gateway.loadPreparationRefresh(state.value,{...payload,runId:options.runId},result,knownPurchases);
   if(!active())return;
   previewGeneration++;
   const next=applyPreparationRefresh(state.value,data);
   state.value=next;
   return true;
  }catch(error){
   if(!active())return;
   const next=updateServerTaskVersion(state.value,payload.taskId,result.taskVersion);
   if(next)state.value=next;
   warning.value=`执行登记已保存；关联数据刷新失败，请点击刷新核对：${error.message}`;
   feedback.warning(warning.value);
  }
 }
 function applyBusinessSettingsResponse(response){
  const item=response?.item;
  if(!item)throw new Error('采购设置接口返回格式不正确。');
  state.value={...state.value,server:{...state.value.server,businessSettings:{...item,loadedForLedgerId:state.value.context.account,ledger:response.ledger,canEdit:response.canEdit},settingsMeta:response.metadata,settingsDirectories:response.directories,settingsCatalog:response.catalog},modules:{...state.value.modules,procurement:{...state.value.modules.procurement,data:{...(state.value.modules.procurement.data||{}),appSettings:fromServerSnapshot(item.data)}}}};
  return response;
 }
 function ensureBusinessSettings({force=false}={}){
  if(!ready.value)return Promise.reject(new Error('数据尚未加载成功，请先重试。'));
  const account=state.value.context.account,current=generation,context=contextGeneration;
  const key=`${current}:${context}:${account}`;
  if(!force&&state.value.server?.businessSettings?.loadedForLedgerId===account)return Promise.resolve(state.value.server.businessSettings);
  if(settingsFlight?.key===key)return settingsFlight.promise;
  const request=++settingsGeneration;
  settingsLoading.value=true;settingsError.value='';
  const active=()=>current===generation&&context===contextGeneration&&request===settingsGeneration&&account===state.value.context.account;
  const promise=gateway.loadBusinessSettings(account).then(response=>{
   if(!active())throw new Error('身份或账套已切换，请重新操作。');
   applyBusinessSettingsResponse(response);return response;
  }).catch(error=>{if(active())settingsError.value=error.message||'采购设置读取失败，请重试。';throw error;})
   .finally(()=>{if(active())settingsLoading.value=false;if(settingsFlight?.promise===promise)settingsFlight=null;});
  settingsFlight={key,promise};return promise;
 }
 async function loadBusinessSettings(ledgerId){
  if(ledgerId!==state.value.context.account)throw new Error('账套已切换，请重新操作。');
  return ensureBusinessSettings({force:true});
 }
 async function loadSettings(scope,ledgerId){
  return gateway.loadSettings(scope,ledgerId);
 }
 async function saveSettings(scope,ledgerId,payload){
  if(busy.value)throw new Error('正在处理请求，请稍候。');
  busy.value=true;const current=generation;
  try{
   const response=await gateway.saveSettings(scope,ledgerId,payload);
   if(current===generation){
    settingsGeneration++;settingsFlight=null;
    state.value={...state.value,server:{...state.value.server,businessSettings:null}};
    try{await ensureBusinessSettings({force:true});}
    catch(error){if(current===generation)warning.value=`设置已保存；业务设置刷新失败：${error.message}`;}
   }
   return response;
  }catch(error){throw integrationError(error);}
  finally{busy.value=false;}
 }
 watch(identity,(value)=>{initialFollowup=null;generation++;settingsGeneration++;settingsFlight=null;settingsLoading.value=false;settingsError.value='';resources.resetResources();state.value=empty();ready.value=false;notice.value='';loadError.value='';if(!value){loading.value=false;return;}const seed=bootstrapSeed?.key===value?bootstrapSeed.data:undefined;bootstrapSeed=null;void reload({bootstrapData:seed});},{immediate:true});
 function applyAccount(account){
  const value=String(account||'');
  const valid=validLedgerScope(state.value.server?.ledgers,value)||(!value&&!enabledLedgers(state.value.server?.ledgers).length);
  if(!valid)return false;
  if(value===state.value.context.account)return true;
  if(value!==state.value.context.account){initialFollowup=null;contextGeneration++;resources.resetResources();}
  state.value={...state.value,context:{...state.value.context,account:value},server:{...state.value.server,businessSettings:null}};
  if(state.value.server?.warehouseSummary)state.value.inventory=projectInventory(state.value.server,value);
  settingsGeneration++;settingsFlight=null;settingsLoading.value=false;settingsError.value='';
  if(ready.value)void ensureBusinessSettings().catch(()=>{});
  return true;
 }
 async function command(kind,payload,options={}){
  if(busy.value||loading.value)throw new Error('正在处理请求，请稍候。');
  if(!ready.value)throw new Error('数据尚未加载成功，请先重试。');
  const beforeSettings=generation,beforeContext=contextGeneration;
  await ensureBusinessSettings();
  if(beforeSettings!==generation||beforeContext!==contextGeneration)throw new Error('身份或账套已切换，请重新操作。');
  if(busy.value)throw new Error('正在处理请求，请稍候。');
  busy.value=true;const current=generation,currentContext=contextGeneration,account=state.value.context.account;
  const contractAutoSave=['savePurchase','savePurchaseContract','generatePurchase'].includes(kind)&&options.autoSave===true;
  const autoSave=(kind==='saveExecutionOperation'||contractAutoSave)&&options.autoSave===true;
  let result;
  try{
   result=await gateway.command(state.value,kind,payload);
   if(current!==generation||currentContext!==contextGeneration)return {};
   // Node autosave refreshes only its execution projection. Reloading the whole
   // workbench for each edit would interrupt drafts and repeat success toasts.
   if(contractAutoSave){
    if(account===state.value.context.account)state.value=replaceServerPurchase(state.value,result.purchase);
    return result;
   }
   if(['submitPurchase','approvePurchase','orderPurchase'].includes(kind)&&result.purchase){
    const before=state.value;
    state.value=replaceServerPurchase(state.value,result.purchase);
    notice.value='已保存至服务器';feedback.success(notice.value);
    refreshPurchaseTasks(before,kind,payload,result,()=>current===generation&&currentContext===contextGeneration&&account===state.value.context.account);
    return result;
   }
   if(autoSave)return result;
   if(kind==='uploadExecutionAttachment')return result;
   if(['savePreparation','saveInventoryCall','saveFinishedInbound','updatePreparation'].includes(kind)&&options.refresh==='preparation'){
    if(result?.reservationStatus&&result.reservationStatus!=='confirmed')return result;
    const scopedRegistration=options.prePurchaseRefresh&&payload.prePurchase&&state.value.server.access?.features?.prePurchaseRegistrationRefresh;
    if(scopedRegistration&&(!result?.id||!/^\d+$/.test(result.taskVersion)
        ||result.taskId!==payload.taskId||result.taskProductId!==payload.productId
        ||result.splitKey!==(payload.splitKey||'')||result.action!=='parts')){
      throw Object.assign(new Error('尚未确认登记结果，请用原请求核对。'),{code:'PREPARATION_RESULT_UNKNOWN'});
    }
    if(account!==state.value.context.account)return result;
    const isCurrent=()=>current===generation&&currentContext===contextGeneration&&account===state.value.context.account;
    const next=updateServerTaskVersion(state.value,payload.taskId,result.taskVersion);
    if(next)state.value=next;
    if(options.purchaseFirst){
     try{
      const purchase=await gateway.loadPreparationPurchase(result,options.purchaseRunLineId);
      if(!isCurrent())return result;
      if(purchase){
       state.value=replaceServerPurchase(state.value,purchase);
       void refreshPreparation(payload,result,options,isCurrent,[purchase]);
       notice.value='已保存至服务器';feedback.success(notice.value);
       return result;
      }
     }catch(error){
      // The registration is committed. A read retry must never create it again.
      if(!isCurrent())return result;
     }
    }
    if(scopedRegistration){
     notice.value='登记成功';feedback.success(notice.value);
     return result;
    }
    const refreshed=await refreshPreparation(payload,result,options,isCurrent);
    if(refreshed&&isCurrent()){notice.value=kind==='saveFinishedInbound'?'成品入库登记已保存，已提交自动下推':'已保存至服务器';feedback.success(notice.value);}
    return result;
   }
   // Technical flags only need one execution-detail read by the active drawer.
   // Keep previews and dataRevision intact to avoid unrelated workbench reloads.
   if(kind==='toggleTechnical'&&options.refresh==='execution'){
    const next=updateServerTaskVersion(state.value,payload.taskId,result.taskVersion);
    if(next){state.value=next;notice.value='已保存至服务器';feedback.success(notice.value);return result;}
   }
   if(kind==='receive'&&result.reassignedProductIds?.length){
    resources.invalidateTask(payload.taskId);
    const next=result.task===null ? removeServerTask(state.value,payload.taskId)
      : applyCommandRefresh(state.value,{tasks:[result.task],executionChanged:true});
    state.value=next;
    return result;
   }
   const next=['review','receive','requestSourceChange'].includes(kind)&&result.task?.id===payload.taskId?replaceServerTask(state.value,result.task):null;
   if(next){
    previewGeneration++;
    const ids=new Set(result.task.products.map(product=>product.id));
    const retainOtherProducts=values=>Object.fromEntries(Object.entries(values||{}).filter(([id])=>!ids.has(id)));
    next.server={...next.server,dataRevision:++dataRevision,previewStates:retainOtherProducts(next.server.previewStates),previewErrors:retainOtherProducts(next.server.previewErrors)};
    state.value=next;notice.value='已保存至服务器';feedback.success(notice.value);
    return result;
   }
   try{
    const before=state.value;
    // Keep the committed contract even if a linked task read fails afterwards.
    if(result.purchase)state.value=applyCommandRefresh(state.value,{tasks:[],purchases:[result.purchase]});
    const data=await gateway.loadCommandRefresh(before,kind,payload,result);
    if(current!==generation||currentContext!==contextGeneration||account!==state.value.context.account)return result;
    if(data){
     if(data.sourcesChanged)previewGeneration++;
     state.value=applyCommandRefresh(state.value,data);
     notice.value='已保存至服务器';feedback.success(notice.value);
     return result;
    }
   }catch(error){
    // The write has committed. A failed read must never resubmit it.
    if(current!==generation||currentContext!==contextGeneration||account!==state.value.context.account)return result;
    const next=updateServerTaskVersion(state.value,payload.taskId,result.taskVersion);
    if(next)state.value=next;
    warning.value=`操作已保存；关联数据刷新失败，请点击刷新核对：${error.message}`;
    feedback.warning(warning.value);return result;
   }
   if(resources.fullResource.value.status==='ready'){
    try{await resources.ensureFullData(true);}catch(error){feedback.warning(`操作已保存；列表刷新失败：${error.message}`);return result;}
   }
   notice.value='已保存至服务器';feedback.success(notice.value);
   return result;
  }catch(error){
   if(error.partial&&current===generation)listRevision.value++;
   const failure=integrationError(error);
   if(!autoSave)feedback.error(failure.message || '操作失败');
   throw failure;
  }
  finally{busy.value=false;if(result&&current===generation&&currentContext===contextGeneration&&kind!=='uploadExecutionAttachment')listRevision.value++;}
 }
 async function preferences(patch){
  if(busy.value||loading.value)throw new Error('正在处理请求，请稍候。');
  if(!ready.value)throw new Error('数据尚未加载成功。');
  busy.value=true;const current=generation;
  try{const account=state.value.context.account,next=await gateway.preferences(state.value,patch);if(current===generation){state.value={...next,context:{...next.context,account}};if(next.context.account!==account)applyAccount(next.context.account);notice.value='设置已保存至服务器';feedback.success(notice.value);}}
  catch(error){const failure=integrationError(error);feedback.error(failure.message || '设置保存失败');throw failure;}
  finally{busy.value=false;}
 }
 async function stockDetail(id,ledgerId=state.value.context.account){
  const current=generation,account=state.value.context.account;
  const result=await gateway.stockDetail(id,ledgerId||'all');
  if(current===generation&&account===state.value.context.account&&ledgerId===account){
   const row=result.item,old=state.value;
   // Command entities are independent of list pages and never imply completeness.
   state.value={...old,inventory:[...old.inventory.filter(item=>item.id!==row.id),row],
    server:{...old.server,stockDetails:{...old.server.stockDetails,[row.id]:row}}};
  }
  return result;
 }
 return {...resources,requestCommerceRefresh:gateway.requestCommerceRefresh,commerceRefreshStatus:gateway.commerceRefreshStatus,
  queryPurchaseApprovals:params=>gateway.queryPurchaseApprovals(params,{canApprove:state.value.server.access.capabilities?.canApprove===true,supported:state.value.server.access.features?.purchaseApprovalInbox===true}),contractPrefill:gateway.contractPrefill,bootstrap:gateway.bootstrap,seedBootstrap,settingsLoading,settingsError,ensureBusinessSettings,listRevision,queryPurchaseFollowup,purchaseFollowupOptions:gateway.purchaseFollowupOptions,exportPurchaseFollowup:gateway.exportPurchaseFollowup,taskOptions:gateway.taskOptions,queryWorkbench,queryStock:gateway.queryStock,stockDetail,refreshStock:gateway.refreshStock,exportStock:gateway.exportStock,filterOptions:gateway.filterOptions,exportWorkbench:gateway.exportWorkbench,searchItems,state,notice,warning,warehouseWarning,loadError,loading,busy,ready,reload,refresh,refreshTask,loadBomPreviews,loadExecutionDetail,refreshItems,loadBusinessSettings,loadSettings,saveSettings,command,preferences,applyAccount,writable:computed(()=>(ready.value&&!busy.value&&!loading.value&&!!state.value.context.account)&&state.value.server?.businessSettings?.loadedForLedgerId===state.value.context.account)};
}
