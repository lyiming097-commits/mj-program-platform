import { adaptWarehouseBundle } from "./warehouseResponseAdapters.js";
import { createBusinessActions } from "./api-actions/business.js";
import { createProcurementActions } from './api-actions/procurement.js';
import { createBatchOutboundActions } from './api-actions/batchOutbound.js';
import { createSettingsActions } from "./api-actions/settings.js";
import { createReceivingActions } from "./api-actions/receiving.js";
import { requireRow } from "./api-actions/common.js";
import {createPrintingActions} from './api-actions/printing.js';
import { createPagedQueries } from './pagedQueries.js';
import { LIST_COLLECTIONS, STATE_COLLECTIONS, pageRows } from './listAdapters.js';
import { scanBarcode } from './warehouseScan.js';
import { idleOperationState, reloadOperationData, trackExternalRefresh } from './api-actions/operationFeedback.js';

const COLLECTIONS = {
  materialCategoryNodes: 'master-data/material-categories',
  companies: "master-data/companies",
  warehouses: "master-data/warehouses", locations: "master-data/locations", materials: "master-data/materials",
  materialTree: "master-data/material-tree", balances: "inventory/balances",
  materialCompanyProfiles: "master-data/material-company-profiles",
  aging: "inventory/aging",
  barcodeRules: "master-data/barcode-rules", barcodeLabels: "master-data/barcode-labels",
  purchaseOrders: "source-documents/purchase-orders", productionTasks: "source-documents/production-tasks", salesRequests: "source-documents/sales-requests",
  outsourcedOrders: "source-documents/outsourced-orders", purchaseReturns: "operations/purchase-returns",
  inbound: "operations/inbound", outbound: "operations/outbound", requisitions: "operations/requisitions", transfers: "operations/transfers", counts: "operations/counts",
};
const CONFIG = { movementListFields: "movement-list-fields", dashboardWidgets: "dashboard-widgets", parameters: "parameters" };
const CONFIG_KEYS = Object.fromEntries(Object.entries(CONFIG).map(([key, resource]) => [key, `configuration/${resource}`]));
const PAGE_DATA = {
  overview: ["companies", "overview", "dashboardWidgets"],
  inbound: ["companies", "warehouses", "movementListFields"],
  outbound: ["companies", "warehouses", "movementListFields"],
  inventory: ["companies", "warehouses", "overview"],
  operations: ["companies", "warehouses"],
  settings: ["companies"],
};
const DOMAIN_DATA = {
  inbound: PAGE_DATA.inbound,
  outbound: PAGE_DATA.outbound,
  inventory: PAGE_DATA.inventory,
  operations: PAGE_DATA.operations,
  settings: PAGE_DATA.settings,
  all: [...Object.keys(COLLECTIONS), ...Object.keys(CONFIG), "overview"],
  overview: PAGE_DATA.overview,
  overviewDetails: ["inbound", "outbound", "transfers", "counts"],
  masterData: ["companies", "warehouses", "locations", "materials"],
  stock: ["companies", "warehouses", "locations", "materials", "balances", "aging"],
  purchaseOrders: ["purchaseOrders", "inbound", "companies", "warehouses", "locations", "materials"],
  productionTasks: ["productionTasks", "inbound", "outbound", "warehouses", "locations", "materials", "balances", "requisitions"],
  salesRequests: ["salesRequests", "outbound", "warehouses", "locations", "materials", "balances"],
  outsourcedOrders: ["outsourcedOrders", "inbound", "outbound", "warehouses", "locations", "materials", "balances"],
  purchaseReturns: ["purchaseReturns", "inbound", "outbound", "warehouses", "locations", "materials", "balances"],
  purchaseReturnsView: ["companies", "purchaseReturns", "inbound", "outbound", "purchaseOrders", "warehouses", "locations", "materials", "balances"],
  barcode: ["barcodeRules", "companies", "warehouses"],
  settingsMaterials: ["companies", "materials"],
  settingsWarehouses: ["companies", "warehouses"],
  settingsLocations: ["companies", "warehouses", "locations"],
  settingsBarcodes: ["barcodeRules", "barcodeLabels", "companies", "materials", "warehouses", "locations"],
  settingsMovementFields: ["companies", "movementListFields"],
  settingsParameters: ["companies", "parameters"],
  form: [...Object.keys(COLLECTIONS), ...Object.keys(CONFIG), "overview"],
  materialForm: ["companies", "materials", "warehouses"],
  warehouseForm: ["companies", "warehouses"],
  locationForm: ["companies", "warehouses", "locations"],
  barcodeForm: ["barcodeRules", "companies", "materials", "warehouses", "locations"],
};

function emptyBundle(companyId="all") {
  return {
    companyId,
    ...Object.fromEntries(Object.keys(COLLECTIONS).map(name=>[name,[]])),
    configuration:Object.fromEntries(Object.keys(CONFIG).map(name=>[name,[]])),
  };
}

export function settingsDataDomain(tabId) {
  if(["materials"].includes(tabId)) return "settingsMaterials";
  if(["warehouses"].includes(tabId)) return "settingsWarehouses";
  if(["locations"].includes(tabId)) return "settingsLocations";
  if(["barcodes"].includes(tabId)) return "settingsBarcodes";
  if(["movementList"].includes(tabId)) return "settingsMovementFields";
  if(["companies"].includes(tabId)) return "settings";
  return "settingsParameters";
}

export function companyWorkspaceDomain(props={}) {
  const action=props.action;
  const actionDomains={
    purchase:"purchaseOrders", "production-inbound":"productionTasks", "production-outbound":"productionTasks",
    "sales-outbound":"salesRequests", "outsourced-inbound":"outsourcedOrders", "return-inbound":"inbound",
    "transfer-outbound":"stock", "other-inbound":"masterData", "other-outbound":"stock", transfer:"stock",
    count:"stock", adjust:"stock", arrival:"inbound", putaway:"inbound",
    "purchase-return":"purchaseReturnsView",
  };
  if(actionDomains[action]) return actionDomains[action];
  if(props.sourceKind==="outsourced") return "outsourcedOrders";
  if(props.sourceKind==="purchase") return "purchaseOrders";
  const formDomains={material:"materialForm",warehouse:"warehouseForm",location:"locationForm",barcodeRule:"barcodeForm",movementField:"settingsMovementFields",parameter:"settingsParameters"};
  return formDomains[props.type] || "form";
}

export async function fetchAll(api, resource, filters = {}) {
  const result=[];
  let page=1;
  while (true) {
    const response=await api.list(resource,{...filters,page,pageSize:200});
    const rows=response.items || [];
    result.push(...rows);
    if (!rows.length || !response.pagination || result.length >= response.pagination.total) return result;
    page+=1;
  }
}

export function createWarehouseGateway(api, reactive = (value)=>value, afterMutation = null, businessReadOnly = null, options = {}) {
  const initial=adaptWarehouseBundle({});
  initial.meta.loaded=false;
  const state=reactive({...initial,loading:false,loadError:"",configurationRevisions:{},workingCount:0,...idleOperationState(),collectionStatus:{},collectionErrors:{}});
  let lifecycle=0;
  let raw=emptyBundle(state.meta.companyId);
  const pendingKeys=new Map();
  const inflight=new Map();
  const collectionTickets=new Map();
  async function acceptRows(resource,rows) {
    const grouped={};
    for(const row of rows) {
      const name=row.resource || LIST_COLLECTIONS[resource];
      if(name)(grouped[name] ||= []).push(row);
    }
    for(const [name,entries] of Object.entries(grouped)) {
      const cache=new Map((raw[name]||[]).map(row=>[String(row.id),row]));
      for(const row of entries)cache.set(String(row.id),row);
      raw[name]=[...cache.values()];
    }
    rebuildState(state.meta.companyId);
  }
  const paged=createPagedQueries({api,reactive,company:()=>state.meta.companyId,generation:()=>lifecycle,
    accept:acceptRows});
  const ledgerSourceCache=new Map();
  const candidateRequests=new Map();
  async function load(companyId=state.meta.companyId || "all", requests=null, target="all", options={}) {
    if(target && typeof target==="object" && !Array.isArray(target)) {
      if(!target.kind) throw new Error('刷新通知缺少业务类型，请重新加载');
      return trackExternalRefresh(context,requests,target,refreshAfterMutation);
    }
    companyId=String(companyId || "all");
    if (companyId!==state.meta.companyId) {
      lifecycle+=1;
      paged.clear();
      pendingKeys.clear();
      const next=adaptWarehouseBundle({companyId});next.meta.loaded=false;
      inflight.clear();
      collectionTickets.clear();
      ledgerSourceCache.clear();
      raw=emptyBundle(companyId);
      Object.assign(state,next,{configurationRevisions:{},workingCount:0,...idleOperationState(),collectionStatus:{},collectionErrors:{}});
    }
    const currentLifecycle=lifecycle;
    state.activePage=typeof target==="string" && PAGE_DATA[target] ? target : state.activePage;
    const names=Array.isArray(target) ? target : DOMAIN_DATA[target] || PAGE_DATA[target] || [target];
    const unique=[...new Set([...names, ...(names.includes('materials') && companyId !== 'all' ? ['materialCompanyProfiles'] : [])])];
    const toLoad=unique.filter(name=>options.force || state.collectionStatus[name]!=="loaded");
    if (!toLoad.length) return state;
    state.loading=true;
    state.loadError="";
    let snapshotApplied = false;
    try {
      const bundle={companyId};
      const revisions={};
      // Only sibling snapshots in this mutation share reads. Later loads and
      // other company scopes always issue their own requests.
      const read=(path,fetch)=>{
        if(!requests)return fetch();
        const key=JSON.stringify([companyId,path]);
        if(!requests.has(key))requests.set(key,Promise.resolve().then(fetch));
        return requests.get(key);
      };
      bundle.configuration={};
      const results = await Promise.allSettled(toLoad.map(async name=>{
        const key=JSON.stringify([companyId,name]);
        if(!options.force && inflight.has(key)) { await inflight.get(key); return; }
        const fetch=async()=>{
          if(COLLECTIONS[name]) return fetchAll(api,COLLECTIONS[name],['companies','materials','materialTree','materialCategoryNodes'].includes(name) ? {} : {companyId});
          if(CONFIG[name]) return api.list(`configuration/${CONFIG[name]}`,{companyId});
          if(name==="overview" && api.overview) return api.overview({companyId});
          return [];
        };
        const request=read(COLLECTIONS[name] || CONFIG_KEYS[name] || name,fetch);
        state.collectionStatus[name]="loading";
        state.collectionErrors[name]="";
        const ticket=(collectionTickets.get(key)||0)+1;
        collectionTickets.set(key,ticket);
        const operation=Promise.resolve(request).then(value=>{
          if(currentLifecycle===lifecycle && companyId===state.meta.companyId && collectionTickets.get(key)===ticket) storeCollection(name,value);
          return value;
        }).catch(error=>{
          if(currentLifecycle===lifecycle && collectionTickets.get(key)===ticket) { state.collectionStatus[name]="error"; state.collectionErrors[name]=error.message; }
          throw error;
        }).finally(()=>{if(inflight.get(key)===operation)inflight.delete(key);});
        inflight.set(key,operation);
        try {
          await operation;
        } catch(error) {
          if(currentLifecycle===lifecycle && collectionTickets.get(key)===ticket) { state.collectionStatus[name]="error"; state.collectionErrors[name]=error.message; }
          throw error;
        }
      }));
      const failure = results.find(result => result.status === 'rejected');
      if (failure) throw failure.reason;
      if(currentLifecycle!==lifecycle)return;
      state.meta.loaded=options.ready!==false && unique.every(name=>state.collectionStatus[name]==="loaded");
      rebuildState(companyId);
      snapshotApplied = true;
      return state;
    } catch (error) {
      if(currentLifecycle===lifecycle)state.loadError=error.message;
      throw error;
    } finally {
      if(currentLifecycle===lifecycle) {
        if(!snapshotApplied) rebuildState(companyId);
        state.loading=Object.values(state.collectionStatus).some(value=>value==="loading");
      }
    }
  }
  function storeCollection(name,value) {
    if(CONFIG[name]) {
      raw.configuration[name]=value.items||[];
      state.configurationRevisions[CONFIG[name]]=value.revision;
    } else if(name==="overview") {
      raw.overview=value;
      raw.businessDate=value.businessDate;
      state.serverOverview=value;
    } else raw[name]=value;
    state.collectionStatus[name]="loaded";
    state.collectionErrors[name]="";
  }
  function rebuildState(companyId) {
    const loaded=state.meta.loaded;
    const adapted=adaptWarehouseBundle(raw);
    options.onAdapt?.();
    adapted.meta.loaded=loaded;
    Object.assign(state,adapted);
    state.meta.companyId=companyId;
  }
  function clear() {
    lifecycle+=1;
    paged.clear();
    pendingKeys.clear();
    inflight.clear();
    collectionTickets.clear();
    ledgerSourceCache.clear();
    const next=adaptWarehouseBundle({});next.meta.loaded=false;
    raw=emptyBundle("all");
    Object.assign(state,next,{loading:false,loadError:"",configurationRevisions:{},workingCount:0,...idleOperationState(),collectionStatus:{},collectionErrors:{}});
  }
  const refreshAfterMutation=async(companyOrRequests, requestsOrScope, maybeScope)=>{
    // Mutation wrappers call this through the same three-argument shape as
    // the raw loader: (companyId, sharedRequests, mutationScope). Keep the
    // shorter (sharedRequests, mutationScope) form for existing callers.
    const requests = maybeScope === undefined ? companyOrRequests : requestsOrScope;
    const scope = maybeScope === undefined ? (requestsOrScope || {}) : (maybeScope || {});
    const responseResource={inbound:'operations/inbound',outbound:'operations/outbound',transfer:'operations/transfers',
      count:'operations/counts',requisition:'operations/requisitions',purchaseReturn:'operations/purchase-returns',barcode:'master-data/barcode-labels'}[scope.kind]
      || (scope.kind==='stock' && scope.response?.item?.onHandQuantity!==undefined?'inventory/balances':null)
      || (scope.kind==='masterData'?{company:'master-data/companies',material:'master-data/materials',warehouse:'master-data/warehouses',location:'master-data/locations',barcodeRule:'master-data/barcode-rules'}[scope.args?.[0]]:null);
    if(responseResource)await acceptRows(responseResource,scope.response?.items || (scope.response?.item?[scope.response.item]:[]));
    await paged.refresh(resource=>{
      if(resource==='overview')return ['stock','inbound','outbound','transfer','count','requisition','purchaseReturn','masterData'].includes(scope.kind);
      if(scope.kind==='configuration')return false;
      if(scope.kind==='barcode')return resource==='master-data/barcode-labels';
      if(scope.kind==='masterData')return resource.startsWith('master-data/') || resource.startsWith('inventory/') || resource.startsWith('operations/movement-');
      return resource.startsWith('operations/') || resource.startsWith('inventory/');
    });
    const detailKind=scope.kind==='documentPrint'?scope.args?.[0]:scope.kind;
    const detailId=scope.kind==='documentPrint'?scope.args?.[1]:scope.args?.[0];
    if(api.detail && (detailKind!=='stock' || scope.response?.item?.onHandQuantity!==undefined) && ['stock','inbound','outbound','transfer','count','purchaseReturn','requisition'].includes(detailKind) && ['string','number'].includes(typeof detailId))
      await queries.ensureRecord(detailKind,detailId);
    const names=new Set();
    const byKind={
      stock:["balances","aging"], inbound:["inbound","purchaseOrders","productionTasks","outsourcedOrders","purchaseReturns","balances"],
      outbound:["outbound","salesRequests","productionTasks","balances"], transfer:["transfers","balances"], count:["counts","balances"],
      requisition:["requisitions","outbound","balances"], purchaseReturn:["purchaseReturns","outbound","inbound","balances"],
      masterData:["companies","warehouses","locations","materials","materialCompanyProfiles","materialCategoryNodes","barcodeRules","barcodeLabels"],
      configuration:["movementListFields","dashboardWidgets","parameters"],
      barcode:["barcodeLabels"],
    };
    const documentCollections={inbound:"inbound",outbound:"outbound",transfer:"transfers",requisition:"requisitions",purchaseReturn:"purchaseReturns"};
    const affected=scope.kind === "documentPrint"
      ? [documentCollections[scope.args?.[0]]].filter(Boolean)
      : byKind[scope.kind];
    if(affected) {
      for(const name of affected) if(["loaded","error"].includes(state.collectionStatus[name])) names.add(name);
    } else {
      for(const name of Object.keys(COLLECTIONS)) if(["loaded","error"].includes(state.collectionStatus[name])) names.add(name);
      for(const name of Object.keys(CONFIG)) if(["loaded","error"].includes(state.collectionStatus[name])) names.add(name);
    }
    if(["stock","inbound","outbound","transfer","count","requisition","purchaseReturn"].includes(scope.kind) && ["loaded","error"].includes(state.collectionStatus.overview)) names.add("overview");
    if(!names.size) return state;
    return load(undefined,requests,[...names],{force:true});
  };
  const context={state,api,load:refreshAfterMutation,afterMutation,businessReadOnly,pendingKeys,getGeneration:()=>lifecycle};
  const actions={...createBusinessActions(context),...createBatchOutboundActions(context),...createSettingsActions(context),...createReceivingActions(context),...createPrintingActions(context),...createProcurementActions(context),reloadData:()=>reloadOperationData(context)};
  const queries={
    page:paged.page, pageState:paged.slot, observePage:paged.observe, invalidatePage:paged.invalidate,
    exportAll:paged.exportAll,
    async transferCandidates(resource, companyId, params={}) {
      if (!['master-data/warehouses','master-data/locations','master-data/materials'].includes(resource) || !companyId || companyId==='all') throw new Error('请选择具体调入公司');
      const current=lifecycle;
      const response=await api.list(resource,{...params,companyId,pageSize:params.pageSize||50});
      if(current!==lifecycle)throw new Error('公司或登录身份已变化，请重新查询');
      // Target choices belong to the form, never to the current company's entity cache.
      const target={...state,meta:{...state.meta,companyId},warehouses:[],locations:[],materials:[]};
      return {...response,items:pageRows(target,resource,response.items||[])};
    },
    async options(resource,params={}) {
      const current=lifecycle;
      const response=await api.list(resource,{...params,companyId:state.meta.companyId});
      if(current!==lifecycle)throw new Error('公司或登录身份已变化，请重新查询');
      return response;
    },
    async reportSource(kind,id) {
      const resource={adjustment:'inventory/adjustments',initialImport:'inventory/initial-imports'}[kind];
      if(!resource || !id)throw new Error('报表原单类型或编号无效');
      const current=lifecycle;
      const response=await api.detail(resource,id,{companyId:state.meta.companyId});
      if(current!==lifecycle)throw new Error('公司或登录身份已变化，请重新打开');
      if(state.meta.companyId!=='all' && String(response.item.companyId)!==state.meta.companyId)throw new Error('记录不属于当前公司');
      return response.item;
    },
    async scanBarcode(text,warehouseId='') {
      const scope=lifecycle, bundle={companyId:state.meta.companyId,companies:raw.companies,warehouses:raw.warehouses};
      const paths=['master-data/materials','master-data/locations','master-data/barcode-labels','inventory/balances','operations/inbound','operations/outbound','operations/transfers','operations/counts'];
      const responses=await Promise.all(paths.map(resource=>api.list(resource,{companyId:state.meta.companyId,barcode:text,page:1,pageSize:200,...(resource==='inventory/balances'&&warehouseId?{warehouseId}:{})})));
      const companies=new Set();
      responses.forEach((response,index)=>{
        bundle[LIST_COLLECTIONS[paths[index]]]=response.items || [];
        for(const id of response.summary?.companyIds || [])companies.add(id);
      });
      if(companies.size>1)throw new Error('条码对应多个公司，请先选择公司或使用含公司编码的条码。');
      for(const label of bundle.barcodeLabels || []) {
        const resource={material:'master-data/materials',location:'master-data/locations'}[label.targetType];
        if(resource && label.targetId) {
          const response=await api.detail(resource,label.targetId);
          if(resource==='master-data/materials' || response.item.companyId===label.companyId)(bundle[LIST_COLLECTIONS[resource]] ||= []).push(response.item);
        }
        if(label.targetType==='lot' && label.targetId){
          const response=await api.list('inventory/balances',{companyId:label.companyId,lotId:label.targetId,pageSize:200,...(warehouseId?{warehouseId}:{})});
          bundle.balances.push(...response.items);
        }
      }
      if(scope!==lifecycle)throw new Error('公司或登录身份已变化，请重新扫码');
      for(const resource of paths)await acceptRows(resource,bundle[LIST_COLLECTIONS[resource]] || []);
      return scanBarcode(adaptWarehouseBundle(bundle),text,warehouseId);
    },
    async employees(params={}) {
      const current=lifecycle;
      const response=await api.list('directory/employees',params);
      if(current!==lifecycle)throw new Error('公司或登录身份已变化，请重新查询');
      return response;
    },
    async candidates(resource,params={}) {
      const current=lifecycle;
      const filters={...params,companyId:state.meta.companyId,pageSize:params.pageSize || 50};
      const key=JSON.stringify([current,resource,Object.entries(filters).sort(([a],[b])=>a.localeCompare(b))]);
      if(candidateRequests.has(key))return candidateRequests.get(key);
      const request=(async()=>{
        const response=await api.list(resource,filters);
        if(current!==lifecycle)throw new Error('公司或登录身份已变化，请重新查询');
        await acceptRows(resource,response.items || []);
        return {...response,items:pageRows(state,resource,response.items || [])};
      })();
      candidateRequests.set(key,request);
      try{return await request;}finally{if(candidateRequests.get(key)===request)candidateRequests.delete(key);}
    },
    async suggestions(resource,params={}) {
      const current=lifecycle;
      const filters={...params,companyId:state.meta.companyId,pageSize:params.pageSize || 50};
      const response=await api.candidates(resource,filters);
      if(current!==lifecycle)throw new Error('公司或登录身份已变化，请重新查询');
      return response;
    },
    async prepareSource(kind,id,{outgoing=false}={}) {
      const record=await queries.ensureRecord(kind,id);
      const ids=[...new Set([...(record.lines||[]),...(record.feedingLines||[])].map(row=>row.materialId).filter(Boolean))];
      for(let index=0;index<ids.length;index+=200)await queries.candidates('master-data/materials',{ids:ids.slice(index,index+200).join(','),pageSize:200});
      if(outgoing)await Promise.all(ids.map(materialId=>queries.candidates('inventory/balances',{materialId,pageSize:50})));
      if(outgoing && kind==='production')await queries.candidates('operations/requisitions',{productionTaskId:id,pageSize:50});
      return record;
    },
    async ensureRecord(kind,id) {
      const resources={inbound:'operations/inbound',outbound:'operations/outbound',transfer:'operations/transfers',count:'operations/counts',stock:'inventory/balances',purchaseReturn:'operations/purchase-returns',requisition:'operations/requisitions',purchase:'source-documents/purchase-orders',production:'source-documents/production-tasks',sales:'source-documents/sales-requests',outsourced:'source-documents/outsourced-orders'};
      const name={purchase:'purchaseOrders',production:'productionTasks',sales:'salesRequests',outsourced:'outsourcedOrders'}[kind] || LIST_COLLECTIONS[resources[kind]];
      if(!name || !id)throw new Error('记录类型或编号无效');
      const current=lifecycle;
      const response=await api.detail(resources[kind],id,{companyId:state.meta.companyId});
      if(current!==lifecycle)throw new Error('公司或登录身份已变化，请重新打开');
      const row=response.item;
      if(state.meta.companyId!=='all' && String(row.companyId)!==state.meta.companyId && !(kind==='transfer' && String(row.toCompanyId)===state.meta.companyId))throw new Error('记录不属于当前公司');
      raw[name]=[...(raw[name]||[]).filter(entry=>String(entry.id)!==String(id)),row];
      rebuildState(state.meta.companyId);
      return state[STATE_COLLECTIONS[name]||name]?.find(entry=>String(entry.id)===String(id));
    },
    async inventoryLedger(balanceId,{dateStart="",dateEnd=""}={}) {
      const balance=requireRow(state.stock,balanceId,"库存");
      const current=lifecycle;
      const rows=await fetchAll(api,"inventory/ledger",{
        companyId:state.meta.companyId,materialId:balance.materialId,lotId:balance.lotId,
        warehouseId:balance.warehouseId,locationId:balance.locationId,dateStart,dateEnd,
      });
      if(current!==lifecycle)throw Object.assign(new Error("公司或登录身份已变化，请重新查询库存流水"),{code:"SCOPE_CHANGED"});
      return rows;
    },
    async inventoryLedgerSource(entry) {
      const sources = [
        ["inboundOrderLineId", "inbound", "inbound"],
        ["outboundOrderLineId", "outbound", "outbound"],
        ["transferOrderLineId", "transfers", "transfer"],
        ["countLineId", "counts", "count"],
      ];
      const source = sources.find(([field]) => entry?.[field]);
      if (!source) return null;
      const [field, collection, kind] = source;
      const key = `${state.meta.companyId}:${field}:${entry[field]}`;
      if (ledgerSourceCache.has(key)) return ledgerSourceCache.get(key);
      const current = lifecycle;
      const resource=COLLECTIONS[collection];
      await queries.candidates(resource,{lineId:entry[field],page:1,pageSize:1});
      if (current !== lifecycle) throw Object.assign(new Error("公司或登录身份已变化，请重新查询库存流水"), { code: "SCOPE_CHANGED" });
      const record = (state[collection] || []).find((row) =>
        (row.items || []).some((line) => String(kind === "count" ? line.lineId : line.id) === String(entry[field])),
      );
      const result = record ? { kind, record } : null;
      ledgerSourceCache.set(key, result);
      return result;
    },
  };
  return {state,actions,queries,load,clear};
}
export { PAGE_DATA, DOMAIN_DATA };
