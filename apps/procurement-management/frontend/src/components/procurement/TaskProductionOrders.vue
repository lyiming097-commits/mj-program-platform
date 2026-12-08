<script setup>
import { useListValueRangeSelection } from '../../composables/useListRangeSelection.js';
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { loginSessionIdentityKey } from '@platform-ui/session-keepalive.js';
import { loadLoginSession, LOGIN_SESSION_CHANGE_EVENT } from '../../session.js';
import { taskProductionOrders } from '../../domain/task-production-orders.js';
import { productionFormat } from '../../domain/production-preparation.js';
import { batchProductionSources, batchProductionQuantity } from '../../domain/task-production-selection.js';
import { canUseBusiness } from '../../domain/access.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import StatusBadge from './StatusBadge.vue';
import PreparationSection from './PreparationSection.vue';

const props = defineProps({ task: Object, detail: Object, productId: String, state: Object, writable: Boolean, busy: Boolean });
const emit = defineEmits(['manage', 'manage-selection']);
const rows = computed(() => taskProductionOrders(props.task, props.detail, props.productId));
const selectedIds = ref([]), notice = ref('');
const sessionIdentity = ref(loginSessionIdentityKey(loadLoginSession()));
const sessionChanged = () => { sessionIdentity.value = loginSessionIdentityKey(loadLoginSession()); };
window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged);
onBeforeUnmount(() => window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged));
const blockedReason = computed(() => !props.state?.server?.access?.features?.productionSheetBatchHandling
  ? '批量生产办理需要配套后端，请等待版本发布。'
  : !props.writable || !canUseBusiness(props.state) ? '当前身份没有生产编制权限。'
  : props.busy ? '正在办理操作，请稍候。' : '');
const availableIds = computed(() => [...new Set(rows.value.flatMap(row => batchProductionSources(row).map(source => source.productionLineId)))]);
const allSelected = computed(() => availableIds.value.length > 0 && availableIds.value.every(id => selectedIds.value.includes(id)));
const someSelected = computed(() => selectedIds.value.length > 0 && !allSelected.value);
const idsFor = row => batchProductionSources(row).map(source => source.productionLineId);
const rowChecked = row => idsFor(row).length > 0 && idsFor(row).every(id => selectedIds.value.includes(id));
const rowSome = row => !rowChecked(row) && idsFor(row).some(id => selectedIds.value.includes(id));
const rowReason = row => blockedReason.value || (!idsFor(row).length
  ? row.part.execution.productionSources?.find(source => source.batchHandlingReason)?.batchHandlingReason || '当前没有可办理的待下发生产明细。' : '');
function setSelected(ids) {
  if (ids.length > 1000) { notice.value = '单张生产任务单最多选择 1000 条明细，请分批办理。'; return false; }
  selectedIds.value = ids; notice.value = '';
}
function toggleAll(checked) { selection.reset(); if (!blockedReason.value) setSelected(checked ? [...availableIds.value] : []); }
watch(availableIds, ids => {
  const next = selectedIds.value.filter(id => ids.includes(id));
  if (next.length !== selectedIds.value.length) { selectedIds.value = next; notice.value = '部分所选生产明细已变化，已移除失效选择，请重新核对。'; }
}, { flush: 'sync' });
watch(() => [props.task.id, props.task.accountId, props.productId, props.state?.context?.userId,
  sessionIdentity.value, props.state?.server?.access?.userId,
  JSON.stringify(props.state?.context?.roles), props.writable], () => { selectedIds.value = []; notice.value = ''; }, { flush: 'sync' });
function manageSelection() { if (!blockedReason.value && selectedIds.value.length) emit('manage-selection', [...selectedIds.value]); }
const selection = useListValueRangeSelection(() => rows.value, {
  values: () => selectedIds.value,
  setValues: setSelected,
  members: idsFor,
  key: row => typeof row === 'string' ? row : row.id,
  eligible: row => !rowReason(row),
  scope: () => [props.task.id, props.productId, sessionIdentity.value, blockedReason.value],
});
</script>

<template>
  <PreparationSection v-if="rows.length" class="pm-related-production" label="关联生产任务">
    <template #heading><h3>关联生产任务 <span class="pm-production-count">{{ rows.length }}</span></h3></template>
    <div class="pm-production-toolbar">
      <ProcurementDisabledHint :disabled="Boolean(blockedReason)||!availableIds.length" :reason="blockedReason||'当前没有可办理的待下发生产明细。'"><label class="pm-production-check-all"><input type="checkbox" aria-label="全选可办理生产明细" :checked="allSelected" :indeterminate="someSelected" :disabled="Boolean(blockedReason)||!availableIds.length" @change="toggleAll($event.target.checked)"/>全选</label></ProcurementDisabledHint>
      <span class="pm-muted" role="status">已选 {{ selectedIds.length }} 条明细</span>
      <ProcurementDisabledHint :disabled="busy||!selectedIds.length" :reason="busy?'正在办理操作，请稍候。':'当前没有已选生产明细。'"><button class="pm-link" type="button" :disabled="busy||!selectedIds.length" @click="selection.reset(); setSelected([])">清除选择</button></ProcurementDisabledHint>
      <div class="pm-production-batch-action">
        <ProcurementDisabledHint :disabled="Boolean(blockedReason)||!selectedIds.length" :reason="blockedReason||'请先勾选待下发生产明细。'">
          <button class="pm-button pm-primary pm-small" type="button" :disabled="Boolean(blockedReason)||!selectedIds.length" @click="manageSelection">批量生产办理</button>
        </ProcurementDisabledHint>
      </div>
    </div>
    <p v-if="blockedReason" class="pm-inline-warning" role="status">{{blockedReason}}</p>
    <p v-if="notice" class="pm-inline-warning" role="status">{{notice}}</p>
    <div class="pm-production-columns" aria-hidden="true"><span>选择</span><span>生产单 / 所属产品</span><span>生产物料</span><span>下发及生产状态</span><span>完成 / 计划数量</span><span>操作</span></div>
    <ul class="pm-production-list" aria-label="关联生产任务列表">
      <li v-for="row in rows" :key="row.id" class="pm-production-row">
        <div class="pm-production-select"><ProcurementDisabledHint :disabled="Boolean(rowReason(row))" :reason="rowReason(row)">
          <input type="checkbox" :aria-label="'选择待下发生产物料 '+row.part.code+' '+row.number" :checked="rowChecked(row)" :indeterminate="rowSome(row)" :disabled="Boolean(rowReason(row))" v-bind="selection.bind(row)"/>
        </ProcurementDisabledHint></div>
        <div class="pm-production-order"><strong :title="row.number">{{ row.number }}</strong><small v-if="row.productName" :title="row.productName">{{ row.productName }}</small></div>
        <div class="pm-production-material"><strong :title="row.part.name">{{ row.part.name }}</strong><small>{{ row.part.code || '物料编码缺失' }}</small></div>
        <div class="pm-production-status"><StatusBadge :value="row.status"/><small v-for="message in row.dispatchErrors" :key="message" class="pm-inline-warning" :title="message">{{ message }}</small><small v-if="row.workshops" :title="row.workshops">{{ row.workshops }}</small></div>
        <span class="pm-production-quantity">{{ row.quantityKnown ? `${productionFormat(row.part.execution.completedQuantity)} / ${productionFormat(row.part.quantity)} ${row.part.unit}` : '数量待回传' }}<small v-if="idsFor(row).length">待办理 {{productionFormat(batchProductionQuantity(row))}} {{row.part.unit}}</small></span>
        <div class="pm-production-action"><ProcurementDisabledHint :disabled="!row.canView" reason="生产物料编码或执行关联缺失，暂时无法办理。"><button class="pm-link" type="button" :disabled="!row.canView" @click="row.canView && emit('manage', row)">生产办理</button></ProcurementDisabledHint></div>
      </li>
    </ul>
  </PreparationSection>
</template>

<style scoped>
.pm-related-production { container-type: inline-size; container-name: related-production; }
.pm-production-count { margin-left: 4px; color: var(--mj-muted); font-size: 12px; font-weight: 500; }
.pm-production-columns, .pm-production-row {
  display: grid;
  grid-template-columns: 36px minmax(0, 1.3fr) minmax(0, 1.2fr) minmax(0, 1.1fr) minmax(0, 1fr) 96px;
  align-items: center;
  gap: 8px;
  padding: 8px;
}
.pm-production-columns { margin-top: 8px; background: var(--mj-workspace); color: var(--mj-muted); font-size: 12px; }
.pm-production-list { margin: 0; padding: 0; list-style: none; }
.pm-production-row { min-height: 48px; border-bottom: 1px solid var(--mj-border); font-size: 13px; }
.pm-production-row:last-child { border-bottom: 0; }
.pm-production-row:hover { background: var(--mj-primary-soft); }
.pm-production-row > * { min-width: 0; }
.pm-production-order, .pm-production-material, .pm-production-status { display: flex; flex-direction: column; align-items: flex-start; gap: 3px; }
.pm-production-order strong, .pm-production-material strong, .pm-production-row small { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pm-production-row strong { font-weight: 600; }
.pm-production-row small { color: var(--mj-muted); font-size: 12px; }
.pm-production-quantity { font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.pm-production-action { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; justify-self: start; white-space: nowrap; }
.pm-related-production { padding: 12px; }
.pm-related-production :deep(.pm-preparation-fold[open] > .pm-preparation-summary) { margin-bottom: 4px; }
.pm-production-columns { margin-top: 4px; }
@container related-production (max-width: 640px) {
  .pm-production-columns { display: none; }
  .pm-production-row { grid-template-columns: 36px minmax(0, 1fr) minmax(0, 1fr); grid-template-areas: 'select order status' 'select material quantity' 'select action action'; }
  .pm-production-select { grid-area: select; }
  .pm-production-order { grid-area: order; }
  .pm-production-material { grid-area: material; }
  .pm-production-status { grid-area: status; }
  .pm-production-status :deep(.pm-badge) { max-width: 100%; white-space: normal; }
  .pm-production-quantity { grid-area: quantity; }
  .pm-production-action { grid-area: action; justify-self: end; }
}
.pm-production-toolbar { display:flex; align-items:center; flex-wrap:wrap; gap:8px 12px; margin:6px 0; }
.pm-production-batch-action { display:flex; flex:0 0 auto; margin-left:auto; }
.pm-production-select { display:flex; justify-content:center; align-items:center; min-height:32px; }
.pm-production-select input { margin:0; }
.pm-production-check-all { display:flex; align-items:center; gap:6px; font-size:12px; }
.pm-production-toolbar .pm-muted { font-size:12px; }
.pm-production-quantity small { display:block; margin-top:3px; white-space:normal; }
</style>
