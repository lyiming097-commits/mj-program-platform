<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { computed, nextTick, onScopeDispose, ref, watch } from 'vue';
import { loginSessionIdentityKey } from '@platform-ui/session-keepalive.js';
import { loadLoginSession, LOGIN_SESSION_CHANGE_EVENT } from '../../session.js';
import { returnControlsGateway as gateway } from '../../data/return-controls-gateway.js';
import { useProcurementBusiness } from '../../composables/procurement-business.js';
import { agreementStatus, downloadBlob } from '../../domain/supplier-relations.js';
import DataTable from '../procurement/DataTable.vue';
import WorkbenchPagination from '../procurement/WorkbenchPagination.vue';
const props=defineProps({search:String});const emit=defineEmits(['navigate','open']);
const business=useProcurementBusiness();const root=ref(null);let pendingFocus='';
function focusRecord(id){pendingFocus=id;const button=[...(root.value?.querySelectorAll('[data-return-control-id]')||[])].find(x=>x.dataset.returnControlId===id);if(button){button.focus({preventScroll:true});pendingFocus='';return true;}return false;}
const supported=computed(()=>business.state.value.server?.access?.features?.supplierReturnControls===true);
const query=computed(()=>new URLSearchParams(props.search||''));
const params=computed(()=>({page:Math.max(1,Number(query.value.get('returnPage'))||1),pageSize:[20,50,100].includes(Number(query.value.get('returnSize')))?Number(query.value.get('returnSize')):20,
  q:query.value.get('return_q')||'',status:query.value.get('returnStatus')||'open',...(query.value.get('returnSupplier')?{supplierId:query.value.get('returnSupplier')}:{}),...(query.value.get('returnOwner')?{ownerUserId:query.value.get('returnOwner')}:{}),...(query.value.get('returnCategory')?{category:query.value.get('returnCategory')}:{})}));
const result=ref(null), loading=ref(false), exporting=ref(false), error=ref(''), candidateError=ref(''), candidates=ref({suppliers:[],owners:[]});
const session=ref(loginSessionIdentityKey(loadLoginSession()));
const sessionChanged=()=>session.value=loginSessionIdentityKey(loadLoginSession());window.addEventListener(LOGIN_SESSION_CHANGE_EVENT,sessionChanged);
const identity=computed(()=>JSON.stringify([session.value,business.state.value.context?.userId]));
const key=computed(()=>JSON.stringify([identity.value,params.value,supported.value]));
const names=computed(()=>Object.fromEntries((business.state.value.server?.people?.employees||[]).map(x=>[x.userId,x.name])));
const columns=[['supplierName','供应商',210],['contactName','联系人',120],['contactPhone','联系方式',150],['itemName','物料名称',200],['itemCode','物料代码',155],['quantityLimit','约定返还数量',160],['mouldFee','模具费',120],['contractDate','合同签订时间',150],['attachments','合同附件',170],['ownerUserId','负责人',120],['currentQuantity','当前数量',150],['statisticsAt','统计时间',170],['basis','备注',240]].map(([key,label,width])=>({key,label,width}));
const filterDefinitions=computed(()=>Object.fromEntries(columns.map(x=>[x.key,x.key==='supplierName'?{type:'select',options:candidates.value.suppliers}:x.key==='ownerUserId'?{type:'select',options:candidates.value.owners}:{type:'none'}])));
function navigate(changes){const next=new URLSearchParams(props.search||'');for(const[k,v]of Object.entries(changes))v?next.set(k,v):next.delete(k);emit('navigate',`/procurement-management/supplier-relations/?${next}`);}
function pageChange(value){navigate({returnPage:String(value.page||1),...(value.pageSize?{returnSize:String(value.pageSize)}:{})});}
let controller,serial=0,exportController;
async function reload(){
  const ticket=++serial;controller?.abort();controller=new AbortController();const current=controller;
  if(!supported.value||business.ready?.value===false){loading.value=false;return;}
  loading.value=true;error.value='';candidateError.value='';
  const responses=await Promise.allSettled([gateway.list(params.value,{signal:current.signal}),gateway.options(params.value,{signal:current.signal})]);
  if(ticket!==serial||current.signal.aborted)return;
  if(responses[0].status==='fulfilled')result.value=responses[0].value;else error.value=responses[0].reason.message||'返还台账加载失败';
  if(responses[1].status==='fulfilled')candidates.value=responses[1].value;else candidateError.value='筛选候选读取失败，请刷新重试';
  loading.value=false;await nextTick();if(pendingFocus&&!query.value.get('returnControl'))focusRecord(pendingFocus);
}
async function exportRows(){if(exporting.value||!supported.value)return;const initial=identity.value;exporting.value=true;exportController=new AbortController();try{const blob=await gateway.export(params.value,{signal:exportController.signal});if(initial===identity.value)downloadBlob(blob,'返还管控.csv');}catch(cause){if(cause.name!=='AbortError')error.value=cause.message;}finally{exporting.value=false;}}
watch(identity,()=>{++serial;controller?.abort();exportController?.abort();result.value=null;candidates.value={suppliers:[],owners:[]};},{flush:'sync'});
watch([key,()=>business.ready?.value],reload,{immediate:true});
onScopeDispose(()=>{++serial;controller?.abort();exportController?.abort();window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT,sessionChanged);});
defineExpose({reload,loading,focusRecord,exportRows,exporting,exportAllowed:supported});
</script>
<template>
  <section ref="root" class="pm-return-directory" aria-label="返还管控台账">
    <p v-if="!supported" class="pm-inline-warning" role="status">返还管控需要配套后端更新，当前不可读取或办理。</p>
    <template v-else>
      <div class="pm-toolbar pm-return-filters">
        <label>搜索<input type="search" aria-label="搜索返还管控" :value="params.q" placeholder="供应商、物料名称或代码" @change="navigate({return_q:$event.target.value,returnPage:''})" @keydown.enter.prevent="navigate({return_q:$event.target.value,returnPage:''})"/></label>
        <label>记录范围<select aria-label="返还记录范围" :value="params.status" @change="navigate({returnStatus:$event.target.value,returnPage:''})"><option value="open">未关闭</option><option value="all">全部历史</option><option value="closed">已关闭</option></select></label>
        <label>分类<select aria-label="返还分类筛选" :value="params.category||''" @change="navigate({returnCategory:$event.target.value,returnPage:''})"><option value="">全部分类</option><option value="mould">模具费</option><option value="sample">打样费</option><option value="rebate">采购返利</option><option value="other">其他返还</option></select></label>
        <button type="button" class="pm-link-button" @click="navigate({return_q:'',returnPage:'',returnSupplier:'',returnOwner:'',returnCategory:'',returnStatus:''})">清空筛选</button>
      </div>
      <p v-if="error" class="pm-error" role="alert">{{error}} <button class="pm-link-button" type="button" @click="reload">重试</button></p>
      <p v-if="candidateError" class="pm-error" role="alert">{{candidateError}}</p>
      <DataTable :rows="error?[]:result?.items||[]" :columns="columns" :loading="loading" loading-variant="skeleton" label="返还管控" freeze-action action-label="操作" :filterable="true" :filters="{supplierName:params.supplierId||'',ownerUserId:params.ownerUserId||''}" :filter-definitions="filterDefinitions" @filter="navigate({[$event.key==='supplierName'?'returnSupplier':'returnOwner']:$event.value,returnPage:''})" @open="emit('open',$event)">
        <template #cell="{row,column,value}">
          <button v-if="column.key==='itemName'" class="pm-link-button" type="button" @click="emit('open',row)">{{value}}</button>
          <span v-else-if="column.key==='quantityLimit'">{{formatDecimal(value,row.conditionText)}}<small class="pm-return-subtext">{{agreementStatus(row.summaryStatus)}}</small></span>
          <span v-else-if="column.key==='currentQuantity'">{{formatDecimal(value,row.calculationStatus==='unlinked'?'待关联':'待核对')}} {{value!=null?row.unit:''}}</span>
          <span v-else-if="column.key==='attachments'">{{value.map(x=>x.filename).join('、')||'—'}}</span>
          <span v-else-if="column.key==='ownerUserId'">{{candidates.owners.find(x=>x.value===value)?.label||names[value]||value}}</span>
          <time v-else-if="column.key==='statisticsAt'" :datetime="value">{{new Date(value).toLocaleString('zh-CN',{hour12:false})}}</time>
          <span v-else :title="String(value??'')">{{value??'—'}}</span>
        </template>
        <template #action="{row}"><button type="button" class="pm-link-button" :data-return-control-id="row.id" @click="emit('open',row)">查看／办理</button></template>
      </DataTable>
      <WorkbenchPagination :result="result" :loading="loading" @change="pageChange"/>
    </template>
  </section>
</template>
<style scoped>
.pm-return-directory{display:flex;flex:1;min-width:0;min-height:0;flex-direction:column;overflow:hidden}.pm-return-filters{padding:8px 12px;flex-wrap:wrap}.pm-return-filters label{display:flex;gap:8px;align-items:center;font-size:12px}.pm-return-filters input,.pm-return-filters select{height:32px;max-width:240px}.pm-return-subtext{display:block;color:var(--pm-muted,#64748b);font-size:12px}.pm-return-directory :deep(.pm-table-region){flex:1;min-height:120px}
</style>
