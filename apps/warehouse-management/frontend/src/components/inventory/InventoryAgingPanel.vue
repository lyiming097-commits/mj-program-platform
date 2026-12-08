<script setup>
import { disabledRegion as vDisabledRegion } from '@/utils/disabledRegion.js';
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { provideSearchSelectScope } from '@/composables/useSearchSelectScope.js';
import { computed, reactive, ref, watch } from "vue";
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import { usePagedWarehouseList } from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';

import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import { availableQuantity } from "@/data/warehouseSelectors.js";
import { transferRestriction as stockTransferRestriction } from "@/data/warehouseTransferRules.js";
import { useWarehouseStore, loadWarehouseWorkspace } from "@/data/warehouseStore.js";
import {
  selectInventoryAgingRows,
  selectInventoryAgingSummary,
} from "@/data/inventorySelectors.js";
import { formatCurrency } from "@/utils/formatters.js";
import WarehouseTableFilter from "@/components/common/WarehouseTableFilter.vue";
import WarehouseCategorySelect from '@/components/common/WarehouseCategorySelect.vue';
import {categoryParameters} from '@/data/materialCategories.js';
import {loadDefaultLocations} from '@/data/formWorkspace.js';
import {useWarehouseToast} from '@/composables/useWarehouseToast.js';

const props = defineProps({
  initialMode: { type: String, default: "risk" },
  showSummary: { type: Boolean, default: true },
  busy: Boolean,
});
const emit = defineEmits(["close", "transfer", "lock", "open-detail"]);
const { state, queries } = useWarehouseStore();
const feedback = useWarehouseToast();
const metadataError=ref('');
watch(()=>state.meta.companyId,async()=>{
  metadataError.value='';
  try {
    await loadWarehouseWorkspace(state.meta.companyId,['warehouses']);
    await loadDefaultLocations({state,queries},state.warehouses.filter(row=>row.status==='在用' && ['待处理库','封存库','隔离库'].includes(row.type)).map(row=>row.id));
  }catch(error){metadataError.value=error.message;}
},{immediate:true});
const mode = ref("risk");
const modes = [
  { id: "risk", label: "异常关注" },
  { id: "fast", label: "短库龄高频" },
  { id: "aged", label: "长库龄低频" },
  { id: "all", label: "全部库存" },
];
const filterMemory = reactive(
  Object.fromEntries(
    modes.map(({ id }) => [id, { material: "", warehouse: "", location: "", category:'' }]),
  ),
);
const filters = computed(() => filterMemory[mode.value]);
provideSearchSelectScope(()=>[state.meta.companyId,mode.value,filters.value]);
const list=usePagedWarehouseList('inventory:aging','inventory/aging',()=>({mode:mode.value,
  keyword:filters.value.material,warehouseId:filters.value.warehouse,locationId:filters.value.location,...categoryParameters(filters.value.category)}));
const summary = computed(() => list.result.value.summary || {totalValue:0,agedValue:0,fastValue:0,riskCount:0});
const rows = computed(() => selectInventoryAgingRows({...state,stock:list.rows.value}, mode.value, {}));
const locationCandidates=params=>queries.options('master-data/locations',{...params,warehouseId:filters.value.warehouse})
  .then(response=>({...response,items:response.items.map(row=>({value:row.id,label:row.code}))}));
const materialCandidates=params=>queries.suggestions('inventory/aging',{...params,candidateField:'keyword',
  mode:mode.value,warehouseId:filters.value.warehouse,locationId:filters.value.location,...categoryParameters(filters.value.category)});
const warehouses = computed(() => state.warehouses);
const locations = computed(() =>
  state.locations.filter(
    (row) =>
      !filters.value.warehouse || row.warehouseId === filters.value.warehouse,
  ),
);
function destination(item, type) {
  return warehouses.value.find(
    (row) =>
      row.companyId === item.row.companyId &&
      row.type === type &&
      row.status === "在用",
  );
}

function resetFilters() {
  Object.assign(filters.value, { material: "", warehouse: "", location: "", category:'' });
}

function transferRestriction(item, target) {
  if (state.meta.companyId === "all") return "请先选择具体公司";
  if (props.busy) return "请求处理中";
  if (metadataError.value) return metadataError.value;
  return stockTransferRestriction(state, item.row, target);
}

function transfer(item, target, event) {
  const restriction = transferRestriction(item, target);
  if (restriction) {
    feedback.warning(restriction);
    return;
  }
  emit("transfer", {
    stockId: item.row.id,
    from: item.row.warehouseId,
    to: target.id,
    quantity: Math.min(1, availableQuantity(item.row)),
    trigger: event?.currentTarget || null,
  });
}

watch(() => state.meta.companyId, () => {
  for (const values of Object.values(filterMemory)) Object.assign(values, {material:'',warehouse:'',location:'',category:''});
});
watch(
  () => props.initialMode,
  () => {
    mode.value = props.initialMode || "risk";
    resetFilters();
  },
  { immediate: true },
);
watch(
  () => filters.value.warehouse,
  () => {
    filters.value.location = "";
  },
);
defineExpose({
  setMode: (value) => {
    mode.value = value;
  },
});
</script>
<template>
  <div class="wm-inventory-aging-body">
    <div v-if="showSummary" class="wm-inventory-aging-summary">
      <button
        type="button"
        :class="{ active: mode === 'all' }"
        @click="mode = 'all'"
      >
        <span>总库存金额</span
        ><strong>{{ formatCurrency(summary.totalValue) }}</strong>
      </button>
      <button
        type="button"
        :class="{ active: mode === 'aged' }"
        @click="mode = 'aged'"
      >
        <span>长库龄低频金额</span
        ><strong>{{ formatCurrency(summary.agedValue) }}</strong>
      </button>
      <button
        type="button"
        :class="{ active: mode === 'fast' }"
        @click="mode = 'fast'"
      >
        <span>短库龄高频金额</span
        ><strong>{{ formatCurrency(summary.fastValue) }}</strong>
      </button>
      <button
        type="button"
        :class="{ active: mode === 'risk' }"
        @click="mode = 'risk'"
      >
        <span>需要处理</span><strong>{{ summary.riskCount }} 项</strong>
      </button>
    </div>
    <div class="wm-inventory-aging-toolbar">
      <div
        class="wm-inventory-aging-modes"
        role="tablist"
        aria-label="库龄分析模式"
      >
        <button
          v-for="item in modes"
          :key="item.id"
          type="button"
          :class="{ active: mode === item.id }"
          role="tab"
          :aria-label="item.label"
          :aria-selected="mode === item.id"
          @click="mode = item.id"
        >
          {{ item.label
          }}<span
            v-if="!showSummary && (item.id === 'aged' || item.id === 'fast')"
            class="wm-inventory-aging-mode-value"
            >{{
              formatCurrency(
                item.id === "aged" ? summary.agedValue : summary.fastValue,
              )
            }}</span
          >
        </button>
      </div>
      <button type="button" class="wm-link-button" @click="resetFilters">
        清空筛选
      </button>
    </div>
    <WarehouseCategorySelect v-model="filters.category" pending label="库龄物料分类" :disabled="busy" disabled-reason="正在处理库存，请稍候" />
    <div
      class="wm-inventory-aging-table"
      v-disabled-region="{ disabled: list.result.value.loading, reason: '正在加载库龄分析，请稍候' }"
      role="region"
      aria-label="库龄分析物料明细"
    >
      <div class="wm-inventory-aging-row header">
        <span>物料</span>
        <span>仓库</span>
        <span>库位</span>
        <span>库存金额</span>
        <span>库龄</span>
        <span>近 30 天出入库</span>
        <span>建议</span>
        <span>操作</span>
      </div>
      <div class="wm-inventory-aging-row filter">
        <span><WarehouseTableFilter
          v-model="filters.material"
          free-value
          placeholder="编码 / 名称"
          aria-label="筛选物料"
          :fetch-options="materialCandidates"
        /></span>
        <span><WarehouseTableFilter
          v-model="filters.warehouse"
          aria-label="筛选仓库"
          placeholder="全部仓库"
          :options="
            warehouses.map((warehouse) => ({
              value: warehouse.id,
              label: warehouse.name,
            }))
          "
        /></span>
        <span><WarehouseTableFilter
          v-model="filters.location"
          aria-label="筛选库位"
          placeholder="全部库位"
          :fetch-options="locationCandidates"
          :options="
            locations.map((location) => ({
              value: location.id,
              label: location.code,
            }))
          "
        /></span>
        <span></span><span></span><span></span><span></span><span></span>
      </div>
      <div
        v-for="item in rows"
        :key="item.row.id"
        :inert="list.result.value.loading ? true : undefined"
        v-record-row="{ open: () => emit('open-detail', item.row), disabled: busy || list.result.value.loading , reason: (busy ? ('正在处理当前操作，请稍候') : ('正在加载列表，请稍候')) }"
        class="wm-inventory-aging-row"
        :class="{ risk: item.abnormal }"
      >
        <span
          ><strong>{{ item.row.code }} · {{ item.row.name }}</strong
          ><small>{{ item.row.spec }}</small></span
        >
        <span>{{ item.row.warehouse }}</span
        ><span>{{ item.row.location }}</span
        ><span
          ><strong>{{ formatCurrency(item.value) }}</strong></span
        ><span
          ><strong>{{ item.ageDays }} 天</strong></span
        ><span
          ><strong>{{ item.movement30d }} 次</strong></span
        ><span><WarehouseStatusBadge :status="item.suggestion" /></span
        ><span class="actions"
          ><WarehouseDisabledHint  :disabled="
              Boolean(transferRestriction(item, destination(item, '待处理库')))
            " :reason="transferRestriction(item, destination(item, '待处理库'))"><button
            type="button"
            class="wm-link-button"
            :disabled="
              Boolean(transferRestriction(item, destination(item, '待处理库')))
            "
            :title="transferRestriction(item, destination(item, '待处理库'))"
            @click="transfer(item, destination(item, '待处理库'), $event)"
          >
            待处理</button
          ></WarehouseDisabledHint><WarehouseDisabledHint  :disabled="
              Boolean(transferRestriction(item, destination(item, '封存库')))
            " :reason="transferRestriction(item, destination(item, '封存库'))"><button
            type="button"
            class="wm-link-button"
            :disabled="
              Boolean(transferRestriction(item, destination(item, '封存库')))
            "
            :title="transferRestriction(item, destination(item, '封存库'))"
            @click="transfer(item, destination(item, '封存库'), $event)"
          >
            封存</button
          ></WarehouseDisabledHint><WarehouseDisabledHint  :disabled="busy || state.meta.companyId === 'all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button
            type="button"
            class="wm-link-button"
            :disabled="busy || state.meta.companyId === 'all'"
            :title="state.meta.companyId === 'all' ? '请先选择具体公司' : ''"
            @click="emit('lock', item.row)"
          >
            {{ item.row.status === "已锁定" ? "解除锁定" : "锁定" }}
          </button></WarehouseDisabledHint></span
        >
      </div>
      <div v-if="!list.result.value.loading && !list.result.value.error && !rows.length" class="wm-inventory-aging-empty">
        没有匹配的物料
      </div>
    </div>
    <WarehousePagination :request-key="list.result.value.ticket" :loaded="list.result.value.hasResult" v-model:page="list.page.value" v-model:page-size="list.pageSize.value" :total="list.result.value.pagination.total" :loading="list.result.value.loading" :error="list.result.value.error" @retry="list.reload()" />
  </div>
</template>
