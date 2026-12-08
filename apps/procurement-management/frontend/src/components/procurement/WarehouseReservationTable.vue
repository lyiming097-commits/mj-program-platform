<script setup>
import { computed } from 'vue';
import DataTable from './DataTable.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import StatusBadge from './StatusBadge.vue';

const props = defineProps({
  facts: { type: Array, default: () => [] },
  statusLabels: { type: Object, required: true },
  writable: Boolean,
  busy: Boolean,
});
const emit = defineEmits(['cancel']);
const documentLabels = { outbound: '出库单', transfer: '调拨单', requisition: '生产领料单' };
const groups = computed(() => props.facts.map(fact => ({
  fact, documents: (fact.documents || []).filter(doc => doc.kind !== 'legacy-outbound'),
})));
const allocations = computed(() => props.facts.flatMap(fact => fact.allocations));
const mixedConsumption = computed(() => allocations.value.some(line => line.kind === 'transfer')
  && allocations.value.some(line => line.kind !== 'transfer'));
const columns = computed(() => [
  { key: 'warehouse', label: '仓库 / 库位', width: 180 },
  { key: 'batchNo', label: '批次', width: 130 },
  { key: 'heldQuantity', label: '已预留', width: 110 },
  { key: 'consumedQuantity', label: mixedConsumption.value ? '已领用 / 已发出'
    : allocations.value.length && allocations.value.every(line => line.kind === 'transfer') ? '已发出' : '已领用', width: mixedConsumption.value ? 140 : 110 },
  { key: 'releasedQuantity', label: '已释放', width: 110 },
]);
const quantityColumns = ['heldQuantity', 'consumedQuantity', 'releasedQuantity'];
const cancelDisabled = computed(() => !props.writable || props.busy);
const cancelReason = computed(() => !props.writable ? '当前身份或账套范围只读。' : '预留命令正在处理，请先核对结果。');

function quantity(value) {
  if (value == null || String(value).trim() === '') return '—';
  // Only trim trailing zeroes; warehouse decimal strings must not be rounded.
  return String(value).replace(/(\.\d*?[1-9])0+$|\.0+$/, '$1');
}
</script>

<template>
  <DataTable v-if="facts.length" class="pm-reservation-table" :columns="columns" :rows="allocations" label="仓储预留明细">
    <template #body>
      <tbody v-for="{ fact, documents } in groups" :key="fact.id" :aria-label="`${fact.taskNumber} 预留记录`">
        <tr class="pm-reservation-group">
          <td :colspan="columns.length">
            <div class="pm-reservation-header">
              <span class="pm-reservation-number" :title="fact.taskNumber">{{ fact.taskNumber }}</span>
              <StatusBadge :value="statusLabels[fact.status] || fact.status" />
              <ProcurementDisabledHint v-if="fact.status==='active'&&!fact.cancelRequested" :disabled="cancelDisabled" :reason="cancelReason">
                <button type="button" class="pm-link pm-reservation-cancel" :disabled="cancelDisabled" @click="emit('cancel',fact)">取消剩余预留</button>
              </ProcurementDisabledHint>
            </div>
          </td>
        </tr>
        <tr v-for="line in fact.allocations" :key="line.id" class="pm-reservation-allocation">
          <td><div class="pm-reservation-place"><span>{{ line.warehouseName || '—' }}</span><span class="pm-reservation-location">· {{ line.locationCode || '—' }}</span></div></td>
          <td><span class="pm-reservation-batch" :title="line.batchNo">{{ line.batchNo || '—' }}</span></td>
          <td v-for="key in quantityColumns" :key="key" class="pm-reservation-quantity">
            <span>{{ quantity(line[key]) }} <small>{{ line.unit || '（单位缺失）' }}</small><small v-if="key==='consumedQuantity'&&mixedConsumption"> · {{ line.kind==='transfer'?'已发出':'已领用' }}</small></span>
          </td>
        </tr>
        <tr v-if="!fact.allocations.length" class="pm-reservation-empty"><td :colspan="columns.length">暂无仓储分配明细</td></tr>
        <tr v-if="documents.length || (fact.purpose==='production'&&fact.linkState==='awaiting-production')" class="pm-reservation-related">
          <td :colspan="columns.length">
            <div class="pm-reservation-related-content">
              <p v-if="fact.purpose==='production'&&fact.linkState==='awaiting-production'" class="pm-reservation-pending">待关联生产任务：任务下发并确认材料归属后生成生产领料单。</p>
              <div v-if="documents.length" class="pm-reservation-documents" role="group" aria-label="关联仓储单据">
                <span class="pm-reservation-document-label">关联单据：</span>
                <span v-for="doc in documents" :key="`${doc.kind}:${doc.id}`" class="pm-reservation-document">
                  <span class="pm-reservation-document-label">{{ documentLabels[doc.kind] || '单据' }}</span>
                  <span class="pm-reservation-document-number">{{ doc.number }}</span>
                  <StatusBadge :value="doc.status" />
                </span>
              </div>
            </div>
          </td>
        </tr>
      </tbody>
    </template>
  </DataTable>
</template>

<style scoped>
.pm-reservation-table { container-type: inline-size; flex: none; width: 100%; min-width: 0; min-height: 0; max-height: none; scrollbar-width: none; }
.pm-reservation-table::-webkit-scrollbar { display: none; }
.pm-reservation-table :deep(.pm-table th:nth-child(n+3)) { text-align: right; }
.pm-reservation-table :deep(.pm-table th) { height: 32px; padding: 6px 8px; }
.pm-reservation-table :deep(.pm-table td) { height: 40px; padding: 6px 8px; font-size: 13px; }
.pm-reservation-table .pm-reservation-group > td { height: 36px; padding: 0; border-top: 1px solid var(--mj-border); background: var(--mj-workspace); }
.pm-reservation-table tbody:first-of-type .pm-reservation-group > td { border-top: 0; }
.pm-reservation-header, .pm-reservation-related-content { position: sticky; left: 0; box-sizing: border-box; width: min(100%, 100cqi); padding: 4px 8px; }
.pm-reservation-header { display: flex; align-items: center; gap: 8px; min-height: 36px; }
.pm-reservation-number { min-width: 0; overflow: hidden; color: var(--mj-body); font-variant-numeric: tabular-nums; text-overflow: ellipsis; white-space: nowrap; }
.pm-reservation-header :deep(.pm-badge) { flex: none; }
.pm-reservation-header :deep(.pm-disabled-hint.is-disabled) { flex: none; margin-left: auto; }
.pm-reservation-cancel { flex: none; margin-left: auto; min-height: 28px; color: var(--mj-danger); font-size: 12px; white-space: nowrap; }
.pm-reservation-cancel:hover:enabled { color: var(--mj-danger); text-decoration: underline; }
.pm-reservation-allocation { height: 40px; }
.pm-reservation-place { display: flex; flex-wrap: wrap; gap: 2px 4px; overflow-wrap: anywhere; white-space: normal; line-height: 1.5; }
.pm-reservation-location, .pm-reservation-quantity small { color: var(--mj-muted); font-size: 12px; }
.pm-reservation-batch { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pm-reservation-quantity { text-align: right; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; white-space: normal; }
.pm-reservation-table .pm-reservation-related > td { height: auto; padding: 0; }
.pm-reservation-related-content { padding-block: 6px; }
.pm-reservation-documents { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; font-size: 12px; }
.pm-reservation-document { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 4px; min-width: 0; max-width: 100%; }
.pm-reservation-document-label { flex: none; color: var(--mj-muted); }
.pm-reservation-document-number { overflow-wrap: anywhere; white-space: normal; font-variant-numeric: tabular-nums; }
.pm-reservation-pending { margin: 0; color: var(--mj-muted); font-size: 12px; line-height: 1.5; overflow-wrap: anywhere; white-space: normal; }
.pm-reservation-pending + .pm-reservation-documents { margin-top: 4px; }
.pm-reservation-empty { color: var(--mj-muted); }
</style>
