<script setup>
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import {computed,onBeforeUnmount,reactive,ref} from "vue";
import MovementDialog from "./MovementDialog.vue";
import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import {useCompanyWorkspace} from "@/composables/useCompanyWorkspace.js";
import {usePagedWarehouseList} from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import {salesEligibility} from '@/data/sourceAdmission.js';
import {useWarehouseConfirm} from '@/composables/useWarehouseConfirm.js';
import FinanceSnapshotDetails from './FinanceSnapshotDetails.vue';
const props=defineProps({open:Boolean,embedded:Boolean,footerTarget:Object,suspended:Boolean,record:Object});
const emit=defineEmits(["close","saved","open-record","dirty-change","busy-change"]);
const workspace=useCompanyWorkspace({...props,action:"sales-outbound"},emit),{state,actions,queries}=workspace;
const query=reactive({number:"",customer:"",approval:""}),applied=ref({});
const suggestionKey=computed(()=>JSON.stringify([state.meta.companyId,query]));
const suggestions=(field,params)=>queries.suggestions('operations/movement-sources',{...params,direction:'outbound',sourceType:'sales',candidateField:field,filters:{id:query.number,party:query.customer,currentApprovalStatus:query.approval}});
const selectedId=ref(props.record?.id||""),error=ref(""),busy=ref(false);
const confirmation=useWarehouseConfirm();
let disposed=false;
onBeforeUnmount(()=>{disposed=true;});
const active=()=>!disposed&&props.open&&!props.suspended;
const sourceList=usePagedWarehouseList('form:sales','operations/movement-sources',()=>({direction:'outbound',sourceType:'sales',filters:{id:applied.value.number,party:applied.value.customer,currentApprovalStatus:applied.value.approval}}),{workspace,enabled:()=>state.meta.loaded && props.open && !props.record,direction:()=> 'outbound'});
const requests=computed(()=>props.record?state.salesRequests.filter(row=>row.id===props.record.id):sourceList.rows.value);
const selected=computed(()=>state.salesRequests.find(row=>row.id===selectedId.value));
function reset(){Object.keys(query).forEach(key=>query[key]="");applied.value={};}
async function work(push){
  if(busy.value||state.refreshRequired||!active())return;
  const eligibility=salesEligibility(state,selected.value,push);
  if(!eligibility.canWork){error.value=eligibility.disabledReason;return;}
  if(!(await confirmation.request({title:'确认办理销售出库吗？',message:'确认后将根据销售下推记录生成仓库出库处理，不会绕过审批或来源版本校验。',tone:'danger',confirmText:'确认办理',summary:[{label:'下推单',value:push.pushNo||push.id},{label:'销售单',value:selected.value.salesOrderNo||selected.value.number}]})))return;
  busy.value=true;error.value='';emit("busy-change",true);
  let record;
  try{
    const result=await actions.createSalesShipment({requestId:selected.value.id,pushId:push.id});
    if(!active())return;
    emit('saved',result);
    if(!result.ok||result.refreshRequired){error.value=result.message;return;}
    record=await queries.ensureRecord('outbound',push.outboundId);
  }catch(reason){if(active())error.value=reason.message||'出库记录加载失败，请重新加载';}
  finally{busy.value=false;emit("busy-change",false);confirmation.release();}
  if(active()&&record)emit("open-record",record);
}
function close(){if(!busy.value)emit("close");}
async function openPush(push){
  if(busy.value||!active())return;
  busy.value=true;emit('busy-change',true);
  let record;
  try{record=await queries.ensureRecord('outbound',push.outboundId);}
  catch(reason){if(active())error.value=reason.message;}
  finally{busy.value=false;emit('busy-change',false);}
  if(active()&&record)emit('open-record',record);
}
defineExpose({discardPendingChanges:()=>{error.value='';}});
</script>
<template>
  <MovementDialog :open="open" :embedded="embedded" :footer-target="footerTarget" :suspended="suspended" title="销售订单出库" subtitle="销售下推需求只读，仓库依次审核、备货、确认出库" :busy="busy" @close="close">
    <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
    <section v-if="!embedded && !record" class="wm-movement-form-card">
    <header><h3>查找销售来源</h3></header>
    <form class="wm-movement-flow-search" @submit.prevent="applied={...query}">
      <label><span>销售订单 / 申请号</span><WarehouseSearchSelect v-model="query.number" free-value aria-label="销售订单 / 申请号" :fetch-key="suggestionKey" :fetch-options="params=>suggestions('id',params)" /></label>
      <label><span>客户</span><WarehouseSearchSelect v-model="query.customer" free-value aria-label="客户" :fetch-key="suggestionKey" :fetch-options="params=>suggestions('party',params)" /></label>
      <label><span>审批状态</span><WarehouseSearchSelect v-model="query.approval" aria-label="审批状态" :options="[{value:'',label:'全部'},'已通过','待审批','已退回']" /></label>
      <div class="wm-movement-flow-search-actions"><button class="wm-secondary-button" type="button" @click="reset">重置</button><button class="wm-primary-button" type="submit">查询</button></div>
    </form>
    <div v-if="!embedded && !record" class="wm-movement-flow-table"><table v-disabled-region="{ disabled: sourceList.result.value.loading, reason: '正在加载来源单据，请稍候' }"><thead><tr><th>销售订单 / 申请</th><th>客户</th><th>申请人</th><th>审批状态</th><th>下推记录</th><th>操作</th></tr></thead><tbody :inert="sourceList.result.value.loading ? true : undefined" :aria-busy="sourceList.result.value.loading">
      <tr v-for="row in requests" :key="row.id" v-record-row="{ open: () => selectedId = row.id, disabled: busy , reason: '正在处理当前操作，请稍候' }"><td>{{ row.salesOrderNo }}<small>{{ row.number }}</small></td><td>{{ row.customer }}</td><td>{{ row.applicant }}</td><td><WarehouseStatusBadge :status="row.approvalStatus" /></td><td>{{ row.deliveryPushes?.length||'待销售下推' }}</td><td><button type="button" class="wm-link-button" @click="selectedId=row.id">查看详情</button></td></tr>
      <tr v-if="!sourceList.result.value.loading && !sourceList.result.value.error && !requests.length"><td colspan="6" class="wm-table-empty">没有匹配的销售来源</td></tr>
    </tbody></table></div>
    <WarehousePagination :request-key="sourceList.result.value.ticket" :loaded="sourceList.result.value.hasResult" v-if="!embedded && !record" v-model:page="sourceList.page.value" v-model:page-size="sourceList.pageSize.value" :total="sourceList.result.value.pagination.total" :loading="sourceList.result.value.loading" :error="sourceList.result.value.error" @retry="sourceList.reload()" />
    </section>
    <div v-if="selected" class="wm-movement-form-stack">
      <section class="wm-movement-form-card">
      <header><div><h3>{{ selected.salesOrderNo }} · 销售申请</h3><p>{{ selected.customer }} · {{ selected.applicant }}</p></div><WarehouseStatusBadge :status="selected.approvalStatus" /></header>
      <details><summary>来源业务字段</summary><FinanceSnapshotDetails :record="{...selected,sourceType:'sales'}" kind="outbound" :actual="false" /></details>
      <dl class="wm-detail-grid"><div><dt>客户 / 申请人</dt><dd>{{ selected.customer }} / {{ selected.applicant }}</dd></div><div><dt>审批依据</dt><dd>{{ selected.approvalStatus }} · {{ selected.approver||'—' }} · <WarehouseTime :value="selected.approvalDate" precision="second" /></dd></div><div><dt>审批意见</dt><dd>{{ selected.approvalOpinion||'—' }}</dd></div><div><dt>来源版本</dt><dd>{{ selected.revision }}</dd></div></dl>
      </section>
      <section class="wm-movement-form-card"><header><h3>销售需求明细</h3></header>
      <div class="wm-movement-flow-table"><table><thead><tr><th>物料</th><th>需求</th><th>累计已出</th><th>待出库占用</th><th>剩余可下推</th></tr></thead><tbody><tr v-for="line in selected.lines" :key="line.id"><td>{{ line.code }} · {{ line.name }}</td><td>{{ line.quantity }} {{ line.unit }}</td><td>{{ line.progress?.issued }}</td><td>{{ line.progress?.pending }}</td><td>{{ line.progress?.remaining }}</td></tr></tbody></table></div>
      </section>
      <section class="wm-movement-form-card"><header><h3>销售下推记录</h3></header>
      <div class="wm-movement-flow-table"><table><thead><tr><th>下推编号</th><th>下推时间 / 版本</th><th>发货明细</th><th>仓库状态</th><th>操作</th></tr></thead><tbody><tr v-for="push in selected.deliveryPushes||[]" :key="push.id" v-record-row="{ open: () => openPush(push), disabled: busy , reason: '正在处理当前操作，请稍候' }"><td>{{ push.pushNo }}</td><td><WarehouseTime :value="push.pushedAt" precision="second" /> / {{ push.sourceRevision }}</td><td><span v-for="line in push.lines" :key="line.id">{{ selected.lines.find(row=>row.id===line.salesRequestLineId)?.name }} · {{ line.quantity }}<br /></span></td><td>{{ push.sourceValid?push.status:'下推已撤回' }}</td><td><button type="button" class="wm-link-button" @click="openPush(push)">查看记录</button><WarehouseDisabledHint  :disabled="busy||!salesEligibility(state,selected,push).canWork" :reason="(busy ? ('正在处理当前操作，请稍候') : (salesEligibility(state,selected,push).disabledReason))"><button type="button" class="wm-link-button" :disabled="busy||!salesEligibility(state,selected,push).canWork" :title="salesEligibility(state,selected,push).disabledReason" @click="work(push)">办理出库</button></WarehouseDisabledHint></td></tr><tr v-if="!selected.deliveryPushes?.length"><td colspan="5" class="wm-table-empty">待销售下推，仓库不能自行生成发货需求</td></tr></tbody></table></div>
      </section>
    </div>
    <template #footer><WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button type="button" class="wm-secondary-button" :disabled="busy" @click="close">{{ embedded ? '返回详情' : '关闭' }}</button></WarehouseDisabledHint></template>
  </MovementDialog>
</template>
