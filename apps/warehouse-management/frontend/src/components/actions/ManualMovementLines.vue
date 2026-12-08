<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { computed, nextTick, ref } from "vue";
import { Trash2 } from "@lucide/vue";
import BatchAddRows from "./BatchAddRows.vue";
import FinanceDescriptionFields from '../movements/FinanceDescriptionFields.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import { blankMovementLine, transferChoices, availableUnits } from "@/data/batchEditing.js";
import { formatQuantity, quantityText } from "@/utils/quantities.js";
const props = defineProps({ state: { type: Object, required: true }, draft: { type: Object, required: true }, showAdvanced: { type: Boolean, default: true } });
const { queries } = useWarehouseStore();
const host = ref(null);
const stocks = computed(() => transferChoices(props.state, props.draft.warehouse));
const locations = computed(() => props.state.locations.filter(row => row.warehouseId === props.draft.warehouse && ['在用', '预警'].includes(row.status)));
async function add(count = 1) {
  const start = props.draft.items.length;
  props.draft.items.push(...Array.from({ length: count }, blankMovementLine));
  await nextTick();
  host.value?.querySelectorAll('[data-movement-line]')[start]?.querySelector('.wm-entity-select input')?.focus();
}
async function nextMaterial(event, index) {
  if (event.key !== 'Enter' || event.isComposing || event.defaultPrevented || !event.target.matches('input,select')) return;
  event.preventDefault(); event.stopPropagation();
  if (event.repeat) return;
  if (index === props.draft.items.length - 1) await add();
  else host.value?.querySelectorAll('[data-movement-line]')[index + 1]?.querySelector('.wm-entity-select input')?.focus();
}
function sync(line, outgoing) {
  const row = (outgoing ? props.state.stock : props.state.materials).find(row => row.id === (outgoing ? line.stockId : line.materialId));
  if (row) Object.assign(line, { materialId: outgoing ? row.materialId : row.id, code: row.code, name: row.name, unit: row.unit, spec: row.spec, ...(outgoing ? { batch: row.batch, location: row.locationId } : {}) });
}
</script>
<template>
  <div class="wm-line-heading"><strong>物料明细</strong><BatchAddRows :count="draft.items.length" @add="add" /></div>
  <div ref="host" class="wm-form-lines">
    <div v-for="(line, index) in draft.items" :key="line.key" class="wm-manual-line-group" data-movement-line @keydown="nextMaterial($event, index)">
      <div class="wm-form-line wm-manual-line" :class="{ 'wm-manual-line-outbound': draft.kind === 'outbound' }">
      <label v-if="draft.kind === 'outbound'"><WarehouseFieldLabel required>库存批次</WarehouseFieldLabel><WarehouseEntitySelect v-model="line.stockId" label="库存批次" resource="inventory/balances" :filters="{warehouseId:draft.warehouse}" :display="stock=>`${stock.code} · ${stock.location} / ${stock.batch} / 可用 ${formatQuantity(quantityText(availableUnits(stock)))}`" :unavailable="stock=>availableUnits(stock)<=0n || ['已锁定','已封存','待处理'].includes(stock.status)" required @change="sync(line,true)" /></label>
      <template v-else><label><WarehouseFieldLabel required>物料</WarehouseFieldLabel><WarehouseEntitySelect v-model="line.materialId" label="物料" resource="master-data/materials" :filters="{status:'启用'}" required @change="sync(line,false)" /></label><label><span>批次（可自动生成）</span><WarehouseSearchSelect v-model="line.batch" free-value aria-label="批次" placeholder="批次" :fetch-key="`${state.meta.companyId}:${draft.warehouse}:${line.materialId}`" :fetch-options="params=>queries.suggestions('inventory/balances',{...params,candidateField:'batch',warehouseId:draft.warehouse,materialId:line.materialId})" /></label><label><WarehouseFieldLabel required>上架库位</WarehouseFieldLabel><WarehouseEntitySelect v-model="line.location" label="上架库位" resource="master-data/locations" :filters="{warehouseId:draft.warehouse}" :display="row=>row.code" :unavailable="row=>!['在用','预警'].includes(row.status)" required /></label></template>
      <label><WarehouseFieldLabel required>数量</WarehouseFieldLabel><input v-model="line.quantity" type="number" min="0.000001" step="0.000001" aria-label="数量" required /></label><WarehouseUnitCost v-if="draft.kind !== 'outbound'" v-model="line.unitCost" :line="line" /><WarehouseDisabledHint  :disabled="draft.items.length === 1" :reason="'至少保留一行物料明细'" label="删除物料"><button type="button" class="wm-icon-button" aria-label="删除物料" :disabled="draft.items.length === 1" @click="draft.items.splice(index, 1)"><Trash2 class="h-4 w-4" /></button></WarehouseDisabledHint>
      </div>
      <FinanceDescriptionFields v-if="showAdvanced" :draft="line" :profile="`other-${draft.kind}`" line :label="line.code ? `${line.code} · 明细业务字段` : '明细业务字段'" />
    </div>
  </div>
</template>
<style scoped>
.wm-form-lines { gap: 7px; }
.wm-manual-line {
  grid-template-columns: minmax(150px, 1.4fr) repeat(4, minmax(85px, .8fr)) 32px;
  align-items: start;
  gap: 7px;
}
.wm-manual-line-outbound { grid-template-columns: minmax(160px, 1fr) minmax(90px, .3fr) 32px; }
.wm-manual-line > * { min-width: 0; }
.wm-manual-line > label { display: grid; gap: 7px; font-size: 12px; color: var(--mj-muted); }
.wm-manual-line > .wm-disabled-hint { align-self: start; }
.wm-manual-line :deep(.wm-entity-select),
.wm-manual-line :deep(.wm-inline-filters) {
  min-width: 0;
  max-width: 100%;
}
.wm-manual-line :deep(.wm-inline-filters) {
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 4px;
  border: 0;
  background: transparent;
  padding: 0;
}
.wm-manual-line :deep(.wm-inline-filters > button) {
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  border: 1px solid var(--mj-border);
  border-radius: 6px;
  background: #fff;
  padding: 4px;
  color: var(--mj-body);
  font-size: 12px;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wm-manual-line :deep(.wm-inline-filters > button:disabled) {
  color: var(--mj-muted);
  cursor: not-allowed;
}
.wm-manual-line :deep(.wm-inline-filters > small) {
  min-width: 0;
  overflow: hidden;
  text-align: center;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
