<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { Check, Download, Filter, Loader2, RefreshCw, X } from '@lucide/vue';
import {
  exportSolutionProducts as exportSolutionProductsFile,
  loadSolutionProductStats,
} from './crm-api_web.js';

const emit = defineEmits(['open-opportunity-detail', 'open-opportunity-solution-products']);
const loading = ref(false);
const error = ref('');
const rows = ref([]);
const summary = ref({ productCount: 0, quantity: 0 });
const exportingProducts = ref(false);
const exportError = ref('');
const exportConfirmOpen = ref(false);
const exportStageSelection = ref([]);
const exportProductSituationValue = ref('');
const situationFilterOpen = ref(false);
const situationFilterRef = ref(null);
const categoryFilterOpen = ref(false);
const categoryFilterRef = ref(null);
const selectedCategoryBValues = ref([]);
const productSituationOptions = [
  { value: '主动项目', label: '主动' },
  { value: '被动项目', label: '被动' },
];
const exportProductSituationOptions = [
  { value: '__all__', label: '全部' },
  ...productSituationOptions,
];
const selectedProductSituationValues = ref([]);
const detailOpen = ref(false);
const detailLoading = ref(false);
const detailError = ref('');
const activeProduct = ref(null);
const detailRows = ref([]);
const activeDetailStage = ref('');

const productStageOrder = ['在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标', '中标待签', '待审合同', '已签合同'];
const defaultProductStages = ['方案渗透', '标前准备', '挂网投标', '中标待签'];
const selectedProductStages = ref([...defaultProductStages]);
const detailStageOrder = productStageOrder;
const legacyStageQuantityFields = {
  方案渗透: 'solutionPenetrationQuantity',
  标前准备: 'preBidPreparationQuantity',
  挂网投标: 'tenderOnlineQuantity',
  中标待签: 'winningConfirmationQuantity',
};

const allProductStagesSelected = computed(() => (
  selectedProductStages.value.length === productStageOrder.length
  && productStageOrder.every(stage => selectedProductStages.value.includes(stage))
));

const allExportStagesSelected = computed(() => (
  exportStageSelection.value.length === productStageOrder.length
  && productStageOrder.every(stage => exportStageSelection.value.includes(stage))
));

const productStageTabs = computed(() => [
  { value: '__all__', label: '全部' },
  ...productStageOrder.map(stage => ({ value: stage, label: stage })),
]);

const visibleProductStageColumns = computed(() => (
  productStageOrder.filter(stage => selectedProductStages.value.includes(stage))
));

const productStatsTableMinWidth = computed(() => `${90 + 234 + 198 + 120 + 220 + 170 + (visibleProductStageColumns.value.length * 104) + 130}px`);
const productStatsEmptyColspan = computed(() => 7 + visibleProductStageColumns.value.length);

const detailStageTabs = computed(() => {
  const stages = new Set();
  detailRows.value.forEach(row => {
    const stage = String(row?.stage || '').trim();
    if (stage) stages.add(stage);
  });
  const orderedStages = [...stages].sort((left, right) => {
    const leftIndex = detailStageOrder.indexOf(left);
    const rightIndex = detailStageOrder.indexOf(right);
    const normalizedLeft = leftIndex >= 0 ? leftIndex : 999;
    const normalizedRight = rightIndex >= 0 ? rightIndex : 999;
    return normalizedLeft - normalizedRight || left.localeCompare(right, 'zh-Hans-CN');
  });
  return [
    { value: '', label: '全部' },
    ...orderedStages.map(stage => ({ value: stage, label: stage })),
  ];
});

const filteredDetailRows = computed(() => {
  const stage = String(activeDetailStage.value || '').trim();
  const baseRows = stage
    ? detailRows.value.filter(row => String(row?.stage || '').trim() === stage)
    : detailRows.value;
  return [...baseRows].sort((left, right) => (
    Number(right.quantity || 0) - Number(left.quantity || 0)
    || String(left.projectName || '').localeCompare(String(right.projectName || ''), 'zh-Hans-CN')
  ));
});

const categoryOptions = computed(() => {
  const rowsByCategory = new Map();
  rows.value.forEach(row => {
    const categoryB = String(row?.categoryB || '').trim();
    if (!categoryB || rowsByCategory.has(categoryB)) return;
    rowsByCategory.set(categoryB, {
      value: categoryB,
      label: categoryB,
      categoryA: String(row?.categoryA || '').trim(),
    });
  });
  return [...rowsByCategory.values()].sort((left, right) => (
    String(left.categoryA || '').localeCompare(String(right.categoryA || ''), 'zh-Hans-CN')
    || String(left.label || '').localeCompare(String(right.label || ''), 'zh-Hans-CN')
  ));
});

const categoryGroups = computed(() => {
  const groups = new Map();
  categoryOptions.value.forEach(option => {
    const groupName = String(option.categoryA || '').trim() || '未分类';
    if (!groups.has(groupName)) {
      groups.set(groupName, []);
    }
    groups.get(groupName).push(option);
  });
  return [...groups.entries()].map(([label, options]) => ({ label, options }));
});

const filteredRows = computed(() => {
  const selectedCategories = new Set(selectedCategoryBValues.value);
  const baseRows = selectedCategories.size
    ? rows.value.filter(row => selectedCategories.has(String(row?.categoryB || '').trim()))
    : rows.value;
  return baseRows.filter(row => productSelectedQuantity(row) > 0);
});

const visibleSummary = computed(() => filteredRows.value.reduce((acc, row) => {
  acc.productCount += 1;
  acc.quantity += productSelectedQuantity(row);
  return acc;
}, { productCount: 0, quantity: 0 }));

const sortedRows = computed(() => [...filteredRows.value].sort((left, right) => (
  productSelectedQuantity(right) - productSelectedQuantity(left)
  || String(left.productName || '').localeCompare(String(right.productName || ''), 'zh-Hans-CN')
  || String(left.productAbbr || '').localeCompare(String(right.productAbbr || ''), 'zh-Hans-CN')
)));

function formatInteger(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 3 });
}

function formatAmount(value) {
  return Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 0 });
}

function productName(row) {
  return String(row?.productName || '').trim() || '-';
}

function productAbbr(row) {
  return String(row?.productAbbr || '').trim() || '-';
}

function productIsEliminated(row) {
  return Boolean(row?.isEliminated);
}

function productModel(row) {
  return String(row?.productModel || '').trim() || '-';
}

function productKingdee(row) {
  return String(row?.kingdee || '').trim() || '-';
}

function productThumb(row) {
  return String(row?.productThumb || '').trim();
}

function productStageQuantity(row, stage) {
  const stageQuantities = row?.stageQuantities && typeof row.stageQuantities === 'object'
    ? row.stageQuantities
    : {};
  if (stage in stageQuantities) return Number(stageQuantities[stage] || 0);
  const legacyField = legacyStageQuantityFields[stage];
  return legacyField ? Number(row?.[legacyField] || 0) : 0;
}

function productSelectedQuantity(row) {
  return selectedProductStages.value.reduce((total, stage) => (
    total + productStageQuantity(row, stage)
  ), 0);
}

function productStageTabActive(tab) {
  return tab?.value !== '__all__' && selectedProductStages.value.includes(tab?.value);
}

function exportStageTabActive(tab) {
  return tab?.value !== '__all__' && exportStageSelection.value.includes(tab?.value);
}

function detailStageTabActive(tab) {
  return Boolean(tab?.value) && activeDetailStage.value === tab.value;
}

function productSituationFilterParams() {
  return productSituationParamsFromValues(selectedProductSituationValues.value);
}

function productSituationParamsFromValues(values = []) {
  const selected = productSituationOptions
    .map(option => option.value)
    .filter(value => values.includes(value));
  if (!selected.length === productSituationOptions.length) return {};
  return { projectSituations: selected.join(',') };
}

function exportProductSituationFilterParams() {
  return productSituationParamsFromValues(exportProductSituationValue.value ? [exportProductSituationValue.value] : []);
}

function pruneSelectedCategoryBValues() {
  const validCategories = new Set(categoryOptions.value.map(item => item.value));
  selectedCategoryBValues.value = selectedCategoryBValues.value.filter(item => validCategories.has(item));
}

async function loadData(options = {}) {
  loading.value = true;
  error.value = '';
  exportError.value = '';
  try {
    const data = await loadSolutionProductStats(productSituationFilterParams(), {
      force: options?.force === true,
    });
    rows.value = Array.isArray(data.items) ? data.items : [];
    if (detailOpen.value && activeProduct.value?.productKey) {
      const matched = rows.value.find(row => String(row?.productKey || '') === String(activeProduct.value?.productKey || ''));
      if (matched) activeProduct.value = matched;
    }
    summary.value = {
      productCount: Number(data.summary?.productCount || rows.value.length || 0),
      quantity: Number(data.summary?.quantity || 0),
    };
    pruneSelectedCategoryBValues();
  } catch (err) {
    error.value = err?.message || '产品统计加载失败';
  } finally {
    loading.value = false;
  }
}

async function exportSolutionProducts() {
  if (exportingProducts.value) return;
  exportingProducts.value = true;
  exportError.value = '';
  try {
    await exportSolutionProductsFile({
      ...exportProductSituationFilterParams(),
      stages: exportStageSelection.value.length
        ? exportStageSelection.value.join(',')
        : '__none__',
    });
    exportConfirmOpen.value = false;
  } catch (err) {
    exportError.value = err?.message || '方案产品导出失败';
  } finally {
    exportingProducts.value = false;
  }
}

function reloadAfterProductSituationChange() {
  loadData();
  if (detailOpen.value && activeProduct.value?.productKey) {
    loadProductDetailRows(activeProduct.value);
  }
}

function productSituationFilterValue() {
  return String(selectedProductSituationValues.value[0] || '').trim();
}

function selectProductSituation(option) {
  const situation = String(option?.value || '').trim();
  if (!situation) return;
  selectedProductSituationValues.value = [situation];
  situationFilterOpen.value = false;
  reloadAfterProductSituationChange();
}

function clearProductSituation(event) {
  event?.stopPropagation();
  if (!selectedProductSituationValues.value.length) return;
  selectedProductSituationValues.value = [];
  reloadAfterProductSituationChange();
}

function productSituationFilterLabel() {
  const selected = productSituationFilterValue();
  if (!selected) return '主被动';
  return productSituationOptions.find(option => option.value === selected)?.label || selected;
}

function productSituationFilterButtonClass() {
  return {
    'is-active': Boolean(productSituationFilterValue()),
    'is-open': situationFilterOpen.value,
  };
}

function toggleSituationFilter() {
  situationFilterOpen.value = !situationFilterOpen.value;
}

function toggleCategoryFilter() {
  categoryFilterOpen.value = !categoryFilterOpen.value;
}

function clearCategoryFilter() {
  selectedCategoryBValues.value = [];
}

function toggleCategoryB(value) {
  const category = String(value || '').trim();
  if (!category) return;
  const selected = new Set(selectedCategoryBValues.value);
  if (selected.has(category)) {
    selected.delete(category);
  } else {
    selected.add(category);
  }
  selectedCategoryBValues.value = categoryOptions.value
    .map(item => item.value)
    .filter(item => selected.has(item));
}

function closeProductStatsFiltersOnOutside(event) {
  const situationRoot = situationFilterRef.value;
  if (situationRoot && !situationRoot.contains(event.target)) {
    situationFilterOpen.value = false;
  }
  const categoryRoot = categoryFilterRef.value;
  if (categoryRoot && !categoryRoot.contains(event.target)) {
    categoryFilterOpen.value = false;
  }
}

function openExportConfirm() {
  exportStageSelection.value = [...selectedProductStages.value];
  exportProductSituationValue.value = productSituationFilterValue();
  exportError.value = '';
  exportConfirmOpen.value = true;
}

function closeExportConfirm() {
  if (exportingProducts.value) return;
  exportConfirmOpen.value = false;
}

function toggleProductStage(value) {
  if (value === '__all__') {
    selectedProductStages.value = allProductStagesSelected.value ? [] : [...productStageOrder];
    return;
  }
  const stage = String(value || '').trim();
  if (!stage) return;
  const selected = new Set(selectedProductStages.value);
  if (selected.has(stage)) {
    selected.delete(stage);
  } else {
    selected.add(stage);
  }
  selectedProductStages.value = productStageOrder.filter(item => selected.has(item));
}

function toggleExportStage(value) {
  if (value === '__all__') {
    exportStageSelection.value = allExportStagesSelected.value ? [] : [...productStageOrder];
    return;
  }
  const stage = String(value || '').trim();
  if (!stage) return;
  const selected = new Set(exportStageSelection.value);
  if (selected.has(stage)) {
    selected.delete(stage);
  } else {
    selected.add(stage);
  }
  exportStageSelection.value = productStageOrder.filter(item => selected.has(item));
}

function exportProductSituationActive(value) {
  if (value === '__all__') return !exportProductSituationValue.value;
  return exportProductSituationValue.value === value;
}

function setExportProductSituation(value) {
  exportProductSituationValue.value = value === '__all__' ? '' : String(value || '').trim();
}

function startProductStatsTableDrag(event) {
  if (event.button !== 0 || event.target?.closest?.('button,input,select,textarea,a')) return;
  event.preventDefault();
  const el = event.currentTarget;
  el.dataset.isDown = 'true';
  el.dataset.dragged = 'false';
  el.dataset.startX = String(event.pageX);
  el.dataset.scrollLeft = String(el.scrollLeft);
}

function moveProductStatsTableDrag(event) {
  const el = event.currentTarget;
  if (el.dataset.isDown !== 'true') return;
  const walk = (event.pageX - Number(el.dataset.startX || 0)) * 1.2;
  if (Math.abs(walk) > 5) {
    el.dataset.dragged = 'true';
    event.preventDefault();
  }
  el.scrollLeft = Number(el.dataset.scrollLeft || 0) - walk;
}

function endProductStatsTableDrag(event) {
  const el = event.currentTarget;
  el.dataset.isDown = 'false';
  if (el.dataset.dragged === 'true') {
    window.setTimeout(() => {
      if (el.dataset.isDown !== 'true') el.dataset.dragged = 'false';
    }, 160);
  }
}

async function loadProductDetailRows(row) {
  if (!row?.productKey) return;
  detailLoading.value = true;
  detailError.value = '';
  detailRows.value = [];
  activeDetailStage.value = '';
  try {
    const data = await loadSolutionProductStats({
      ...productSituationFilterParams(),
      productKey: row.productKey,
    });
    detailRows.value = Array.isArray(data.items) ? data.items : [];
  } catch (err) {
    detailError.value = err?.message || '商机列表加载失败';
  } finally {
    detailLoading.value = false;
  }
}

async function openProductDetail(row, event = null) {
  const container = event?.currentTarget?.closest?.('[data-product-stats-scroll]');
  if (container?.dataset.dragged === 'true') {
    container.dataset.dragged = 'false';
    event?.preventDefault?.();
    event?.stopPropagation?.();
    return;
  }
  if (!row?.productKey) return;
  activeProduct.value = row;
  detailOpen.value = true;
  await loadProductDetailRows(row);
}

function closeProductDetail() {
  detailOpen.value = false;
  activeProduct.value = null;
  detailRows.value = [];
  detailError.value = '';
  activeDetailStage.value = '';
}

function openOpportunityDetail(row) {
  const opportunityId = String(row?.opportunityId || '').trim();
  if (!opportunityId) return;
  emit('open-opportunity-detail', { opportunityId });
}

function openOpportunitySolutionProducts(row) {
  const opportunityId = String(row?.opportunityId || '').trim();
  if (!opportunityId) return;
  emit('open-opportunity-solution-products', { opportunityId });
}

onMounted(() => {
  loadData();
  document.addEventListener('mousedown', closeProductStatsFiltersOnOutside);
});

onBeforeUnmount(() => {
  document.removeEventListener('mousedown', closeProductStatsFiltersOnOutside);
});
</script>

<template>
  <div class="flex h-full min-h-0 select-none flex-col overflow-hidden rounded-lg border border-slate-200 bg-white text-slate-900 shadow-sm">
    <div class="flex shrink-0 items-start justify-between gap-4 border-b border-slate-200 px-4 py-3">
      <div class="min-w-0 flex-1">
        <div class="relative z-40 flex max-w-full flex-wrap items-center gap-1.5">
          <button
            v-for="tab in productStageTabs"
            :key="tab.value"
            type="button"
            class="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md border px-2.5 text-xs font-semibold transition-colors"
            :class="productStageTabActive(tab) ? 'border-blue-300 bg-blue-100 text-slate-950 shadow-sm hover:bg-blue-200' : 'border-slate-200 bg-slate-100 text-slate-900 hover:bg-slate-200'"
            @click="toggleProductStage(tab.value)"
          >
            <span
              v-if="tab.value !== '__all__'"
              class="flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border"
              :class="productStageTabActive(tab) ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-400 bg-white text-transparent'"
            >
              <Check class="h-3 w-3" />
            </span>
            {{ tab.label }}
          </button>
        </div>
        <div class="relative z-40 mt-2 flex h-8 items-center gap-2">
          <CrmSearchableSelect
            :model-value="productSituationFilterValue()"
            :options="productSituationOptions"
            class="w-[96px] shrink-0"
            size="compact"
            placeholder="主被动"
            search-placeholder="搜索类型"
            aria-label="项目主被动"
            @change="$event ? selectProductSituation({ value: $event }) : clearProductSituation()"
          />
          <div ref="categoryFilterRef" class="relative shrink-0">
            <button
              type="button"
              class="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md px-3 text-xs font-semibold transition-colors"
              :class="selectedCategoryBValues.length ? 'bg-blue-600 text-white shadow-sm hover:bg-blue-700' : 'bg-blue-50 text-blue-700 hover:bg-blue-100'"
              @click="toggleCategoryFilter"
            >
              <Filter class="h-3.5 w-3.5" />
              类型筛选
              <span
                v-if="selectedCategoryBValues.length"
                class="inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-blue-600 px-1 text-[10px] leading-none text-white"
              >
                {{ selectedCategoryBValues.length }}
              </span>
            </button>
            <div
              v-if="categoryFilterOpen"
              class="absolute left-0 top-full z-50 mt-2 w-[420px] rounded-lg border border-slate-200 bg-white text-xs shadow-xl"
              @click.stop
            >
              <div class="flex h-11 items-center justify-between border-b border-slate-100 px-3">
                <div class="flex items-center gap-2">
                  <div class="flex h-6 w-6 items-center justify-center rounded-md bg-blue-50 text-blue-600">
                    <Filter class="h-3.5 w-3.5" />
                  </div>
                  <div class="font-semibold text-slate-900">类型筛选</div>
                  <div class="rounded bg-blue-50 px-1.5 py-0.5 font-mono text-[11px] text-blue-600">
                    {{ selectedCategoryBValues.length }}/{{ categoryOptions.length }}
                  </div>
                </div>
                <button
                  type="button"
                  class="h-7 rounded-md px-2 text-xs font-semibold text-blue-600 hover:bg-blue-50 hover:text-blue-700"
                  @click="clearCategoryFilter"
                >
                  全部
                </button>
              </div>
              <div v-if="categoryGroups.length" class="max-h-[320px] overflow-y-auto px-3 py-2">
                <div
                  v-for="group in categoryGroups"
                  :key="group.label"
                  class="border-b border-slate-100 py-2 last:border-b-0"
                >
                  <div class="mb-1.5 flex items-center justify-between">
                    <div class="text-[11px] font-semibold text-slate-500">{{ group.label }}</div>
                    <div class="font-mono text-[11px] text-slate-400">{{ group.options.length }}</div>
                  </div>
                  <div class="grid grid-cols-2 gap-1.5">
                    <button
                      v-for="option in group.options"
                      :key="option.value"
                      type="button"
                      class="flex h-8 min-w-0 items-center gap-2 rounded-md border px-2 text-left font-semibold transition-colors"
                      :class="selectedCategoryBValues.includes(option.value) ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50'"
                      :title="option.label"
                      @click="toggleCategoryB(option.value)"
                    >
                      <span
                        class="flex h-4 w-4 shrink-0 items-center justify-center rounded border"
                        :class="selectedCategoryBValues.includes(option.value) ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 bg-white'"
                      >
                        <Check v-if="selectedCategoryBValues.includes(option.value)" class="h-3 w-3" />
                      </span>
                      <span class="truncate">{{ option.label }}</span>
                    </button>
                  </div>
                </div>
              </div>
              <div v-else class="py-8 text-center text-slate-400">暂无类型</div>
            </div>
          </div>
          <div
            v-if="selectedCategoryBValues.length"
            class="min-w-0 truncate text-xs font-medium text-slate-500"
          >
            {{ selectedCategoryBValues.join('、') }}
          </div>
        </div>
      </div>
      <div class="flex shrink-0 items-center gap-3">
        <span v-if="exportError" class="max-w-[240px] truncate text-xs font-medium text-rose-500">{{ exportError }}</span>
        <div class="text-xs font-medium text-slate-500">
          产品 {{ formatInteger(visibleSummary.productCount) }} · 数量 {{ formatInteger(visibleSummary.quantity) }}
        </div>
        <button
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50 px-3 text-xs font-semibold text-emerald-700 transition-colors hover:border-emerald-300 hover:bg-emerald-100 disabled:cursor-not-allowed disabled:opacity-60"
          :disabled="exportingProducts"
          @click="openExportConfirm"
        >
          <Download class="h-3.5 w-3.5" />
          {{ exportingProducts ? '导出中...' : '导出产品' }}
        </button>
        <button
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
          :disabled="loading"
          @click="loadData({ force: true })"
        >
          <RefreshCw class="h-3.5 w-3.5" :class="loading ? 'animate-spin' : ''" />
          刷新
        </button>
      </div>
    </div>

    <div v-if="loading" class="flex min-h-0 flex-1 items-center justify-center text-sm text-slate-400">
      <Loader2 class="mr-2 h-4 w-4 animate-spin" />
      正在加载方案产品统计...
    </div>
    <div v-else-if="error" class="flex min-h-0 flex-1 items-center justify-center text-sm text-red-500">
      {{ error }}
    </div>
    <div
      v-else
      data-product-stats-scroll
      class="min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing"
      style="scrollbar-width:none"
      @mousedown="startProductStatsTableDrag"
      @mousemove="moveProductStatsTableDrag"
      @mouseup="endProductStatsTableDrag"
      @mouseleave="endProductStatsTableDrag"
    >
      <table class="product-stats-table w-full table-fixed border-collapse text-sm" :style="{ minWidth: productStatsTableMinWidth }">
        <colgroup>
          <col style="width:90px" />
          <col style="width:234px" />
          <col style="width:198px" />
          <col style="width:120px" />
          <col style="width:220px" />
          <col style="width:170px" />
          <col v-for="stage in visibleProductStageColumns" :key="`product-stage-col:${stage}`" style="width:104px" />
          <col style="width:130px" />
        </colgroup>
        <thead class="sticky top-0 z-20 bg-slate-50">
          <tr class="text-center text-[13px] font-semibold text-slate-700">
            <th class="product-stats-freeze-left sticky left-0 z-30 border border-slate-200 px-3 py-2.5">图片</th>
            <th class="product-stats-freeze-left product-stats-freeze-left-edge sticky z-30 border border-slate-200 px-3 py-2.5" style="left:90px">产品名称</th>
            <th class="border border-slate-200 px-3 py-2.5">产品简称</th>
            <th class="border border-slate-200 px-3 py-2.5">是否淘汰</th>
            <th class="border border-slate-200 px-3 py-2.5">产品型号</th>
            <th class="border border-slate-200 px-3 py-2.5">金蝶代码</th>
            <th
              v-for="stage in visibleProductStageColumns"
              :key="`product-stage-head:${stage}`"
              class="border border-slate-200 px-3 py-2.5"
            >
              {{ stage }}
            </th>
            <th class="product-stats-freeze-right product-stats-freeze-right-edge sticky right-0 z-30 border border-slate-200 px-3 py-2.5">总和</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(row, index) in sortedRows"
            :key="`${row.productKey}-${index}`"
            class="cursor-pointer bg-white transition-colors hover:bg-blue-50/50"
            @click="openProductDetail(row, $event)"
          >
            <td class="product-stats-freeze-left sticky left-0 z-10 border border-slate-200 px-3 py-2.5 text-center">
              <div class="mx-auto flex h-12 w-12 items-center justify-center overflow-hidden rounded border border-slate-200 bg-slate-50">
                <img v-if="productThumb(row)" :src="productThumb(row)" alt="" class="h-full w-full object-contain" loading="lazy" />
                <span v-else class="text-[11px] text-slate-300">无图</span>
              </div>
            </td>
            <td class="product-stats-freeze-left product-stats-freeze-left-edge sticky z-10 border border-slate-200 px-3 py-2.5 font-medium text-blue-700" style="left:90px">
              <span class="line-clamp-3 whitespace-normal break-words">{{ productName(row) }}</span>
            </td>
            <td class="border border-slate-200 px-3 py-2.5 font-medium text-slate-800">
              <span class="line-clamp-3 whitespace-normal break-words">{{ productAbbr(row) }}</span>
            </td>
            <td class="border border-slate-200 px-3 py-2.5 text-center">
              <span v-if="productIsEliminated(row)" class="inline-flex h-6 items-center rounded-full border border-red-200 bg-red-50/70 px-2.5 text-xs font-semibold text-red-600">淘汰产品</span>
              <span v-else class="text-xs font-medium text-slate-300">-</span>
            </td>
            <td class="border border-slate-200 px-3 py-2.5 text-center text-slate-700">
              <span class="line-clamp-3 whitespace-normal break-words">{{ productModel(row) }}</span>
            </td>
            <td class="border border-slate-200 px-3 py-2.5 text-center font-mono text-xs text-slate-600">
              <span class="line-clamp-3 whitespace-normal break-words">{{ productKingdee(row) }}</span>
            </td>
            <td
              v-for="stage in visibleProductStageColumns"
              :key="`${row.productKey}-${stage}`"
              class="border border-slate-200 px-3 py-2.5 text-center font-mono text-slate-900"
            >
              {{ formatInteger(productStageQuantity(row, stage)) }}
            </td>
            <td class="product-stats-freeze-right product-stats-freeze-right-edge sticky right-0 z-10 border border-slate-200 px-3 py-2.5 text-center font-mono text-[15px] text-red-600">{{ formatInteger(productSelectedQuantity(row)) }}</td>
          </tr>
          <tr v-if="!sortedRows.length">
            <td :colspan="productStatsEmptyColspan" class="border border-slate-200 px-4 py-16 text-center text-sm text-slate-400">暂无方案产品</td>
          </tr>
        </tbody>
      </table>
    </div>

    <Teleport to="body">
      <div
        v-if="exportConfirmOpen"
        class="fixed inset-0 z-[130] flex items-center justify-center bg-black/20 px-4"
        v-backdrop-dismiss="closeExportConfirm"
      >
        <div class="w-[520px] max-w-[calc(100vw-32px)] rounded-lg border border-gray-200 bg-white p-5 shadow-xl" @click.stop>
          <div class="text-sm font-semibold text-gray-900">确定导出</div>
          <p class="mt-2 text-xs leading-5 text-gray-500">请选择本次导出的项目阶段和主被动，默认等于当前页面筛选；类型筛选不参与导出。</p>
          <div class="mt-4 flex flex-wrap gap-1.5">
            <button
              v-for="tab in productStageTabs"
              :key="`export-stage:${tab.value}`"
              type="button"
              class="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md border px-2.5 text-xs font-semibold transition-colors"
              :class="exportStageTabActive(tab) ? 'border-blue-300 bg-blue-100 text-slate-950 shadow-sm hover:bg-blue-200' : 'border-slate-200 bg-slate-100 text-slate-900 hover:bg-slate-200'"
              @click="toggleExportStage(tab.value)"
            >
              <span
                v-if="tab.value !== '__all__'"
                class="flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border"
                :class="exportStageTabActive(tab) ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-400 bg-white text-transparent'"
              >
                <Check class="h-3 w-3" />
              </span>
              {{ tab.label }}
            </button>
          </div>
          <div class="mt-3 flex items-center gap-2">
            <span class="shrink-0 text-xs font-semibold text-slate-500">主被动</span>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="option in exportProductSituationOptions"
                :key="`export-situation:${option.value}`"
                type="button"
                class="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md border px-2.5 text-xs font-semibold transition-colors"
                :class="exportProductSituationActive(option.value) ? 'border-blue-300 bg-blue-100 text-slate-950 shadow-sm hover:bg-blue-200' : 'border-slate-200 bg-slate-100 text-slate-900 hover:bg-slate-200'"
                @click="setExportProductSituation(option.value)"
              >
                <span
                  v-if="option.value !== '__all__'"
                  class="flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border"
                  :class="exportProductSituationActive(option.value) ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-400 bg-white text-transparent'"
                >
                  <Check class="h-3 w-3" />
                </span>
                {{ option.label }}
              </button>
            </div>
          </div>
          <div v-if="exportError" class="mt-3 rounded-md border border-rose-100 bg-rose-50 px-3 py-2 text-xs text-rose-600">{{ exportError }}</div>
          <div class="mt-5 flex justify-end gap-2">
            <button
              type="button"
              class="rounded-md border border-gray-200 bg-white px-4 py-1.5 text-sm text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-60"
              :disabled="exportingProducts"
              @click="closeExportConfirm"
            >
              取消
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-60"
              :disabled="exportingProducts"
              @click="exportSolutionProducts"
            >
              <Download class="h-3.5 w-3.5" />
              {{ exportingProducts ? '导出中...' : '确定导出' }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="detailOpen" class="fixed inset-0 z-[120] flex justify-end bg-slate-900/20" v-backdrop-dismiss="closeProductDetail">
        <div class="flex h-full w-[1120px] max-w-[92vw] flex-col bg-white shadow-2xl" @click.stop>
          <div class="flex shrink-0 items-start justify-between border-b border-slate-200 px-5 py-4">
            <div class="min-w-0">
              <div class="truncate text-base font-bold text-slate-900">{{ productName(activeProduct) }}</div>
              <div class="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <span>简称：{{ productAbbr(activeProduct) }}</span>
                <span>型号：{{ productModel(activeProduct) }}</span>
                <span>金蝶：{{ productKingdee(activeProduct) }}</span>
                <span>数量：{{ formatInteger(activeProduct?.quantity) }}</span>
              </div>
            </div>
            <button class="rounded-md p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600" @click="closeProductDetail">
              <X class="h-4 w-4" />
            </button>
          </div>

          <div v-if="detailLoading" class="flex min-h-0 flex-1 items-center justify-center text-sm text-slate-400">
            <Loader2 class="mr-2 h-4 w-4 animate-spin" />
            正在加载商机列表...
          </div>
          <div v-else-if="detailError" class="flex min-h-0 flex-1 items-center justify-center text-sm text-red-500">
            {{ detailError }}
          </div>
          <div v-else class="min-h-0 flex-1 overflow-auto p-4">
            <div class="mb-3 flex flex-wrap items-center gap-1.5">
              <button
                v-for="tab in detailStageTabs"
                :key="tab.value || 'all'"
                type="button"
                class="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md border px-2.5 text-xs font-semibold transition-colors"
                :class="detailStageTabActive(tab) ? 'border-blue-300 bg-blue-100 text-slate-950 shadow-sm hover:bg-blue-200' : 'border-slate-200 bg-slate-100 text-slate-900 hover:bg-slate-200'"
                @click="activeDetailStage = tab.value"
              >
                <span
                  v-if="tab.value"
                  class="flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border"
                  :class="detailStageTabActive(tab) ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-400 bg-white text-transparent'"
                >
                  <Check class="h-3 w-3" />
                </span>
                {{ tab.label }}
              </button>
            </div>
            <table class="min-w-[1170px] w-full table-fixed border-collapse text-[12px]">
              <colgroup>
                <col style="width:330px" />
                <col style="width:120px" />
                <col style="width:120px" />
                <col style="width:120px" />
                <col style="width:100px" />
                <col style="width:80px" />
                <col style="width:120px" />
                <col style="width:70px" />
                <col style="width:100px" />
              </colgroup>
              <thead class="sticky top-0 z-10 bg-slate-50 text-center font-semibold text-slate-700">
                <tr>
                  <th class="border border-slate-200 px-2 py-2">项目名称</th>
                  <th class="border border-slate-200 px-2 py-2">项目阶段</th>
	                  <th class="border border-slate-200 px-2 py-2">我方金额</th>
	                  <th class="border border-slate-200 px-2 py-2">总金额</th>
	                  <th class="border border-slate-200 px-2 py-2">业务员</th>
	                  <th class="border border-slate-200 px-2 py-2">主被动</th>
	                  <th class="border border-slate-200 px-2 py-2">是否淘汰</th>
	                  <th class="sticky right-[100px] z-20 border border-slate-200 bg-slate-50 px-2 py-2">数量</th>
	                  <th class="sticky right-0 z-20 border border-slate-200 bg-slate-50 px-2 py-2">方案</th>
	                </tr>
	              </thead>
	              <tbody>
	                <tr
	                  v-for="row in filteredDetailRows"
	                  :key="`${row.opportunityId}-${row.productName}-${row.productModel}`"
	                  class="group cursor-pointer bg-white transition-colors hover:bg-blue-50/40"
	                  @click="openOpportunityDetail(row)"
	                >
	                  <td class="border border-slate-200 px-2 py-2 font-medium text-slate-900">
	                    <span class="line-clamp-2">{{ row.projectName || '-' }}</span>
	                  </td>
                  <td class="border border-slate-200 px-2 py-2 text-center text-slate-700">{{ row.stage || '-' }}</td>
	                  <td class="border border-slate-200 px-2 py-2 text-right font-mono text-blue-700">{{ formatAmount(row.ourAmount) }}</td>
	                  <td class="border border-slate-200 px-2 py-2 text-right font-mono text-slate-700">{{ formatAmount(row.totalAmount) }}</td>
	                  <td class="border border-slate-200 px-2 py-2 text-center text-slate-700">{{ row.owner || '-' }}</td>
	                  <td class="border border-slate-200 px-2 py-2 text-center text-slate-700">{{ row.projectSituation || '-' }}</td>
	                  <td class="border border-slate-200 px-2 py-2 text-center">
	                    <span v-if="productIsEliminated(row)" class="inline-flex h-6 items-center rounded-full border border-red-200 bg-red-50/70 px-2.5 text-xs font-semibold text-red-600">淘汰产品</span>
	                    <span v-else class="text-xs font-medium text-slate-300">-</span>
	                  </td>
	                  <td class="sticky right-[100px] border border-slate-200 bg-white px-2 py-2 text-center font-mono text-red-600 group-hover:bg-blue-50">{{ formatInteger(row.quantity) }}</td>
	                  <td class="sticky right-0 border border-slate-200 bg-white px-2 py-2 text-center group-hover:bg-blue-50">
	                    <button
	                      type="button"
	                      class="inline-flex h-7 w-[68px] shrink-0 items-center justify-center whitespace-nowrap rounded-md border border-slate-200 bg-white px-2 text-[12px] font-semibold leading-none text-slate-700 hover:bg-slate-50"
	                      @click.stop="openOpportunitySolutionProducts(row)"
	                    >
	                      查看方案
	                    </button>
	                  </td>
	                </tr>
	                <tr v-if="!filteredDetailRows.length">
	                  <td colspan="9" class="border border-slate-200 px-4 py-16 text-center text-sm text-slate-400">暂无商机</td>
	                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </Teleport>

  </div>
</template>

<style scoped>
.product-stats-freeze-left,
.product-stats-freeze-right {
  background: #f8fafc;
}

.product-stats-table thead .product-stats-freeze-left,
.product-stats-table thead .product-stats-freeze-right {
  background: #f1f5f9;
}

.product-stats-table tbody tr:hover .product-stats-freeze-left,
.product-stats-table tbody tr:hover .product-stats-freeze-right {
  background: #eff6ff;
}

.product-stats-freeze-left-edge {
  box-shadow:
    inset -3px 0 0 #64748b,
    10px 0 16px -14px rgba(15, 23, 42, 0.75);
}

.product-stats-freeze-right-edge {
  box-shadow:
    inset 3px 0 0 #64748b,
    -10px 0 16px -14px rgba(15, 23, 42, 0.75);
}
</style>
