<script setup>
import ProcurementFilterControl from '../components/procurement/ProcurementFilterControl.vue';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';
import { readOnlyReason } from '../domain/disabled-reasons.js';

import { computed, onBeforeUnmount, ref, watch } from 'vue';

import { useProcurementBusiness } from '../composables/procurement-business.js';
import { useProcurementToast } from '../composables/useProcurementToast.js';
import { remindersGateway, useReminderResource } from '../composables/useReminders.js';
import { reminderClearFilterPatch, reminderFilters, saveReminderFile } from "../data/reminders-gateway.js";
import DataTable from '../components/procurement/DataTable.vue';

import ProcurementFormHost from '../components/procurement/ProcurementFormHost.vue';
import ReminderDetailDrawer from '../components/procurement/ReminderDetailDrawer.vue';
import ProcurementLoadingState from '../components/common/ProcurementLoadingState.vue';
import StatusBadge from '../components/procurement/StatusBadge.vue';


const props = defineProps({search:String,suspended:Boolean,requestLeave:Function,identity:String});
const emit = defineEmits(['navigate','dirty-change','busy-change']);
const {state,command,writable,busy} = useProcurementBusiness();
const feedback = useProcurementToast();
const list = useReminderResource(remindersGateway.list), summary = useReminderResource(remindersGateway.summary);
const detail = useReminderResource(async id => {
  const row = await remindersGateway.detail(id);
  if (account.value !== 'all' && row.ledgerId !== account.value) throw new Error('催办不属于当前账套，请切换账套后查看。');
  return row;
});
const form = ref(null), formDirty = ref(false), formBusy = ref(false), exporting = ref(false), keyword = ref('');

const account = computed(() => state.value.context.account);
const ledger = computed(() => account.value && account.value !== 'all' ? {ledgerId:account.value} : {});
const filters = computed(() => reminderFilters(props.search));
const recordId = computed(() => new URLSearchParams(props.search).get('record') || '');
const contextKey = computed(() => JSON.stringify([account.value,props.identity,state.value.context.userId]));
const revision = computed(() => `${state.value.server?.dataRevision || 0}:${state.value.server?.reminderRevision || 0}`);
const scopes = [['received','待我处理'],['sent','我发起的'],['mine','我相关的'],['all','全部催办']];

const columns = [['number','任务编号',205],['source','关联单据',220],['nodeLabel','节点',115],['dueDate','要求办结',120],['status','状态',95],['senderName','发起人',100],['recipientName','接收人',100],['content','催办内容',300]].map(([key,label,width])=>({key,label,width}));
const statusLabels = { open:'未办结', done:'已办结', all:'全部状态' };
const urlParams = computed(() => new URLSearchParams(props.search));
function optionLabel(options, value) {
  const option = (options || []).find(item => (typeof item === 'string' ? item : item?.value) === value);
  return typeof option === 'string' ? option : option?.label || value;
}
const filterSummary = computed(() => {
  const current = filters.value;
  const entries = [];
  if (urlParams.value.has('status') && ((current.status !== 'open'))) entries.push({ key:'status', label:`状态：${statusLabels[current.status] || current.status}` });
  if (urlParams.value.has('node') && current.node !== 'all') entries.push({ key:'node', label:`节点：${optionLabel(list.data.value?.filters.nodes, current.node)}` });
  if (current.person) entries.push({ key:'person', label:`人员：${optionLabel(list.data.value?.filters.people, current.person)}` });
  if (current.q) entries.push({ key:'q', label:`搜索：${current.q}` });
  if (current.taskId) entries.push({ key:'taskId', label:`关联任务：${current.taskId}` });
  if (current.purchaseOrderId) entries.push({ key:'purchaseOrderId', label:`关联采购单：${current.purchaseOrderId}` });
  return entries;
});
const hasFilterSummary = computed(() => filterSummary.value.length > 0);
function leave(action) { if(props.requestLeave) props.requestLeave(action); else action(); }
function route(patch, replace=false) {
  const params = new URLSearchParams(props.search);
  for(const [key,value] of Object.entries(patch)) { if(value === null || value === '') params.delete(key); else params.set(key,String(value)); }
  leave(() => emit('navigate',`/procurement-management/task-system/${params.size?'?'+params:''}`,replace));
}
function filter(key,value) { route({[key]:value,page:1,record:null}); }

function clearFilters() {
  route(reminderClearFilterPatch());
}
function removeFilter(key) { route({ [key]:null, page:1, record:null }); }
function reloadList() { return list.load({...filters.value,...ledger.value}); }
function reloadSummary() { { summary.clear(); return; } return summary.load(ledger.value); }
function scopeCount(id) { return list.data.value?.scopeCounts?.[id] ?? '—'; }
function reloadDetail() { if(recordId.value) return detail.load(recordId.value); detail.clear(); }
function openForm(kind,reminder) { if(!writable.value) return; leave(() => {form.value={kind,reminder};}); }
function closeForm() { if(!formBusy.value) leave(()=>{form.value=null;formDirty.value=false;}); }
function saved(result) { form.value=null;formDirty.value=false;route({record:result.reminderId}); }
function discard() { form.value=null;formDirty.value=false; }
defineExpose({discard});
let sourceRequest=0;
onBeforeUnmount(()=>{sourceRequest++;});
async function order(row) {
  const request=++sourceRequest,started=contextKey.value;
  const params = new URLSearchParams({ledgerId:(account.value==='all')?'all':row.ledgerId});
  if(row.targetType === 'task') { params.set('task',row.targetId);params.set('node',row.nodeKey); }
  else {
    try {
      const purchase=await remindersGateway.purchase(row.targetId);
      if(request!==sourceRequest||started!==contextKey.value)return;
      if(purchase?.id!==row.targetId||purchase.ledgerId!==row.ledgerId||!purchase.lines?.[0]?.id)throw new Error('关联采购合同读取不完整，请重试。');
      params.set('view','plan');params.set('purchase',purchase.lines[0].id);
    } catch(error) {
      if(request===sourceRequest&&started===contextKey.value)feedback.error(error.message||'关联采购合同读取失败，请重试。');
      return;
    }
  }
  leave(()=>emit('navigate',`/procurement-management/?${params}`));
}
async function download(file) {
  const started=contextKey.value;
  try {const response=await remindersGateway.download(file.id);if(started===contextKey.value)await saveReminderFile(response,file.filename);}
  catch(error) {if(started===contextKey.value)feedback.error(error.message);}
}
async function exportRows() {
  if(exporting.value)return;
  exporting.value=true;const started=contextKey.value;
  try {const response=await remindersGateway.export({...filters.value,...ledger.value});if(started===contextKey.value)await saveReminderFile(response,'采购催办.csv');}
  catch(error) {if(started===contextKey.value)feedback.error(error.message);}
  finally {exporting.value=false;}
}
function isOverdue(row) {
  return row?.timeliness?.status === 'overdue';
}
function targetTypeLabel(row) { return row?.targetType === 'task' ? '采购任务' : row?.targetType === 'purchase' ? '采购单' : '关联单据'; }
function contentSummary(value) {
  const text = String(value || '').replace(/\s+/g, ' ').trim();
  return text.length > 120 ? `${text.slice(0, 120)}…` : text || '—';
}
watch(()=>props.search,()=>{keyword.value=filters.value.q;},{immediate:true});
watch([contextKey,revision,filters],reloadList,{immediate:true});
watch([contextKey,revision],reloadSummary,{immediate:true});
watch([contextKey,revision,recordId],reloadDetail,{immediate:true});
watch(contextKey,()=>{sourceRequest++;discard();detail.clear();if(recordId.value)route({record:null,person:null,page:1},true);});
watch(formDirty,value=>emit('dirty-change',value),{flush:'sync'});
watch([busy,formBusy,exporting],values=>emit('busy-change',values.some(Boolean)),{immediate:true,flush:'sync'});
</script>
<template>
  <section class="pm-workspace pm-reminder-workspace" aria-label="任务系统">
    
    <div class="pm-reminder-card">
      
      
      
      
      <section class="pm-reminder-list" :class="{'pm-card':false}">
        <div class="pm-reminder-list-toolbar">
          <nav class="pm-segmented" aria-label="任务范围"><button v-for="[id,label] in scopes" :key="id" type="button" :class="{active:filters.scope===id}" :aria-label="label" :aria-description="(`${scopeCount(id)} 条催办`)" :aria-pressed="filters.scope===id" @click="filter('scope',id)">{{label}}<span  class="pm-reminder-tab-count" aria-hidden="true">{{scopeCount(id)}}</span></button></nav>
          <div  class="pm-toolbar"><button type="button" class="pm-button" @click="reloadList();reloadSummary();reloadDetail()">刷新</button><ProcurementDisabledHint :disabled="exporting" reason="正在导出，请稍候。"><button type="button" class="pm-button" :disabled="exporting" @click="exportRows">{{exporting?'正在导出…':'导出当前结果'}}</button></ProcurementDisabledHint></div>
        </div>
        <form v-form-validation class="pm-toolbar pm-reminder-filters" @submit.prevent="filter('q',keyword.trim())">
          <label>状态<ProcurementFilterControl type="search-select" v-validation-field="{ key: ['filters','status'].join('.'), value: filters.status }" :model-value="filters.status" :options="[{value:'open',label:'未办结'},{value:'done',label:'已办结'},{value:'all',label:'全部状态'}]" aria-label="催办状态" :clearable="false" :searchable="false" size="filter" @update:model-value="filter('status',$event)"/></label>
          <label>节点<ProcurementFilterControl type="search-select" v-validation-field="{ key: ['filters','node'].join('.'), value: filters.node }" :model-value="filters.node" :options="[{value:'all',label:'全部节点'},...(list.data.value?.filters.nodes || [])]" aria-label="筛选催办节点" :clearable="false" size="filter" @update:model-value="filter('node',$event)"/></label>
          <label>人员<ProcurementFilterControl type="search-select" v-validation-field="{ key: ['filters','person'].join('.'), value: filters.person }" :model-value="filters.person" :options="list.data.value?.filters.people || []" aria-label="筛选催办人员" placeholder="全部人员" size="filter" @update:model-value="filter('person',$event)"/></label>
          <div class="pm-reminder-search-group"><label class="pm-reminder-search">搜索<ProcurementFilterControl inline v-validation-field="{ key: 'keyword', value: keyword }" v-model="keyword" aria-label="搜索催办" type="search" placeholder="编号、单据、人员或内容"/></label><button type="submit" class="pm-button">搜索</button></div>
          
        </form>
        <div v-if="hasFilterSummary" class="pm-reminder-filter-summary" aria-label="当前筛选条件"><span class="pm-muted">当前筛选</span><button v-for="item in filterSummary" :key="item.key" type="button" class="pm-reminder-filter-chip" :aria-label="`移除${item.label}`" @click="removeFilter(item.key)">{{item.label}} <span aria-hidden="true">×</span></button><button  type="button" class="pm-link pm-reminder-clear" @click="clearFilters">清空筛选</button></div>
        <p v-if="list.error.value" class="pm-reminder-resource-error" role="alert">{{list.error.value}} <button type="button" class="pm-link" @click="reloadList">重新加载催办</button></p>
        <ProcurementLoadingState v-if="list.loading.value" variant="inline" label="正在加载催办列表…"/>
        <DataTable v-else :rows="list.data.value?.items || []" :columns="columns" label="采购催办列表" action-label="操作" :freeze="(2)" empty-text="暂无符合条件的催办">
          <template #cell="{row,column,value}">
            <template v-if="column.key==='number'"><button type="button" class="pm-link" @click="route({record:row.id})">{{row.number}}</button><small class="pm-reminder-secondary">{{row.createdAt}}</small></template>
            <template v-else-if="column.key==='source'"><button type="button" class="pm-link" @click="order(row)">{{row.targetNumber || '未关联单据'}}</button><small class="pm-reminder-secondary">{{targetTypeLabel(row)}} · {{row.supplierName || row.targetTitle || '—'}}</small></template>
            <template v-else-if="column.key==='dueDate'"><span :class="{'pm-reminder-overdue':isOverdue(row)}">{{value || '未指定'}}</span><small v-if="row.timeliness?.status === 'overdue'" class="pm-reminder-overdue">已逾期</small><small v-else-if="row.timeliness?.status === 'grace'">宽限期</small><small v-else-if="row.timeliness?.status === 'dueSoon'">临期</small></template>
            <template v-else-if="column.key==='content'"><span class="pm-reminder-content" :title="row.content || ''">{{contentSummary(row.content)}}</span><small v-if="row.completionNote" class="pm-reminder-secondary">办结说明：{{contentSummary(row.completionNote)}}</small><small v-if="row.attachments?.length" class="pm-reminder-secondary">附件 {{row.attachments.length}} 个</small></template>
            <template v-else-if="column.key==='status'"><StatusBadge :value="row.status==='done'?'已办结':'未办结'"/></template><template v-else>{{value || '—'}}</template>
          </template>
          <template #action="{row}"><div class="pm-reminder-actions"><button type="button" class="pm-link" @click="route({record:row.id})">详情</button><ProcurementDisabledHint v-if="row.capabilities.complete" :disabled="!writable" :reason="readOnlyReason(state)"><button type="button" class="pm-link" :disabled="!writable" @click="openForm('completeUrge',row)">办结</button></ProcurementDisabledHint><ProcurementDisabledHint v-else-if="row.capabilities.continue" :disabled="!writable" :reason="readOnlyReason(state)"><button type="button" class="pm-link" :disabled="!writable" @click="openForm('urge',row)">继续催办</button></ProcurementDisabledHint></div></template>
        </DataTable>
        <footer class="pm-toolbar pm-reminder-pagination"><span>共 {{list.data.value?.total ?? 0}} 条 · 第 {{filters.page}} / {{list.data.value?.totalPages || 1}} 页</span><ProcurementDisabledHint :disabled="list.loading.value || filters.page<=1" :reason="(list.loading.value) ? ('正在加载数据，请稍候再试。') : (filters.page<=1) ? ('已经是第一页。') : ''"><button type="button" class="pm-button" :disabled="list.loading.value || filters.page<=1" @click="route({page:filters.page-1,record:null})">上一页</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="list.loading.value || filters.page>=(list.data.value?.totalPages || 1)" :reason="(list.loading.value) ? ('正在加载数据，请稍候再试。') : (filters.page>=(list.data.value?.totalPages || 1)) ? ('已经是最后一页。') : ''"><button type="button" class="pm-button" :disabled="list.loading.value || filters.page>=(list.data.value?.totalPages || 1)" @click="route({page:filters.page+1,record:null})">下一页</button></ProcurementDisabledHint></footer>
      </section>
    </div>
    <ReminderDetailDrawer :open="Boolean(recordId)" :record="detail.data.value" :loading="detail.loading.value" :error="detail.error.value" :suspended="suspended || Boolean(form)" :writable="writable" @close="route({record:null})" @retry="reloadDetail" @order="order" @download="download" @action="openForm"/>
    <ProcurementFormHost :form="form" :state="state" :command="command" :suspended="suspended" @close="closeForm" @saved="saved" @dirty-change="formDirty=$event" @busy-change="formBusy=$event"/>
  </section>
</template>
<style scoped src="../styles/task-system.css"></style>
