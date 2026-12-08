import {computed,onBeforeUnmount,ref,watch} from 'vue';
import {batchStageOptions,manualBatchCreation} from '../data/batchOutbound/catalog.js';
import {outboundListKey,outboundListType,outboundListScope,outboundListCandidates,outboundBatchSizeReason} from '../data/batchOutbound/listSelection.js';

export function useOutboundListSelection({state,queries,tab,view,rows,loading,scope,enabled=ref(true)}) {
  const type=ref(''),stage=ref(''),selected=ref([]),candidates=ref([]),checking=ref(false),error=ref('');
  const actual=computed(()=>view.value==='records');
  const stages=computed(()=>batchStageOptions(type.value).filter(row=>!manualBatchCreation(type.value,row.value)&&!(actual.value&&row.value==='create')));
  const stageLabel=computed(()=>stages.value.find(row=>row.value===stage.value)?.label||'出库');
  const canCreate=computed(()=>['transfer','other'].includes(type.value));
  const matchingRows=computed(()=>rows.value.filter(row=>outboundListType(row,actual.value)===type.value&&!(actual.value&&type.value==='production')));
  let ticket=0;
  function clear(){selected.value=[];}
  watch([()=>state.meta.companyId,tab,view],()=>{
    clear();type.value=tab.value==='all'?'':tab.value;
  },{immediate:true,flush:'sync'});
  watch([type,view],()=>{
    stage.value=actual.value?(type.value==='transfer'?'arrive':'archive'):stages.value[0]?.value||'';
    if(!stages.value.some(row=>row.value===stage.value))stage.value=stages.value[0]?.value||'';
    clear();
  },{immediate:true,flush:'sync'});
  const current=computed(()=>JSON.stringify([enabled.value,state.meta.companyId,type.value,stage.value,view.value,scope.value,
    loading.value,matchingRows.value.map(row=>[outboundListKey(row),row.version||row.revision])]));
  async function reload() {
    const request=++ticket,signature=current.value;
    candidates.value=[];error.value='';checking.value=false;clear();
    if(!enabled.value||loading.value||!type.value||!stage.value||!matchingRows.value.length||state.meta.companyId==='all')return;
    checking.value=true;
    const context=outboundListScope(matchingRows.value,actual.value,stage.value);
    try {
      const items=[];
      for(let page=1;;page++) {
        const response=await queries.options('operations/outbound-batches/candidates',{
          ...context.params,type:type.value,stage:stage.value,page,pageSize:200,
        });
        if(request!==ticket||signature!==current.value)return;
        items.push(...response.items);
        if(!response.items.length||items.length>=response.pagination.total)break;
      }
      candidates.value=items;
    }catch(reason){if(request===ticket&&signature===current.value)error.value=reason.message||'办理条件加载失败，请重试';}
    finally{if(request===ticket)checking.value=false;}
  }
  watch(current,()=>{void reload();},{immediate:true});
  const scopeReason=computed(()=>{
    if(!state.meta.companyId||state.meta.companyId==='all')return '全部公司仅供查看，请先选择具体公司';
    if(state.companies.some(company=>company.id===state.meta.companyId&&company.status!=='启用'))return '所属公司已停用，不能办理业务';
    if(state.workingCount)return '正在处理另一项操作，请稍候';
    if(state.refreshRequired)return '业务已提交，需要重新加载后再办理';
    return '';
  });
  function eligibility(row) {
    let reason=scopeReason.value;
    if(!reason&&loading.value)reason='列表加载中，暂不能选择';
    if(!reason&&!type.value)reason='请先选择本批出库类型，同批仅处理同一种类型';
    if(!reason&&outboundListType(row,actual.value)!==type.value)reason='同一批只能处理一种出库类型';
    if(!reason&&actual.value&&type.value==='production')reason='实领记录仅供追溯，请从来源单选择原领料单办理后续阶段';
    if(!reason&&checking.value)reason='正在核对本阶段办理条件，请稍候';
    if(!reason&&error.value)reason='办理条件加载失败，请重试';
    if(!reason) {
      const matches=outboundListCandidates(row,candidates.value,actual.value);
      if(!matches.some(candidate=>candidate.canWork))reason=matches.find(candidate=>candidate.disabledReason)?.disabledReason||row.disabledReason||`当前单据没有可办理的${stageLabel.value}记录，请切换阶段或查看详情`;
    }
    return {canWork:!reason,disabledReason:reason};
  }
  const chosen=computed(()=>rows.value.filter(row=>selected.value.includes(outboundListKey(row))));
  const selectedCandidates=computed(()=>{
    const byKey=new Map();
    for(const row of chosen.value)for(const candidate of outboundListCandidates(row,candidates.value,actual.value)) {
      if(candidate.canWork)byKey.set(candidate.recordKey,candidate);
    }
    return [...byKey.values()];
  });
  const disabledReason=computed(()=>{
    if(scopeReason.value)return scopeReason.value;
    if(loading.value)return '正在加载列表，请稍候';
    if(!type.value||!stage.value)return '请先选择本批出库类型与办理阶段';
    if(checking.value)return '正在核对本阶段办理条件，请稍候';
    if(error.value)return '办理条件加载失败，请重试';
    if(!chosen.value.length)return '请先勾选本阶段可办理的同类型单据';
    const blocked=chosen.value.find(row=>!eligibility(row).canWork);
    if(blocked)return eligibility(blocked).disabledReason;
    return outboundBatchSizeReason(selectedCandidates.value);
  });
  function toggle(key) {
    const row=rows.value.find(entry=>outboundListKey(entry)===key);
    if(!row||!eligibility(row).canWork)return;
    selected.value=selected.value.includes(key)?selected.value.filter(value=>value!==key):[...selected.value,key];
  }
  function selectAll(checked) {
    selected.value=checked?rows.value.filter(row=>eligibility(row).canWork).map(outboundListKey):[];
  }
  function request(create=false) {
    if(create ? scopeReason.value||!canCreate.value : disabledReason.value)return null;
    return {type:type.value,stage:create?'create':stage.value,candidates:JSON.parse(JSON.stringify(create?[]:selectedCandidates.value))};
  }
  onBeforeUnmount(()=>{ticket++;});
  return {type,stage,stages,stageLabel,canCreate,selected,chosen,selectedCandidates,checking,error,disabledReason,scopeReason,
    key:outboundListKey,eligibility,toggle,selectAll,clear,reload,request,
    headerReason:computed(()=>!type.value?'请先选择本批出库类型':checking.value?'正在核对本阶段办理条件，请稍候':'')};
}
