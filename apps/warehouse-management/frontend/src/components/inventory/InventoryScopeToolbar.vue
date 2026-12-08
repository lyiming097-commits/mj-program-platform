<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import { ChevronDown, ChevronUp, Download, ScanLine, SlidersHorizontal } from "@lucide/vue";
import { computed, ref } from "vue";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { formatCurrency, formatQuantityGroups } from "@/utils/formatters.js";
import WarehouseSearchSelect from "@/components/common/WarehouseSearchSelect.vue";
const {state}=useWarehouseStore();

const props = defineProps({
  warehouse: { type: String, default: "all" },
  showWarehouse: { type: Boolean, default: true },
  values: { type: Array, default: () => [] },
  exporting: { type: Boolean, default: false },
});

const emit = defineEmits(["update:warehouse", "scan", "export", "adjust"]);
const activeValue = computed(() => props.values.find((item) => item.id === props.warehouse) || props.values[0] || null);
const warehouseBreakdownOpen = ref(false);

function cardMeta(item) {
  const identifier = state.meta.companyId === "all" && item.companyCode
    ? `${item.companyCode} · ${item.code}`
    : item.code;
  const available = formatQuantityGroups(item.availableByUnit || []);
  return [identifier, `${item.count} SKU`, `可用 ${available}`].filter(Boolean).join(' · ');
}
</script>

<template>
  <section class="wm-panel wm-inventory-scope" aria-label="仓库库存金额与操作">
    <div class="wm-inventory-scope-head">
      <div v-if="showWarehouse" class="wm-inventory-scope-title">
        <label class="wm-inventory-scope-picker">
          <span>仓库范围</span>
          <WarehouseSearchSelect
            :model-value="warehouse"
            :options="values.map(item => ({ value: item.id, label: `${item.name}${state.meta.companyId === 'all' && item.companyCode ? ` · ${item.companyCode}` : ''}` }))"
            :selected-label="activeValue ? `${activeValue.name}${state.meta.companyId === 'all' && activeValue.companyCode ? ` · ${activeValue.companyCode}` : ''}` : ''"
            placeholder="选择仓库"
            aria-label="仓库范围"
            @change="value => emit('update:warehouse', value)"
          />
        </label>
        <div class="wm-inventory-scope-summary" aria-live="polite">
          <strong>{{ formatCurrency(activeValue?.value || 0) }}</strong>
          <span>{{ activeValue?.count || 0 }} SKU</span>
          <span>可用 {{ formatQuantityGroups(activeValue?.availableByUnit || []) }}</span>
        </div>
      </div>
      <div class="wm-inventory-scope-actions">
        <span v-if="state.meta.companyId === 'all'" id="warehouse-inventory-scope-note" class="wm-settings-scope-note">全部公司仅供查看，库存调整需选择具体公司。</span>
        <button
          v-if="showWarehouse"
          type="button"
          class="wm-secondary-button"
          :aria-expanded="warehouseBreakdownOpen"
          aria-controls="inventory-warehouse-breakdown"
          @click="warehouseBreakdownOpen = !warehouseBreakdownOpen"
        >
          <component :is="warehouseBreakdownOpen ? ChevronUp : ChevronDown" class="h-4 w-4" />
          {{ warehouseBreakdownOpen ? "收起各仓金额" : "查看各仓金额" }}
        </button>
        <button type="button" class="wm-secondary-button" @click="emit('scan')"><ScanLine class="h-4 w-4" />扫码查询</button>
        <WarehouseDisabledHint  :disabled="exporting" :reason="'正在导出，请等待本次下载完成'"><button type="button" class="wm-secondary-button" :aria-busy="exporting" :disabled="exporting" :title="exporting ? '正在导出台账' : '导出当前筛选结果'" @click="emit('export')"><WarehouseLoadingState v-if="exporting" variant="button" label="正在导出…" /><template v-else><Download class="h-4 w-4" />导出台账</template></button></WarehouseDisabledHint>
        <WarehouseDisabledHint  :disabled="state.meta.companyId==='all'" :reason="'全部公司仅供查看，请先选择具体公司'"><button type="button" class="wm-secondary-button" :disabled="state.meta.companyId==='all'" :title="state.meta.companyId==='all' ? '请先选择具体公司' : '调整当前库存'" :aria-describedby="state.meta.companyId==='all' ? 'warehouse-inventory-scope-note' : undefined" @click="emit('adjust')"><SlidersHorizontal class="h-4 w-4" />库存调整</button></WarehouseDisabledHint>
      </div>
    </div>
    <div v-show="showWarehouse && warehouseBreakdownOpen" id="inventory-warehouse-breakdown" class="wm-warehouse-value-grid" aria-label="按仓库查看库存金额">
      <button v-for="item in values" :key="item.id" type="button" class="wm-warehouse-value-card" :class="{ active: warehouse === item.id }" :aria-pressed="warehouse === item.id" :title="`${item.name} · ${item.companyName || item.companyCode || ''} · ${cardMeta(item)} · ${formatCurrency(item.value)}`" @click="emit('update:warehouse', item.id)">
        <span class="wm-warehouse-card-top"><strong>{{ item.name }}</strong><b>{{ formatCurrency(item.value) }}</b></span>
        <span class="wm-warehouse-card-meta">{{ cardMeta(item) }}</span>
      </button>
    </div>
  </section>
</template>
