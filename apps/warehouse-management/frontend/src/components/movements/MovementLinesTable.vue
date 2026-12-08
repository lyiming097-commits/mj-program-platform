<script setup>
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { provideSearchSelectScope } from '@/composables/useSearchSelectScope.js';
import { computed } from "vue";
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import WarehouseTableScroll from "@/components/common/WarehouseTableScroll.vue";
import WarehouseTableFilter from "@/components/common/WarehouseTableFilter.vue";
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import WarehouseSelectionHint from "@/components/common/WarehouseSelectionHint.vue";
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import {
  movementColumns,
  movementColumnValue,
} from "@/data/movementColumns.js";
import { movementNextAction } from "@/data/movementSelectors.js";
import { formatQuantity } from "@/utils/quantities.js";
import {movementStatusOptions,movementTypes} from '@/data/listFilterOptions.js';
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { SCREENSHOT_FIELD_MAP } from '@/data/finance/screenshotFields.js';
const props = defineProps({
  rows: { type: Array, default: () => [] },
  fields: { type: Array, default: () => [] },
  filters: { type: Object, default: () => ({}) },
  kind: String,
  sourceType: { type: String, default: "all" },
  actual: Boolean,
  readOnly: Boolean,
  loading: Boolean,
  requestKey: { type: [String, Number], default: "" },
  error: String,
  selectable: Boolean,
  reserveSelectionColumn: Boolean,
  centered: Boolean,
  selectedKeys: { type: Array, default: () => [] },
  selectionKey: { type: Function, default: row => row.id },
  selectionHeaderReason: { type: String, default: '' },
  selectionEligibility: {
    type: Function,
    default: (row) => ({
      canWork: row.canWork,
      disabledReason: row.disabledReason,
    }),
  },
  sort: { type: String, default: "date-desc" },
  sortable: { type: Boolean, default: true },
  expanded: Boolean,
});
const emit = defineEmits([
  "open",
  "work",
  "advance",
  "select",
  "select-all",
  "sort",
  "filter",
  "selection-blocked",
]);
const { state, queries } = useWarehouseStore();
provideSearchSelectScope(()=>[state.meta.companyId,props.kind,props.sourceType,props.actual,props.filters]);
const statusOptions = computed(() => movementStatusOptions({
  kind: props.kind,
  sourceType: props.sourceType,
  actual: props.actual,
  rows: props.rows,
  value: props.filters.status,
}));
const columns = computed(() => movementColumns(props.fields, props.kind, {
  sourceType: props.sourceType,
  actual: props.actual,
  expanded: props.expanded,
  configuration: state.meta.companyId === 'all' ? [] : state.settings.movementListFields,
}));
const hasSelectionColumn = computed(
  () => props.selectable || props.reserveSelectionColumn,
);
const width = computed(() =>
  columns.value.reduce(
    (sum, col) => sum + col.width,
    hasSelectionColumn.value ? 45 : 0,
  ),
);
const lines = (row) => (row.items?.length ? row.items : [{}]);
function selectionState(row) {
  if (props.loading) {
    return { canWork: false, reason: "列表加载中，暂不能选择" };
  }
  if (props.readOnly) {
    return { canWork: false, reason: "全部公司仅供查看，请先选择具体公司" };
  }
  const eligibility = props.selectionEligibility(row) || {};
  return {
    canWork: eligibility.canWork === true,
    reason: eligibility.canWork === true
      ? ""
      : eligibility.disabledReason || "当前记录不可办理",
  };
}
const eligibleRows = computed(() =>
  props.rows.filter((row) => selectionState(row).canWork),
);
const selectedCount = computed(
  () =>
    eligibleRows.value.filter((row) => props.selectedKeys.includes(props.selectionKey(row)))
      .length,
);
const headerSelectionReason = computed(() => {
  if (props.loading) return "列表加载中";
  if (props.readOnly) return "全部公司仅供查看";
  if (props.selectionHeaderReason) return props.selectionHeaderReason;
  if (!props.rows.length) return "当前页没有记录";
  if (!eligibleRows.value.length) return "当前没有可办理记录";
  return "";
});
const headerSelectionSummary = computed(() =>
  !props.loading && !props.readOnly && eligibleRows.value.length
    ? `可选 ${eligibleRows.value.length} 笔`
    : "",
);
function selectionHintId(row) {
  const key = row.recordKey || row.sourceKey || `${props.kind}:${row.id}`;
  return `wm-selection-reason-${String(key).replace(/[^a-zA-Z0-9_-]/g, "-")}`;
}
const next = (row) => movementNextAction(row.kind || props.kind, row);
const sortState = (col) =>
  props.sort.startsWith(`${col.sort}-`)
    ? props.sort.endsWith("asc")
      ? "ascending"
      : "descending"
    : "none";
function sortBy(col) {
  if (col.sort)
    emit(
      "sort",
      `${col.sort}-${sortState(col) === "ascending" ? "desc" : "asc"}`,
    );
}
function candidateOptions(field, params, customField) {
  if (field === "warehouse") {
    return queries.suggestions("master-data/warehouses", { candidateField: "name", ...params })
      .then(response => ({ ...response, items: response.items.map(row => ({ value: row.value, label: row.label })) }));
  }
  if (!["id", "party", "owner", "source", "material", "code", "name", "spec", "unit", "location", "quantity"].includes(field) && !SCREENSHOT_FIELD_MAP.get(field)?.filter) return Promise.resolve({items:[],pagination:{page:1,pageSize:50,total:0}});
  return queries.suggestions(`operations/movement-${props.actual ? "records" : "sources"}`, {
    direction: props.kind,
    sourceType: props.sourceType,
    view: props.actual ? "records" : "sources",
    candidateField: field,
    customField,
    filters: JSON.stringify(props.filters),
    ...params,
  });
}
</script>
<template>
  <div class="wm-movement-table-shell" :aria-busy="loading">
    <WarehouseLoadingState
      v-if="loading"
      class="wm-movement-table-loading"
      variant="panel"
      :label="actual ? '正在加载实际记录…' : '正在加载来源单据…'"
      :request-key="requestKey"
    />
    <WarehouseTableScroll
      :label="actual ? '实际单据物料明细' : '来源单物料明细'"
      :min-width="`${width}px`"
    >
    <table v-disabled-region="{ disabled: loading, reason: '正在加载数据，请稍候' }"
      class="wm-data-table wm-movement-lines-table"
      :class="[
        actual ? 'wm-movement-record-table' : 'wm-source-table',
        'wm-product-style-table',
        { 'wm-has-selection-column': hasSelectionColumn },
        { 'wm-centered': centered },
      ]"
    >
      <colgroup>
        <col v-if="hasSelectionColumn" style="width: 45px" />
        <col
          v-for="col in columns"
          :key="col.key"
          :style="{ width: `${col.width}px` }"
        />
      </colgroup>
      <thead>
        <tr>
          <th
            v-if="hasSelectionColumn"
            class="wm-frozen-selection"
            aria-hidden="true"
          ></th>
          <th
            v-for="col in columns"
            :key="col.key"
            :class="col.sticky ? `wm-frozen-${col.sticky}` : ''"
            :aria-sort="sortable && col.sort ? sortState(col) : undefined"
          >
            <button
              v-if="sortable && col.sort"
              type="button"
              class="wm-table-sort"
              @click="sortBy(col)"
            >
              {{ col.label }}
              {{ sortState(col) === "ascending" ? "↑" : sortState(col) === "descending" ? "↓" : "" }}
            </button>
            <template v-else>{{ col.label }}</template>
          </th>
        </tr>
        <tr class="wm-table-filter-row">
          <th v-if="hasSelectionColumn" class="wm-frozen-selection">
            <WarehouseSelectionHint
              v-if="selectable"
              id="wm-selection-header-reason"
              :reason="headerSelectionReason"
              label="全选提示"
              @blocked="emit('selection-blocked', $event)"
            >
              <input
                type="checkbox"
                aria-label="全选当前页可办理单据"
                :aria-describedby="headerSelectionReason ? 'wm-selection-header-reason' : undefined"
                :disabled="loading || readOnly || !eligibleRows.length || Boolean(selectionHeaderReason)"
                :checked="
                  eligibleRows.length > 0 && selectedCount === eligibleRows.length
                "
                :indeterminate="
                  selectedCount > 0 && selectedCount < eligibleRows.length
                "
                @change="emit('select-all', $event.target.checked)"
              />
            </WarehouseSelectionHint>
            <small
              v-if="selectable && headerSelectionSummary"
              class="wm-selection-summary"
            >{{ headerSelectionSummary }}</small>
          </th>
          <th v-for="col in columns" :key="col.key">
            <WarehouseTableFilter
              v-if="col.key === 'number'"
              aria-label="筛选单据号"
              placeholder="搜索或输入"
              :model-value="filters.id || ''"
              :fetch-options="params => candidateOptions('id', params)"
              free-value
              @update:model-value="emit('filter', 'id', $event)"
            /><WarehouseTableFilter
              v-else-if="col.key === 'status'"
              aria-label="筛选状态"
              :model-value="filters.status || ''"
              placeholder="全部状态"
              :options="statusOptions"
              @update:model-value="emit('filter', 'status', $event)"
            /><WarehouseTableFilter
              v-else-if="col.key === 'type'"
              aria-label="筛选单据类型"
              :model-value="filters.recordType || ''"
              placeholder="全部类型"
              :options="[
                ...new Set([...(movementTypes[kind] || []),...rows.map((row) => row.type).filter(Boolean)]),
              ]"
              @update:model-value="emit('filter', 'recordType', $event)"
            /><WarehouseTableFilter
              v-else-if="col.key === 'warehouse'"
              aria-label="筛选仓库"
              placeholder="全部仓库"
              :model-value="filters.warehouse || ''"
              :fetch-options="params => candidateOptions('warehouse', params)"
              :free-value="false"
              @update:model-value="emit('filter', 'warehouse', $event)"
            /><div
              v-else-if="col.key === 'date'"
              class="wm-table-date-range"
            >
              <WarehouseDatePicker
                :model-value="filters.dateStart || ''"
                control-height="28px"
                placeholder="开始日期"
                aria-label="开始日期"
                @update:model-value="emit('filter', 'dateStart', $event)"
              /><WarehouseDatePicker
                :model-value="filters.dateEnd || ''"
                control-height="28px"
                placeholder="结束日期"
                aria-label="结束日期"
                @update:model-value="emit('filter', 'dateEnd', $event)"
              />
            </div><WarehouseDatePicker v-else-if="col.screenshot && col.filter && col.type === 'date'" :model-value="filters[col.key] || ''" control-height="28px" :aria-label="`筛选${col.label}`" @update:model-value="emit('filter',col.key,$event)" /><WarehouseTableFilter
              v-else-if="col.screenshot && col.filter"
              :aria-label="`筛选${col.label}`"
              :model-value="filters[col.key] || ''"
              :options="col.type === 'boolean' ? [{value:'true',label:'是'},{value:'false',label:'否'},{value:'unknown',label:'未提供'}] : col.key === 'sourceRedBlue' ? [{value:'blue',label:'蓝字'},{value:'red',label:'红字'}] : []"
              :free-value="!['boolean'].includes(col.type) && col.key !== 'sourceRedBlue'"
              :fetch-options="col.type !== 'boolean' && col.key !== 'sourceRedBlue' ? params => candidateOptions(col.valueKey || col.key,params,col.key) : undefined"
              placeholder="全部／输入条件"
              @update:model-value="emit('filter', col.key, $event)"
            /><WarehouseTableFilter
              v-else-if="
                (!col.screenshot && col.valueKey) ||
                [
                  'party',
                  'owner',
                  'source',
                  'warehouse',
                  'location',
                  'code',
                  'name',
                  'spec',
                  'unit',
                  'quantity',
                ].includes(col.key)
              "
              :aria-label="`筛选${col.label}`"
              placeholder="搜索或输入"
              :model-value="filters[col.valueKey || col.key] || ''"
              :fetch-options="params => candidateOptions(col.valueKey || col.key, params)"
              :free-value="['party','owner','source','location','code','name','spec'].includes(col.valueKey || col.key)"
              @update:model-value="emit('filter', col.valueKey || col.key, $event)"
            />
          </th>
        </tr>
      </thead>
      <tbody
        v-for="row in rows"
        :key="row.recordKey || row.sourceKey || `${kind}:${row.id}`"
        :inert="loading ? true : undefined"
      >
        <tr v-for="(line, index) in lines(row)" :key="line.id || index"
          v-record-row="{ open: () => emit('open', row), disabled: loading, keyboard: index === 0 , reason: '正在加载数据，请稍候' }">
          <td
            v-if="hasSelectionColumn && index === 0"
            class="wm-frozen-selection"
            :rowspan="lines(row).length"
          >
            <WarehouseSelectionHint
              v-if="selectable"
              :id="selectionHintId(row)"
              :reason="selectionState(row).reason"
              :label="`选择${actual ? (kind === 'outbound' ? '实际单据' : '收货') : '来源'} ${row.number}`"
              @blocked="emit('selection-blocked', { row, ...$event })"
            >
              <input
                type="checkbox"
                :checked="selectionState(row).canWork && selectedKeys.includes(selectionKey(row))"
                :disabled="!selectionState(row).canWork"
                :aria-label="`选择${actual ? (kind === 'outbound' ? '实际单据' : '收货') : '来源'} ${row.number}`"
                :aria-describedby="selectionState(row).reason ? selectionHintId(row) : undefined"
                @change="emit('select', selectionKey(row))"
              />
            </WarehouseSelectionHint>
          </td>
          <template v-for="col in columns" :key="col.key"
            ><td
              v-if="col.scope === 'line' || index === 0"
              :rowspan="col.scope === 'document' ? lines(row).length : 1"
              :class="col.sticky ? `wm-frozen-${col.sticky}` : ''"
            >
              <WarehouseDisabledHint v-if="col.key === 'number'" :disabled="loading" :reason="'正在加载数据，请稍候'" :label="`打开${row.number || '当前单据'}详情`"><button

                type="button"
                class="wm-movement-document"
                :disabled="loading"
                title="打开单据详情"
                :aria-label="`打开${row.number || '当前单据'}详情`"
                @click="emit('open', row)"
              >
                <strong>{{ row.number }}</strong
                ><span>{{ row.companyName }}</span>
              </button></WarehouseDisabledHint>
              <div
                v-else-if="col.key === 'type'"
                class="wm-movement-field-stack"
              >
                <strong>{{ movementColumnValue(kind, row, line, "type") }}</strong>
              </div>
              <div
                v-else-if="col.key === 'date'"
                class="wm-movement-field-stack"
              >
                <strong><WarehouseTime :value="row.date || row.planDate" precision="date" /></strong>
                <span v-if="actual && kind === 'inbound'"
                  >入库 <WarehouseTime :value="row.postedAt" precision="date" empty="未记账" /></span
                >
              </div>
              <WarehouseStatusBadge
                v-else-if="col.key === 'status'"
                :status="row.status"
              />
              <div
                v-else-if="col.key === 'actions'"
                class="wm-movement-row-actions"
              >
                <WarehouseDisabledHint v-if="!actual || next(row)" :disabled="loading || readOnly || (!actual && !row.canWork)" :reason="(loading || readOnly ? ((loading ? ('正在加载数据，请稍候') : ('全部公司仅供查看，请先选择具体公司'))) : (row.disabledReason))"><button

                  type="button"
                  class="wm-link-button"
                  :disabled="loading || readOnly || (!actual && !row.canWork)"
                  :title="
                    readOnly
                      ? '请先选择具体公司'
                      : !actual && !row.canWork
                        ? row.disabledReason ||
                          '来源无效或无剩余数量，请在记录中继续办理'
                        : ''
                  "
                  @click="emit(actual ? 'advance' : 'work', row)"
                >
                  {{ actual ? next(row)?.short : "办理" }}</button></WarehouseDisabledHint>
              </div>
              <div
                v-else-if="(col.valueKey || col.key) === 'quantity'"
                class="wm-movement-field-stack"
              >
                <strong
                  >{{ actual ? "登记" : "需求" }}
                  {{
                    formatQuantity(
                      actual
                        ? (line.registeredQuantity ?? line.quantity)
                        : line.quantity,
                    )
                  }}</strong
                ><span
                  >{{ kind === "inbound" ? "已入库" : "已出库" }}
                  {{
                    formatQuantity(
                      actual
                        ? row.stockPosted
                          ? row.workflowVersion >= 2 && row.purchaseOrderId
                            ? line.acceptedQuantity
                            : line.quantity
                          : 0
                        : (line.progress?.received ??
                            line.progress?.issued ??
                            0),
                    )
                  }}</span
                ><span v-if="!actual"
                  >待办理 {{ formatQuantity(line.progress?.pending) }} · 剩余
                  {{ formatQuantity(line.progress?.remaining) }}</span
                >
              </div>
              <span v-else>{{
                movementColumnValue(kind, row, line, col.valueKey || col.key)
              }}</span>
            </td></template
          >
        </tr>
      </tbody>
      <tbody v-if="!loading && !error && !rows.length">
        <tr>
          <td
            :colspan="columns.length + (hasSelectionColumn ? 1 : 0)"
            class="wm-table-empty"
          >
            没有匹配的{{ actual ? "实际记录" : "来源单据" }}
          </td>
        </tr>
      </tbody>
    </table>
    </WarehouseTableScroll>
  </div>
</template>
