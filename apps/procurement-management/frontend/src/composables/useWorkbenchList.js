import { computed, onScopeDispose, ref, toValue, watch } from 'vue';
import { useProcurementBusiness } from './procurement-business.js';
import { useProcurementToast } from './useProcurementToast.js';
import { workbenchQueryKeys } from '../data/workbench-query.js';

export function urlObject(search,key) {
  try { const value=JSON.parse(new URLSearchParams(search).get(key)||'{}');return value&&!Array.isArray(value)&&typeof value==='object'?value:{}; }
  catch { return {}; }
}
export function useWorkbenchList({state, mode, search, query, table, viewId, onPage}) {
  const business=useProcurementBusiness(),feedback=useProcurementToast();
  const result=ref(null),loading=ref(false),error=ref(''),exporting=ref(false);
  let timer,sequence=0,disposed=false;
  const request=computed(()=>{
    const params=new URLSearchParams(toValue(search));
    const size=Number(params.get('pageSize'));
    return {mode,ledgerId:state.value.context.account==='all'?null:state.value.context.account||null,
      page:(Math.max(1,Number(params.get('page'))||1)),pageSize:([20,50,100].includes(size)?size:20),
      workflowTab:params.get('workflowTab')||'all',q:toValue(query)||'',
      ...((mode==='workflow')&&['pending','purchase'].includes(params.get('workflowTab'))?{workflowGrouping:'owner_product'}:{}),
      filters:mode==='workflow'?urlObject(toValue(search),'workflowFilters'):{},
      table:toValue(table)||{},viewId:toValue(viewId)||'',timeZone:Intl.DateTimeFormat().resolvedOptions().timeZone};
  });
  const keys=computed(()=>workbenchQueryKeys(request.value));
  const accountScope=computed(()=>`${state.value.server?.access?.userId}:${state.value.context.account}`);
  const scope=computed(()=>`${accountScope.value}:${state.value.server?.dataRevision||0}`);
  watch(accountScope,()=>{result.value=null;error.value='';},{flush:'sync'});
  async function refresh({keepExisting=false}={}){
    clearTimeout(timer);
    const current=++sequence,key=scope.value,body=JSON.parse(JSON.stringify(request.value));
    if(!business.ready.value||!state.value.context.account){result.value=null;loading.value=false;error.value='';return;}
    loading.value=!keepExisting||!result.value;error.value='';
    const fingerprint=keys.value.query;
    const active=()=>!disposed&&current===sequence&&scope.value===key&&keys.value.query===fingerprint;
    try{
      let data=await business.queryWorkbench(body);
      if(!active())return;
      if(!Array.isArray(data.items))throw new Error('列表响应不完整，请重试。');
      if(body.workflowGrouping&&data.workflowGrouping!==body.workflowGrouping)throw new Error('后端待发布：负责人和产品分组尚未接通。');
      
      result.value=data;
      if((data.page!==body.page))onPage?.({page:data.page},true);
    }catch(reason){if(active()){error.value=body.workflowGrouping&&/workflowGrouping/.test(`${reason.message} ${JSON.stringify(reason.data||{})}`)?'后端待发布：负责人和产品分组尚未接通。':reason.message||'列表加载失败，请重试。';}}
    finally{if(active())loading.value=false;}
  }
  // Detail/cache changes never alter the current page or trigger global reads.
  watch([()=>scope.value,()=>keys.value.query,()=>keys.value.nonText,()=>keys.value.text,()=>business.ready.value,()=>business.listRevision.value],(next,previous=[])=>{
    sequence++;clearTimeout(timer);
    if(!business.ready.value||!state.value.context.account){result.value=null;loading.value=false;error.value='';return;}
    const textOnly=next[0]===previous[0]&&next[2]===previous[2]&&next[4]===previous[4]&&next[5]===previous[5]&&next[3]!==previous[3];
    loading.value=true;
    if(textOnly)timer=setTimeout(()=>void refresh(),300);
    else void refresh();
  },{immediate:true});
  const optionProviders=new Map();
  function options(field){
    if(!optionProviders.has(field))optionProviders.set(field,async({q='',page=1}={})=>{
      const started=scope.value;
      const data=await business.filterOptions({...request.value,field,optionQuery:q,optionPage:page});
      if(started!==scope.value)throw new Error('账套已切换，请重新打开筛选。');
      return {...data,pagination:{page:data.page,pageSize:data.pageSize,total:data.total}};
    });
    return optionProviders.get(field);
  }
  async function exportRows(columns,name){
    if(exporting.value)return;
    exporting.value=true;
    const started=scope.value;
    try{
      const blob=await business.exportWorkbench({...request.value,columns:columns.map(column=>column.key)});
      if(started!==scope.value||disposed)return;
      const url=URL.createObjectURL(blob),anchor=document.createElement('a');
      anchor.href=url;anchor.download=`${name}.csv`;anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(reason){feedback.error(reason.message||'导出失败，请重试。');}
    finally{exporting.value=false;}
  }
  onScopeDispose(()=>{disposed=true;sequence++;clearTimeout(timer);});
  return {result,loading,error,refresh,options,exportRows,exporting,request,
    rows:computed(()=>result.value?.items||[]),fetchKey:computed(()=>`${scope.value}:${mode}:${request.value.workflowTab}:${request.value.workflowGrouping||''}`)};
}
