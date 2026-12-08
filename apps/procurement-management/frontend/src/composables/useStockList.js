import { computed, onScopeDispose, ref, watch } from 'vue';
import { useProcurementToast } from './useProcurementToast.js';

/** Page state and detail entities deliberately have separate lifetimes. */
export function useStockList({business,request,itemId,onPage}) {
  const result=ref(null),loading=ref(false),error=ref(''),detail=ref(null),detailError=ref('');
  const refreshing=ref(false),exporting=ref(false),clock=ref(Date.now());
  const feedback=useProcurementToast();
  let sequence=0,detailSequence=0,disposed=false,timer,polling=false,pinned=null,pinScope='';
  const key=computed(()=>JSON.stringify(request.value));
  async function load(latest=false){
    if(latest)pinned=null;
    const current=++sequence,fingerprint=key.value;
    if(!business.ready.value)return;
    loading.value=true;error.value='';
    try{
      const {page,...scope}=request.value;
      const currentScope=JSON.stringify(scope);
      if(pinScope!==currentScope||page===1)pinned=null;
      let data;
      try {data=await business.queryStock({...request.value,snapshotId:pinned||'',filters:JSON.stringify(request.value.filters)});}
      catch(reason){if(reason.code!=='STOCK_SNAPSHOT_EXPIRED')throw reason;pinned=null;data=await business.queryStock({...request.value,filters:JSON.stringify(request.value.filters)});}
      if(disposed||current!==sequence||key.value!==fingerprint)return;
      pinned=data.snapshotId;pinScope=currentScope;
      if(!Array.isArray(data.results))throw new Error('库存分页响应不完整，请重试。');
      result.value=data;
      if(data.page!==request.value.page)onPage({page:data.page},true);
    }catch(reason){if(current===sequence&&!disposed)error.value=reason.message||'库存读取失败';}
    finally{if(current===sequence)loading.value=false;}
  }
  watch([key,()=>business.ready.value],()=>{sequence++;clearTimeout(timer);timer=setTimeout(()=>void load(),120);},{immediate:true});
  watch(()=>request.value.identity,()=>{result.value=null;detail.value=null;error.value='';},{flush:'sync'});
  watch(()=>business.listRevision.value,()=>{void load();});
  async function loadDetail(){
    const current=++detailSequence,id=itemId.value,ledger=request.value.ledgerId;
    detail.value=null;detailError.value='';
    if(!id?.startsWith('warehouse:')||!business.ready.value)return;
    try{
      const data=await business.stockDetail(id,ledger);
      if(!disposed&&current===detailSequence)detail.value=data.item;
    }catch(reason){if(current===detailSequence)detailError.value=reason.message||'物料详情读取失败';}
  }
  watch([itemId,()=>request.value.ledgerId,()=>business.ready.value],()=>void loadDetail(),{immediate:true});
  watch([()=>result.value?.snapshotId,()=>business.listRevision.value],()=>{if(itemId.value)void loadDetail();});
  async function refresh(){
    if(refreshing.value)return;
    refreshing.value=true;pinned=null;
    try{const response=await business.refreshStock();if(result.value)result.value={...result.value,refresh:response.refresh};await load();}
    catch(reason){error.value=reason.message||'刷新请求失败';}
    finally{refreshing.value=false;}
  }
  async function exportRows(){
    if(exporting.value)return;
    exporting.value=true;
    try{
      const blob=await business.exportStock({...request.value,snapshotId:pinned||'',filters:JSON.stringify(request.value.filters)});
      if(disposed)return;
      const url=URL.createObjectURL(blob),anchor=document.createElement('a');
      anchor.href=url;anchor.download='库存概览.csv';anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(reason){feedback.error(reason.message||'导出失败，请重试。');}
    finally{exporting.value=false;}
  }
  const interval=setInterval(()=>{
    clock.value=Date.now();
    const active=['queued','running'].includes(result.value?.refresh?.status);
    // Poll while a requested refresh runs; otherwise check the completed generation every minute.
    if(!polling&&!loading.value&&(active||clock.value%60000<2500)){
      polling=true;void load(true).finally(()=>{polling=false;});
    }
  },2000);
  onScopeDispose(()=>{disposed=true;sequence++;detailSequence++;clearTimeout(timer);clearInterval(interval);});
  return {result,loading,error,detail,detailError,load,loadDetail,refresh,exportRows,exporting,
    stale:computed(()=>Boolean(result.value?.asOf)&&clock.value-Date.parse(result.value.asOf)>180000),
    running:computed(()=>refreshing.value||['queued','running'].includes(result.value?.refresh?.status))};
}
