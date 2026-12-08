import {computed,ref,watch} from 'vue';
import {INBOUND_BATCH_TYPES,BATCH_STAGES,batchSourceEligibility,batchRecordEligibility,sourceBatchDraft,sourceForBatch,validateBatchSize} from '@/data/batchInbound.js';
import {retainSelection} from '@/data/batchReceiving.js';
import {loadDefaultLocations} from '@/data/formWorkspace.js';

export function useInboundBatch({kind,tab,view,state,queries,list,rows,records,interaction,feedback}){
  const selectedSources=ref([]),selectedReceipts=ref([]),batchMode=ref(''),batchDialog=ref(null),batchEntries=ref([]);
  const requestedType=ref(''),stage=ref('quality');
  const type=computed(()=>['purchase','production','outsourced'].includes(tab.value)?tab.value:requestedType.value);
  const types=computed(()=>tab.value==='other'?INBOUND_BATCH_TYPES.filter(row=>['return','other'].includes(row.value)):INBOUND_BATCH_TYPES);
  const stages=computed(()=>BATCH_STAGES.filter(row=>type.value==='purchase'?row.value!=='verify-arrival':row.value!=='quality'));
  const enabled=computed(()=>kind.value==='inbound'&&view.value!=='returns');
  const sourceEligibility=row=>batchSourceEligibility(state,type.value,row);
  const receiptEligibility=row=>batchRecordEligibility(state,type.value,stage.value,row);
  const batchSources=computed(()=>rows.value.filter(row=>row.sourceType===type.value&&selectedSources.value.includes(row.id)));
  const batchReceipts=computed(()=>records.value.filter(row=>selectedReceipts.value.includes(row.id)));
  const batchCanWork=computed(()=>view.value==='sources'?batchSources.value.length>0&&batchSources.value.every(row=>sourceEligibility(row).canWork):batchReceipts.value.length>0&&batchReceipts.value.every(row=>receiptEligibility(row).canWork));
  const batchDisabledReason=computed(()=>{
    if(state.meta.companyId==='all')return '全部公司仅供查看，请先选择具体公司';
    if(list.result.value.loading)return '正在加载列表，请稍候';
    if(!type.value)return '请先选择一种入库类型，同批仅处理同一种类型';
    const entries=view.value==='sources'?batchSources.value:batchReceipts.value;
    if(!entries.length)return '请先勾选本批需要办理的同类型单据';
    const check=view.value==='sources'?sourceEligibility:receiptEligibility;
    const blocked=entries.find(row=>!check(row).canWork);
    return blocked ? `${blocked.number}：${check(blocked).disabledReason}` : '';
  });
  function clear(){selectedSources.value=[];selectedReceipts.value=[];}
  watch([tab,view,kind,()=>state.meta.companyId,list.page,list.pageSize],clear);
  watch(tab,value=>{requestedType.value=value==='other'?'other':'';});
  watch(type,()=>{stage.value=type.value==='purchase'?'quality':type.value==='other'?'verify-arrival':'putaway';clear();});
  watch(stage,clear);
  watch([rows,records],()=>{
    selectedSources.value=retainSelection(selectedSources.value,rows.value.filter(row=>sourceEligibility(row).canWork));
    selectedReceipts.value=retainSelection(selectedReceipts.value,records.value.filter(row=>receiptEligibility(row).canWork));
  });
  function selectAll(checked){
    const sourceView=view.value==='sources';
    const eligible=(sourceView?rows.value:records.value).filter(row=>(sourceView?sourceEligibility:receiptEligibility)(row).canWork);
    (sourceView?selectedSources:selectedReceipts).value=checked?eligible.map(row=>row.id):[];
  }
  async function openBatch(mode){
    if(!state.meta.companyId||state.meta.companyId==='all'){feedback.warning('请先选择具体公司');return;}
    if(state.workingCount){feedback.info('正在处理另一项操作，请稍后再试');return;}
    if(!type.value){feedback.warning('请先选择本批入库类型');return;}
    if(['other','return'].includes(mode)){batchMode.value=mode;return;}
    if(list.result.value.loading){feedback.info('列表正在加载，请稍后再试');return;}
    const entries=mode==='receipt'?batchSources.value:batchReceipts.value;
    const limit=validateBatchSize(entries);if(limit){feedback.warning(limit);return;}
    const check=mode==='receipt'?sourceEligibility:receiptEligibility;
    const blocked=entries.find(row=>!check(row).canWork);
    if(blocked){feedback.warning(`${blocked.number}：${check(blocked).disabledReason}`);return;}
    interaction.setBusy('batch-load',true);
    try{
      for(const row of entries)await queries.ensureRecord(mode==='receipt'?type.value:'inbound',row.id);
      const materialIds=[...new Set(entries.flatMap(row=>(row.items||row.lines||[]).map(line=>line.materialId)))];
      for(let index=0;index<materialIds.length;index+=200)await queries.candidates('master-data/materials',{ids:materialIds.slice(index,index+200).join(','),pageSize:200});
      const warehouses=mode==='receipt'?sourceBatchDraft(state,type.value,entries).flatMap(row=>row.lines.map(line=>line.warehouse)):entries.map(row=>row.warehouseId);
      await loadDefaultLocations({state,queries},warehouses);
      const latest=entries.map(row=>mode==='receipt'?{...sourceForBatch(state,type.value,row.id),sourceType:type.value}:state.inbound.find(doc=>doc.id===row.id));
      const stale=latest.find((row,index)=>!row||!check(row).canWork||(mode==='receipt'?String(row.revision)!==String(entries[index].revision):row.version!==entries[index].version));
      if(stale||latest.some(row=>!row)){feedback.warning('所选单据已变化，请在刷新后的列表中重新选择');clear();return;}
      batchEntries.value=JSON.parse(JSON.stringify(latest));batchMode.value=mode;
    }catch(error){feedback.error(error.message||'批量数据加载失败');}
    finally{interaction.setBusy('batch-load',false);}
  }
  return {selectedSources,selectedReceipts,batchMode,batchDialog,batchEntries,batchEnabled:enabled,batchType:type,requestedType,batchTypes:types,batchStage:stage,batchStages:stages,
    sourceEligibility,receiptEligibility,batchCanWork,batchDisabledReason,selectAll,openBatch,clearBatchSelection:clear};
}
