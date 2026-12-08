import { ref, watch } from 'vue';

/** Direct task/purchase URLs load independently from the visible list page. */
export function useTaskWorkspaceReads({business,params,state}) {
  const detailLoading=ref(false),detailError=ref(''),purchaseError=ref('');
  let ticket=0;
  async function loadDetail(){
    const id=params.value.get('task'),account=state.value.context.account,current=++ticket;
    detailError.value='';
    if(!id){detailLoading.value=false;return;}
    detailLoading.value=true;
    try{await business.ensureTask(id,true);}
    catch(error){if(current===ticket&&account===state.value.context.account)detailError.value=error.message||'任务详情读取失败';}
    finally{if(current===ticket)detailLoading.value=false;}
  }
  watch([()=>params.value.get('task'),()=>state.value.context.account],()=>{void loadDetail();},{immediate:true});
  watch([()=>params.value.get('purchase'),()=>state.value.context.account],async([id,account])=>{
    purchaseError.value='';if(!id)return;
    try{await business.ensurePurchase(id);}
    catch(error){if(id===params.value.get('purchase')&&account===state.value.context.account)purchaseError.value=error.message;}
  },{immediate:true});
  return {detailLoading,detailError,purchaseError,loadDetail};
}
