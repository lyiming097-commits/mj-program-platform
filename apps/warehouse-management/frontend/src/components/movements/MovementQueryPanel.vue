<script setup>
import { reactive, ref, watch } from "vue";
import { ChevronDown, ChevronUp, Search } from "@lucide/vue";
import WarehouseSearchSelect from "@/components/common/WarehouseSearchSelect.vue";
import WarehouseTableFilter from "@/components/common/WarehouseTableFilter.vue";
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { provideSearchSelectScope } from '@/composables/useSearchSelectScope.js';

const props = defineProps({
  kind: { type: String, required: true },
  types: { type: Array, default: () => [] },
  statuses: { type: Array, default: () => [] },
  warehouses: { type: Array, default: () => [] },
  applied: { type: Object, default: null },
  appliedSummary: { type: Array, default: () => [] },
  resultCount: { type: Number, default: 0 },
});
const emit = defineEmits(["apply", "reset"]);
const { state, queries } = useWarehouseStore();

const collapsed = ref(true);
const advanced = ref(false);
const draft = reactive({ id: "", recordType: "", status: "", warehouse: "", dateStart: "", dateEnd: "", material: "", party: "", source: "", owner: "" });
provideSearchSelectScope(()=>[state.meta.companyId,props.kind,draft]);

function movementSuggestions(field, params) {
  return queries.suggestions("operations/movement-sources", {
    direction: props.kind,
    sourceType: "all",
    candidateField: field,
    view: "sources",
    filters: JSON.stringify(draft),
    ...params,
  });
}

function warehouseSuggestions(params) {
  return queries.suggestions("master-data/warehouses", { candidateField: "name", ...params });
}

function warehouseLabel(value) {
  return props.warehouses.find(row => String(row.id) === String(value))?.name || "";
}

function loadApplied() {
  Object.keys(draft).forEach((key) => { draft[key] = props.applied?.[key] || ""; });
}

function applyQuery() {
  emit("apply", { ...draft });
}

function resetQuery() {
  Object.keys(draft).forEach((key) => { draft[key] = ""; });
  emit("reset");
}

watch(() => props.applied, loadApplied, { deep: true, immediate: true });
</script>

<template>
  <section class="wm-movement-query-panel">
    <button type="button" class="wm-movement-query-toggle" :aria-expanded="!collapsed" @click="collapsed = !collapsed">
      <span><Search class="h-4 w-4" />{{ kind === "inbound" ? "入库" : "出库" }}单查询</span>
      <span>{{ collapsed ? "展开查询" : "收起查询" }}<ChevronDown v-if="collapsed" class="h-4 w-4" /><ChevronUp v-else class="h-4 w-4" /></span>
    </button>
    <form v-if="!collapsed" class="wm-movement-query-body" @submit.prevent="applyQuery">
      <label><span>单据号</span><WarehouseSearchSelect v-model="draft.id" free-value placeholder="单号 / 条码 / 来源" aria-label="单据号" :fetch-options="params => movementSuggestions('id', params)" /></label>
      <label><span>业务类型</span><WarehouseTableFilter v-model="draft.recordType" placeholder="全部业务类型" aria-label="业务类型" :options="types" /></label>
      <label><span>单据状态</span><WarehouseTableFilter v-model="draft.status" placeholder="全部单据状态" aria-label="单据状态" :options="statuses" /></label>
      <label><span>仓库</span><WarehouseSearchSelect v-model="draft.warehouse" placeholder="全部仓库" aria-label="仓库" :selected-label="warehouseLabel(draft.warehouse)" :options="warehouses.map(row => ({value: row.id, label: `${row.name}${row.companyName ? ` · ${row.companyName}` : ''}`}))" :fetch-options="warehouseSuggestions" /></label>
      <label class="wm-movement-date-field"><span>单据日期</span><div><WarehouseDatePicker v-model="draft.dateStart" control-height="28px" placeholder="开始日期" aria-label="起始日期" /><i>至</i><WarehouseDatePicker v-model="draft.dateEnd" control-height="28px" placeholder="结束日期" aria-label="终止日期" /></div></label>
      <div v-if="advanced" class="wm-movement-query-advanced">
        <label><span>物料</span><WarehouseSearchSelect v-model="draft.material" free-value placeholder="物料编码 / 名称 / 规格" aria-label="物料" :fetch-options="params => movementSuggestions('material', params)" /></label>
        <label><span>{{ kind === "inbound" ? "往来方" : "去向" }}</span><WarehouseSearchSelect v-model="draft.party" free-value :placeholder="kind === 'inbound' ? '供应商 / 车间' : '客户 / 部门 / 车间'" :aria-label="kind === 'inbound' ? '往来方' : '去向'" :fetch-options="params => movementSuggestions('party', params)" /></label>
        <label><span>来源单据</span><WarehouseSearchSelect v-model="draft.source" free-value placeholder="采购单 / 任务单 / 来源单号" aria-label="来源单据" :fetch-options="params => movementSuggestions('source', params)" /></label>
        <label><span>经办人</span><WarehouseSearchSelect v-model="draft.owner" free-value placeholder="经办人姓名" aria-label="经办人" :fetch-options="params => movementSuggestions('owner', params)" /></label>
      </div>
      <div class="wm-movement-query-footer">
        <button type="button" class="wm-movement-query-more" :aria-expanded="advanced" @click="advanced = !advanced">{{ advanced ? "收起条件" : "更多条件" }}</button>
        <button type="button" class="wm-link-button" @click="resetQuery">重置</button>
        <button type="submit" class="wm-primary-button"><Search class="h-4 w-4" />查询</button>
      </div>
    </form>
    <div v-if="applied" class="wm-movement-query-applied" aria-live="polite">
      <strong>匹配 {{ resultCount }} 笔</strong>
      <span v-for="summary in appliedSummary.length ? appliedSummary : ['全部日期 · 全部条件']" :key="summary">{{ summary }}</span>
    </div>
  </section>
</template>
