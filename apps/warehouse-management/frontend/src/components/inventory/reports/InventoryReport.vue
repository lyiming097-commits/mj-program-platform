<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { Archive, ArrowDown, ArrowUp, ArrowUpDown, Download, Printer, ScanLine, SlidersHorizontal } from '@lucide/vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import { usePagedWarehouseList } from '@/composables/usePagedWarehouseList.js';
import { useWarehouseToast } from '@/composables/useWarehouseToast.js';
import { clearReportFilters, createReportFilters, hasReportFilters, reportColumns, reportExport, reportHasAdvancedColumns, reportParameters, reportValue } from '@/data/inventoryReports.js';
import { downloadCsv } from '@/utils/warehouseFiles.js';
import WarehouseTableFilter from '@/components/common/WarehouseTableFilter.vue';
import WarehouseTableScroll from '@/components/common/WarehouseTableScroll.vue';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseLoadingState from '@/components/common/WarehouseLoadingState.vue';
import WarehouseTime from '@/components/common/WarehouseTime.vue';
import WarehouseStatusBadge from '@/components/common/WarehouseStatusBadge.vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import WarehouseTableColumnToggle from '@/components/common/WarehouseTableColumnToggle.vue';
import { provideSearchSelectScope } from '@/composables/useSearchSelectScope.js';
import { recordRow as vRecordRow } from '@/utils/recordRow.js';
import WarehouseCategorySelect from '@/components/common/WarehouseCategorySelect.vue';
import {categoryParameters} from '@/data/materialCategories.js';

const props = defineProps({ suspended: Boolean });
const emit = defineEmits(['open-stock', 'print-stock', 'scan', 'adjust', 'aging']);
const { state, queries } = useWarehouseStore();
const feedback = useWarehouseToast();
const businessDate = computed(() => state.meta.businessDateReady ? state.meta.businessDate : '');
const filters = reactive(createReportFilters());
const appliedFilters = ref({ ...filters });
const error = ref('');
const expandedColumns = ref(false);
const columns = computed(() => reportColumns('ledger', expandedColumns.value));
const tableWidth = computed(() => `${columns.value.reduce((sum, [, , width]) => sum + width, 0) + 150}px`);
const parameters = computed(() => businessDate.value ? reportParameters(appliedFilters.value, businessDate.value) : {});
const list = usePagedWarehouseList('inventory:ledger', 'inventory/reports/ledger', () => parameters.value, {
  enabled: () => Boolean(businessDate.value),
});
const loading = computed(() => list.result.value.loading);
const blocked = computed(() => loading.value || props.suspended || list.exporting.value);
const hasActiveFilters = computed(() => hasReportFilters(filters));
const tableBusy = computed(() => !businessDate.value || loading.value);
const title = '库存台账';

provideSearchSelectScope(() => [state.meta.companyId]);

function scopedCandidates(resource, candidateField, params, extra = {}) {
  return queries.suggestions(resource, {
    ...params,
    companyId: state.meta.companyId,
    candidateField,
    ...extra,
  });
}

const materialCodeCandidates = params => scopedCandidates('master-data/materials', 'code', params, {categoryId:filters.categoryId,uncategorized:filters.uncategorized});
const warehouseCandidates = params => scopedCandidates('master-data/warehouses', 'name', params);
const locationCandidates = params => scopedCandidates('inventory/balances', 'locationId', params, {
  ...(filters.warehouseId ? { warehouseId: filters.warehouseId } : {}),
});
const lotCandidates = params => scopedCandidates('inventory/balances', 'lotId', params, {
  ...(filters.warehouseId ? { warehouseId: filters.warehouseId } : {}),
  ...(filters.locationId ? { locationId: filters.locationId } : {}),
});
const categoryFilter = computed({get:()=>filters.uncategorized ? 'uncategorized' : filters.categoryId,
  set:value=>Object.assign(filters,{category:'',categoryId:'',uncategorized:'',includeDescendants:'',materialId:''},categoryParameters(value))});
const statusCandidates = params => scopedCandidates('inventory/balances', 'status', params);
const textCandidates = (field, params) => scopedCandidates('inventory/balances', field, params);

watch(() => filters.warehouseId, (next, previous) => {
  if (previous !== undefined && next !== previous) filters.locationId = '';
});

watch(() => state.meta.companyId, (next, previous) => {
  if (previous === undefined || next === previous) return;
  Object.assign(filters, createReportFilters());
  clearUrlFilters();
});

watch(filters, () => {
  if (!businessDate.value) return;
  try {
    reportParameters(filters, businessDate.value);
    appliedFilters.value = { ...filters };
    error.value = '';
  } catch (failure) {
    error.value = failure.message || '筛选条件无效';
  }
}, { deep: true, flush: 'post' });

function clearUrlFilters() {
  const url = new URL(window.location.href);
  let changed = false;
  for (const key of ['materialId', 'warehouseId', 'warehouse', 'locationId', 'location', 'lotId', 'batch']) {
    if (url.searchParams.has(key)) {
      url.searchParams.delete(key);
      changed = true;
    }
  }
  if (changed) window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`);
}

function setFilter(key, value) {
  filters[key] = value;
}

function clearAllFilters() {
  if (blocked.value) return;
  Object.assign(filters, clearReportFilters(filters));
  clearUrlFilters();
}

function sortKeyFor(key) {
  if (key === 'materialCode') return 'code';
  if (key === 'currentLastMovementAt') return 'date';
  return '';
}

function sortState(key) {
  const sortKey = sortKeyFor(key);
  if (!sortKey) return 'none';
  if (appliedFilters.value.sort === sortKey) return 'ascending';
  if (appliedFilters.value.sort === `-${sortKey}`) return 'descending';
  return 'none';
}

function sortIcon(key) {
  const state = sortState(key);
  return state === 'ascending' ? ArrowUp : state === 'descending' ? ArrowDown : ArrowUpDown;
}

function toggleSort(key) {
  const sortKey = sortKeyFor(key);
  if (!sortKey || blocked.value) return;
  filters.sort = appliedFilters.value.sort === sortKey ? `-${sortKey}` : sortKey;
}

async function exportRows() {
  try {
    const data = reportExport('ledger', await list.exportRows());
    downloadCsv(`迈杰仓储_库存台账_${businessDate.value}.csv`, data.headers, data.rows);
    feedback.success('当前库存台账已导出');
  } catch (failure) {
    feedback.error(failure.message || '库存台账导出失败');
  }
}

function openStock(row) {
  if (!row.balanceId) {
    feedback.warning('该台账行没有可打开的当前库存余额');
    return;
  }
  emit('open-stock', { ...row, id: row.balanceId, code: row.materialCode, name: row.materialName, spec: row.specification, unit: row.unit, companyCode: row.companyCode, onHand: row.currentOnHandQuantity, locked: row.currentLockedQuantity, unitCost: row.currentUnitCost });
}

function displayValue(row, key) {
  return reportValue(row, key);
}
</script>

<template>
  <section class="wm-inventory-report" aria-label="库存台账">
    <div class="wm-ledger-toolbar wm-panel">
      <div class="wm-ledger-toolbar-actions">
        <WarehouseTableColumnToggle v-if="reportHasAdvancedColumns('ledger')" v-model:expanded="expandedColumns" label="高级字段" :disabled="blocked" disabled-reason="台账正在加载或导出，请稍候" />
        <WarehouseDisabledHint :disabled="!hasActiveFilters || blocked" reason="当前没有可清除的表头筛选，或台账正在加载、导出"><button type="button" class="wm-secondary-button" :disabled="!hasActiveFilters || blocked" @click="clearAllFilters">清除筛选</button></WarehouseDisabledHint>
        <WarehouseDisabledHint :disabled="blocked || !list.result.value.hasResult || Boolean(list.result.value.error)" reason="请等待台账成功加载后再导出"><button type="button" class="wm-secondary-button" :disabled="blocked || !list.result.value.hasResult || Boolean(list.result.value.error)" @click="exportRows"><Download class="h-4 w-4" />{{ list.exporting.value ? '正在导出…' : '导出台账' }}</button></WarehouseDisabledHint>
        <button type="button" class="wm-secondary-button" @click="emit('aging')"><Archive class="h-4 w-4" />库存金额与库龄分析</button>
        <button type="button" class="wm-secondary-button" @click="emit('scan')"><ScanLine class="h-4 w-4" />扫码查询</button>
        <WarehouseDisabledHint :disabled="state.meta.companyId === 'all'" reason="全部公司仅供查看，请先选择具体公司"><button type="button" class="wm-secondary-button" :disabled="state.meta.companyId === 'all'" @click="emit('adjust')"><SlidersHorizontal class="h-4 w-4" />库存调整</button></WarehouseDisabledHint>
      </div>
      <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
    </div>

    <WarehouseLoadingState :active="tableBusy" variant="inline" :label="businessDate ? '正在读取库存台账…' : '正在读取服务端业务日期…'" :request-key="list.result.value.ticket" />
    <WarehouseTableScroll :label="title" :min-width="tableWidth" class="wm-report-table wm-inventory-ledger">
      <table class="wm-data-table wm-product-style-table" :aria-busy="tableBusy" :style="{ width: tableWidth }">
        <colgroup><col v-for="[key,,width] in columns" :key="key" :style="{ width: `${width}px` }" /><col style="width: 150px" /></colgroup>
        <thead>
          <tr>
            <th v-for="[key,label] in columns" :key="key" scope="col" :aria-sort="sortState(key)">
              <button v-if="sortKeyFor(key)" type="button" class="wm-table-sort-button" :aria-label="`按${label}${sortState(key) === 'ascending' ? '降序' : '升序'}排序`" @click="toggleSort(key)">
                {{ label }}<component :is="sortIcon(key)" aria-hidden="true" />
              </button>
              <span v-else>{{ label }}</span>
            </th>
            <th scope="col">操作</th>
          </tr>
          <tr class="wm-table-filter-row" data-testid="inventory-ledger-header-filters">
            <th v-for="[key,label] in columns" :key="key">
              <div v-if="key === 'materialCode'" class="wm-table-filter-stack">
                <WarehouseTableFilter :model-value="filters.materialId" aria-label="筛选物料代码" placeholder="物料代码" :fetch-options="materialCodeCandidates" :fetch-key="state.meta.companyId" :disabled="list.exporting.value" disabled-reason="台账正在导出，请稍候" @update:model-value="setFilter('materialId', $event)" />
                <WarehouseCategorySelect v-model="categoryFilter" pending label="筛选物料分类" :disabled="list.exporting.value" disabled-reason="台账正在导出，请稍候" />
              </div>
              <WarehouseTableFilter v-else-if="key === 'materialName'" :model-value="filters.materialName" free-value aria-label="筛选物料名称" placeholder="物料名称" :fetch-options="params => textCandidates('name', params)" :fetch-key="state.meta.companyId" :disabled="list.exporting.value" disabled-reason="台账正在导出，请稍候" @update:model-value="setFilter('materialName', $event)" />
              <WarehouseTableFilter v-else-if="key === 'specification'" :model-value="filters.specification" free-value aria-label="筛选规格型号" placeholder="规格型号" :fetch-options="params => textCandidates('spec', params)" :fetch-key="state.meta.companyId" :disabled="list.exporting.value" disabled-reason="台账正在导出，请稍候" @update:model-value="setFilter('specification', $event)" />
              <WarehouseTableFilter v-else-if="key === 'unit'" :model-value="filters.unit" free-value aria-label="筛选基本单位" placeholder="基本单位" :fetch-options="params => textCandidates('unit', params)" :fetch-key="state.meta.companyId" :disabled="list.exporting.value" disabled-reason="台账正在导出，请稍候" @update:model-value="setFilter('unit', $event)" />
              <WarehouseTableFilter v-else-if="key === 'warehouseName'" :model-value="filters.warehouseId" aria-label="筛选仓库" placeholder="全部仓库" :fetch-options="warehouseCandidates" :fetch-key="state.meta.companyId" :disabled="list.exporting.value" disabled-reason="台账正在导出，请稍候" @update:model-value="setFilter('warehouseId', $event)" />
              <WarehouseTableFilter v-else-if="key === 'locationCode'" :model-value="filters.locationId" aria-label="筛选库位" placeholder="全部库位" :fetch-options="locationCandidates" :fetch-key="`${state.meta.companyId}:${filters.warehouseId}`" :disabled="list.exporting.value" disabled-reason="台账正在导出，请稍候" @update:model-value="setFilter('locationId', $event)" />
              <WarehouseTableFilter v-else-if="key === 'batchNo'" :model-value="filters.lotId" aria-label="筛选批次" placeholder="全部批次" :fetch-options="lotCandidates" :fetch-key="`${state.meta.companyId}:${filters.warehouseId}:${filters.locationId}`" :disabled="list.exporting.value" disabled-reason="台账正在导出，请稍候" @update:model-value="setFilter('lotId', $event)" />
              <div v-else-if="key === 'currentAvailableQuantity'" class="wm-report-quantity-filter">
                <input :value="filters.minAvailable" type="number" min="0" step="0.000001" inputmode="decimal" aria-label="筛选最小可用数量" placeholder="最小" @input="setFilter('minAvailable', $event.target.value)" />
                <input :value="filters.maxAvailable" type="number" min="0" step="0.000001" inputmode="decimal" aria-label="筛选最大可用数量" placeholder="最大" @input="setFilter('maxAvailable', $event.target.value)" />
              </div>
              <WarehouseTableFilter v-else-if="key === 'currentStatus'" :model-value="filters.status" aria-label="筛选库存状态" placeholder="全部状态" :fetch-options="statusCandidates" :fetch-key="state.meta.companyId" :disabled="list.exporting.value" disabled-reason="台账正在导出，请稍候" @update:model-value="setFilter('status', $event)" />
              <WarehouseTableFilter v-else-if="key === 'planningTrackingNo'" :model-value="filters.planningTrackingNo" free-value aria-label="筛选计划跟踪号" placeholder="计划跟踪号" :fetch-options="params => textCandidates('planningTrackingNo', params)" :fetch-key="state.meta.companyId" :disabled="list.exporting.value" disabled-reason="台账正在导出，请稍候" @update:model-value="setFilter('planningTrackingNo', $event)" />
            </th>
            <th></th>
          </tr>
        </thead>
        <tbody :inert="tableBusy || suspended ? true : undefined">
          <tr v-for="row in list.rows.value" :key="row.id" :class="{ 'wm-report-risk': ['已锁定'].includes(row.currentStatus) }" v-record-row="{ open: () => openStock(row), disabled: tableBusy || suspended, reason: tableBusy ? '正在加载台账，请稍候' : '请先关闭当前详情或操作' }">
            <td v-for="[key] in columns" :key="key" :data-column="key" :class="{ 'wm-report-number': key.endsWith('Quantity') || key.endsWith('Stock') || key.includes('Value') || key.includes('Cost') }">
              <WarehouseStatusBadge v-if="key === 'currentStatus'" :status="row[key]" />
              <WarehouseTime v-else-if="key === 'currentLastMovementAt' && row[key]" :value="row[key]" precision="minute" />
              <span v-else>{{ displayValue(row, key) }}</span>
            </td>
            <td><div class="wm-table-actions"><WarehouseDisabledHint :disabled="tableBusy || !row.balanceId" reason="该台账行没有可操作的当前库存余额"><button type="button" class="wm-icon-button" :disabled="tableBusy || !row.balanceId" aria-label="打印物料条码" title="打印物料条码" @click.stop="emit('print-stock', row)"><Printer class="h-4 w-4" /></button></WarehouseDisabledHint><WarehouseDisabledHint :disabled="tableBusy || !row.balanceId" reason="该台账行没有可操作的当前库存余额"><button type="button" class="wm-link-button" aria-label="详情" :disabled="tableBusy || !row.balanceId" @click.stop="openStock(row)">详情／流水</button></WarehouseDisabledHint></div></td>
          </tr>
          <tr v-if="businessDate && !loading && !list.result.value.error && !list.rows.value.length"><td :colspan="columns.length + 1" class="wm-table-empty">当前表头筛选条件下暂无库存台账记录</td></tr>
        </tbody>
      </table>
    </WarehouseTableScroll>
    <WarehousePagination :request-key="list.result.value.ticket" :loaded="list.result.value.hasResult" v-model:page="list.page.value" v-model:page-size="list.pageSize.value" :total="list.result.value.pagination.total" :loading="tableBusy" :error="list.result.value.error" :disabled="suspended" disabled-reason="请先关闭库存详情" @retry="list.reload()" />
  </section>
</template>

<style scoped>
.wm-inventory-report{display:flex;flex:1;min-height:0;min-width:0;flex-direction:column;gap:7px}
.wm-ledger-toolbar{padding:10px;border:1px solid var(--wm-border,#e2e8f0);border-radius:8px;background:#fff}
.wm-ledger-toolbar-actions{display:flex;gap:7px;flex-wrap:wrap;justify-content:flex-end}
.wm-table-sort-button{display:inline-flex;align-items:center;gap:5px;border:0;background:transparent;padding:0;color:inherit;font:inherit;text-align:left;cursor:pointer}
.wm-table-sort-button svg{width:14px;height:14px;flex:0 0 auto}
.wm-report-quantity-filter{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px}
.wm-report-quantity-filter input{min-width:0;width:100%;height:28px;padding:0 5px;border:1px solid var(--mj-filter-border);border-radius:var(--mj-filter-radius);background:var(--mj-filter-surface);font-size:11px}
/* This is the scroll host; the legacy ledger panel class hides overflow. */
.wm-report-table{flex:1;min-height:140px;overflow:auto}.wm-report-table td{overflow-wrap:anywhere}.wm-report-table td.wm-report-number{white-space:nowrap;overflow-wrap:normal;text-align:right;font-variant-numeric:tabular-nums}.wm-report-risk{background:#fff7ed}
/* Keep the labels and filters together without a fixed row-height offset. */
.wm-report-table thead{position:sticky;top:0;z-index:30}
.wm-report-table thead th{position:static;top:auto}
</style>
