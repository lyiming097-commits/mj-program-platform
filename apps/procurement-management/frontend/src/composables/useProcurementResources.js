import { computed, ref } from 'vue';
import { serverState } from '../data/server/state.js';
import { applyCommandRefresh } from '../data/server/command-refresh.js';
import { projectPurchases } from '../data/server/purchases.js';
import { projectInventory } from '../data/server/inventory.js';

/** Resource readiness is independent of the current list page and detail cache. */
export function useProcurementResources({state,gateway,scope}) {
  const resources=ref({});
  const pending=new Map();
  function reset(){resources.value={};pending.clear();}
  async function load(key,read,apply,force=false){
    const started=scope();
    if(!force&&resources.value[key]?.status==='ready')return;
    if(pending.has(key))return pending.get(key);
    resources.value={...resources.value,[key]:{status:force&&resources.value[key]?.status==='ready'?'ready':'loading',refreshing:true,error:''}};
    const request=(async()=>{
      try{
        const data=await read();
        if(scope()!==started||pending.get(key)!==request)return;
        apply(data);
        resources.value={...resources.value,[key]:{status:'ready',error:''}};
      }catch(error){
        if(scope()===started&&pending.get(key)===request)resources.value={...resources.value,[key]:{status:'error',error:error.message||'数据加载失败'}};
        throw error;
      }finally{if(pending.get(key)===request)pending.delete(key);}
    })();
    pending.set(key,request);
    return request;
  }
  function invalidateTask(taskId){
    const keys=[`task:${taskId}`];
    if(pending.has('full'))keys.push('full');
    const remaining={...resources.value};
    for(const key of keys){
      pending.delete(key);
      delete remaining[key];
    }
    resources.value=remaining;
  }
  const ensureReferences=()=>load('references',gateway.loadReferences,data=>{
    const server={...state.value.server,...data};
    state.value=applyCommandRefresh({...state.value,server,context:{...state.value.context,userName:data.people.employees.find(person=>person.userId===server.access.userId)?.name||server.access.userId}},{tasks:server.tasks});
  });
  async function ensureTask(taskId,force=false){
    const started=scope();
    await ensureReferences();
    if(scope()!==started)return;
    return load(`task:${taskId}`,()=>gateway.loadTaskContext(taskId),data=>{
      const old=state.value,raw=old.server;
      const cached=raw.tasks.find(task=>task.id===taskId),incoming=data.tasks[0];
      if(cached&&BigInt(cached.version)>BigInt(incoming.version))return;
      const ids=new Set(data.purchases.map(order=>order.id));
      const purchases=raw.purchases.filter(order=>!order.allocations?.some(row=>row.taskId===taskId)||ids.has(order.id));
      const server={...raw,purchases,production:raw.production.filter(order=>order.taskId!==taskId)};
      const base={...old,server,purchases:projectPurchases(server)};
      const next=applyCommandRefresh(base,data);
      next.server={...next.server,previews:{...next.server.previews,...data.previews}};
      state.value=next;
    },force);
  }
  async function ensurePurchase(lineId,force=false){
    const started=scope();
    await ensureReferences();
    if(scope()!==started)return;
    return load(`purchase:${lineId}`,()=>gateway.loadPurchaseContext(lineId),data=>{state.value=applyCommandRefresh(state.value,data);},force);
  }
  const ensureInventory=(force=false)=>load('inventory',()=>gateway.loadInventory(state.value.server.access),data=>{
    const server={...state.value.server,...data};
    state.value={...state.value,server,inventory:'warehouseSummary' in data?projectInventory(server,state.value.context.account):state.value.inventory};
  },force);
  const ensureFullData=(force=false)=>load('full',gateway.loadFull,data=>{
    const old=state.value;
    const next=serverState(data,old,old.context.account);
    next.server={...next.server,businessSettings:old.server.businessSettings,settingsMeta:old.server.settingsMeta,
      settingsDirectories:old.server.settingsDirectories,settingsCatalog:old.server.settingsCatalog,
      workbenchSummary:old.server.workbenchSummary,dataRevision:old.server.dataRevision,itemsRevision:old.server.itemsRevision};
    next.modules=old.modules;
    state.value=next;
    resources.value={...resources.value,references:{status:'ready'},inventory:{status:'ready'}};
  },force);
  return {resources,fullResource:computed(()=>resources.value.full||{status:'idle',error:''}),resetResources:reset,invalidateTask,
    ensureReferences,ensureTask,ensurePurchase,ensureInventory,ensureFullData};
}
