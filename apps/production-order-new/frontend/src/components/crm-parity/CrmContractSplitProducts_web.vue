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
  locked: { type: Boolean, default: false },
});

const emit = defineEmits(['update:modelValue', 'request-delete']);

let localSequence = 0;
let productSearchRequest = 0;
let productSearchTimer = 0;

const defaultProductDomain = '自制设备';
const nonContractProductGroupKey = 'non-contract-products';
const nonContractProductLabel = '非合同新增产品';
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

const indexedSplitRows = computed(() => props.modelValue.map((line, index) => ({ line, index })));

const inlineRows = computed(() => {
  const rows = [];
  props.contractProducts.forEach((line, index) => {
    rows.push({ line, key: `contract:${line.id || index}`, isParent: true, sequence: index + 1 });
    const children = indexedSplitRows.value.filter(entry => entry.line?.isContractFallback !== true
      && String(entry.line?.sourceContractLineId || '') === String(line.id || '') && line.id);
    children.forEach((entry, childIndex) => rows.push({
      ...entry, key: `split:${entry.line.id || entry.index}`, isParent: false,
      sequenceRowspan: childIndex === 0 ? children.length : 0,
    }));
  });
  const orphans = indexedSplitRows.value.filter(({ line }) => !contractProductIdSet.value.has(String(line?.sourceContractLineId || '')));
  if (orphans.length) rows.push({ key: nonContractProductGroupKey, isGroup: true });
  orphans.forEach((entry, index) => rows.push({
    ...entry, key: `orphan:${entry.line.id || entry.index}`, isParent: false,
    sequenceRowspan: index === 0 ? orphans.length : 0,
  }));
  return rows;
});

function splitRowsFor(line) {
  const sourceId = String(line?.id || '');
  if (!sourceId) return [];
  return props.modelValue.filter(item => (
    item?.isContractFallback !== true
    && String(item?.sourceContractLineId || '') === sourceId
  ));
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

function splitButtonText(line) {
  const count = splitProductKindCountFor(line);
  return count ? `拆单（${count}）` : '拆单';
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
  if (props.locked) return count ? `已拆出${count}种产品，完成确认后不可修改` : '拆单已完成确认，当前不可修改';
  if (!props.editing) return count ? `已拆出${count}种产品，当前不可调整` : '当前不可拆单';
  return count ? `调整${line?.productName || '当前合同产品'}的${count}种拆单产品` : `拆分${line?.productName || '当前合同产品'}`;
}

function splitButtonAriaLabel(line) {
  return `${splitButtonText(line)}：${line?.productName || '当前合同产品'}`;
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
    .filter(item => (
      item?.isContractFallback !== true
      && String(item?.sourceContractLineId || '') === sourceId
      && item?.productId !== ''
      && item?.productId != null
    ))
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
  emitRows(otherRows);
  closeProductPicker();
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
  const current = props.contractProducts.find(item => String(item?.id || '') === sourceId);
  if (current) return current;
  const snapshot = line?.sourceContractLineSnapshot;
  return number(snapshot?.quantity) > 0 ? snapshot : null;
}

function emitRows(rows) {
  emit('update:modelValue', rows);
}

function updateLine(index, key, value) {
  if (!props.editing || !Number.isInteger(index) || index < 0) return;
  const rows = clone(props.modelValue);
  if (!rows[index]) return;
  rows[index][key] = String(value ?? '');
  if (key === 'perUnitQuantity') {
    // Historical standalone products without a source use one as their base quantity.
    const source = sourceProduct(rows[index]) || { quantity: 1 };
    rows[index].quantity = value === '' ? '' : actualQuantity(value, source);
  }
  emitRows(rows);
}

function requestRemoveLine(entry) {
  if (!props.editing || entry?.isFallback || !Number.isInteger(entry?.index) || entry.index < 0) return;
  emit('request-delete', {
    index: entry.index,
    line: clone(entry.line),
  });
}
</script>

<template>
  <div>
    <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm" aria-label="合同产品及拆单" data-ai-split-workspace-panel="inline-products">
      <h3 class="mb-3 text-sm font-semibold text-gray-900">合同产品</h3>
      <div class="product-detail-scroll overflow-x-auto rounded-md border border-gray-200" tabindex="0" role="region" aria-label="合同产品及拆单表格，可横向滚动">
        <table class="contract-product-grid w-full border-separate border-spacing-0 text-left text-sm">
          <caption class="sr-only">合同产品及拆单</caption>
          <colgroup>
            <col class="split-sequence-column" /><col class="split-name-column" />
            <col class="split-spec-column" /><col class="split-unit-column" /><col class="split-quantity-column" /><col class="split-per-unit-column" />
            <col class="split-price-column" /><col class="split-tax-column" /><col class="split-amount-column" />
            <col class="split-brand-column" /><col class="split-custom-column" /><col class="split-remark-column" /><col class="split-action-column" />
          </colgroup>
          <thead class="bg-gray-50 text-center text-xs font-semibold text-gray-500">
            <tr>
              <th scope="col" class="split-sequence-cell sticky left-0 z-30 bg-gray-50">序号</th>
              <th scope="col" class="split-name-cell sticky z-20 bg-gray-50">产品名称</th>
              <th scope="col">规格型号</th><th scope="col">单位</th><th scope="col">合计数量</th><th scope="col">单件</th>
              <th scope="col">含税单价（元）</th><th scope="col">税率（%）</th><th scope="col">金额（元）</th>
              <th scope="col">品牌型号</th><th scope="col">定制</th><th scope="col">备注（定制要求等）</th>
              <th scope="col" class="split-operation-cell sticky z-30 border-l-2 border-gray-300 bg-gray-50">操作</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="entry in inlineRows" :key="entry.key">
              <tr v-if="entry.isGroup" class="bg-gray-50"><th colspan="13" scope="rowgroup" class="text-left font-semibold text-gray-600"><span class="sticky left-2">{{ nonContractProductLabel }}</span></th></tr>
              <tr v-else :data-split-row="entry.isParent ? 'contract' : 'child'" :data-split-line-id="entry.line.id" :class="entry.isParent ? 'bg-white' : 'bg-slate-50/60'">
                <td v-if="entry.isParent || entry.sequenceRowspan" :rowspan="entry.isParent ? 1 : entry.sequenceRowspan" class="split-sequence-cell sticky left-0 z-20 bg-white text-center tabular-nums text-gray-500">{{ entry.isParent ? entry.sequence : '' }}</td>
                <td class="split-name-cell sticky z-10" :class="entry.isParent ? 'bg-white' : 'bg-slate-50'">
                  <div :class="entry.isParent ? 'font-semibold text-gray-800' : 'flex items-start gap-1.5 text-gray-700'">
                    <span v-if="!entry.isParent" class="text-gray-400" aria-hidden="true">↳</span>
                    <span>{{ entry.line.productName || '-' }}</span>
                  </div>
                </td>
                <td class="text-gray-700">
                  <div>{{ entry.line.specModel || '-' }}</div>
                  <div v-if="!entry.isParent && entry.line.kingdeeCode" class="mt-1 break-all font-mono text-xs text-gray-500" :title="`金蝶代码：${entry.line.kingdeeCode}`">{{ entry.line.kingdeeCode }}</div>
                </td>
                <td class="text-center text-gray-700">{{ entry.line.unit || '-' }}</td>
                <td data-split-total-quantity class="text-right font-mono text-gray-700">
                  {{ entry.line.quantity === '' ? '-' : quantityText(entry.line.quantity) }}
                </td>
                <td data-split-per-unit class="text-right font-mono text-gray-700">
                  <input v-if="!entry.isParent && editing" :value="entry.line.perUnitQuantity ?? perUnitQuantity(entry.line)" type="number" min="0.001" step="0.001" inputmode="decimal" :aria-label="`${entry.line.productName || '拆单产品'}单件`" class="split-quantity-input h-8 w-full rounded-md border border-gray-200 bg-white px-2 text-right font-mono text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @input="updateLine(entry.index, 'perUnitQuantity', $event.target.value)" />
                  <span v-else>{{ entry.isParent ? '-' : quantityText(perUnitQuantity(entry.line)) }}</span>
                </td>
                <td class="text-right font-mono text-gray-700">{{ entry.isParent ? formatMoney(entry.line.salePrice) : '-' }}</td>
                <td class="text-right font-mono text-gray-700">{{ entry.isParent ? `${number(entry.line.taxRate)}%` : '-' }}</td>
                <td class="text-right font-mono font-semibold text-gray-800">{{ entry.isParent ? formatMoney(lineAmount(entry.line)) : '-' }}</td>
                <td class="text-gray-700">{{ entry.line.brandModel || '-' }}</td>
                <td class="text-center">
                  <span v-if="entry.isParent" role="checkbox" aria-readonly="true" :aria-checked="entry.line.customizationType === 'custom'" :aria-label="`第 ${entry.sequence} 行定制`" :title="entry.line.customizationType === 'custom' ? '定制' : '标准'" class="example-filter-checkbox" :class="{ 'is-checked': entry.line.customizationType === 'custom' }"><Check class="h-3 w-3" aria-hidden="true" /></span>
                </td>
                <td class="text-gray-700">
                  <input v-if="!entry.isParent && editing" :value="entry.line.remark" :aria-label="`${entry.line.productName || '拆单产品'}备注`" class="h-8 w-full rounded-md border border-gray-200 bg-white px-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @input="updateLine(entry.index, 'remark', $event.target.value)" />
                  <span v-else class="line-clamp-3 whitespace-pre-wrap">{{ entry.line.remark || '-' }}</span>
                </td>
                <td class="split-operation-cell sticky z-20 border-l-2 border-gray-300 bg-white text-center">
                  <button v-if="entry.isParent" type="button" class="split-source-action inline-flex h-8 items-center justify-center rounded-md border font-semibold transition-colors" :class="splitButtonClass(entry.line)" :disabled="!editing" :title="splitButtonTitle(entry.line)" :aria-label="splitButtonAriaLabel(entry.line)" @click="openProductPicker(entry.line)">{{ splitButtonText(entry.line) }}</button>
                  <button v-else-if="editing" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-gray-400 hover:bg-red-50 hover:text-red-600" :aria-label="`删除拆单产品${entry.line.productName || ''}`" title="删除拆单产品" aria-haspopup="dialog" data-ai-action="sales-order.split-product.delete.open" data-split-product-delete-trigger @click="requestRemoveLine(entry)"><Trash2 class="h-4 w-4" /></button>
                </td>
              </tr>
            </template>
            <tr v-if="!inlineRows.length"><td colspan="13" class="py-10 text-center text-gray-400"><Package class="mx-auto mb-2 h-6 w-6 text-gray-300" />暂无合同产品</td></tr>
          </tbody>
        </table>
      </div>
      <div class="mt-3 w-full overflow-hidden rounded-md border border-gray-200 bg-gray-50 text-sm font-semibold text-gray-800">
        <div class="grid w-full grid-cols-2 divide-x divide-gray-200">
          <div class="flex min-w-0 items-center gap-3 px-3 py-3"><span class="shrink-0 whitespace-nowrap text-[11px] font-semibold text-gray-500">总金额（大写）：</span><span class="min-w-0 flex-1 text-right">{{ amountUppercase || formatChineseAmount(productTotal) }}</span></div>
          <div class="flex min-w-0 items-center gap-3 px-3 py-3"><span class="shrink-0 whitespace-nowrap text-[11px] font-semibold text-gray-500">总金额（￥）：</span><span class="min-w-0 flex-1 text-right font-mono text-sm font-bold text-blue-700">{{ formatMoney(productTotal) }}</span></div>
        </div>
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
  --split-sequence-width: 3rem;
  --split-operation-width: 7rem;
  width: 1584px;
  min-width: 100%;
  table-layout: fixed;
}
.contract-product-grid th, .contract-product-grid td {
  padding: 0.625rem 0.5rem;
  border-bottom: 1px solid #e2e8f0;
}
.contract-product-grid tbody tr:last-child td { border-bottom: 0; }
.split-sequence-column { width: var(--split-sequence-width); }
.split-name-column { width: 13rem; }
.split-spec-column { width: 10rem; }
.split-unit-column { width: 4rem; }
.split-quantity-column { width: 8rem; }
.split-per-unit-column { width: 5rem; }
.split-price-column, .split-amount-column { width: 8rem; }
.split-tax-column { width: 5rem; }
.split-brand-column { width: 7rem; }
.split-custom-column { width: 4rem; }
.split-remark-column { width: 17rem; }
.split-action-column { width: var(--split-operation-width); }
.split-name-cell { left: var(--split-sequence-width); }
.contract-product-grid .split-operation-cell {
  right: 0;
  width: var(--split-operation-width);
  box-sizing: border-box;
  background-clip: padding-box;
}
.split-source-action {
  max-width: 100%;
  padding-inline: 0.375rem;
  font-size: 0.75rem;
  white-space: nowrap;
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
