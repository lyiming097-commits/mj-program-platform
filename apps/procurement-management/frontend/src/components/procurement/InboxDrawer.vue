<script setup>
import { useTableFilterDefinitions, useTableFilters } from "../../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../../domain/table-filter-definitions.js";
import { computed } from "vue";
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import { ClipboardCheck, X } from '@lucide/vue';
import DataTable from './DataTable.vue';
import { inboxEntries } from '../../domain/inbox.js';
import { filterRows, uniqueFilterOptions } from '../../domain/table-filters.js';
import WorkbenchPagination from './WorkbenchPagination.vue';
import { usePurchaseApprovalInbox } from '../../composables/usePurchaseApprovalInbox.js';
const props=defineProps({kind:String,state:Object,suspended:Boolean,search:String,identity:String});
const emit=defineEmits(['close','task','purchase','list-change']);
const inbox=usePurchaseApprovalInbox(props,emit);
const titles={intake:'接单审批',purchase:'采购审批'};
const rows=computed(()=>inbox.enabled.value ? inbox.result.value?.items||[] : inboxEntries(props.state,props.kind));
const localFilters=useTableFilters({title:'',status:'',by:''});
const filters=computed(()=>inbox.enabled.value?inbox.filters.value:localFilters.value);
const filteredRows=computed(()=>inbox.enabled.value?rows.value:filterRows(rows.value,filters.value,filterDefinitions.value));
const options=key=>inbox.enabled.value?(inbox.result.value?.filterOptions[key]||[]).map(value=>({value,label:value})):uniqueFilterOptions(rows.value,key);
const filterDefinitions=useTableFilterDefinitions(()=>({title:{type:'text',placeholder:'内容',ariaLabel:'筛选内容',searchable:true},status:{type:'select',options:options('status'),placeholder:'状态'},by:{type:'select',options:options('by'),placeholder:'相关人员'}}), () => rangeDefinitions({dates:["time"]}));
function updateFilter(event){if(inbox.enabled.value)inbox.filter(event);else localFilters.value[event.key]=event.value;}
const columns=[{key:'title',label:'内容',width:320},{key:'status',label:'状态',width:165},{key:'by',label:'相关人员',width:130},{key:'time',label:'时间',width:170}];
function open(row){if(inbox.enabled.value&&inbox.loading.value)return;emit(row.purchaseId?'purchase':'task',row.purchaseId||row.taskId);}
</script>
<template>
 <PlatformDetailDrawer :open="Boolean(kind)" :suspended="suspended" labelled-by="pm-inbox-title" @close="emit('close')"><template v-if="kind">
  <header class="pm-drawer-header"><span class="pm-drawer-icon"><ClipboardCheck :size="21"/></span><div><h2 id="pm-inbox-title">{{titles[kind]}}</h2><p>{{inbox.enabled.value ? inbox.result.value?.total ?? '—' : rows.length}} 条记录</p></div><button type="button" class="pm-icon-button" aria-label="关闭待办" @click="emit('close')"><X :size="19"/></button></header>
  <div class="pm-drawer-body pm-task-drawer-body" :class="{'pm-purchase-inbox':inbox.enabled.value}">
   <p v-if="inbox.enabled.value&&inbox.loading.value" role="status">正在加载采购审批…</p>
   <div v-if="inbox.enabled.value&&inbox.error.value" role="alert"><p>{{inbox.error.value}}</p><button type="button" class="pm-button" @click="inbox.refresh">重试采购审批</button></div>
   <section class="pm-info-section" :aria-busy="inbox.enabled.value&&inbox.loading.value"><DataTable :columns="columns" :rows="filteredRows" :label="titles[kind]+'记录'" action-label="查看" filterable :filters="filters" :filter-definitions="filterDefinitions" @filter="updateFilter" @open="open"><template #cell="{row,column,value}"><button v-if="column.key==='title'" type="button" class="pm-cell-link" @click="open(row)">{{value}}</button><span v-else>{{value||'—'}}</span></template></DataTable></section>
   <WorkbenchPagination v-if="inbox.enabled.value" :result="inbox.result.value" :loading="inbox.loading.value" @change="inbox.change"/>
  </div>
  <footer class="pm-drawer-footer"><button type="button" class="pm-button" @click="emit('close')">关闭</button></footer>
 </template></PlatformDetailDrawer>
</template>
<style scoped>
.pm-purchase-inbox { display:flex;flex-direction:column;min-height:0;overflow:hidden; }
.pm-purchase-inbox > .pm-info-section { display:flex;flex-direction:column;flex:1 1 0;min-height:0;overflow:hidden;margin-bottom:0; }
.pm-purchase-inbox :deep(.pm-table-region) { flex:1 1 0;min-height:0;overflow:auto; }
.pm-purchase-inbox > :deep(.pm-workbench-pagination) { flex:none; }
</style>
