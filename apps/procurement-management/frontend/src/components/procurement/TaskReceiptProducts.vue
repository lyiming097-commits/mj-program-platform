<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { computed } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import DataTable from './DataTable.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { receiptProducts, receiptSelection, receiptStatusLabel } from '../../domain/intake.js';
import { peopleOptions } from '../../data/server/options.js';
import { receiptPurchaserReason } from '../../domain/task-responsibility.js';
const props = defineProps({ task: Object, state: Object, draft: Object, editable: Boolean, compact: Boolean, onlyPending: Boolean });
// Scope from server assignments, never the editable purchaser draft. Read-only task details stay complete.
const rows = computed(() => receiptProducts(props.task, props.state, props.editable || props.onlyPending));
const selection = computed(() => receiptSelection(props.task, props.draft));
const overrideReason = computed(() => receiptPurchaserReason(props.state));
const candidates = computed(() => peopleOptions(props.state, true));
const selected = row => props.draft?.productIds?.includes(row.id);
const assignment = row => props.draft?.assignments?.find(value => value.productId === row.id);
const assignmentKey = row => `assignments.${props.draft?.assignments?.findIndex(value => value.productId === row.id)}.purchaser`;
function options(row) {
  const current = assignment(row)?.purchaser;
  return current && !candidates.value.some(option => option.value === current)
    ? [...candidates.value, { value: current, label: `${row.purchaser}（已失效，请重新选择）`, disabled: true }] : candidates.value;
}
const columns = computed(() => (props.compact ? [
  ['name', '产品 / 编码', 280], ['model', '规格型号', 200], ['quantity', '数量', 100],
  ['purchaser', '负责采购人', 140], ['confirmedDate', '产品交期', 130],
] : [
  ['name', '产品 / 编码', 230], ['purchaser', '负责采购人', 130], ['receiptStatus', '接收状态', 110],
  ['confirmedDate', '产品交期', 130], ['receivedBy', '接收人', 130], ['receivedAt', '接收时间', 190], ['receiveNote', '接收备注', 240],
]).map(([key, label, width]) => ({ key, label, width })));
</script>
<template>
  <section v-validation-field="{ key: 'productIds', value: draft?.productIds, applicable: editable, required: editable, label: '本次办理的产品' }" class="pm-intake-card pm-product-receipts" :class="{ 'pm-receipt-selectable': editable }" aria-label="产品接收明细">
    <div v-if="compact" class="pm-intake-card-heading"><h3>{{ editable ? '待接收产品' : '产品接收明细' }}<span v-if="editable" class="pm-required" aria-hidden="true"> *</span></h3><span role="status" aria-live="polite"><template v-if="editable">本次接收 {{ selection.productIds.length }} 项 · 改派 {{ selection.reassignments.length }} 项 · </template>整单已接收 {{ task.server?.receiptSummary?.received ?? 0 }} / {{ task.products.length }} 项</span></div>
    <template v-else><h3>{{ editable ? '待接收产品' : '产品接收明细' }}<span v-if="editable" class="pm-required" aria-hidden="true"> *</span></h3><p class="pm-muted">{{ receiptStatusLabel(task) }} · 已接收 {{ task.server?.receiptSummary?.received ?? 0 }} / {{ task.products.length }} 项</p></template>
    <p v-if="editable" class="pm-intake-help">{{ compact && !overrideReason ? '勾选的产品由本人接收。更换负责人后，该产品转给新负责人，由对方接收。交期沿用已审批来源。' : '仅接收当前分配给本人的待接收产品。交期沿用已审批来源。' }}</p>
    <p v-if="editable && compact && overrideReason" class="pm-inline-info" role="status">{{ overrideReason }}</p>
    <DataTable :rows="rows" :columns="columns" label="产品接收明细表" :selectable="editable" :selected="draft?.productIds || []" simple-empty empty-text="暂无待接收产品" @update:selected="draft.productIds = $event">
      <template #cell="{ row, column, value }">
        <div v-if="column.key === 'name'" class="pm-cell-stack"><strong>{{ value }}</strong><small>{{ row.code }}</small></div>
        <span v-else-if="column.key === 'quantity'" class="pm-receipt-quantity">{{ formatDecimal(value) }} {{ row.unit }}</span>
        <div v-else-if="column.key === 'purchaser' && editable && compact"
          v-validation-field="{ key: assignmentKey(row), value: assignment(row)?.purchaser, applicable: selected(row) && !overrideReason, required: selected(row) && !overrideReason, label: `${row.name}采购负责人` }"
          class="pm-receipt-purchaser">
          <span class="pm-required" aria-hidden="true" :style="{ visibility: selected(row) && !overrideReason ? 'visible' : 'hidden' }">*</span>
          <ProcurementDisabledHint :disabled="!selected(row) || Boolean(overrideReason)" :reason="overrideReason || '先勾选该产品，再调整采购负责人。'">
            <PlatformSearchSelect :model-value="assignment(row)?.purchaser || ''" :options="options(row)"
              :disabled="!selected(row) || Boolean(overrideReason)" :clearable="false"
              :aria-label="`${row.name}采购负责人`" :menu-z-index="180" @update:model-value="assignment(row).purchaser = $event" />
          </ProcurementDisabledHint>
        </div>
        <span v-else>{{ value || '—' }}</span>
      </template>
    </DataTable>
  </section>
</template>
<style scoped>
.pm-product-receipts { min-width: 0; max-width: 100%; }
.pm-receipt-purchaser { display: flex; align-items: center; gap: 4px; min-width: 0; }
.pm-receipt-purchaser > .pm-disabled-hint { flex: 1; min-width: 0; }
</style>
