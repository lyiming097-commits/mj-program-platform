import {computed,onBeforeUnmount,reactive,ref,watch} from 'vue';
import {manualBatchCreation} from '../data/batchOutbound/catalog.js';

export function useOutboundBatchCandidates({state,queries,type,stage,enabled,trackRefresh=false,scope=ref({})}) {
  const page=ref(1),pageSize=ref(50),selected=ref([]),rows=ref([]),loading=ref(false),error=ref(''),loaded=ref(false),total=ref(0);
  const draft=reactive({q:'',dateStart:'',dateEnd:''}),filters=ref({...draft});
  let ticket=0;
  const queryRevision=ref(0);
  const current=computed(()=>[state.meta.companyId,type.value,stage.value,page.value,pageSize.value,JSON.stringify(filters.value),JSON.stringify(scope.value),queryRevision.value].join('|'));
  const slotName=computed(()=>`outbound-batch:${current.value}`);
  const result=computed(()=>trackRefresh?queries.pageState(slotName.value):null);
  let unobserve=()=>{};
  watch([current,enabled],()=>{
    unobserve();
    unobserve=trackRefresh&&enabled.value&&type.value&&stage.value&&!manualBatchCreation(type.value,stage.value)
      ?queries.observePage(slotName.value):()=>{};
  },{immediate:true,flush:'sync'});
  watch(()=>[result.value?.ticket,result.value?.loading,result.value?.error,result.value?.hasResult],()=>{
    const saved=result.value;
    if(!saved||!enabled.value||manualBatchCreation(type.value,stage.value))return;
    loading.value=saved.loading;error.value=saved.error;loaded.value=saved.hasResult;
    if(saved.hasResult&&!saved.loading&&!saved.error){
      rows.value=saved.items||[];total.value=saved.pagination.total;
      selected.value=selected.value.filter(key=>rows.value.some(row=>row.recordKey===key&&row.canWork));
      page.value=saved.pagination.page;
    }
  });
  const params=()=>({...scope.value,type:type.value,stage:stage.value,page:page.value,pageSize:pageSize.value,...Object.fromEntries(Object.entries(filters.value).filter(([,value])=>value))});
  async function reload() {
    const request=++ticket,scope=current.value;
    error.value='';
    if(!enabled.value||!type.value||!stage.value||manualBatchCreation(type.value,stage.value)) {rows.value=[];total.value=0;loading.value=false;return;}
    loading.value=true;
    try {
      const response=trackRefresh
        ?await queries.page(slotName.value,'operations/outbound-batches/candidates',params(),{force:true})
        :await queries.options('operations/outbound-batches/candidates',params());
      if(request!==ticket||scope!==current.value)return;
      if(!response)return;
      rows.value=response.items||[];total.value=response.pagination.total;loaded.value=true;
      selected.value=selected.value.filter(key=>rows.value.some(row=>row.recordKey===key&&row.canWork));
      page.value=response.pagination.page;
    } catch(reason) {if(request===ticket){error.value=reason.message||'候选单据加载失败';}}
    finally {if(request===ticket)loading.value=false;}
  }
  watch([()=>state.meta.companyId,type,stage,pageSize,scope],()=>{page.value=1;selected.value=[];},{flush:'sync'});
  watch([current,enabled],()=>{selected.value=[];rows.value=[];loaded.value=false;void reload();},{immediate:true});
  const selectedRows=computed(()=>rows.value.filter(row=>selected.value.includes(row.recordKey)&&row.canWork));
  function toggle(row,checked) {
    if(loading.value||!row.canWork)return;
    selected.value=checked?[...new Set([...selected.value,row.recordKey])]:selected.value.filter(key=>key!==row.recordKey);
  }
  function selectAll(checked) {selected.value=checked?rows.value.filter(row=>row.canWork).map(row=>row.recordKey):[];}
  function apply() {
    if(draft.dateStart&&draft.dateEnd&&draft.dateStart>draft.dateEnd){error.value='开始日期不能晚于结束日期';return;}
    filters.value={...draft};selected.value=[];page.value=1;queryRevision.value+=1;
  }
  function reset() {Object.assign(draft,{q:'',dateStart:'',dateEnd:''});apply();}
  async function latestSelection(chosen=selectedRows.value) {
    const scope=current.value;
    if(!chosen.length)throw new Error('请先选择本阶段可办理的单据');
    const response=await queries.options('operations/outbound-batches/candidates',{type:type.value,stage:stage.value,
      ids:chosen.map(row=>row.id).join(','),pageSize:200});
    if(scope!==current.value||!enabled.value)throw new Error('查询范围已变化，请重新选择单据');
    const latest=new Map(response.items.map(row=>[row.recordKey,row]));
    if(chosen.some(row=>!latest.get(row.recordKey)?.canWork||String(latest.get(row.recordKey).version)!==String(row.version))) {
      await reload();throw new Error('所选单据状态或版本已变化，请核对刷新后的列表并重新选择');
    }
    return chosen.map(row=>latest.get(row.recordKey));
  }
  onBeforeUnmount(()=>{ticket+=1;unobserve();});
  return {page,pageSize,selected,rows,loading,error,loaded,total,draft,selectedRows,toggle,selectAll,apply,reset,reload,latestSelection};
}
