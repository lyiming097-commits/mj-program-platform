<script setup>
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { provideSearchSelectScope } from '@/composables/useSearchSelectScope.js';
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import { Archive, Printer } from "@lucide/vue";
import { computed, ref } from "vue";
import { useWarehouseStore } from "@/data/warehouseStore.js";

import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import WarehouseTableScroll from "@/components/common/WarehouseTableScroll.vue";
import WarehouseTableFilter from "@/components/common/WarehouseTableFilter.vue";
import WarehouseTableColumnToggle from "@/components/common/WarehouseTableColumnToggle.vue";
import InventoryColumnFilters from './InventoryColumnFilters.vue';
import {
  availableQuantity,
  materialBarcode,
} from "@/data/warehouseSelectors.js";
import { formatCurrency, formatNumber } from "@/utils/formatters.js";
import { describeQuantities } from '@/utils/quantities.js';
const { state, queries } = useWarehouseStore();
const candidateScope = () => ({warehouseId:props.filters.warehouse, materialId:props.filters.materialId,
  keyword:props.filters.keyword, status:props.filters.status, category:props.filters.category,
  productId:props.filters.product, locationId:props.filters.location, batch:props.filters.batch,
  minAvailable:props.filters.minAvailable, maxAvailable:props.filters.maxAvailable, lastMovementDays:props.filters.lastMovement,
  filters:JSON.stringify({columns:props.filters.columns,custom:props.filters.custom})});
const candidates = (kind,params) => queries.options('inventory/balances',{...candidateScope(),...params,options:kind});
const textCandidates = (kind, params, customField) => queries.suggestions('inventory/balances', { ...candidateScope(), ...params, candidateField:kind, customField });

const props = defineProps({
  loading: Boolean,
  error: String,
  rows: { type: Array, default: () => [] },
  filters: { type: Object, required: true },
  categories: { type: Array, default: () => [] },
  enabledFields: { type: Array, default: () => [] },
  options: { type: Object, required: true },
  resultSummary: { type: Object, required: true },
});
provideSearchSelectScope(()=>[state.meta.companyId,props.filters]);

const emit = defineEmits([
  "update-filter",
  "update-custom-filter",
  "update-column-filter",
  "reset",
  "open-aging",
  "open-detail",
  "print",
]);

const coreKeys = new Set(["warehouse", "material", "status", "category"]);
const enabledKeys = computed(
  () => new Set(props.enabledFields.map((field) => field.key)),
);
const customFieldsFor = (...sources) =>
  props.enabledFields.filter(
    (field) =>
      !coreKeys.has(field.key) && sources.includes(field.sourceKey || "name"),
  );
const expandedColumns = ref(false);
const tableWidth = computed(() => `${
  150 + 180 + 140 + 80 +
  (expandedColumns.value ? 110 + 110 : 0) + 120 +
  120 + 110 + 110 + 110 + 90 + 115 +
  (expandedColumns.value ? 75 : 0) +
  160 + 105 + 120 + 90
}px`);
const visibleColumnCount = computed(() => 15 + (expandedColumns.value ? 3 : 0));

function updateFilter(key, value) {
  emit("update-filter", { key, value });
}

function valueFromEvent(event) {
  return event.target.value;
}
</script>

<template>
  <section class="wm-panel wm-inventory-ledger">
    <div class="wm-inventory-ledger-head">
      <div class="wm-inventory-ledger-heading">
        <h2>库存台账</h2>
        <p class="wm-inventory-result-summary">
          查询结果 {{ resultSummary.count }} 条库存记录 · 可用
          {{ resultSummary.availableByUnit ? describeQuantities(resultSummary.availableByUnit) : formatNumber(resultSummary.available) }}
          <template v-if="resultSummary.conditions.length">
            · {{ resultSummary.conditions.join(" / ") }}</template
          >
        </p>
      </div>
      <div class="wm-inventory-ledger-head-actions">
        <button
          type="button"
          class="wm-secondary-button"
          @click="emit('open-aging')"
        >
          <Archive class="h-4 w-4" />库存金额与库龄分析
        </button>
        <button type="button" class="wm-link-button" @click="emit('reset')">
          清空筛选
        </button>
        <WarehouseTableColumnToggle v-model:expanded="expandedColumns" label="高级字段" />
      </div>
    </div>

    <div
      v-if="enabledKeys.has('category')"
      class="wm-inventory-categories"
      role="tablist"
      aria-label="库存分类查看"
    >
      <button
        v-for="category in categories"
        :key="category.id"
        type="button"
        :class="{ active: filters.category === category.id }"
        :aria-pressed="filters.category === category.id"
        @click="updateFilter('category', category.id)"
      >
        {{ category.label }} {{ category.count }}
      </button>
    </div>

    <WarehouseTableScroll label="库存物料明细，可左右拖动" :min-width="tableWidth">
      <table v-disabled-region="{ disabled: loading, reason: '正在加载数据，请稍候' }" class="wm-data-table wm-inventory-table wm-product-style-table" :style="{ width: tableWidth }">
        <colgroup>
          <col style="width: 150px" />
          <col style="width: 180px" />
          <col style="width: 140px" />
          <col style="width: 80px" />
          <template v-if="expandedColumns"><col style="width: 110px" /><col style="width: 110px" /></template>
          <col style="width: 120px" />
          <col style="width: 120px" />
          <col style="width: 110px" />
          <col style="width: 110px" />
          <col style="width: 110px" />
          <col style="width: 90px" />
          <col style="width: 115px" />
          <template v-if="expandedColumns"><col style="width: 95px" /><col style="width: 75px" /></template>
          <col style="width: 160px" />
          <col style="width: 105px" />
          <col style="width: 120px" />
          <col style="width: 90px" />
        </colgroup>
        <thead>
          <tr>
            <th>物料代码</th><th>物料名称</th><th>规格型号</th><th>基本单位</th>
            <template v-if="expandedColumns"><th title="来自真实记账流水，多个跟踪号不表示当前余额按跟踪号分摊">关联计划跟踪号</th><th>仓库代码</th></template>
            <th>物料条码</th>
            <th>仓库</th>
            <th>库位</th>
            <th>批次</th>
            <th>现有</th>
            <th>锁定</th>
            <th>可用</th>
            <template v-if="expandedColumns"><th>单价</th></template>
            <th>金额</th>
            <th>状态</th>
            <th>最近变动</th>
            <th>操作</th>
          </tr>
          <tr class="wm-table-filter-row" id="inventory-column-filters">
            <th><InventoryColumnFilters kind="material" :filters="filters" :fields="enabledFields"
              :fetch-candidates="candidates" :fetch-text-candidates="textCandidates"
              @update-filter="emit('update-filter', $event)"
              @update-custom-filter="emit('update-custom-filter', $event)" /></th>
            <th v-for="[key,label] in [['name','物料名称'],['spec','规格型号'],['unit','基本单位']]" :key="key"><WarehouseTableFilter :model-value="filters.columns[key] || ''" free-value :aria-label="`筛选${label}`" :placeholder="label" :fetch-options="params => textCandidates(key,params)" @update:model-value="emit('update-column-filter',{key,value:$event})" /></th>
            <template v-if="expandedColumns"><th><WarehouseTableFilter :model-value="filters.columns.planningTrackingNo" free-value aria-label="筛选计划跟踪号" placeholder="计划跟踪号" :fetch-options="params => textCandidates('planningTrackingNo',params)" @update:model-value="emit('update-column-filter',{key:'planningTrackingNo',value:$event})" /></th><th><WarehouseTableFilter :model-value="filters.columns.warehouseCode" free-value aria-label="筛选仓库代码" placeholder="仓库代码" :fetch-options="params => textCandidates('warehouseCode',params)" @update:model-value="emit('update-column-filter',{key:'warehouseCode',value:$event})" /></th></template><th><div class="wm-table-filter-stack"><WarehouseTableFilter
              :model-value="filters.columns.barcode"
              free-value
              aria-label="筛选物料条码"
              placeholder="条码"
              :fetch-options="params => textCandidates('barcode', params)"
              @update:model-value="emit('update-column-filter', { key: 'barcode', value: $event })"
            /><WarehouseTableFilter
              v-for="field in customFieldsFor('barcode')"
              :key="field.key"
              :model-value="filters.custom?.[field.key] || ''"
              free-value
              :aria-label="`筛选${field.fieldLabel || field.label}`"
              :placeholder="field.fieldLabel || field.label"
              :fetch-options="params => textCandidates(field.sourceKey || field.key, params, field.key)"
              @update:model-value="emit('update-custom-filter', { key: field.key, value: $event })"
            /></div></th>
            <th><div class="wm-table-filter-stack"><WarehouseTableFilter
              v-if="enabledKeys.has('warehouse')"
              :model-value="filters.warehouse"
              aria-label="筛选仓库"
              placeholder="全部仓库"
              :options="options.warehouses.map((warehouse) => ({ value: warehouse.id, label: warehouse.id === 'all' ? '全部仓库' : `${warehouse.name}${warehouse.companyCode ? ` · ${warehouse.companyCode}` : ''}` }))"
              @update:model-value="updateFilter('warehouse', $event)"
            /><WarehouseTableFilter
              v-for="field in customFieldsFor('warehouse')"
              :key="field.key"
              :model-value="filters.custom?.[field.key] || ''"
              free-value
              :aria-label="`筛选${field.fieldLabel || field.label}`"
              :placeholder="field.fieldLabel || field.label"
              :fetch-options="params => textCandidates(field.sourceKey || field.key, params, field.key)"
              @update:model-value="emit('update-custom-filter', { key: field.key, value: $event })"
            /></div></th>
            <th><InventoryColumnFilters kind="location" :filters="filters" :fields="enabledFields"
              :fetch-candidates="candidates" :fetch-text-candidates="textCandidates"
              @update-filter="emit('update-filter', $event)"
              @update-custom-filter="emit('update-custom-filter', $event)" /></th>
            <th><div class="wm-table-filter-stack"><WarehouseTableFilter
              v-if="enabledKeys.has('batch')"
              :model-value="filters.batch"
              aria-label="筛选批次"
              placeholder="全部批次"
              :fetch-options="params => candidates('batches',params)"
              :options="[{ value: 'all', label: '全部批次' }, ...options.batches]"
              @update:model-value="updateFilter('batch', $event)"
            /><WarehouseTableFilter
              :model-value="filters.columns.batch"
              free-value
              aria-label="筛选批次文本"
              placeholder="批次号"
              :fetch-options="params => textCandidates('batch', params)"
              @update:model-value="emit('update-column-filter', { key: 'batch', value: $event })"
            /><WarehouseTableFilter
              v-for="field in customFieldsFor('batch')"
              :key="field.key"
              :model-value="filters.custom?.[field.key] || ''"
              free-value
              :aria-label="`筛选${field.fieldLabel || field.label}`"
              :placeholder="field.fieldLabel || field.label"
              :fetch-options="params => textCandidates(field.sourceKey || field.key, params, field.key)"
              @update:model-value="emit('update-custom-filter', { key: field.key, value: $event })"
            /></div></th>
            <th></th>
            <th></th>
            <th><div class="wm-inventory-quantity-filter" v-if="enabledKeys.has('quantity')"><input
              :value="filters.minAvailable"
              type="number"
              min="0"
              aria-label="最小可用数量"
              placeholder="最小"
              @input="updateFilter('minAvailable', valueFromEvent($event))"
            /><input
              :value="filters.maxAvailable"
              type="number"
              min="0"
              aria-label="最大可用数量"
              placeholder="最大"
              @input="updateFilter('maxAvailable', valueFromEvent($event))"
            /></div></th>
            <template v-if="expandedColumns"><th><WarehouseTableFilter
              :model-value="filters.columns.unitCost"
              free-value
              aria-label="筛选单价"
              placeholder="金额"
              :fetch-options="params => textCandidates('unitCost', params)"
              @update:model-value="emit('update-column-filter', { key: 'unitCost', value: $event })"
            /></th></template>
            <th><div class="wm-table-filter-stack"><WarehouseTableFilter
              :model-value="filters.columns.amount"
              free-value
              aria-label="筛选库存金额"
              placeholder="金额"
              :fetch-options="params => textCandidates('amount', params)"
              @update:model-value="emit('update-column-filter', { key: 'amount', value: $event })"
            /><WarehouseTableFilter
              v-for="field in customFieldsFor('value')"
              :key="field.key"
              :model-value="filters.custom?.[field.key] || ''"
              free-value
              :aria-label="`筛选${field.fieldLabel || field.label}`"
              :placeholder="field.fieldLabel || field.label"
              :fetch-options="params => textCandidates(field.sourceKey || field.key, params, field.key)"
              @update:model-value="emit('update-custom-filter', { key: field.key, value: $event })"
            /></div></th>
            <th><div class="wm-table-filter-stack"><WarehouseTableFilter
              v-if="enabledKeys.has('status')"
              :model-value="filters.status"
              aria-label="筛选库存状态"
              placeholder="全部状态"
              :options="[{ value: 'all', label: '全部状态' }, '正常', '已封存', '已锁定']"
              @update:model-value="updateFilter('status', $event)"
            /><WarehouseTableFilter
              v-for="field in customFieldsFor('status')"
              :key="field.key"
              :model-value="filters.custom?.[field.key] || ''"
              free-value
              :aria-label="`筛选${field.fieldLabel || field.label}`"
              :placeholder="field.fieldLabel || field.label"
              :fetch-options="params => textCandidates(field.sourceKey || field.key, params, field.key)"
              @update:model-value="emit('update-custom-filter', { key: field.key, value: $event })"
            /></div></th>
            <th><div class="wm-table-filter-stack"><WarehouseTableFilter
              v-if="enabledKeys.has('lastMovement')"
              :model-value="filters.lastMovement"
              aria-label="筛选最近变动时间"
              placeholder="全部时间"
              :options="[{ value: 'all', label: '全部时间' }, { value: '0', label: '今日' }, { value: '3', label: '近 3 天' }, { value: '7', label: '近 7 天' }, { value: '30', label: '近 30 天' }]"
              @update:model-value="updateFilter('lastMovement', $event)"
            /><WarehouseTableFilter
              :model-value="filters.columns.last"
              free-value
              aria-label="筛选最近变动"
              placeholder="日期"
              :fetch-options="params => textCandidates('last', params)"
              @update:model-value="emit('update-column-filter', { key: 'last', value: $event })"
            /><WarehouseTableFilter
              v-for="field in customFieldsFor('last')"
              :key="field.key"
              :model-value="filters.custom?.[field.key] || ''"
              free-value
              :aria-label="`筛选${field.fieldLabel || field.label}`"
              :placeholder="field.fieldLabel || field.label"
              :fetch-options="params => textCandidates(field.sourceKey || field.key, params, field.key)"
              @update:model-value="emit('update-custom-filter', { key: field.key, value: $event })"
            /></div></th>
            <th></th>
          </tr>
        </thead>
        <tbody :inert="loading ? true : undefined" :aria-busy="loading">
          <tr
            v-for="row in rows"
            :key="row.id"
            v-record-row="{ open: () => emit('open-detail', row), disabled: loading || state.workingCount > 0 , reason: (loading ? ('正在加载数据，请稍候') : ('正在提交或刷新业务数据，请稍候')) }"
          >
            <td>
              <strong>{{ row.code || '未提供' }}</strong>
              <small v-if="state.meta.companyId === 'all'">{{ row.companyName }}</small>
            </td>
            <td><strong>{{row.name || '未提供'}}</strong><small>{{row.category || '未分类'}}</small></td>
            <td>{{row.spec || '未提供'}}</td><td>{{row.unit || '未提供'}}</td>
            <template v-if="expandedColumns"><td>{{row.planningTrackingNos?.join('、') || '未提供'}}</td><td>{{row.warehouseCode || '未提供'}}</td></template>
            <td>{{ materialBarcode(row) }}</td>
            <td>{{ row.warehouse }}</td>
            <td>{{ row.location }}</td>
            <td>{{ row.batch || "未分批" }}</td>
            <td>{{ formatNumber(row.onHand) }} {{ row.unit }}</td>
            <td>{{ formatNumber(row.locked) }}</td>
            <td>
              <strong>{{ formatNumber(availableQuantity(row)) }}</strong>
            </td>
            <template v-if="expandedColumns"><td>{{ formatCurrency(row.unitCost) }} / {{ row.unit }}</td></template>
            <td>
              <strong>{{ formatCurrency(row.onHand * row.unitCost) }}</strong>
            </td>
            <td><WarehouseStatusBadge :status="row.status" /></td>
            <td><WarehouseTime :value="row.last" /></td>
            <td>
              <div class="wm-table-actions">
                <WarehouseDisabledHint  :disabled="loading || state.meta.companyId === 'all'" :reason="(loading ? ('正在加载数据，请稍候') : ('全部公司仅供查看，请先选择具体公司'))" label="打印物料条码"><button
                  type="button"
                  class="wm-icon-button"
                  :disabled="loading || state.meta.companyId === 'all'"
                  :title="state.meta.companyId === 'all' ? '请先选择具体公司' : '打印物料条码'"
                  :aria-describedby="state.meta.companyId === 'all' ? 'warehouse-inventory-scope-note' : undefined"
                  aria-label="打印物料条码"
                  @click.stop="emit('print', row)"
                >
                  <Printer class="h-4 w-4" /></button
                ></WarehouseDisabledHint><WarehouseDisabledHint  :disabled="loading" :reason="'正在加载数据，请稍候'"><button
                  type="button"
                  class="wm-link-button"
                  :disabled="loading"
                  @click.stop="emit('open-detail', row)"
                >
                  详情
                </button></WarehouseDisabledHint>
              </div>
            </td>
          </tr>
          <tr v-if="!loading && !error && !rows.length">
            <td :colspan="visibleColumnCount" class="wm-table-empty">
              当前筛选条件下暂无库存记录
            </td>
          </tr>
        </tbody>
      </table>
    </WarehouseTableScroll>
  </section>
</template>
