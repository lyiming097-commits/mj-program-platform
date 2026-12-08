<script setup>
import { computed, ref, watch } from 'vue';
import DataTable from './DataTable.vue';
import TaskNodeOverview from './TaskNodeOverview.vue';
import TaskOperationTable from './TaskOperationTable.vue';
import TaskNodeRecordComposer from './TaskNodeRecordComposer.vue';
import TaskContractOperationPanel from './TaskContractOperationPanel.vue';
import TaskWarehouseNodePanel from './TaskWarehouseNodePanel.vue';
import TaskPaymentNodePanel from './TaskPaymentNodePanel.vue';
import TaskInvoiceNodePanel from './TaskInvoiceNodePanel.vue';
import TaskExpenseNodePanel from './TaskExpenseNodePanel.vue';
import TaskArchiveNodePanel from './TaskArchiveNodePanel.vue';
import TaskBusinessPanel from './TaskBusinessPanel.vue';

const props = defineProps({
  task: { type: Object, required: true },
  detail: { type: Object, default: null },
  nodeId: { type: String, default: 'request' },
  state: { type: Object, required: true },
  writable: Boolean,
  autoSave: Boolean,
  suspended: Boolean,
  requestLeave: Function,
  showOverview: { type: Boolean, default: true },
  guardDrafts: Boolean,
  command: { type: Function, required: true },
});
const emit = defineEmits(['node-change', 'reload', 'error', 'dirty-change']);
const error = ref('');
const operationsRef = ref(null);
const businessRef = ref(null), recordRef = ref(null);
const operationDirty = ref(false), businessDirty = ref(false), recordDirty = ref(false);
watch(() => operationDirty.value || businessDirty.value || recordDirty.value, value => emit('dirty-change', value), { immediate: true, flush: 'sync' });
defineExpose({ discard: () => { operationsRef.value?.discard(); businessRef.value?.discard?.(); recordRef.value?.discard(); } });
const node = computed(() => props.detail?.nodes?.find((item) => item.id === props.nodeId) || props.detail?.nodes?.[0] || null);
const businessNode = computed(() => {
  if (!props.guardDrafts || !['invoice', 'payment', 'expense'].includes(props.nodeId)) return node.value;
  const purchaseTable = props.detail?.nodes?.find(item => item.id === 'contract')?.tables?.find(item => item.id === 'purchase-lines');
  return purchaseTable ? { ...node.value, tables: [...(node.value?.tables || []), purchaseTable] } : node.value;
});
const summary = computed(() => props.detail?.summary || {});
const specialized = computed(() => props.guardDrafts && ['invoice', 'payment', 'expense', 'archive'].includes(props.nodeId) ? TaskBusinessPanel : ({
  contract: TaskContractOperationPanel,
  inspection: TaskWarehouseNodePanel,
  warehouse: TaskWarehouseNodePanel,
  payment: TaskPaymentNodePanel,
  invoice: TaskInvoiceNodePanel,
  expense: TaskExpenseNodePanel,
  archive: TaskArchiveNodePanel,
}[props.nodeId] || null));

const subblockTables = computed(() => {
  const blocks = node.value?.subblocks || {};
  return [
    ['internal', '内产', [{ key: 'taskSource', label: '任务来源' }, { key: 'material', label: '内产材料' }, { key: 'workshop', label: '下发车间' }, { key: 'productionOrder', label: '生产任务单' }, { key: 'stored', label: '半成品入库' }, { key: 'status', label: '任务状态' }]],
    ['outsourcing', '委外', [{ key: 'material', label: '委外材料' }, { key: 'supplier', label: '委外供应商' }, { key: 'technicalAttachment', label: '技术附件' }, { key: 'recovery', label: '回收方式' }, { key: 'status', label: '委外状态' }]],
    ['assembly', '装配', [{ key: 'taskSource', label: '领料来源' }, { key: 'workshop', label: '生产车间' }, { key: 'material', label: '组装对象' }, { key: 'stored', label: '成品入库' }, { key: 'status', label: '组装状态' }]],
  ].filter(([key]) => (blocks[key] || []).length).map(([key, label, columns]) => ({ key, label, columns, rows: blocks[key] }));
});
function tableColumns(table) { return (table.columns || []).map((column) => ({ ...column, width: column.width || 150 })); }
function tableRows(table) { return (table.rows || []).map((row, index) => ({ ...row, id: row.id || `${table.id}-${index}` })); }
function reload() { emit('reload'); }
function onError(message) { error.value = message; emit('error', message); }
</script>

<template>
  <section v-if="detail && node" class="pm-task-execution-detail" aria-label="采购执行节点详情">
    <TaskNodeOverview v-if="showOverview" :node="node" :summary="summary" />
    <slot name="node-actions" />
    <p v-if="error" class="pm-inline-warning pm-execution-error" role="alert">{{ error }}</p>
    <TaskOperationTable :key="`${task.id}:${node.id}`" ref="operationsRef" :task="task" :node="node" :writable="writable" :command="command" :auto-save="autoSave" :suspended="suspended" :request-leave="requestLeave" @reload="reload" @error="onError" @dirty-change="operationDirty = $event" />

    <component
      :is="specialized"
      ref="businessRef"
      v-if="specialized && node.capabilities?.canView"
      :task="task"
      :node="businessNode"
      :kind="nodeId"
      :guard-drafts="guardDrafts"
      :state="state"
      :writable="writable && node.capabilities?.canEdit"
      :command="command"
      @reload="reload"
      @error="onError"
      @dirty-change="businessDirty = $event"
    />

    <template v-if="!specialized && node.capabilities?.canView">
      <section v-for="table in node.tables || []" :key="table.id" class="pm-info-section pm-execution-table">
        <div class="pm-section-heading"><h3>{{ table.label }}</h3><span class="pm-muted">{{ table.rows?.length || 0 }} 条</span></div>
        <DataTable :rows="tableRows(table)" :columns="tableColumns(table)" :label="table.label" empty-text="暂无记录，等待真实接口回传" />
      </section>
    </template>

    <section v-for="table in subblockTables" :key="table.key" class="pm-info-section pm-execution-subblock">
      <div class="pm-section-heading"><h3>{{ table.label }}</h3><span class="pm-muted">关联子区块</span></div>
      <DataTable :rows="tableRows({ ...table, id: table.key })" :columns="tableColumns(table)" :label="table.label" empty-text="暂无记录" />
    </section>

    <section v-if="node.capabilities?.canView" class="pm-info-section pm-execution-records">
      <div class="pm-section-heading"><div><h3>最近相关记录</h3><p class="pm-muted">节点办理、备注和附件关联记录。</p></div></div>
      <ol v-if="node.relatedRecords?.length" class="pm-activity">
        <li v-for="record in node.relatedRecords" :key="record.recordId">
          <strong>{{ record.note || record.resultObject?.result || record.kind || '节点记录' }}</strong>
          <small>{{ record.createdAt || '时间待回传' }} · {{ record.createdByName || '未记录' }}<template v-if="record.attachments?.length"> · {{ record.attachments.length }} 个附件</template></small>
        </li>
      </ol>
      <p v-else class="pm-muted">暂无记录。</p>
    </section>
    <TaskNodeRecordComposer v-if="node.capabilities?.canEdit" ref="recordRef" class="pm-execution-record-composer" :task="task" :node="node" :writable="writable" :command="command" :guard-drafts="guardDrafts" @dirty-change="recordDirty = $event" @reload="reload" @error="onError" />
    <p v-if="node.pendingState" class="pm-muted pm-node-state">{{ node.pendingState }}</p>
    <p v-else-if="node.emptyState" class="pm-muted pm-node-state">{{ node.emptyState }}</p>
  </section>
  <section v-else class="pm-info-section"><p class="pm-muted">正在加载执行节点详情…</p></section>
</template>
