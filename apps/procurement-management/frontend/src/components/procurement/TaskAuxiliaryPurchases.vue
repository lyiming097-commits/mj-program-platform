<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
import { computed, reactive } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import DataTable from './DataTable.vue';
import FormField from './FormField.vue';
import TaskPurchaseContracts from './TaskPurchaseContracts.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { useDirectPurchase } from '../../composables/useDirectPurchase.js';
import { supplierOptions } from '../../data/server/options.js';
import { taskEditReason } from '../../domain/disabled-reasons.js';

const props = defineProps({ task: Object, state: Object, detail: Object, productId: String,
  writable: Boolean, command: Function, suspended: Boolean, requestLeave: Function });
const emit = defineEmits(['purchase', 'action', 'dirty-change', 'reload-execution']);
const work = useDirectPurchase(props, emit), ui = reactive(work);
defineExpose({ discard: work.discard });
const reason = computed(() => ui.compatibilityReason || (ui.canEdit ? '' : taskEditReason(props.state, props.task, props.detail, 'contract', props.writable)));
const columns = [
  ['selected', '选择', 64], ['name', '辅料 / 编码', 200], ['quantity', '需求数量', 100],
  ['allocatedQuantity', '已制单', 100], ['remainingQuantity', '剩余可制单', 120],
  ['purchaseQuantity', '本次采购数量', 150], ['unitPrice', '预估单价', 145],
].map(([key, label, width]) => ({ key, label, width }));
const contracts = computed(() => props.detail.nodes.find(row => row.id === 'contract')?.tables
  .find(row => row.id === 'purchase-lines')?.rows.filter(row=>ui.products.some(product=>product.purchases?.some(purchase=>purchase.lineId===row.lineId))) || []);
const locked = computed(() => ui.busy || Boolean(ui.pending) || !ui.canEdit);
function eligible(row) { return row.received && Number(row.remainingQuantity) > 0; }
const selection = useListRangeSelection(() => ui.products, {
  selected: row => ui.lines[row.id]?.selected,
  eligible: row => !locked.value && eligible(row),
  update: ui.toggle,
  scope: () => [props.task.id, props.productId, props.state.context.userId, locked.value],
});
</script>

<template>
  <section v-form-validation="{ gate: ui.validation, errors: ui.fieldErrors, rules: () => ui.pending ? [] : [{ key: 'selection', value: ui.products.filter(row => ui.lines[row.id]?.selected), required: true, label: '要采购的辅料' }] }" class="pm-info-section" aria-label="辅料采购单">
    <div class="pm-section-heading"><h3>辅料采购单</h3><span class="pm-badge">辅料直接采购</span></div>
    <p class="pm-muted">选择已接收的辅料明细制作采购草稿，再在合同表单中完善供应商和条款、提交审批。不同采购负责人的明细请分别制单。</p>
    <p v-if="ui.compatibilityReason" class="pm-inline-info" role="status">{{ ui.compatibilityReason }}</p>
    <p v-if="ui.error" class="pm-inline-warning" role="alert">{{ ui.error }}</p>
    <p v-if="ui.pending && !ui.busy" class="pm-inline-warning" role="status">创建结果待核对，当前明细已锁定。请点击“核对原创建请求”继续。</p>
    <DataTable :rows="ui.products" :columns="columns" :selection-shortcuts="selection" label="辅料采购明细" simple-empty>
      <template #cell="{ row, column, value }">
        <div v-if="column.key === 'name'" class="pm-cell-stack"><strong>{{ row.name }}</strong><small>{{ row.code }} · {{ row.unit }}</small></div>
        <ProcurementDisabledHint v-else-if="column.key === 'selected'" :disabled="locked || !eligible(row)" :reason="locked ? reason || '正在提交或核对原请求。' : !row.received ? '请先接收待办理的明细。' : '该明细已足额制单。'">
          <input type="checkbox" :aria-label="`采购${row.name}`" :checked="ui.lines[row.id]?.selected" :disabled="locked || !eligible(row)" v-bind="selection.bind(row)"/>
        </ProcurementDisabledHint>
        <ProcurementDisabledHint v-else-if="column.key === 'purchaseQuantity'" :disabled="locked || !ui.lines[row.id]?.selected" :reason="locked ? reason || '正在提交或核对原请求。' : '请先勾选要采购的辅料。'"><input data-money="true" inputmode="decimal" v-validation-field="{ key: ['items',ui.products.filter(row => ui.lines[row.id]?.selected).indexOf(row),'quantity'].join('.'), value: ui.lines[row.id].quantity }" v-model="ui.lines[row.id].quantity" :required="ui.lines[row.id]?.selected" type="number" min="0.000001" :max="row.remainingQuantity" step="0.000001" :aria-label="`${row.name}本次采购数量`" :disabled="locked || !ui.lines[row.id]?.selected"/></ProcurementDisabledHint>
        <ProcurementDisabledHint v-else-if="column.key === 'unitPrice'" :disabled="locked || !ui.lines[row.id]?.selected" :reason="locked ? reason || '正在提交或核对原请求。' : '请先勾选要采购的辅料。'"><input data-money="true" inputmode="decimal" v-validation-field="{ key: ['items',ui.products.filter(row => ui.lines[row.id]?.selected).indexOf(row),'unitPrice'].join('.'), value: ui.lines[row.id].unitPrice }" v-model="ui.lines[row.id].unitPrice" type="text" min="0" step="0.000001" :aria-label="`${row.name}预估单价`" :disabled="locked || !ui.lines[row.id]?.selected"/></ProcurementDisabledHint>
        <span v-else>{{ ['quantity','orderedQuantity','remainingQuantity'].includes(column.key) ? formatDecimal(value) : value ?? '—' }}</span>
      </template>
    </DataTable>
    <form class="pm-direct-purchase-actions" @submit.prevent="ui.submit">
      <ProcurementDisabledHint :disabled="locked" :reason="reason || '正在提交或核对原请求。'"><fieldset class="pm-form-grid" :disabled="locked"><FormField label="供应商（可在合同中补充）"><PlatformSearchSelect v-validation-field="{ key: ['ui','supplier'].join('.'), value: ui.supplier }" v-model="ui.supplier" :options="supplierOptions(state, true, task.accountId)" :disabled="locked" aria-label="辅料采购供应商" :menu-z-index="180"/></FormField></fieldset></ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="!ui.canEdit || ui.busy" :reason="ui.busy ? '正在创建采购草稿，请稍候。' : reason"><button type="submit" class="pm-button pm-primary" :disabled="!ui.canEdit || ui.busy">{{ ui.busy ? '正在创建…' : ui.pending ? '核对原创建请求' : '制作采购单' }}</button></ProcurementDisabledHint>
    </form>
  </section>
  <TaskPurchaseContracts :lines="contracts" :state="state" :writable="ui.canEdit && !ui.busy && !ui.pending" :blocked-reason="reason" @purchase="emit('purchase', $event)" @dispatch="ids => emit('action', 'warehouseDispatch', ids.length === 1 ? { purchaseId: ids[0] } : { purchaseIds: ids })"/>
</template>

<style scoped>
.pm-direct-purchase-actions { display: flex; flex-wrap: wrap; align-items: end; gap: 12px; margin-top: 12px; }
.pm-direct-purchase-actions fieldset { border: 0; padding: 0; margin: 0; min-width: 0; flex: 1 1 260px; }
</style>
