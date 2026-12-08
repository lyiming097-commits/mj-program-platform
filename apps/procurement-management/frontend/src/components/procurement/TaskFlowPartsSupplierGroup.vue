<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { computed, ref } from 'vue';
import { ChevronDown, ChevronRight } from '@lucide/vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { partsStockPlan } from '../../domain/parts-stock.js';
import { partsSupplierContracts } from '../../domain/preparation-purchase-groups.js';

const props = defineProps({ group: Object, expanded: Boolean, ui: Object, purchases: Array, disabledReason: String });
const emit = defineEmits(['toggle', 'action']);
const arrivals = ref(new Set());
const selected = computed(() => props.group.rows.filter(part => part.selected && props.ui.canSelectPart(part)));
const available = computed(() => props.group.rows.filter(props.ui.canSelectPart));
const plan = computed(() => {
  const ids = new Set(selected.value.map(part => part.id));
  return partsStockPlan(props.ui.draft.parts.map(part => ({ ...part, selected: ids.has(part.id) })));
});
const createLabel = computed(() => {
  const stock = selected.value.some(part => Number(plan.value.get(part.id)?.stock) > 0);
  const purchase = selected.value.some(part => Number(plan.value.get(part.id)?.purchase) > 0);
  return stock && purchase ? '保存库存计划并制作采购单' : stock ? '保存库存使用计划' : '制作采购单';
});
const createReason = computed(() => props.disabledReason || (available.value.length ? '' : '本组没有待办理物料。'));
const dispatch = computed(() => props.ui.partsDispatchFor(props.group.rows));
const dispatchReason = computed(() => props.ui.busy ? '正在办理操作，请稍候再试。'
  : props.ui.committed || props.ui.uncertain ? '请先通过底部按钮完成当前保存。' : dispatch.value.reason);
const contracts = computed(() => partsSupplierContracts(props.group.rows, props.purchases));
const format = value => formatDecimal(value, '—', { grouped: true });

function create(event) {
  if (createReason.value) return;
  props.ui.submitMaterialGroup(props.group.rows);
}
function toggleArrival(key) {
  const next = new Set(arrivals.value);
  if (next.has(key)) next.delete(key);
  else next.add(key);
  arrivals.value = next;
}
</script>

<template>
  <div class="pm-parts-supplier-group" :aria-label="`${group.label}公共操作`">
    <div class="pm-parts-supplier-heading">
      <button class="pm-parts-supplier-toggle" type="button" :aria-label="`${group.label}物料分组`" :aria-expanded="expanded" @click="emit('toggle')">
        <ChevronDown v-if="expanded" :size="14" /><ChevronRight v-else :size="14" />
        <strong>{{ group.label }}</strong><span>{{ group.rows.length }} 条记录</span>
      </button>
      <div v-validation-field="{ key: ui.materialGroupKey(group.rows), value: selected, identity: group.key, label: '本组待办理物料' }" class="pm-parts-supplier-actions" role="group" :aria-label="`${group.label}采购操作`">
        <span class="pm-muted">已选 {{ selected.length }} 项 · 可下推 {{ dispatch.purchaseIds.length }} 项</span>
        <ProcurementDisabledHint :disabled="Boolean(createReason)" :reason="createReason">
          <button class="pm-button pm-primary" type="button" :disabled="Boolean(createReason)" @click="create">{{ createLabel }}（{{ selected.length }} 项）</button>
        </ProcurementDisabledHint>
        <ProcurementDisabledHint :disabled="Boolean(dispatchReason)" :reason="dispatchReason">
          <button class="pm-button" type="button" :disabled="Boolean(dispatchReason)" @click="ui.dispatchParts(group.rows)">下推仓库</button>
        </ProcurementDisabledHint>
      </div>
    </div>
    <ul v-if="expanded && contracts.length" class="pm-parts-supplier-contracts" :aria-label="`${group.label}采购单列表`">
      <li v-for="contract in contracts" :key="contract.key">
        <div class="pm-parts-supplier-contract-heading">
          <span class="pm-parts-supplier-contract-number">{{ contract.number }}</span><span class="pm-muted">{{ contract.lines.length }} 项物料</span>
          <button class="pm-link" type="button" @click="ui.contract({ purchaseId: contract.purchaseId })">查看采购单</button>
          <button class="pm-link" type="button" :aria-expanded="arrivals.has(contract.key)" @click="toggleArrival(contract.key)">到货情况</button>
        </div>
        <ul v-if="arrivals.has(contract.key)" class="pm-parts-supplier-arrivals" :aria-label="`${contract.number}到货明细`">
          <li v-for="line in contract.lines" :key="line.id">
            <span>{{ line.name }}<small>{{ line.code }}</small></span>
            <span>采购 {{ format(line.quantity) }} {{ line.unit }}</span><span>到货 {{ format(line.received) }} {{ line.unit }}</span><span>合格入库 {{ format(line.stored) }} {{ line.unit }}</span>
            <button class="pm-link" type="button" :aria-label="`${line.name}查看到货明细`" @click="emit('action','purchase-execution',{purchaseId:line.id})">查看 / 跟进</button>
          </li>
        </ul>
      </li>
    </ul>
  </div>
</template>
