<script setup>
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import {computed,reactive,ref,watch} from 'vue';
import WarehouseDialog from '@/components/common/WarehouseDialog.vue';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseSelectionHint from '@/components/common/WarehouseSelectionHint.vue';
import WarehouseDatePicker from '@/components/common/WarehouseDatePicker.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import BatchResult from './BatchResult.vue';
import {useWarehouseStore} from '@/data/warehouseStore.js';
import {currentOperatorName} from '@/data/currentOperator.js';
import {loadDefaultLocations} from '@/data/formWorkspace.js';
import {receivingLocations} from '@/data/productionReceiving.js';
import {creationBatchErrors,creationBatchPayload} from '@/data/batchInboundCreation.js';
import {quantityUnits} from '@/utils/quantities.js';
import {useBatchSubmission} from '@/composables/useBatchSubmission.js';
import {useDraftTransition} from '@/composables/useDraftTransition.js';
import {usePagedWarehouseList} from '@/composables/usePagedWarehouseList.js';
const props=defineProps({suspended:Boolean});
const emit=defineEmits(['close','saved','dirty-change','busy-change','open-record']);
const {state,actions,queries}=useWarehouseStore();
const draft=reactive({date:state.meta.businessDate,ownerName:currentOperatorName(),note:'',lines:[],confirmed:{}});
const snapshot=ref(JSON.stringify(draft)),confirmOpen=ref(false),loading=ref(false),loadError=ref(''),attempted=ref(false),created=ref([]);
const submission=useBatchSubmission(),{busy:submitting,uncertain,committed,error}=submission;
const busy=computed(()=>submitting.value||loading.value);
const leaveBlocked=computed(()=>submission.leaveBlocked.value||loading.value);
const dirty=computed(()=>uncertain.value||(!committed.value&&snapshot.value!==JSON.stringify(draft)));
const transition=useDraftTransition({dirty,busy:leaveBlocked,confirmOpen});
const queryDraft=ref(''),appliedQuery=ref('');
const list=usePagedWarehouseList('batch:return-issues','operations/movement-records',()=>({direction:'outbound',sourceType:'production',filters:{stockPosted:true,code:appliedQuery.value}}),{direction:()=> 'outbound'});
let ticket=0;
async function loadRows(records){
  if(dirty.value||uncertain.value||committed.value)return;
  const request=++ticket;loading.value=true;loadError.value='';
  try{
    const ids=[...new Set(records.flatMap(row=>row.items.map(line=>line.materialId)))];
    for(let index=0;index<ids.length;index+=200)await queries.candidates('master-data/materials',{ids:ids.slice(index,index+200).join(','),pageSize:200});
    await loadDefaultLocations({state,queries},records.map(row=>row.warehouseId));
    if(request!==ticket)return;
    draft.lines=records.flatMap(row=>row.items.map(line=>({...line,originalIssueLineId:line.id,originalDocumentId:row.id,number:row.number,
      selected:false,quantity:String(line.availableReturnQuantity??'0'),warehouseId:row.warehouseId,
      locationId:receivingLocations(state,row.warehouseId).find(location=>location.id===line.locationId)?.id||receivingLocations(state,row.warehouseId)[0]?.id||''})));
    snapshot.value=JSON.stringify(draft);
  }catch(reason){loadError.value=reason.message;}finally{if(request===ticket)loading.value=false;}
}
// Enriching material/location caches rebuilds adapted rows. Only a new page
// response should hydrate this draft, otherwise enrichment restarts itself.
watch(()=>list.result.value.loading?null:list.result.value.items,items=>{
  if(items&&list.result.value.hasResult)void loadRows(list.rows.value);
},{immediate:true});
const groups=computed(()=>{
  const map=new Map();
  for(const line of draft.lines.filter(row=>row.selected)){
    if(!map.has(line.originalDocumentId))map.set(line.originalDocumentId,{id:line.originalDocumentId,number:line.number,warehouseId:line.warehouseId,date:draft.date,ownerName:draft.ownerName,note:draft.note,confirmed:draft.confirmed[line.originalDocumentId],lines:[]});
    map.get(line.originalDocumentId).lines.push(line);
  }
  return [...map.values()];
});
const errors=computed(()=>attempted.value?creationBatchErrors(state,'return',groups.value):[]);
function reason(line){
  if(loading.value||list.result.value.loading)return '正在加载原领料记录';
  if(quantityUnits(line.availableReturnQuantity??'0')<=0n)return '没有剩余可退量（待上架退料也占用额度）';
  if(!receivingLocations(state,line.warehouseId).length)return '请为本行选择有有效库位的退料仓库';
  return '';
}
function changePage(key,value){transition.request(()=>{draft.lines=[];draft.confirmed={};snapshot.value=JSON.stringify(draft);list[key].value=value;});}
function queryOriginals(reset=false){transition.request(()=>{
  draft.lines=[];draft.confirmed={};snapshot.value=JSON.stringify(draft);
  if(reset)queryDraft.value='';
  const value=queryDraft.value.trim();
  if(value===appliedQuery.value)void list.reload();else appliedQuery.value=value;
});}
watch(dirty,value=>emit('dirty-change',value));watch(leaveBlocked,value=>emit('busy-change',value),{flush:'sync'});
function closeNow(){ticket++;emit('dirty-change',false);emit('close');}
function close(){if(uncertain.value)error.value='请求结果尚未确认，请原样重试核对后再关闭';transition.request(closeNow);}
async function submit(confirmation={}){attempted.value=true;const result=await submission.submit(()=>{if(creationBatchErrors(state,'return',groups.value).length)throw new Error('请修正以下单据或明细');return {...creationBatchPayload('return',groups.value),...confirmation};},actions.createInboundBatch);if(!result?.ok)return;created.value=result.records||[];emit('dirty-change',false);emit('saved',result);}
defineExpose({discardPendingChanges:()=>{if(leaveBlocked.value)return;transition.cancel();closeNow();}});
</script>
<template>
  <WarehouseDialog :requirements-readonly="committed" :validation-message="uncertain || committed ? '' : creationBatchErrors(state,'return',groups)[0]?.message || ''" :open="true" title="批量退料入库" subtitle="仅关联真实生产领料；按原领料单、仓库和库位分单，待上架数量占用可退额度" :busy="busy" :suspended="suspended||confirmOpen" :confirm-disabled="committed||state.meta.companyId==='all'||Boolean(loadError)" :confirm-disabled-reason="loadError || (state.meta.companyId === 'all' ? '全部公司仅供查看，请先选择具体公司' : (committed ? '本次操作已成功，请勿重复提交；数据未刷新时请重新加载' : ('请完成必填信息并选择可办理明细')))" confirm-text="登记本批退料" :confirmation="{ title: '确认登记本批退料吗？', message: '确认后将按原生产领料单和库位生成待上架退料记录。', confirmText: '确认登记退料' }" wide movement @close="close" @confirm="submit">
    <p v-if="error||loadError" class="wm-form-error" role="alert">{{ error||loadError }} <button v-if="loadError" type="button" class="wm-link-button" @click="loadRows(list.rows.value)">重新加载候选</button></p>
    <ul v-if="errors.length&&!committed" class="wm-form-error" role="alert"><li v-for="(row,index) in errors" :key="index">{{ row.message }}</li></ul>
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定；再次提交将使用同一令牌核对结果。</p>
    <BatchResult v-if="committed" :records="created" :source-count="groups.length" next="上架分配" @open-record="$emit('open-record',{kind:'inbound',record:$event})" />
    <WarehouseDisabledHint v-else :disabled="busy||uncertain" :reason="(busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))" region><fieldset  class="wm-batch-fields" :disabled="busy||uncertain">
      <div class="wm-movement-form-stack">
      <section class="wm-movement-form-card"><header><h3>批量退料信息</h3></header><div class="wm-form-grid"><label><WarehouseFieldLabel required>退料日期</WarehouseFieldLabel><WarehouseDatePicker required v-model="draft.date" aria-label="批量退料日期" /></label><label><WarehouseFieldLabel required>经办人</WarehouseFieldLabel><input aria-required="true" v-model="draft.ownerName" /></label></div></section>
      <section class="wm-movement-form-card"><header><h3>筛选原领料</h3></header><div class="wm-form-grid"><label><span>原领料物料代码</span><input v-model="queryDraft" type="search" aria-label="筛选原领料物料代码" @keydown.enter.prevent="queryOriginals()" /></label><div class="wm-batch-add"><button type="button" class="wm-secondary-button" @click="queryOriginals()">查询原领料</button><button type="button" class="wm-link-button" @click="queryOriginals(true)">重置原领料查询</button></div></div></section>
      <section class="wm-movement-form-card"><header><h3>原领料与退料明细</h3></header>
      <div class="wm-movement-flow-table"><table><thead><tr><th>选择</th><th>原领料单</th><th>物料 / 原批次</th><th>库存单位成本</th><th>剩余可退</th><th><WarehouseFieldLabel required>本次退料</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>退料仓库</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>库位</WarehouseFieldLabel></th></tr></thead><tbody>
        <tr v-for="line in draft.lines" :key="line.id"><td><WarehouseSelectionHint :reason="reason(line)" :label="`${line.code} 批量退料选择提示`"><input v-model="line.selected" type="checkbox" :disabled="Boolean(reason(line))" :aria-label="`选择退料 ${line.number} ${line.code}`" @change="draft.confirmed[line.originalDocumentId]=false" /></WarehouseSelectionHint></td><td>{{ line.number }}</td><td>{{ line.code }} · {{ line.name }} / {{ line.batch }}</td><td><WarehouseUnitCost :model-value="line.unitCost" :line="line" :disabled="!line.selected" readonly source="继承原领料批次成本" /></td><td>{{ line.availableReturnQuantity }}</td>
          <td><WarehouseDisabledHint  :disabled="!line.selected" :reason="'请先勾选本行明细'" :label="`${line.number} ${line.code} 退料数量`"><input :aria-required="line.selected" v-model="line.quantity" type="text" inputmode="decimal" :disabled="!line.selected" :aria-label="`${line.number} ${line.code} 退料数量`" @input="draft.confirmed[line.originalDocumentId]=false" /></WarehouseDisabledHint></td>
          <td><WarehouseEntitySelect :required="line.selected" v-model="line.warehouseId" resource="master-data/warehouses" :label="`${line.number} ${line.code} 退料仓库`" :unavailable="row=>row.status!=='在用'" @change="line.locationId='';draft.confirmed[line.originalDocumentId]=false" /></td>
          <td><WarehouseEntitySelect :required="line.selected" v-model="line.locationId" resource="master-data/locations" :filters="{warehouseId:line.warehouseId}" :disabled="!line.warehouseId" :disabled-reason="'请先选择本行仓库'" :label="`${line.number} ${line.code} 退料库位`" :unavailable="row=>!['在用','预警'].includes(row.status)" :display="row=>row.code" @change="draft.confirmed[line.originalDocumentId]=false" /></td>
        </tr><tr v-if="!draft.lines.length&&!loading"><td colspan="7" class="wm-table-empty">当前页没有可关联的实际生产领料</td></tr>
      </tbody></table></div>
      <WarehousePagination :request-key="list.result.value.ticket" :loaded="list.result.value.hasResult" :page="list.page.value" :page-size="list.pageSize.value" :total="list.result.value.pagination.total" :loading="list.result.value.loading" :error="list.result.value.error" :disabled="busy||uncertain" :disabled-reason="(busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))" @update:page="changePage('page',$event)" @update:page-size="changePage('pageSize',$event)" @retry="list.reload()" />
      </section>
      <section class="wm-movement-form-card"><header><h3>逐单核对与说明</h3></header>
      <label v-for="group in groups" :key="group.id" class="wm-batch-confirm"><input aria-required="true" v-model="draft.confirmed[group.id]" type="checkbox" :aria-label="`${group.number} 已核对退料`" /><WarehouseFieldLabel required>{{ group.number }} 已核对退料数量和位置</WarehouseFieldLabel></label>
      <label class="wm-form-field"><span>退料说明</span><textarea v-model="draft.note" /></label>
      </section>
      </div>
    </fieldset></WarehouseDisabledHint>
    <template v-if="committed" #footer><button type="button" class="wm-primary-button" @click="close">返回入库列表</button></template>
  </WarehouseDialog>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
