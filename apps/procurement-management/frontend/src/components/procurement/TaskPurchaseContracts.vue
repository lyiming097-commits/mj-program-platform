<script setup>
import { computed } from 'vue';
import { PURCHASE_LABELS } from '../../domain/constants.js';
import { warehouseDispatchReason } from '../../domain/warehouse-dispatch.js';
import { contractInboundProgress } from '../../data/server/contract-inbound-progress.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import StatusBadge from './StatusBadge.vue';
import PreparationSection from './PreparationSection.vue';


const props = defineProps({
  lines: { type: Array, default: () => [] },
  state: { type: Object, required: true },
  writable: { type: Boolean, default: false },
  blockedReason: { type: String, default: '' },
});
const emit = defineEmits(['purchase', 'dispatch']);

const purchasesById = computed(() => new Map(props.state.purchases.map(purchase => [purchase.id, purchase])));
const contracts = computed(() => {
  const groups = new Map();
  for (const line of props.lines) {
    const id = line.orderId || line.purchaseOrder || line.id;
    if (!groups.has(id)) groups.set(id, { id, number: line.purchaseOrder, supplier: line.supplier,
      contractNumber:line.contractNumber,prePurchase:line.documentOrigin==='pre_purchase',status: PURCHASE_LABELS[line.status] || (line.status === 'cancelled' ? '已取消' : '状态未知'), lines: [] });
    groups.get(id).lines.push(line);
  }
  return [...groups.values()].map(contract => ({ ...contract,
    inbound: contractInboundProgress(contract.lines, purchasesById.value) }));
});
const numberPrefix = value => value?.length > 24 ? value.slice(0, -8) : value || '未编号';
const materialSummary = lines => lines.map(line => [line.item, line.itemCode].filter(Boolean).join(' · ')).join('\n');
function dispatchableIds(contract) {
  return [...new Set(contract.lines
    .map(line => line.lineId)
    .filter(id => id && !warehouseDispatchReason(props.state, id)))];
}
function dispatchReason(contract) {
  if (!props.writable) return props.blockedReason || '当前任务暂不可办理下推仓库。';
  const line = contract.lines.find(item => item.lineId && warehouseDispatchReason(props.state, item.lineId));
  return line ? warehouseDispatchReason(props.state, line.lineId) : '该合同没有可下推的采购明细。';
}
function dispatch(contract) {
  if (!props.writable||contract.prePurchase) return;
  const ids = dispatchableIds(contract);
  if (!ids.length) return;
  emit('dispatch', ids);
}
</script>

<template>
  <PreparationSection v-if="contracts.length" class="pm-related-contracts" label="关联采购单与合同">
    <template #heading><div class="pm-section-heading">
      <h3>关联采购单与合同 <span class="pm-contract-count" :aria-label="`${contracts.length} 张采购单`">{{ contracts.length }}</span></h3>
    </div></template>
    <div class="pm-contract-columns" aria-hidden="true">
      <span>采购单编号</span><span>供应商</span><span>物料摘要</span><span>状态</span><span>入库进度</span><span>下推仓库</span><span>操作</span>
    </div>
    <ul class="pm-contract-list" aria-label="关联采购单与合同列表">
      <li v-for="contract in contracts" :key="contract.id" class="pm-contract-row">
        <span class="pm-contract-number" :title="contract.number"><span class="pm-sr-only">采购单编号：</span><span class="pm-contract-number-prefix">{{ numberPrefix(contract.number) }}</span><span v-if="contract.number?.length > 24" class="pm-contract-number-suffix">{{ contract.number.slice(-8) }}</span></span>
        <span class="pm-contract-supplier" :title="contract.supplier || '待选择供应商'"><span class="pm-sr-only">供应商：</span>{{ contract.supplier || '待选择供应商' }}</span>
        <div class="pm-contract-materials" :title="materialSummary(contract.lines)">
          <span class="pm-contract-material-name">{{ contract.lines[0].item || '未填写物料名称' }}</span>
          <small>{{ contract.lines.length > 1 ? `共 ${contract.lines.length} 项物料` : contract.lines[0].itemCode || '1 项物料' }}</small>
        </div>
        <div class="pm-contract-status"><small v-if="contract.prePurchase">{{contract.contractNumber?'合同已制作':'合同待制作'}}</small><StatusBadge :value="contract.status" /></div>
        <div class="pm-contract-inbound" role="group" aria-label="入库进度" :title="contract.inbound.title">
          <span class="pm-badge" :class="`pm-badge-${contract.inbound.tone}`">{{ contract.inbound.label }}</span>
          <small v-for="(quantity, index) in contract.inbound.quantities" :key="index">{{ quantity }}</small>
        </div>
        <div class="pm-contract-dispatch"><span v-if="contract.prePurchase" class="pm-muted">到货跟进办理</span><template v-else>
          <ProcurementDisabledHint
            :disabled="!writable || !dispatchableIds(contract).length"
            :reason="dispatchReason(contract)"
            label="下推仓库"
          >
            <button
              type="button"
              class="pm-button pm-small"
              :disabled="!writable || !dispatchableIds(contract).length"
              :title="dispatchableIds(contract).length ? `将下推 ${dispatchableIds(contract).length} 条可下推明细` : dispatchReason(contract)"
              @click="dispatch(contract)"
            >下推仓库</button>
          </ProcurementDisabledHint>
          <small v-if="dispatchableIds(contract).length">可下推 {{ dispatchableIds(contract).length }} 项</small>
        </template></div>
        <div v-if="contract.prePurchase || purchasesById.get(contract.lines[0].lineId)?.contractKind==='outsourcing'" class="pm-contract-view"><button type="button" class="pm-link" :data-purchase-entry="`task:${contract.lines[0].lineId}`" @click="emit('purchase',{id:contract.lines[0].lineId,view:'order'})">{{purchasesById.get(contract.lines[0].lineId)?.contractKind==='outsourcing'?'委外单办理':'采购单办理'}}</button><button v-if="purchasesById.get(contract.lines[0].lineId)?.contractKind==='outsourcing'" type="button" class="pm-link" :data-purchase-entry="`task-contract:${contract.lines[0].lineId}`" @click="emit('purchase',{id:contract.lines[0].lineId,view:'contract'})">委外合同办理</button></div>
        <button v-else type="button" class="pm-link pm-contract-view" @click="emit('purchase', contract.lines[0].lineId)">{{contract.prePurchase?'查看采购单 / 合同':'查看合同'}}</button>
      </li>
    </ul>
  </PreparationSection>
</template>

<style scoped>
.pm-related-contracts { container-type: inline-size; container-name: related-contracts; }
.pm-contract-count { display: inline-block; margin-left: 4px; padding: 0 5px; border-radius: 4px; background: var(--mj-workspace); color: var(--mj-muted); font-size: 12px; font-weight: 500; font-variant-numeric: tabular-nums; }
.pm-contract-columns, .pm-contract-row {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr) minmax(0, 1.4fr) 80px 120px 96px 64px;
  align-items: center;
  column-gap: 8px;
  padding: 8px;
}
.pm-contract-columns { margin-top: 8px; color: var(--mj-muted); background: var(--mj-workspace); font-size: 12px; }
.pm-contract-list { margin: 0; padding: 0; list-style: none; }
.pm-contract-row { min-height: 48px; border-bottom: 1px solid var(--mj-border); font-size: 13px; }
.pm-contract-row:last-child { border-bottom: 0; }
.pm-contract-row:hover { background: var(--mj-primary-soft); }
.pm-contract-row > * { min-width: 0; }
.pm-contract-supplier, .pm-contract-material-name, .pm-contract-materials small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pm-contract-number { display: flex; font-variant-numeric: tabular-nums; white-space: nowrap; }
.pm-contract-number-prefix { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.pm-contract-number-suffix { flex-shrink: 0; }
.pm-contract-material-name { font-weight: 600; }
.pm-contract-materials small { margin-top: 3px; color: var(--mj-muted); font-size: 12px; }
.pm-contract-view { display: flex; flex-direction: column; gap: 4px; justify-self: start; white-space: nowrap; }
.pm-contract-inbound { display: flex; flex-direction: column; align-items: flex-start; gap: 3px; }
.pm-contract-inbound small { max-width: 100%; color: var(--mj-muted); font-size: 12px; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.pm-contract-dispatch { display: flex; align-items: flex-start; flex-direction: column; gap: 3px; }
.pm-contract-dispatch small { color: var(--mj-muted); font-size: 11px; white-space: nowrap; }
.pm-contract-columns, .pm-contract-row { grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr) minmax(0, 1.4fr) 80px 120px 96px 96px; }
@container related-contracts (max-width: 640px) {
  .pm-contract-columns { display: none; }
  .pm-contract-row { grid-template-columns: minmax(0, 1fr) auto; grid-template-areas: 'number status' 'supplier supplier' 'materials materials' 'inbound inbound' 'dispatch action'; row-gap: 8px; padding-block: 12px; }
  .pm-contract-number { grid-area: number; }
  .pm-contract-supplier { grid-area: supplier; }
  .pm-contract-materials { grid-area: materials; }
  .pm-contract-status { grid-area: status; justify-self: end; }
  .pm-contract-inbound { grid-area: inbound; flex-direction: row; flex-wrap: wrap; align-items: center; gap: 8px; }
  .pm-contract-dispatch { grid-area: dispatch; }
  .pm-contract-view { grid-area: action; justify-self: end; }
}
</style>
