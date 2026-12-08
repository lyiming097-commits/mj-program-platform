<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, onBeforeUnmount, reactive, ref } from 'vue';
import { Check, Loader2, Package, Search, Trash2, X } from '@lucide/vue';
import { loadCrmProducts } from './crm-api_web.js';

const props = defineProps({
  contractProducts: { type: Array, default: () => [] },
  amountUppercase: { type: String, default: '' },
  modelValue: { type: Array, default: () => [] },
  editing: { type: Boolean, default: false },
});

const emit = defineEmits(['update:modelValue', 'confirm-split']);

let localSequence = 0;
let productSearchRequest = 0;
let productSearchTimer = 0;

const defaultProductDomain = '自制设备';
const productCatalogPageSize = 12;
const productPickerOpen = ref(false);
const activeContractProduct = ref(null);
const productSearch = ref('');
const productResults = ref([]);
const productLoading = ref(false);
const productError = ref('');
const productCatalogTotal = ref(0);
const productCatalogPage = ref(1);
const productDomainOptions = ref([defaultProductDomain]);
const productDomain = ref(defaultProductDomain);
const productCategoryA = ref('');
const productCategoryB = ref('');
const productCategoriesA = ref([]);
const productCategoriesB = ref([]);
const productHeaderFilters = reactive({ name: '', model: '', kingdeeCode: '', lifecycle: '' });
const productSelections = reactive({});
const productLifecycleFilterOptions = ['成熟产品'];
const selectedSplitCategory = ref('');

function clone(value) {
  if (!value || typeof value !== 'object') return value;
  try {
    return structuredClone(value);
  } catch {
    return JSON.parse(JSON.stringify(value));
  }
}

function number(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function quantityText(value) {
  const parsed = number(value);
  return parsed.toLocaleString('zh-CN', { maximumFractionDigits: 3 });
}

function lineAmount(line) {
  return Math.round(number(line?.salePrice) * number(line?.quantity) * 100) / 100;
}

function formatMoney(value) {
  return `¥${number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatChineseAmount(value) {
  const digits = ['零', '壹', '贰', '叁', '肆', '伍', '陆', '柒', '捌', '玖'];
  const smallUnits = ['', '拾', '佰', '仟'];
  const bigUnits = ['', '万', '亿', '兆'];
  const cents = Math.max(0, Math.round(number(value) * 100));
  const integer = Math.floor(cents / 100);
  const decimal = cents % 100;

  const sectionToChinese = (section) => {
    let text = '';
    let position = 0;
    let pendingZero = false;
    let remaining = section;
    while (remaining > 0) {
      const digit = remaining % 10;
      if (digit === 0) {
        if (text) pendingZero = true;
      } else {
        text = `${digits[digit]}${smallUnits[position]}${pendingZero ? '零' : ''}${text}`;
        pendingZero = false;
      }
      remaining = Math.floor(remaining / 10);
      position += 1;
    }
    return text;
  };

  let integerText = '';
  if (integer === 0) {
    integerText = digits[0];
  } else {
    const sections = [];
    let remaining = integer;
    while (remaining > 0) {
      sections.unshift(remaining % 10000);
      remaining = Math.floor(remaining / 10000);
    }
    sections.forEach((section, index) => {
      if (section === 0) {
        if (integerText && !integerText.endsWith('零')) integerText += '零';
        return;
      }
      if (integerText && section < 1000 && !integerText.endsWith('零')) integerText += '零';
      integerText += `${sectionToChinese(section)}${bigUnits[sections.length - index - 1] || ''}`;
    });
    integerText = integerText.replace(/零+$/g, '');
  }

  const jiao = Math.floor(decimal / 10);
  const fen = decimal % 10;
  if (!jiao && !fen) return `${integerText}元整`;
  let decimalText = '';
  if (jiao) decimalText += `${digits[jiao]}角`;
  if (fen) decimalText += `${!jiao ? '零' : ''}${digits[fen]}分`;
  return `${integerText}元${decimalText}`;
}

const productTotal = computed(() => props.contractProducts.reduce((total, line) => total + lineAmount(line), 0));
const productCatalogPageCount = computed(() => Math.max(1, Math.ceil(productCatalogTotal.value / productCatalogPageSize)));
const productSelectionCount = computed(() => Object.keys(productSelections).length);
const contractProductIdSet = computed(() => new Set(
  props.contractProducts.map(line => String(line?.id || '')).filter(Boolean),
));

const orphanSplitRows = computed(() => props.modelValue.filter(line => (
  !contractProductIdSet.value.has(String(line?.sourceContractLineId || ''))
)));

const splitCategoryOptions = computed(() => [
  ...props.contractProducts.map((line, index) => ({
    key: `contract:${String(line?.id || '')}`,
    domKey: `contract-${index}`,
    sourceId: String(line?.id || ''),
    label: line?.productName || '未命名产品',
    count: splitRowsFor(line).length,
    kind: 'contract',
  })).filter(option => option.sourceId),
  {
    key: 'other',
    domKey: 'other',
    sourceId: '',
    label: '其他',
    count: orphanSplitRows.value.length,
    kind: 'other',
  },
]);

const activeSplitCategory = computed(() => {
  const options = splitCategoryOptions.value;
  const selected = options.find(option => option.key === selectedSplitCategory.value);
  if (selected) return selected;
  return options.find(option => option.count > 0) || options[0] || null;
});

const activeSplitRows = computed(() => props.modelValue
  .map((line, index) => ({ line, index }))
  .filter(({ line }) => {
    if (activeSplitCategory.value?.kind === 'other') {
      return !contractProductIdSet.value.has(String(line?.sourceContractLineId || ''));
    }
    return String(line?.sourceContractLineId || '') === activeSplitCategory.value?.sourceId;
  }));

const activeSplitDisplayRows = computed(() => {
  const groups = new Map();
  activeSplitRows.value.forEach((entry) => {
    const sourceId = String(entry.line?.sourceContractLineId || sourceSnapshot(entry.line)?.id || '').trim();
    const groupKey = sourceId ? `source:${sourceId}` : `legacy:${entry.index}`;
    if (!groups.has(groupKey)) groups.set(groupKey, []);
    groups.get(groupKey).push(entry);
  });
  return Array.from(groups.entries()).flatMap(([groupKey, entries]) => entries.map((entry, groupIndex) => ({
    ...entry,
    displayKey: String(entry.line?.id || `${groupKey}:${entry.index}`),
    sourceRowspan: groupIndex === 0 ? entries.length : 0,
  })));
});

function splitRowsFor(line) {
  const sourceId = String(line?.id || '');
  return props.modelValue.filter(item => String(item?.sourceContractLineId || '') === sourceId);
}

function selectSplitCategory(category) {
  selectedSplitCategory.value = category?.key || 'other';
}

function splitCategoryTabId(category) {
  return `split-category-tab-${category?.domKey || 'other'}`;
}

function splitCategoryPanelId(category) {
  return `split-category-panel-${category?.domKey || 'other'}`;
}

function sourceSnapshot(line) {
  if (line?.sourceContractLineSnapshot && typeof line.sourceContractLineSnapshot === 'object') {
    return line.sourceContractLineSnapshot;
  }
  return {
    id: line?.sourceContractLineId || '',
    productName: line?.sourceContractProductName || '',
    specModel: line?.sourceContractProductSpecModel || '',
    unit: line?.sourceContractProductUnit || '',
  };
}

function sourceSnapshotLabel(line) {
  const snapshot = sourceSnapshot(line);
  return snapshot?.productName || snapshot?.name || '原合同产品已删除';
}

function splitProductKindKey(line, index) {
  const productId = String(line?.productId ?? '').trim();
  if (productId) return `product:${productId}`;
  const details = [line?.kingdeeCode, line?.productName, line?.specModel, line?.brandModel, line?.unit]
    .map(value => String(value || '').trim().toLocaleLowerCase('zh-CN'));
  return details.some(Boolean) ? `details:${details.join('|')}` : `row:${line?.id || index}`;
}

function splitProductKindCountFor(line) {
  return new Set(splitRowsFor(line).map(splitProductKindKey)).size;
}

function splitButtonClass(line) {
  if (splitProductKindCountFor(line) > 0) {
    return props.editing
      ? 'border-amber-300 bg-amber-50 text-amber-700 hover:border-amber-400 hover:bg-amber-100'
      : 'cursor-not-allowed border-amber-200 bg-amber-50 text-amber-600 opacity-75';
  }
  return props.editing
    ? 'border-blue-200 bg-blue-50 text-blue-700 hover:border-blue-300 hover:bg-blue-100'
    : 'cursor-not-allowed border-gray-200 bg-gray-100 text-gray-400';
}

function splitButtonTitle(line) {
  const count = splitProductKindCountFor(line);
  if (!props.editing) return count ? `已拆出${count}种产品，进入编辑后可调整` : '当前不可拆单';
  return count ? `调整${line?.productName || '当前合同产品'}的${count}种拆单产品` : `拆分${line?.productName || '当前合同产品'}`;
}

function productSelectionKey(item) {
  return String(item?.productId || '').trim();
}

function perUnitQuantity(line, source = null) {
  const explicit = number(line?.perUnitQuantity);
  if (explicit > 0) return explicit;
  const actual = number(line?.quantity);
  const sourceQuantity = number(source?.quantity || sourceProduct(line)?.quantity);
  return sourceQuantity > 0 ? actual / sourceQuantity : actual;
}

function actualQuantity(perUnit, source = activeContractProduct.value) {
  return Math.round(number(source?.quantity) * number(perUnit) * 1000) / 1000;
}

function clearProductSelections() {
  Object.keys(productSelections).forEach(key => delete productSelections[key]);
}

function resetProductCatalogFilters() {
  productSearch.value = '';
  productCategoryA.value = '';
  productCategoryB.value = '';
  productHeaderFilters.name = '';
  productHeaderFilters.model = '';
  productHeaderFilters.kingdeeCode = '';
  productHeaderFilters.lifecycle = '';
}

function closeProductPicker() {
  productSearchRequest += 1;
  window.clearTimeout(productSearchTimer);
  productPickerOpen.value = false;
  activeContractProduct.value = null;
  productResults.value = [];
  productError.value = '';
  clearProductSelections();
}

function openProductPicker(line) {
  if (!props.editing) return;
  activeContractProduct.value = clone(line);
  productDomain.value = productDomainOptions.value[0] || defaultProductDomain;
  resetProductCatalogFilters();
  clearProductSelections();

  const sourceId = String(line?.id || '');
  props.modelValue
    .filter(item => String(item?.sourceContractLineId || '') === sourceId && item?.productId !== '' && item?.productId != null)
    .forEach(item => {
      const key = String(item.productId);
      productSelections[key] = {
        item: {
          productId: item.productId,
          label: item.productName,
          model: item.specModel,
          brand: item.brandModel,
          kingdeeCode: item.kingdeeCode,
          quantityUnit: item.unit,
        },
        quantity: perUnitQuantity(item, line) || 1,
      };
    });

  productPickerOpen.value = true;
  loadProductCatalog(1);
}

function selectProductDomain(domain) {
  const value = String(domain || '').trim();
  if (!value || !productDomainOptions.value.includes(value)) return;
  productDomain.value = value;
  productCategoryA.value = '';
  productCategoryB.value = '';
  loadProductCatalog(1);
}

function applyProductCatalogFilter() {
  window.clearTimeout(productSearchTimer);
  loadProductCatalog(1);
}

function scheduleProductCatalogFilter() {
  window.clearTimeout(productSearchTimer);
  productSearchTimer = window.setTimeout(() => loadProductCatalog(1), 250);
}

function isProductSelected(item) {
  const key = productSelectionKey(item);
  return Boolean(key && productSelections[key]);
}

function selectProductCatalogItem(item) {
  const key = productSelectionKey(item);
  if (!key) return;
  productError.value = '';
  if (productSelections[key]) {
    delete productSelections[key];
    return;
  }
  productSelections[key] = { item: { ...item }, quantity: 1 };
}

function updateProductDraftQuantity(item, value) {
  const key = productSelectionKey(item);
  if (!key || !productSelections[key]) return;
  const quantity = Math.max(0.001, Math.round((number(value) || 1) * 1000) / 1000);
  productSelections[key].quantity = quantity;
}

function productCatalogLifecycle(row) {
  return String(row?.lifecycle || (row?.isEliminated ? '淘汰产品' : '成熟产品')).trim() || '-';
}

function productCatalogLifecycleClass(row) {
  return row?.isEliminated
    ? 'border-red-200 bg-red-50/70 text-red-600'
    : 'border-emerald-100 bg-emerald-50 text-emerald-600';
}

async function loadProductCatalog(page = 1) {
  if (!productPickerOpen.value) return;
  const requestId = ++productSearchRequest;
  productLoading.value = true;
  productError.value = '';
  try {
    const result = await loadCrmProducts({
      q: productSearch.value.trim(),
      productDomain: productDomain.value,
      name: productHeaderFilters.name,
      model: productHeaderFilters.model,
      kingdeeCode: productHeaderFilters.kingdeeCode,
      lifecycle: productHeaderFilters.lifecycle,
      categoryA: productCategoryA.value,
      categoryB: productCategoryB.value,
      excludeEliminated: 1,
      page,
      pageSize: productCatalogPageSize,
    });
    if (requestId !== productSearchRequest || !productPickerOpen.value) return;
    productResults.value = result.items;
    productCatalogTotal.value = result.total;
    productCatalogPage.value = result.page;
    productCategoriesA.value = result.categoriesA;
    productCategoriesB.value = result.categoriesB;
    if (result.productDomains.length) productDomainOptions.value = result.productDomains;
    result.items.forEach(item => {
      const key = productSelectionKey(item);
      if (key && productSelections[key]) productSelections[key].item = { ...item };
    });
  } catch (error) {
    if (requestId !== productSearchRequest) return;
    productResults.value = [];
    productError.value = error?.message || '产品库加载失败';
  } finally {
    if (requestId === productSearchRequest) productLoading.value = false;
  }
}

function applySelectedProducts() {
  if (!props.editing || !activeContractProduct.value) return;
  const selections = Object.values(productSelections);
  if (!selections.length) {
    productError.value = '请至少选择一个产品';
    return;
  }

  const sourceId = String(activeContractProduct.value.id || '');
  const currentSourceRows = props.modelValue.filter(line => String(line?.sourceContractLineId || '') === sourceId);
  const otherRows = clone(props.modelValue).filter(line => String(line?.sourceContractLineId || '') !== sourceId);
  const sourceStartIndex = props.modelValue.findIndex(line => String(line?.sourceContractLineId || '') === sourceId);
  const insertIndex = sourceStartIndex < 0
    ? otherRows.length
    : props.modelValue.slice(0, sourceStartIndex).filter(line => String(line?.sourceContractLineId || '') !== sourceId).length;
  const selectedRows = selections.map(({ item, quantity }) => {
    const existing = currentSourceRows.find(line => String(line?.productId || '') === String(item?.productId || ''));
    const sourceSnapshot = {
      id: sourceId,
      productId: activeContractProduct.value?.productId || '',
      productName: activeContractProduct.value?.productName || '',
      specModel: activeContractProduct.value?.specModel || '',
      unit: activeContractProduct.value?.unit || '',
      quantity: number(activeContractProduct.value?.quantity),
    };
    return {
      ...clone(existing || {}),
      id: existing?.id || nextId(),
      sourceContractLineId: sourceId,
      sourceGroup: 'contract',
      sourceContractLineSnapshot: sourceSnapshot,
      productId: item?.productId || '',
      kingdeeCode: String(item?.kingdeeCode || ''),
      productName: String(item?.label || ''),
      specModel: String(item?.model || ''),
      brandModel: String(item?.brand || ''),
      unit: String(item?.quantityUnit || '套'),
      perUnitQuantity: Math.max(0.001, Math.round((number(quantity) || 1) * 1000) / 1000),
      quantity: actualQuantity(quantity, activeContractProduct.value),
      remark: String(existing?.remark || ''),
    };
  });
  otherRows.splice(insertIndex, 0, ...selectedRows);
  selectedSplitCategory.value = `contract:${sourceId}`;
  emitRows(otherRows);
  closeProductPicker();
  emit('confirm-split', clone(otherRows));
}

onBeforeUnmount(() => {
  productSearchRequest += 1;
  window.clearTimeout(productSearchTimer);
});

function nextId() {
  localSequence += 1;
  return `split-line-${Date.now()}-${localSequence}`;
}

function sourceProduct(line) {
  const sourceId = String(line?.sourceContractLineId || '');
  return props.contractProducts.find(item => String(item?.id || '') === sourceId) || null;
}

function sourceLabel(line) {
  const source = sourceProduct(line);
  return source?.productName || sourceSnapshotLabel(line);
}

function emitRows(rows) {
  emit('update:modelValue', rows);
}

function updateLine(index, key, value) {
  if (!props.editing) return;
  const rows = clone(props.modelValue);
  if (!rows[index]) return;
  rows[index][key] = key === 'quantity' ? value : String(value ?? '');
  emitRows(rows);
}

function removeLine(index) {
  if (!props.editing) return;
  const rows = clone(props.modelValue);
  rows.splice(index, 1);
  emitRows(rows);
}
</script>

<template>
  <div class="space-y-5">
    <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
      <div class="mb-4 flex items-center gap-2">
        <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
        <h3 class="text-[13px] font-semibold text-gray-900">合同产品</h3>
      </div>

      <div class="product-detail-scroll overflow-x-auto rounded-md border border-gray-200">
        <table class="contract-product-grid w-full min-w-[1300px] border-separate border-spacing-0 text-left">
          <caption class="sr-only">合同产品</caption>
          <thead class="bg-gray-50 text-center">
            <tr class="border-b border-gray-200">
              <th class="sticky left-0 z-20 w-52 bg-gray-50 px-2 py-2.5 text-xs font-semibold text-gray-500">产品名称</th>
              <th class="w-40 px-2 py-2.5 text-xs font-semibold text-gray-500">规格型号</th>
              <th class="w-20 px-2 py-2.5 text-xs font-semibold text-gray-500">单位</th>
              <th class="w-24 px-2 py-2.5 text-xs font-semibold text-gray-500">数量</th>
              <th class="w-32 px-2 py-2.5 text-xs font-semibold text-gray-500">含税单价（元）</th>
              <th class="w-24 px-2 py-2.5 text-xs font-semibold text-gray-500">税率（%）</th>
              <th class="w-32 px-2 py-2.5 text-xs font-semibold text-gray-500">金额（元）</th>
              <th class="w-36 px-2 py-2.5 text-xs font-semibold text-gray-500">品牌型号</th>
              <th class="w-56 px-2 py-2.5 text-xs font-semibold text-gray-500">备注（定制要求等）</th>
              <th class="split-operation-cell sticky z-30 border-l-2 border-gray-300 bg-gray-50 px-1 py-2.5 text-center text-xs font-semibold text-gray-500">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gray-100">
            <tr v-for="line in contractProducts" :key="line.id" class="align-middle hover:bg-blue-50/30">
              <td class="sticky left-0 z-10 bg-white px-2 py-2.5"><span class="text-sm font-semibold text-gray-800">{{ line.productName || '-' }}</span></td>
              <td class="px-2 py-2.5"><span class="text-sm text-gray-700">{{ line.specModel || '-' }}</span></td>
              <td class="px-2 py-2.5"><span class="block text-center text-sm text-gray-700">{{ line.unit || '-' }}</span></td>
              <td class="px-2 py-2.5"><span class="block text-right font-mono text-sm text-gray-700">{{ quantityText(line.quantity) }}</span></td>
              <td class="px-2 py-2.5"><span class="block text-right font-mono text-sm text-gray-700">{{ formatMoney(line.salePrice) }}</span></td>
              <td class="px-2 py-2.5"><span class="block text-right font-mono text-sm text-gray-700">{{ number(line.taxRate) }}%</span></td>
              <td class="px-2 py-2.5 text-right font-mono text-sm font-semibold text-gray-800">{{ formatMoney(lineAmount(line)) }}</td>
              <td class="px-2 py-2.5"><span class="text-sm text-gray-700">{{ line.brandModel || '-' }}</span></td>
              <td class="px-2 py-2.5"><span class="line-clamp-3 whitespace-pre-wrap text-sm text-gray-700">{{ line.remark || '-' }}</span></td>
              <td class="split-operation-cell sticky z-20 border-l-2 border-gray-300 bg-white px-1 py-2.5 text-center">
                <div class="flex items-center justify-center whitespace-nowrap">
                  <button
                    type="button"
                    class="inline-flex h-8 items-center justify-center rounded-md border px-2 text-xs font-semibold transition-colors"
                    :class="splitButtonClass(line)"
                    :disabled="!editing"
                    :title="splitButtonTitle(line)"
                    :aria-label="splitButtonTitle(line)"
                    @click="openProductPicker(line)"
                  >拆单<span v-if="splitProductKindCountFor(line) > 0">（{{ splitProductKindCountFor(line) }}）</span></button>
                </div>
              </td>
            </tr>
            <tr v-if="!contractProducts.length">
              <td colspan="10" class="px-3 py-10 text-center text-sm text-gray-400"><Package class="mx-auto mb-2 h-6 w-6 text-gray-300" />暂无合同产品</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="mt-3 w-full overflow-hidden rounded-md border border-gray-200 bg-gray-50 text-sm font-semibold text-gray-800">
        <div class="grid w-full grid-cols-2 divide-x divide-gray-200">
          <div class="flex min-w-0 items-center gap-3 px-3 py-3">
            <span class="shrink-0 whitespace-nowrap text-[11px] font-semibold text-gray-500">总金额（大写）：</span>
            <span class="min-w-0 flex-1 text-right">{{ amountUppercase || formatChineseAmount(productTotal) }}</span>
          </div>
          <div class="flex min-w-0 items-center gap-3 px-3 py-3">
            <span class="shrink-0 whitespace-nowrap text-[11px] font-semibold text-gray-500">总金额（￥）：</span>
            <span class="min-w-0 flex-1 text-right font-mono text-sm font-bold text-blue-700">{{ formatMoney(productTotal) }}</span>
          </div>
        </div>
      </div>
    </section>

    <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2">
          <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
          <h3 class="text-[13px] font-semibold text-gray-900">拆单结果</h3>
        </div>
        <span class="text-xs font-semibold text-gray-500">共 {{ modelValue.length }} 项</span>
      </div>

      <div class="mb-3 flex max-w-full gap-1 overflow-x-auto border-b border-gray-200" role="tablist" aria-label="拆单产品分类">
        <button
          v-for="category in splitCategoryOptions"
          :id="splitCategoryTabId(category)"
          :key="category.key"
          type="button"
          role="tab"
          class="inline-flex h-9 shrink-0 items-center gap-2 border-b-2 px-3 text-xs font-semibold transition-colors"
          :class="activeSplitCategory?.key === category.key ? 'border-blue-600 text-blue-700' : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-800'"
          :aria-controls="splitCategoryPanelId(category)"
          :aria-selected="activeSplitCategory?.key === category.key"
          :tabindex="activeSplitCategory?.key === category.key ? 0 : -1"
          @click="selectSplitCategory(category)"
        >
          <span class="max-w-52 truncate" :title="category.label">{{ category.label }}</span>
          <span class="inline-flex min-w-5 justify-center rounded bg-gray-100 px-1.5 py-0.5 font-mono text-[11px] text-gray-500">{{ category.count }}</span>
        </button>
      </div>

      <div
        v-if="activeSplitCategory"
        :id="splitCategoryPanelId(activeSplitCategory)"
        role="tabpanel"
        :aria-labelledby="splitCategoryTabId(activeSplitCategory)"
        class="product-detail-scroll split-result-scroll overflow-x-scroll rounded-md border border-gray-200"
      >
        <table class="split-result-grid border-separate border-spacing-0 text-sm" :class="{ 'split-result-grid--editable': editing }">
          <caption class="sr-only">{{ activeSplitCategory.label }}的拆单结果</caption>
          <colgroup>
            <col class="split-result-contract-column" />
            <col class="split-result-product-column" />
            <col class="split-result-spec-column" />
            <col class="split-result-kingdee-column" />
            <col class="split-result-brand-column" />
            <col class="split-result-unit-column" />
            <col class="split-result-per-unit-column" />
            <col class="split-result-actual-column" />
            <col class="split-result-remark-column" />
            <col v-if="editing" class="split-result-operation-column" />
          </colgroup>
          <thead class="bg-gray-50 text-center text-xs font-semibold text-gray-500">
            <tr>
              <th scope="col" class="border-b border-gray-200 px-3 py-2.5 text-left">合同产品</th>
              <th scope="col" class="border-b border-gray-200 px-3 py-2.5 text-left">拆单产品</th>
              <th scope="col" class="border-b border-gray-200 px-3 py-2.5">规格型号</th>
              <th scope="col" class="split-result-kingdee-header border-b border-gray-200 px-2 py-2.5">金蝶代码</th>
              <th scope="col" class="border-b border-gray-200 px-3 py-2.5">品牌型号</th>
              <th scope="col" class="border-b border-gray-200 px-3 py-2.5">单位</th>
              <th scope="col" class="border-b border-gray-200 px-3 py-2.5 text-right">单件用量</th>
              <th scope="col" class="split-result-actual-header border-b border-gray-200 px-3 py-2.5 text-right">实际数量</th>
              <th scope="col" class="split-result-remark-header border-b border-gray-200 px-3 py-2.5 text-left">备注</th>
              <th v-if="editing" scope="col" class="split-result-operation-cell sticky right-0 z-20 border-b border-l-2 border-gray-300 bg-gray-50 px-2 py-2.5">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="entry in activeSplitDisplayRows" :key="entry.displayKey" class="hover:bg-blue-50/30">
              <th v-if="entry.sourceRowspan" :rowspan="entry.sourceRowspan" scope="rowgroup" class="border-b border-gray-100 bg-white px-3 py-2.5 text-left align-middle font-normal">
                <div class="line-clamp-2 text-xs font-semibold text-gray-700">{{ sourceLabel(entry.line) }}</div>
                <div v-if="activeSplitCategory.kind === 'other'" class="mt-0.5 text-[11px] text-gray-400">原归属已移至其他</div>
              </th>
              <td class="border-b border-gray-100 px-3 py-2.5 font-semibold text-gray-800">{{ entry.line.productName || '-' }}</td>
              <td class="border-b border-gray-100 px-3 py-2.5 text-center text-gray-700">{{ entry.line.specModel || '-' }}</td>
              <td class="split-result-kingdee-cell border-b border-gray-100 px-2 py-2.5 text-center font-mono text-xs text-gray-700"><div class="line-clamp-3 whitespace-normal break-all leading-4" :title="entry.line.kingdeeCode || '-'">{{ entry.line.kingdeeCode || '-' }}</div></td>
              <td class="border-b border-gray-100 px-3 py-2.5 text-center text-gray-700">{{ entry.line.brandModel || '-' }}</td>
              <td class="border-b border-gray-100 px-3 py-2.5 text-center text-gray-700">{{ entry.line.unit || '-' }}</td>
              <td class="border-b border-gray-100 px-3 py-2.5 text-right font-mono text-gray-700">{{ quantityText(perUnitQuantity(entry.line)) }}</td>
              <td class="split-result-actual-cell border-b border-gray-100 px-3 py-2.5">
                <input v-if="editing" :value="entry.line.quantity" type="number" min="0.001" step="0.001" inputmode="decimal" :aria-label="`${entry.line.productName || '拆单产品'}实际数量`" class="split-quantity-input h-8 w-full rounded-md border border-gray-200 bg-white px-3 text-right font-mono text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @input="updateLine(entry.index, 'quantity', $event.target.value)" />
                <span v-else class="block text-right font-mono font-semibold text-gray-800">{{ quantityText(entry.line.quantity) }}</span>
              </td>
              <td class="split-result-remark-cell border-b border-gray-100 px-3 py-2.5">
                <input v-if="editing" :value="entry.line.remark" :aria-label="`${entry.line.productName || '拆单产品'}备注`" class="h-8 w-full rounded-md border border-gray-200 bg-white px-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @input="updateLine(entry.index, 'remark', $event.target.value)" />
                <span v-else class="line-clamp-2 text-gray-700">{{ entry.line.remark || '-' }}</span>
              </td>
              <td v-if="editing" class="split-result-operation-cell sticky right-0 z-10 border-b border-l-2 border-gray-300 bg-white px-2 py-2 text-center">
                <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-gray-400 hover:bg-red-50 hover:text-red-600" :aria-label="`删除拆单产品${entry.line.productName || ''}`" title="删除拆单产品" @click="removeLine(entry.index)"><Trash2 class="h-4 w-4" /></button>
              </td>
            </tr>
            <tr v-if="!activeSplitRows.length">
              <td :colspan="editing ? 10 : 9" class="px-4 py-12 text-center text-sm text-gray-400">
                <Package class="mx-auto mb-2 h-6 w-6 text-gray-300" />
                {{ activeSplitCategory.kind === 'other' ? '暂无失去合同产品归属的拆单结果' : '当前合同产品暂无拆单结果' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <Teleport to="body">
      <div
        v-if="productPickerOpen"
        data-crm-overlay-root
        class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/45 p-4"
        role="dialog"
        aria-modal="true"
        aria-labelledby="split-product-picker-title"
        v-backdrop-dismiss="closeProductPicker"
      >
        <section data-crm-overlay-content class="flex max-h-[82vh] w-full max-w-[1240px] flex-col overflow-hidden rounded-lg border border-gray-200 bg-white shadow-2xl" @click.stop>
          <header class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
            <div class="min-w-0">
              <h3 id="split-product-picker-title" class="truncate text-base font-semibold text-gray-900">选择拆单产品</h3>
              <p class="mt-0.5 truncate text-xs font-medium text-gray-400">对应合同产品：{{ activeContractProduct?.productName || '-' }}，合同数量：{{ quantityText(activeContractProduct?.quantity) }}</p>
            </div>
            <button type="button" class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-gray-400 hover:bg-gray-100 hover:text-gray-700" aria-label="关闭产品选择" title="关闭" @click="closeProductPicker"><X class="h-5 w-5" /></button>
          </header>

          <div class="flex shrink-0 gap-2 overflow-x-auto border-b border-gray-100 bg-white px-5 py-2.5">
            <button
              v-for="domain in productDomainOptions"
              :key="domain"
              type="button"
              class="h-8 shrink-0 rounded-md border px-3 text-sm font-medium transition-colors"
              :class="productDomain === domain ? 'border-blue-500 bg-blue-600 text-white shadow-sm' : 'border-gray-200 bg-white text-gray-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700'"
              @click="selectProductDomain(domain)"
            >{{ domain }}</button>
          </div>

          <div class="flex shrink-0 flex-wrap items-center gap-2 border-b border-gray-100 px-5 py-3">
            <div class="relative w-72">
              <Search class="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-300" />
              <input v-model.trim="productSearch" class="h-8 w-full rounded-md border border-gray-200 bg-white pl-8 pr-3 text-sm outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder="搜索产品名称/简称/型号/金蝶代码" @keydown.enter="applyProductCatalogFilter" />
            </div>
            <button type="button" class="h-8 rounded-md border border-gray-200 bg-white px-3 text-sm font-semibold text-gray-600 hover:bg-gray-50" @click="applyProductCatalogFilter">查询</button>
            <div class="ml-auto text-xs font-medium text-gray-400">共 {{ productCatalogTotal }} 条</div>
          </div>

          <div class="min-h-0 flex-1 overflow-auto">
            <table class="w-full min-w-[1240px] border-separate border-spacing-0 text-sm">
              <thead class="sticky top-0 z-10 bg-gray-50 text-xs font-semibold text-gray-500">
                <tr>
                  <th class="w-12 border-b border-gray-200 px-3 py-2 text-center">选择</th>
                  <th class="w-20 border-b border-gray-200 px-3 py-2 text-center">图片</th>
                  <th class="w-[250px] border-b border-gray-200 px-3 py-2 text-left">产品名称</th>
                  <th class="w-[160px] border-b border-gray-200 px-3 py-2 text-center">产品型号</th>
                  <th class="w-[150px] border-b border-gray-200 px-3 py-2 text-center">二级分类</th>
                  <th class="w-[150px] border-b border-gray-200 px-3 py-2 text-center">三级分类</th>
                  <th class="w-[130px] border-b border-gray-200 px-3 py-2 text-center">金蝶代码</th>
                  <th class="w-[116px] border-b border-gray-200 px-3 py-2 text-center">生命周期</th>
                  <th class="w-24 border-b border-gray-200 px-3 py-2 text-center">单件用量</th>
                  <th class="w-24 border-b border-gray-200 px-3 py-2 text-center">实际数量</th>
                </tr>
                <tr class="bg-white">
                  <th class="border-b border-gray-200 px-2 py-1"></th>
                  <th class="border-b border-gray-200 px-2 py-1"></th>
                  <th class="border-b border-gray-200 px-2 py-1"><input v-model.trim="productHeaderFilters.name" class="h-7 w-full rounded border border-gray-200 bg-white px-2 text-xs font-normal outline-none placeholder:text-gray-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder="搜索产品名称" @input="scheduleProductCatalogFilter" @keydown.enter="applyProductCatalogFilter" /></th>
                  <th class="border-b border-gray-200 px-2 py-1"><input v-model.trim="productHeaderFilters.model" class="h-7 w-full rounded border border-gray-200 bg-white px-2 text-xs font-normal outline-none placeholder:text-gray-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder="搜索型号" @input="scheduleProductCatalogFilter" @keydown.enter="applyProductCatalogFilter" /></th>
                  <th class="border-b border-gray-200 px-2 py-1"><select v-model="productCategoryA" class="h-7 w-full rounded border border-gray-200 bg-white px-1.5 text-xs font-normal text-gray-600 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" @change="productCategoryB = ''; applyProductCatalogFilter()"><option value="">二级</option><option v-for="option in productCategoriesA" :key="option" :value="option">{{ option }}</option></select></th>
                  <th class="border-b border-gray-200 px-2 py-1"><select v-model="productCategoryB" class="h-7 w-full rounded border border-gray-200 bg-white px-1.5 text-xs font-normal text-gray-600 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" @change="applyProductCatalogFilter"><option value="">三级</option><option v-for="option in productCategoriesB" :key="option" :value="option">{{ option }}</option></select></th>
                  <th class="border-b border-gray-200 px-2 py-1"><input v-model.trim="productHeaderFilters.kingdeeCode" class="h-7 w-full rounded border border-gray-200 bg-white px-2 text-xs font-normal outline-none placeholder:text-gray-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder="搜索代码" @input="scheduleProductCatalogFilter" @keydown.enter="applyProductCatalogFilter" /></th>
                  <th class="border-b border-gray-200 px-2 py-1"><select v-model="productHeaderFilters.lifecycle" class="h-7 w-full rounded border border-gray-200 bg-white px-1.5 text-xs font-normal text-gray-600 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" @change="applyProductCatalogFilter"><option value="">生命周期</option><option v-for="option in productLifecycleFilterOptions" :key="option" :value="option">{{ option }}</option></select></th>
                  <th class="border-b border-gray-200 px-2 py-1"></th>
                  <th class="border-b border-gray-200 px-2 py-1"></th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="productLoading"><td colspan="10" class="px-3 py-10 text-center text-sm text-gray-400"><Loader2 class="mx-auto mb-2 h-5 w-5 animate-spin" />加载中...</td></tr>
                <tr v-for="item in productResults" v-else :key="item.productId" class="cursor-pointer" :class="isProductSelected(item) ? 'bg-blue-50' : 'hover:bg-blue-50/60'" @click="selectProductCatalogItem(item)">
                  <td class="border-b border-gray-100 px-3 py-2 text-center"><span class="inline-flex h-4 w-4 items-center justify-center rounded border" :class="isProductSelected(item) ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white text-transparent'"><Check class="h-3 w-3" /></span></td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center"><img v-if="item.productThumb" :src="item.productThumb" alt="" class="mx-auto h-10 w-10 rounded border border-gray-100 object-cover" /><div v-else class="mx-auto flex h-10 w-10 items-center justify-center rounded border border-gray-100 bg-gray-50 text-[10px] font-semibold text-gray-300">无图</div></td>
                  <td class="border-b border-gray-100 px-3 py-2"><div class="line-clamp-2 font-semibold leading-5 text-blue-700">{{ item.label || '-' }}</div><div class="mt-0.5 truncate text-[11px] font-medium text-gray-400">{{ item.abbr || '-' }}</div></td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center text-gray-600">{{ item.model || '-' }}</td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center text-gray-600">{{ item.categoryA || '-' }}</td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center text-gray-600">{{ item.categoryB || '-' }}</td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center font-mono text-xs text-gray-700">{{ item.kingdeeCode || '-' }}</td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center"><span class="inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-semibold" :class="productCatalogLifecycleClass(item)">{{ productCatalogLifecycle(item) }}</span></td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center"><input v-if="isProductSelected(item)" :value="productSelections[productSelectionKey(item)].quantity" type="number" min="0.001" step="0.001" inputmode="decimal" class="h-8 w-20 rounded-md border border-blue-200 bg-white px-2 text-center font-mono text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @click.stop @input="updateProductDraftQuantity(item, $event.target.value)" /><span v-else class="font-mono text-sm text-gray-300">-</span></td>
                  <td class="border-b border-gray-100 px-3 py-2 text-right font-mono text-sm font-semibold text-gray-700">{{ isProductSelected(item) ? quantityText(actualQuantity(productSelections[productSelectionKey(item)].quantity)) : '-' }}</td>
                </tr>
                <tr v-if="!productLoading && !productError && !productResults.length"><td colspan="10" class="px-3 py-10 text-center text-sm text-gray-400">暂无产品</td></tr>
              </tbody>
            </table>
          </div>

          <footer class="flex shrink-0 items-center justify-between border-t border-gray-100 px-5 py-3">
            <div class="text-xs font-medium" :class="productError ? 'text-red-500' : 'text-gray-500'">{{ productError || `已选 ${productSelectionCount} 项，可跨页继续选择` }}</div>
            <div class="flex items-center gap-2">
              <button type="button" class="h-8 rounded-md border border-gray-200 bg-white px-3 text-sm font-semibold text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50" :disabled="productCatalogPage <= 1" @click="loadProductCatalog(productCatalogPage - 1)">上一页</button>
              <span class="min-w-[4rem] text-center text-xs font-medium text-gray-400">{{ productCatalogPage }} / {{ productCatalogPageCount }}</span>
              <button type="button" class="h-8 rounded-md border border-gray-200 bg-white px-3 text-sm font-semibold text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50" :disabled="productCatalogPage >= productCatalogPageCount" @click="loadProductCatalog(productCatalogPage + 1)">下一页</button>
              <button type="button" class="h-8 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300" :disabled="!productSelectionCount" @click="applySelectedProducts">确认拆单（{{ productSelectionCount }}）</button>
            </div>
          </footer>
        </section>
      </div>
    </Teleport>

  </div>
</template>

<style scoped>
.product-detail-scroll {
  scrollbar-width: auto;
  scrollbar-color: #94a3b8 #f1f5f9;
}

.contract-product-grid th:not(:last-child) {
  border-right: 1px solid #cbd5e1;
}

.contract-product-grid td:not(:last-child) {
  border-right: 1px solid #dbe3ee;
}

.contract-product-grid {
  --split-operation-width: 5rem;
  width: max-content;
  min-width: 100%;
  table-layout: fixed;
}

.contract-product-grid .split-operation-cell {
  right: 0;
  width: var(--split-operation-width);
  min-width: var(--split-operation-width);
  max-width: var(--split-operation-width);
  box-sizing: border-box;
  background-clip: padding-box;
}

.split-result-scroll {
  scrollbar-gutter: stable;
}

.split-result-grid {
  --split-result-contract-width: 168px;
  --split-result-product-width: 184px;
  --split-result-spec-width: 160px;
  --split-result-kingdee-width: 144px;
  --split-result-brand-width: 112px;
  --split-result-unit-width: 72px;
  --split-result-per-unit-width: 104px;
  --split-result-actual-width: 136px;
  --split-result-remark-width: 256px;
  --split-result-operation-width: 64px;
  width: 1336px;
  min-width: 1336px;
  max-width: 1336px;
  table-layout: fixed;
}

.split-result-grid--editable {
  width: 1400px;
  min-width: 1400px;
  max-width: 1400px;
}

.split-result-contract-column { width: var(--split-result-contract-width); }
.split-result-product-column { width: var(--split-result-product-width); }
.split-result-spec-column { width: var(--split-result-spec-width); }
.split-result-kingdee-column { width: var(--split-result-kingdee-width); }
.split-result-brand-column { width: var(--split-result-brand-width); }
.split-result-unit-column { width: var(--split-result-unit-width); }
.split-result-per-unit-column { width: var(--split-result-per-unit-width); }
.split-result-actual-column { width: var(--split-result-actual-width); }
.split-result-remark-column { width: var(--split-result-remark-width); }
.split-result-operation-column { width: var(--split-result-operation-width); }

.split-result-operation-cell {
  width: var(--split-result-operation-width);
  min-width: var(--split-result-operation-width);
  max-width: var(--split-result-operation-width);
  box-sizing: border-box;
  background-clip: padding-box;
}

.split-quantity-input {
  appearance: textfield;
  -moz-appearance: textfield;
}

.split-quantity-input::-webkit-inner-spin-button,
.split-quantity-input::-webkit-outer-spin-button {
  margin: 0;
  -webkit-appearance: none;
}

.product-detail-scroll::-webkit-scrollbar {
  display: block;
  height: 10px;
}

.product-detail-scroll::-webkit-scrollbar-track {
  background: #f1f5f9;
  border-top: 1px solid #e2e8f0;
}

.product-detail-scroll::-webkit-scrollbar-thumb {
  background: #94a3b8;
  border-radius: 9999px;
}

.product-detail-scroll::-webkit-scrollbar-thumb:hover {
  background: #64748b;
}
</style>
