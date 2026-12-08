import { computed, inject, onScopeDispose, ref, watch } from 'vue';
import { procurementBusinessKey } from './procurement-business.js';
import { useProcurementToast } from './useProcurementToast.js';
import { urlObject } from './useWorkbenchList.js';
import { followupRequest } from '../domain/purchase-followup-request.js';

/** Arrival pages are independent of full-module and detail entity caches. */
export function usePurchaseFollowupList(props, emit, {enabled=()=>true}={}) {
 const business=inject(procurementBusinessKey,null),feedback=useProcurementToast();
 const result=ref(null),loading=ref(false),error=ref(''),exporting=ref(false);
 const server=computed(()=>Boolean(props.state.server));
 const params=computed(()=>new URLSearchParams(props.urlSearch));
 const set=(patch,replace=false)=>emit('list-change',patch,replace);
 const field=(key,fallback)=>computed({get:()=>params.value.get(key)||fallback,set:value=>set({[key]:value,page:1})});
 const tab=computed({get:()=>request.value.status,set:value=>set({planStatus:value,page:1})}),scope=field('planScope','all'),group=field('planGroup',''),sort=field('planSort','risk');
 const filters=computed({get:()=>urlObject(props.urlSearch,'planFilters'),set:value=>set({planFilters:Object.values(value).some(v=>v!==''&&v!=null)?JSON.stringify(value):null,page:1})});
 const request=computed(()=>followupRequest(props.urlSearch,props.state.context.account,props.query||'',props.kind||'all'));
 const supported=computed(()=>!server.value||!props.kind||props.kind==='all'||props.state.server?.access?.features?.purchaseFollowupKinds===true);
 const compatibilityMessage=computed(()=>supported.value?'':'当前后端尚不支持按采购类型分流，请配套发布后端后再查看。');
 const identity=computed(()=>`${props.state.server?.access?.userId}:${props.state.context.account}:${props.kind||'all'}:${supported.value}:${props.state.server?.dataRevision||0}`);
 const key=computed(()=>JSON.stringify(request.value));
 const isText=([k,v])=>!['supplier','buyer','category','purpose'].includes(k)&&typeof v==='string';
 const nonText=computed(()=>JSON.stringify({...request.value,page:undefined,q:'',filters:Object.fromEntries(Object.entries(request.value.filters).filter(entry=>!isText(entry)))}));
 const textKey=computed(()=>JSON.stringify([request.value.q,Object.entries(request.value.filters).filter(isText)]));
 let sequence=0,timer,disposed=false;
 watch(identity,()=>{result.value=null;error.value='';sequence++;},{flush:'sync'});
 async function refresh(){
  if(!enabled()){loading.value=false;return;}
  clearTimeout(timer);const current=++sequence,fingerprint=key.value,scopeKey=identity.value;
  const active=()=>!disposed&&sequence===current&&key.value===fingerprint&&identity.value===scopeKey;
  if(!server.value||!business?.ready.value||!props.state.context.account){loading.value=false;return;}
  if(!supported.value){loading.value=false;return;}
  loading.value=true;error.value='';
  try{
   const data=await business.queryPurchaseFollowup(request.value);
   if(!active())return;
   if(!Array.isArray(data.items))throw new Error('到货列表响应不完整，请重试。');
   result.value=data;
   if(data.page!==request.value.page)set({page:data.page},true);
  }catch(reason){if(active())error.value=reason.message||'到货列表加载失败，请重试。';}
  finally{if(active())loading.value=false;}
 }
 watch([enabled,identity,key,nonText,textKey,()=>business?.ready.value,()=>business?.listRevision.value],(next,previous=[])=>{
  sequence++;clearTimeout(timer);
  if(!server.value)return;
  loading.value=true;
  if(next[0]===previous[0]&&next[1]===previous[1]&&next[3]===previous[3]&&next[4]!==previous[4]&&next[5]===previous[5]&&next[6]===previous[6])timer=setTimeout(refresh,300);
  else void refresh();
 },{immediate:true});
 const providers=new Map();
 function options(field){
  if(!providers.has(field))providers.set(field,async({q='',page=1}={})=>{
   if(!supported.value)throw new Error(compatibilityMessage.value);
   if(!props.state.context.account)return {items:[],total:0,page,pageSize:50,pagination:{page,pageSize:50,total:0}};
   const scopeKey=identity.value;
   const data=await business.purchaseFollowupOptions({...request.value,field,optionQuery:q,optionPage:page});
   if(scopeKey!==identity.value)throw new Error('账套已切换，请重新打开筛选。');
   return {...data,pagination:{page:data.page,pageSize:data.pageSize,total:data.total}};
  });
  return providers.get(field);
 }
 async function exportRows(columns){
  if(exporting.value)return;exporting.value=true;
  const scopeKey=identity.value;
  try{
   if(!supported.value)throw new Error(compatibilityMessage.value);
   if(!props.state.context.account)throw new Error('暂无启用账套，请先维护账套。');
   const blob=await business.exportPurchaseFollowup({...request.value,columns:columns.map(c=>c.key)});
   if(disposed||scopeKey!==identity.value)return;
   const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=props.kind==='outsource'?'委外跟进.csv':'采购计划.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(reason){feedback.error(reason.message||'导出失败，请重试。');}
  finally{exporting.value=false;}
 }
 onScopeDispose(()=>{disposed=true;sequence++;clearTimeout(timer);});
 return {server,result,rows:computed(()=>result.value?.items||[]),loading,error,supported,compatibilityMessage,refresh,options,exportRows,exporting,tab,scope,group,sort,filters,set,fetchKey:identity};
}
