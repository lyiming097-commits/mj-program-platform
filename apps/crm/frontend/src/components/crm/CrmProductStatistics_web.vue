<script setup>
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import { computed, onMounted, ref } from 'vue';
import {
  Check,
  ChevronRight,
  Layers3,
  Loader2,
  PackageOpen,
  RefreshCw,
  Search,
  X,
} from '@lucide/vue';
import { loadSolutionProductStats } from './crm-api_web.js';

const emit = defineEmits(['open-opportunity-detail', 'open-opportunity-solution-products']);

const stageOrder = ['在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标', '中标待签', '待审合同', '已签合同'];
const selectedStages = ref([...stageOrder]);
const ownership = ref('');
const selectedCategoryPath = ref([]);
const expandedCategoryKeys = ref(new Set());
const keyword = ref('');
const loading = ref(false);
const error = ref('');
const rows = ref([]);
const detailOpen = ref(false);
const detailLoading = ref(false);
const detailError = ref('');
const activeProduct = ref(null);
const detailRows = ref([]);

const ownershipOptions = [
  { value: '', label: '全部' },
  { value: '自有', label: '自有' },
  { value: '合作', label: '合作' },
];

const allStagesSelected = computed(() => (
  selectedStages.value.length === stageOrder.length
  && stageOrder.every(stage => selectedStages.value.includes(stage))
));

function numeric(value) {
  const number = Number(value || 0);
  return Number.isFinite(number) ? number : 0;
}

function categoryPathFor(row) {
  const rawPath = Array.isArray(row?.categoryPath) ? row.categoryPath : [];
  const source = rawPath.length
    ? rawPath
    : [row?.productDomain, row?.categoryA, row?.categoryB];
  const result = [];
  source.forEach(value => {
    const label = String(value || '').trim();
    if (label && result.at(-1) !== label) result.push(label);
  });
  return result.length ? result : ['未分类'];
}

function productOwnership(row) {
  const value = String(row?.productOwnership || '').trim();
  if (value === '自有') return '自有';
  if (value === '合作' || value === '外购') return '合作';
  return categoryPathFor(row)[0].startsWith('自制') ? '自有' : '合作';
}

function stageValue(row, field, stage) {
  const values = row?.[field];
  return values && typeof values === 'object' ? numeric(values[stage]) : 0;
}

function selectedAmount(row) {
  return selectedStages.value.reduce((total, stage) => total + stageValue(row, 'stageAmounts', stage), 0);
}

function selectedQuantity(row) {
  return selectedStages.value.reduce((total, stage) => total + stageValue(row, 'stageQuantities', stage), 0);
}

function selectedLineCount(row) {
  return selectedStages.value.reduce((total, stage) => {
    const count = stageValue(row, 'stageLineCounts', stage);
    if (count) return total + count;
    return total + ((stageValue(row, 'stageAmounts', stage) || stageValue(row, 'stageQuantities', stage)) ? 1 : 0);
  }, 0);
}

const stageRows = computed(() => rows.value.filter(row => selectedLineCount(row) > 0));
const ownershipRows = computed(() => stageRows.value.filter(row => (
  !ownership.value || productOwnership(row) === ownership.value
)));

function buildCategoryTree(sourceRows) {
  const roots = new Map();
  sourceRows.forEach(row => {
    const path = categoryPathFor(row);
    let level = roots;
    const productKey = String(row?.productKey || '');
    path.forEach((name, index) => {
      const key = path.slice(0, index + 1).join('\u001f');
      if (!level.has(name)) {
        level.set(name, {
          key,
          name,
          path: path.slice(0, index + 1),
          amount: 0,
          quantity: 0,
          lineCount: 0,
          productKeys: new Set(),
          childMap: new Map(),
        });
      }
      const node = level.get(name);
      node.amount += selectedAmount(row);
      node.quantity += selectedQuantity(row);
      node.lineCount += selectedLineCount(row);
      if (productKey) node.productKeys.add(productKey);
      level = node.childMap;
    });
  });

  const finalize = map => [...map.values()]
    .map(node => ({
      key: node.key,
      name: node.name,
      path: node.path,
      amount: node.amount,
      quantity: node.quantity,
      lineCount: node.lineCount,
      productCount: node.productKeys.size,
      children: finalize(node.childMap),
    }))
    .sort((left, right) => right.amount - left.amount || left.name.localeCompare(right.name, 'zh-Hans-CN'));
  return finalize(roots);
}

const categoryTree = computed(() => buildCategoryTree(ownershipRows.value));
const maxRootAmount = computed(() => Math.max(1, ...categoryTree.value.map(item => item.amount)));

const flattenedCategoryNodes = computed(() => {
  const result = [];
  const visit = (nodes, depth = 0) => {
    nodes.forEach(node => {
      result.push({ ...node, depth });
      if (expandedCategoryKeys.value.has(node.key)) visit(node.children, depth + 1);
    });
  };
  visit(categoryTree.value);
  return result;
});

function matchesSelectedCategory(row) {
  const selected = selectedCategoryPath.value;
  if (!selected.length) return true;
  const path = categoryPathFor(row);
  return selected.every((value, index) => path[index] === value);
}

const categoryRows = computed(() => ownershipRows.value.filter(matchesSelectedCategory));
const visibleRows = computed(() => {
  const query = keyword.value.trim().toLocaleLowerCase('zh-CN');
  return categoryRows.value
    .filter(row => {
      if (!query) return true;
      return [
        row?.productName,
        row?.productAbbr,
        row?.productModel,
        row?.brand,
        row?.kingdeeCode,
        ...categoryPathFor(row),
      ].some(value => String(value || '').toLocaleLowerCase('zh-CN').includes(query));
    })
    .sort((left, right) => (
      selectedAmount(right) - selectedAmount(left)
      || String(left?.productName || '').localeCompare(String(right?.productName || ''), 'zh-Hans-CN')
    ));
});

const stageSummary = computed(() => {
  const summaryRows = stageRows.value;
  const amountForDomain = domain => summaryRows.reduce((total, row) => (
    categoryPathFor(row)[0] === domain ? total + selectedAmount(row) : total
  ), 0);
  return {
    amount: summaryRows.reduce((total, row) => total + selectedAmount(row), 0),
    ownEquipmentAmount: amountForDomain('自制设备'),
    cooperativeEquipmentAmount: amountForDomain('合作设备'),
    productCount: summaryRows.length,
  };
});

const visibleSummary = computed(() => ({
  amount: visibleRows.value.reduce((total, row) => total + selectedAmount(row), 0),
  quantity: visibleRows.value.reduce((total, row) => total + selectedQuantity(row), 0),
  lineCount: visibleRows.value.reduce((total, row) => total + selectedLineCount(row), 0),
  productCount: visibleRows.value.length,
}));

const selectedCategoryLabel = computed(() => (
  selectedCategoryPath.value.length ? selectedCategoryPath.value.join(' / ') : '全部商品'
));

const filteredDetailRows = computed(() => detailRows.value
  .filter(row => selectedStages.value.includes(String(row?.stage || '').trim()))
  .sort((left, right) => (
    stageOrder.indexOf(String(left?.stage || '')) - stageOrder.indexOf(String(right?.stage || ''))
    || numeric(right?.lineAmount) - numeric(left?.lineAmount)
  )));

function formatAmount(value) {
  return numeric(value).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function formatQuantity(value) {
  return numeric(value).toLocaleString('zh-CN', { maximumFractionDigits: 3 });
}

function productName(row) {
  return String(row?.productName || '').trim() || '未命名商品';
}

function productModel(row) {
  return String(row?.productModel || '').trim() || '-';
}

function categoryLevel(row, index) {
  const path = categoryPathFor(row);
  if (index < 2) return path[index] || '-';
  return path.slice(index).join(' / ') || '-';
}

function productShare(row) {
  return visibleSummary.value.amount > 0
    ? selectedAmount(row) / visibleSummary.value.amount * 100
    : 0;
}

function toggleStage(stage) {
  if (stage === '__all__') {
    selectedStages.value = allStagesSelected.value ? [] : [...stageOrder];
    return;
  }
  const selected = new Set(selectedStages.value);
  if (selected.has(stage)) selected.delete(stage);
  else selected.add(stage);
  selectedStages.value = stageOrder.filter(item => selected.has(item));
}

function stageIsSelected(stage) {
  return stage !== '__all__' && selectedStages.value.includes(stage);
}

function selectOwnership(value) {
  ownership.value = value;
  selectedCategoryPath.value = [];
}

function selectCategory(node = null) {
  selectedCategoryPath.value = node?.path ? [...node.path] : [];
  if (node?.children?.length && !expandedCategoryKeys.value.has(node.key)) {
    const next = new Set(expandedCategoryKeys.value);
    next.add(node.key);
    expandedCategoryKeys.value = next;
  }
}

function categoryIsSelected(node) {
  return node.path.length === selectedCategoryPath.value.length
    && node.path.every((value, index) => selectedCategoryPath.value[index] === value);
}

function toggleCategoryExpanded(node, event) {
  event.stopPropagation();
  const next = new Set(expandedCategoryKeys.value);
  if (next.has(node.key)) next.delete(node.key);
  else next.add(node.key);
  expandedCategoryKeys.value = next;
}

async function loadData(options = {}) {
  if (loading.value) return;
  loading.value = true;
  error.value = '';
  try {
    const data = await loadSolutionProductStats({}, { force: options?.force === true });
    rows.value = Array.isArray(data.items) ? data.items : [];
    const validRoots = new Set(categoryTree.value.map(item => item.name));
    if (selectedCategoryPath.value.length && !validRoots.has(selectedCategoryPath.value[0])) {
      selectedCategoryPath.value = [];
    }
  } catch (err) {
    error.value = err?.message || '商品统计加载失败';
  } finally {
    loading.value = false;
  }
}

async function openProductDetail(row) {
  if (!row?.productKey) return;
  activeProduct.value = row;
  detailOpen.value = true;
  detailLoading.value = true;
  detailError.value = '';
  detailRows.value = [];
  try {
    const data = await loadSolutionProductStats({ productKey: row.productKey });
    detailRows.value = Array.isArray(data.items) ? data.items : [];
  } catch (err) {
    detailError.value = err?.message || '方案明细加载失败';
  } finally {
    detailLoading.value = false;
  }
}

function closeProductDetail() {
  if (detailLoading.value) return;
  detailOpen.value = false;
  activeProduct.value = null;
  detailRows.value = [];
  detailError.value = '';
}

function openOpportunityDetail(row) {
  const opportunityId = String(row?.opportunityId || '').trim();
  if (opportunityId) emit('open-opportunity-detail', { opportunityId });
}

function openOpportunitySolutionProducts(row) {
  const opportunityId = String(row?.opportunityId || '').trim();
  if (opportunityId) emit('open-opportunity-solution-products', { opportunityId });
}

function startTableDrag(event) {
  if (event.button !== 0 || event.target?.closest?.('button,input,a')) return;
  const element = event.currentTarget;
  element.dataset.dragging = 'true';
  element.dataset.dragged = 'false';
  element.dataset.startX = String(event.pageX);
  element.dataset.startScrollLeft = String(element.scrollLeft);
}

function moveTableDrag(event) {
  const element = event.currentTarget;
  if (element.dataset.dragging !== 'true') return;
  const distance = event.pageX - numeric(element.dataset.startX);
  if (Math.abs(distance) > 5) {
    element.dataset.dragged = 'true';
    event.preventDefault();
  }
  element.scrollLeft = numeric(element.dataset.startScrollLeft) - distance;
}

function endTableDrag(event) {
  event.currentTarget.dataset.dragging = 'false';
}

function handleProductRowClick(row, event) {
  const scroller = event.currentTarget.closest('[data-product-statistics-table]');
  if (scroller?.dataset.dragged === 'true') {
    scroller.dataset.dragged = 'false';
    return;
  }
  openProductDetail(row);
}

onMounted(loadData);
</script>

<template>
  <div class="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white text-slate-900 shadow-sm">
    <div class="shrink-0 border-b border-slate-200 px-4 py-3">
      <div class="flex min-w-0 flex-wrap items-center gap-1.5">
        <span class="mr-1 text-xs font-semibold text-slate-500">商机阶段</span>
        <button
          type="button"
          class="inline-flex h-7 items-center rounded-md border px-2.5 text-xs font-semibold transition-colors"
          :class="allStagesSelected ? 'border-blue-300 bg-blue-100 text-slate-950' : 'border-slate-200 bg-slate-100 text-slate-700 hover:bg-slate-200'"
          @click="toggleStage('__all__')"
        >
          全部
        </button>
        <button
          v-for="stage in stageOrder"
          :key="stage"
          type="button"
          class="inline-flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-xs font-semibold transition-colors"
          :class="stageIsSelected(stage) ? 'border-blue-300 bg-blue-100 text-slate-950' : 'border-slate-200 bg-slate-100 text-slate-700 hover:bg-slate-200'"
          @click="toggleStage(stage)"
        >
          <span
            class="flex h-3.5 w-3.5 items-center justify-center rounded-[3px] border"
            :class="stageIsSelected(stage) ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-400 bg-white text-transparent'"
          >
            <Check class="h-3 w-3" />
          </span>
          {{ stage }}
        </button>
      </div>
    </div>

    <div class="grid shrink-0 grid-cols-4 divide-x divide-slate-200 border-b border-slate-200 bg-slate-50/70">
      <div class="min-w-0 px-4 py-3">
        <div class="text-xs font-medium text-slate-500">方案商品总额</div>
        <div class="mt-1 truncate font-mono text-lg font-bold text-slate-950" :title="`￥${formatAmount(stageSummary.amount)}`">￥{{ formatAmount(stageSummary.amount) }}</div>
      </div>
      <div class="min-w-0 px-4 py-3">
        <div class="text-xs font-medium text-slate-500">自制设备</div>
        <div class="mt-1 truncate font-mono text-lg font-bold text-blue-700" :title="`￥${formatAmount(stageSummary.ownEquipmentAmount)}`">￥{{ formatAmount(stageSummary.ownEquipmentAmount) }}</div>
      </div>
      <div class="min-w-0 px-4 py-3">
        <div class="text-xs font-medium text-slate-500">合作设备</div>
        <div class="mt-1 truncate font-mono text-lg font-bold text-emerald-700" :title="`￥${formatAmount(stageSummary.cooperativeEquipmentAmount)}`">￥{{ formatAmount(stageSummary.cooperativeEquipmentAmount) }}</div>
      </div>
      <div class="min-w-0 px-4 py-3">
        <div class="text-xs font-medium text-slate-500">商品种类</div>
        <div class="mt-1 font-mono text-lg font-bold text-slate-950">{{ stageSummary.productCount.toLocaleString('zh-CN') }}</div>
      </div>
    </div>

    <div v-if="loading" class="flex min-h-0 flex-1 items-center justify-center text-sm text-slate-400">
      <Loader2 class="mr-2 h-4 w-4 animate-spin" />
      正在汇总商城方案商品...
    </div>
    <div v-else-if="error" class="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 text-sm text-rose-600">
      <span>{{ error }}</span>
      <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-700 hover:bg-slate-50" @click="loadData">
        <RefreshCw class="h-3.5 w-3.5" />重新加载
      </button>
    </div>
    <div v-else class="flex min-h-0 flex-1 overflow-hidden">
      <aside class="flex w-[320px] shrink-0 flex-col border-r border-slate-200 bg-slate-50/40">
        <div class="shrink-0 border-b border-slate-200 p-3">
          <div class="mb-2 flex items-center gap-2 text-sm font-bold text-slate-900">
            <Layers3 class="h-4 w-4 text-blue-600" />
            商品分类
          </div>
          <div class="grid grid-cols-3 gap-1 rounded-md bg-slate-200/70 p-1">
            <button
              v-for="option in ownershipOptions"
              :key="option.value || 'all'"
              type="button"
              class="h-7 rounded text-xs font-semibold transition-colors"
              :class="ownership === option.value ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:bg-white/60'"
              @click="selectOwnership(option.value)"
            >
              {{ option.label }}
            </button>
          </div>
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto p-2">
          <button
            type="button"
            class="mb-1 flex h-9 w-full items-center justify-between rounded-md px-2.5 text-left text-xs font-semibold"
            :class="!selectedCategoryPath.length ? 'bg-blue-100 text-blue-800' : 'text-slate-700 hover:bg-slate-100'"
            @click="selectCategory()"
          >
            <span>全部商品</span>
            <span class="font-mono text-[11px]">￥{{ formatAmount(ownershipRows.reduce((total, row) => total + selectedAmount(row), 0)) }}</span>
          </button>
          <button
            v-for="node in flattenedCategoryNodes"
            :key="node.key"
            type="button"
            class="group relative mb-1 flex min-h-10 w-full items-center overflow-hidden rounded-md pr-2 text-left text-xs transition-colors"
            :class="categoryIsSelected(node) ? 'bg-blue-100 text-blue-900' : 'text-slate-700 hover:bg-slate-100'"
            :style="{ paddingLeft: `${8 + node.depth * 18}px` }"
            @click="selectCategory(node)"
          >
            <span
              v-if="node.depth === 0"
              class="absolute inset-y-0 left-0 bg-blue-100/60"
              :style="{ width: `${Math.max(3, node.amount / maxRootAmount * 100)}%` }"
            />
            <span class="relative mr-1 flex h-5 w-5 shrink-0 items-center justify-center">
              <ChevronRight
                v-if="node.children.length"
                class="h-3.5 w-3.5 transition-transform"
                :class="expandedCategoryKeys.has(node.key) ? 'rotate-90' : ''"
                @click="toggleCategoryExpanded(node, $event)"
              />
            </span>
            <span class="relative min-w-0 flex-1 truncate font-medium" :title="node.path.join(' / ')">{{ node.name }}</span>
            <span class="relative ml-2 shrink-0 text-right font-mono text-[11px] text-slate-500">￥{{ formatAmount(node.amount) }}</span>
          </button>
          <div v-if="!flattenedCategoryNodes.length" class="py-12 text-center text-xs text-slate-400">当前阶段暂无商品分类</div>
        </div>
      </aside>

      <section class="flex min-w-0 flex-1 flex-col overflow-hidden">
        <div class="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-3">
          <div class="min-w-0">
            <div class="truncate text-sm font-bold text-slate-900">{{ selectedCategoryLabel }}</div>
            <div class="mt-0.5 text-[11px] text-slate-500">
              {{ visibleSummary.productCount }} 种商品 · {{ visibleSummary.lineCount }} 条方案明细 · 数量 {{ formatQuantity(visibleSummary.quantity) }} · ￥{{ formatAmount(visibleSummary.amount) }}
            </div>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <label class="relative block w-[220px]">
              <Search class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                v-model="keyword"
                type="search"
                class="h-8 w-full rounded-md border border-slate-200 bg-white pl-8 pr-3 text-xs text-slate-800 outline-none placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                placeholder="搜索商品、型号、品牌或分类"
                aria-label="搜索商品"
              />
            </label>
            <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-600 hover:bg-slate-50" title="刷新商品统计" @click="loadData({ force: true })">
              <RefreshCw class="h-4 w-4" />
            </button>
          </div>
        </div>

        <div
          data-product-statistics-table
          class="min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing"
          @mousedown="startTableDrag"
          @mousemove="moveTableDrag"
          @mouseup="endTableDrag"
          @mouseleave="endTableDrag"
        >
          <table class="w-full min-w-[1480px] table-fixed border-collapse text-xs">
            <colgroup>
              <col style="width:240px" />
              <col style="width:86px" />
              <col style="width:150px" />
              <col style="width:180px" />
              <col style="width:190px" />
              <col style="width:120px" />
              <col style="width:180px" />
              <col style="width:120px" />
              <col style="width:95px" />
              <col style="width:95px" />
              <col style="width:150px" />
              <col style="width:90px" />
            </colgroup>
            <thead class="sticky top-0 z-20 bg-slate-50 text-center font-semibold text-slate-700">
              <tr>
                <th class="product-table-left sticky left-0 z-30 border border-slate-200 px-3 py-2.5">商品名称</th>
                <th class="border border-slate-200 px-2 py-2.5">归属</th>
                <th class="border border-slate-200 px-2 py-2.5">一级分类</th>
                <th class="border border-slate-200 px-2 py-2.5">二级分类</th>
                <th class="border border-slate-200 px-2 py-2.5">三级分类</th>
                <th class="border border-slate-200 px-2 py-2.5">品牌</th>
                <th class="border border-slate-200 px-2 py-2.5">规格型号</th>
                <th class="border border-slate-200 px-2 py-2.5">金蝶代码</th>
                <th class="border border-slate-200 px-2 py-2.5">方案明细</th>
                <th class="border border-slate-200 px-2 py-2.5">数量</th>
                <th class="product-table-right product-table-right-edge sticky right-[90px] z-30 border border-slate-200 px-2 py-2.5">商品金额（元）</th>
                <th class="product-table-right sticky right-0 z-30 border border-slate-200 px-2 py-2.5">金额占比</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="row in visibleRows"
                :key="row.productKey"
                class="group cursor-pointer bg-white hover:bg-blue-50/50"
                @click="handleProductRowClick(row, $event)"
              >
                <td class="product-table-left sticky left-0 z-10 border border-slate-200 px-3 py-2.5 font-semibold text-blue-700">
                  <span class="line-clamp-2 whitespace-normal break-words">{{ productName(row) }}</span>
                  <span v-if="row.productAbbr && row.productAbbr !== row.productName" class="mt-0.5 block truncate text-[11px] font-normal text-slate-400">{{ row.productAbbr }}</span>
                </td>
                <td class="border border-slate-200 px-2 py-2.5 text-center">
                  <span class="inline-flex h-6 items-center rounded-full border px-2 text-[11px] font-semibold" :class="productOwnership(row) === '自有' ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-emerald-200 bg-emerald-50 text-emerald-700'">{{ productOwnership(row) }}</span>
                </td>
                <td class="border border-slate-200 px-2 py-2.5 text-center text-slate-700">{{ categoryLevel(row, 0) }}</td>
                <td class="border border-slate-200 px-2 py-2.5 text-center text-slate-700">{{ categoryLevel(row, 1) }}</td>
                <td class="border border-slate-200 px-2 py-2.5 text-center text-slate-700"><span class="line-clamp-2">{{ categoryLevel(row, 2) }}</span></td>
                <td class="border border-slate-200 px-2 py-2.5 text-center text-slate-700">{{ row.brand || '-' }}</td>
                <td class="border border-slate-200 px-2 py-2.5 text-center text-slate-700"><span class="line-clamp-2">{{ productModel(row) }}</span></td>
                <td class="border border-slate-200 px-2 py-2.5 text-center font-mono text-[11px] text-slate-600">{{ row.kingdeeCode || '-' }}</td>
                <td class="border border-slate-200 px-2 py-2.5 text-center font-mono text-slate-700">{{ selectedLineCount(row) }}</td>
                <td class="border border-slate-200 px-2 py-2.5 text-right font-mono text-slate-800">{{ formatQuantity(selectedQuantity(row)) }}</td>
                <td class="product-table-right product-table-right-edge sticky right-[90px] z-10 border border-slate-200 px-3 py-2.5 text-right font-mono font-semibold text-slate-950">{{ formatAmount(selectedAmount(row)) }}</td>
                <td class="product-table-right sticky right-0 z-10 border border-slate-200 px-2 py-2.5 text-right font-mono text-slate-700">{{ productShare(row).toFixed(1) }}%</td>
              </tr>
              <tr v-if="!visibleRows.length">
                <td colspan="12" class="border border-slate-200 px-4 py-16 text-center text-sm text-slate-400">
                  <PackageOpen class="mx-auto mb-2 h-6 w-6" />
                  当前筛选下暂无方案商品
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>

    <Teleport to="body">
      <div v-if="detailOpen" class="fixed inset-0 z-[130] flex justify-end bg-slate-950/25" v-backdrop-dismiss="closeProductDetail">
        <aside class="flex h-full w-[1120px] max-w-[94vw] flex-col border-l border-slate-200 bg-white shadow-2xl" @click.stop>
          <div class="flex shrink-0 items-start justify-between border-b border-slate-200 px-5 py-4">
            <div class="min-w-0">
              <div class="truncate text-base font-bold text-slate-950">{{ productName(activeProduct) }}</div>
              <div class="mt-1 text-xs text-slate-500">{{ categoryPathFor(activeProduct).join(' / ') }} · {{ productModel(activeProduct) }}</div>
            </div>
            <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" title="关闭" @click="closeProductDetail">
              <X class="h-4 w-4" />
            </button>
          </div>
          <div v-if="detailLoading" class="flex min-h-0 flex-1 items-center justify-center text-sm text-slate-400">
            <Loader2 class="mr-2 h-4 w-4 animate-spin" />正在加载方案明细...
          </div>
          <div v-else-if="detailError" class="flex min-h-0 flex-1 items-center justify-center text-sm text-rose-600">{{ detailError }}</div>
          <div v-else class="min-h-0 flex-1 overflow-auto p-4">
            <table class="w-full min-w-[980px] table-fixed border-collapse text-xs">
              <colgroup>
                <col style="width:300px" />
                <col style="width:105px" />
                <col style="width:105px" />
                <col style="width:150px" />
                <col style="width:120px" />
                <col style="width:100px" />
                <col style="width:135px" />
                <col style="width:100px" />
              </colgroup>
              <thead class="sticky top-0 z-10 bg-slate-50 text-center font-semibold text-slate-700">
                <tr>
                  <th class="border border-slate-200 px-2 py-2.5">项目名称</th>
                  <th class="border border-slate-200 px-2 py-2.5">阶段</th>
                  <th class="border border-slate-200 px-2 py-2.5">业务员</th>
                  <th class="border border-slate-200 px-2 py-2.5">方案名称</th>
                  <th class="border border-slate-200 px-2 py-2.5">报价单价</th>
                  <th class="border border-slate-200 px-2 py-2.5">数量</th>
                  <th class="border border-slate-200 px-2 py-2.5">金额（元）</th>
                  <th class="border border-slate-200 px-2 py-2.5">方案</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in filteredDetailRows" :key="`${row.opportunityId}:${row.solutionItemId}`" class="cursor-pointer bg-white hover:bg-blue-50/50" @click="openOpportunityDetail(row)">
                  <td class="border border-slate-200 px-2 py-2.5 font-medium text-slate-900"><span class="line-clamp-2">{{ row.projectName || '-' }}</span></td>
                  <td class="border border-slate-200 px-2 py-2.5 text-center text-slate-700">{{ row.stage || '-' }}</td>
                  <td class="border border-slate-200 px-2 py-2.5 text-center text-slate-700">{{ row.owner || '-' }}</td>
                  <td class="border border-slate-200 px-2 py-2.5 text-center text-slate-700">{{ row.solutionName || '-' }}</td>
                  <td class="border border-slate-200 px-2 py-2.5 text-right font-mono text-slate-700">{{ formatAmount(row.salespersonPrice) }}</td>
                  <td class="border border-slate-200 px-2 py-2.5 text-right font-mono text-slate-700">{{ formatQuantity(row.quantity) }}</td>
                  <td class="border border-slate-200 px-2 py-2.5 text-right font-mono font-semibold text-slate-950">{{ formatAmount(row.lineAmount) }}</td>
                  <td class="border border-slate-200 px-2 py-2.5 text-center">
                    <button type="button" class="inline-flex h-7 items-center rounded-md border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50" @click.stop="openOpportunitySolutionProducts(row)">查看方案</button>
                  </td>
                </tr>
                <tr v-if="!filteredDetailRows.length">
                  <td colspan="8" class="border border-slate-200 px-4 py-16 text-center text-sm text-slate-400">当前阶段暂无方案明细</td>
                </tr>
              </tbody>
            </table>
          </div>
        </aside>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.product-table-left,
.product-table-right {
  background: #ffffff;
}

thead .product-table-left,
thead .product-table-right {
  background: #f8fafc;
}

tbody tr:hover .product-table-left,
tbody tr:hover .product-table-right {
  background: #eff6ff;
}

.product-table-left {
  box-shadow: inset -3px 0 0 #94a3b8, 10px 0 16px -14px rgba(15, 23, 42, 0.65);
}

.product-table-right-edge {
  box-shadow: inset 3px 0 0 #94a3b8, -10px 0 16px -14px rgba(15, 23, 42, 0.65);
}
</style>
