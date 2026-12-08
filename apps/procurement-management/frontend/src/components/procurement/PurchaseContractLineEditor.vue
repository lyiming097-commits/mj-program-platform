<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { moneyInputText } from '../../domain/money.js';
import { sumMoney } from '../../domain/money.js';
import { computed } from 'vue';
import DataTable from './DataTable.vue';
import PurchaseContractField from './PurchaseContractField.vue';
import { contractAmount, uppercaseMoney } from '../../domain/contracts.js';
import { money } from '../../domain/constants.js';
import { contractLineNote } from '../../domain/contract-document-lines.js';

const props = defineProps({ draft: Object, state: Object, errors: Object, fields: Array, readonly: Boolean, documentReadonly: Boolean });
const contractNotesEditable = computed(() => props.state.server?.access?.features?.contractLineRemarksEditing === true);
const field = key => props.fields.find(item => item[0] === key)
  || (key === 'itemRemark' && props.draft.server?.lines.length > 1 ? ['itemRemark', '物料备注'] : undefined);
const columns = computed(() => [
  { key: 'identity', label: '货品 / 编码', keys: ['name', 'code'], width: 440 },
  ...[['model', 150], ['unit', 80], ['quantity', 120], ['price', 130]].map(([key, width]) => ({
    key, label: ({ quantity: '数量', price: '含税单价' })[key] || field(key)[1], keys: [key], width,
  })),
  { key: 'amount', label: '金额（元）', width: 110 },
  { key: 'due', label: '交货日期', keys: ['due'], width: 150 },
  ...(field('itemRemark') ? [{ key: 'itemRemark', label: '物料备注', keys: ['itemRemark'], width: 200 }] : []),
]);
const rows = computed(() => props.draft.server?.lines?.length ? props.draft.server.lines.map(line => line.id === props.draft.server.lineId ? props.draft : props.draft.contractLines?.find(row => row.id === line.id) || ({
  id: line.id, itemId: line.itemId, code: line.itemCode, name: line.itemName, model: line.model, unit: line.unit,
  quantity: formatDecimal(line.quantity), price: moneyInputText(line.unitPrice), due: line.requiredDate || '', itemRemark: contractLineNote(props.draft.server, line),
})) : [props.draft]);
const total = computed(() => sumMoney(rows.value.map(row => contractAmount(row.quantity, row.price))));
const sourceLabel = row => props.state.tasks.filter(task => props.draft.server?.allocations?.some(allocation => allocation.orderLineId === row.id && allocation.taskId === task.id)).map(task => task.number || task.name).join('、') || '独立采购明细';
</script>

<template>
  <div class="pm-contract-line-editor">
    <DataTable :rows="rows" :columns="columns" label="合同物料编辑表" class="pm-contract-line-table" simple-empty>
      <template #header="{ column }"><span>{{ column.label }}</span><span v-if="column.keys?.some(key => field(key)[2])" class="pm-required" aria-hidden="true"> *</span></template>
      <template #cell="{ row, column }">
        <output v-if="column.key === 'amount'" aria-label="本行金额">{{ money(contractAmount(row.quantity, row.price)) }}</output>
        <div v-else class="pm-contract-cell-fields" :class="{ 'pm-contract-identity-fields': column.key === 'identity' }">
          <PurchaseContractField v-for="key in column.keys" :key="key" :field="field(key)" :placeholder="field(key)[1]" :value-title="column.key === 'identity' ? row[key] : undefined" :draft="row" :state="state" :errors="row === draft ? errors : errors.lineErrors?.[row.id] || {}" :readonly="readonly || documentReadonly && (key !== 'itemRemark' || !contractNotesEditable) || draft.server?.documentOrigin==='pre_purchase' && ['identity','model','unit','quantity'].includes(column.key) || (column.key === 'identity' || column.key === 'model' || column.key === 'unit') && Boolean(draft.server?.mergeSources?.length || draft.server?.allocations?.some(a => a.orderLineId === row.id))" />
          <small v-if="column.key === 'identity' && rows.length > 1" class="pm-muted pm-contract-identity-source" :title="sourceLabel(row)">{{ sourceLabel(row) }}</small>
        </div>
      </template>
    </DataTable>
    <div class="pm-contract-line-total"><span>{{ rows.length > 1 ? '合同金额' : '本行金额' }}</span><strong>{{ money(total) }}</strong><span>{{ uppercaseMoney(total) }}</span></div>
  </div>
</template>
