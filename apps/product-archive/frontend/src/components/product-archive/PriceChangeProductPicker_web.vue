<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { Package, PackagePlus, X, Search } from '@lucide/vue';
import { PlatformTableFilterMenu } from '@platform-ui';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import { useProductArchiveApi } from '@/api';
const { apiGet } = useProductArchiveApi();
import { useProductArchiveWorkspaceContext } from './ProductArchiveWorkspaceContext_web';
import { PRICE_CHANGE_DISPLAY_FIELDS } from './priceChangePriceFields.js';
import { formatProductGrossMarginRate } from './productPriceCalculation.js';
import { calculatePriceChangeAutoPrices } from './priceChangePriceCalculation.js';
const props = defineProps({ open: Boolean, excluded: { type: Array, default: () => [] }, suspended: Boolean });
const emit = defineEmits(['close', 'add', 'dirty', 'busy']);
const context = useProductArchiveWorkspaceContext();
const emptyFilters = productDomain => ({ productDomain, levelTwo: '', category: '', levelFour: '' });
const filters = ref(emptyFilters('')), domain = computed(() => filters.value.productDomain);
const search = ref(''), page = ref(1), totalPages = ref(1), total = ref(0), rows = ref([]), chosen = ref(new Map()), loading = ref(false), adding = ref(false), error = ref(''), errorAction = ref('load');
const panel = ref(null), searchInput = ref(null);
const selectionOpen = ref(false), selectionToggle = ref(null), selectionList = ref(null), selectionErrors = ref(new Map());
const selectedRows = computed(() => [...chosen.value.values()]);
const categoryColumns = computed(() => [
  { key: 'levelTwo', label: '一级分类', options: () => context.archiveCategoryLevelTwoOptions(filters.value), parent: 'productDomain' },
  { key: 'category', label: '二级分类', options: () => context.archiveCategoryThirdOptions(filters.value), parent: 'levelTwo' },
  { key: 'levelFour', label: '三级分类', options: () => context.archiveCategoryFourthOptions(filters.value), parent: 'category' },
].filter(field => context.productFieldVisible(field.key, domain.value)));
const hasFilters = computed(() => Boolean(search.value || filters.value.levelTwo || filters.value.category || filters.value.levelFour));
let previousFocus = null, disposed = false;
let sequence = 0, timer;
const excludedIds = computed(() => new Set(props.excluded.map(String)));
const priceFields = computed(() => PRICE_CHANGE_DISPLAY_FIELDS.filter(field => (field.permissionKeys || [field.key])
  .every(key => context.productFieldVisible(`priceInfo.${key}`, domain.value))));
const displayPrices = computed(() => new Map(rows.value.map(row => {
  const prices = row.priceInfo || {};
  const automatic = calculatePriceChangeAutoPrices(prices, key => context.productFieldVisible(`priceInfo.${key}`, row.productDomain), { productDomain: row.productDomain });
  return [row.id, { ...prices, ...automatic, grossMarginRate: formatProductGrossMarginRate(prices) }];
})));
function priceText(row, field) {
  if (!(field.permissionKeys || [field.key]).every(key => context.productFieldVisible(`priceInfo.${key}`, row.productDomain))) return '—';
  const value = displayPrices.value.get(row.id)?.[field.key];
  if (value == null || value === '') return '—';
  return field.type === 'number' && Number.isFinite(Number(value)) ? Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) : String(value);
}
function selectionName(row) {
  for (const key of ['shortName', 'name', 'model']) {
    if (row[key] && context.productFieldVisible(key, row.productDomain)) return row[key];
  }
  return `产品 #${row.id}`;
}
async function load() {
  if (!props.open || adding.value) return;
  clearTimeout(timer); const requestId = ++sequence; loading.value = true; rows.value = []; error.value = '';
  try {
    const params = { ...filters.value, q: search.value, pageSize: 20, includePriceInfo: 1 };
    let requestedPage = page.value;
    // A removed last page is reread once; repeated catalogue changes require an explicit retry.
    for (let attempt = 0; attempt < 2; attempt++) {
      const response = await apiGet(context.archiveEndpoint('/products/'), { ...params, page: requestedPage });
      if (requestId !== sequence) return;
      totalPages.value = Math.max(1, Number(response.totalPages) || 1); total.value = response.total || 0;
      if (requestedPage > totalPages.value) {
        page.value = requestedPage = totalPages.value;
        if (attempt === 0) continue;
        throw new Error('产品目录已变化，请重新加载');
      }
      page.value = Math.max(1, Math.min(totalPages.value, Number(response.page) || requestedPage));
      rows.value = response.items || [];
      break;
    }
  } catch (cause) { if (requestId === sequence) { error.value = context.formatApiError(cause); errorAction.value = 'load'; } }
  finally { if (requestId === sequence) loading.value = false; }
}
watch(() => props.open, open => {
  ++sequence; clearTimeout(timer);
  adding.value = false; loading.value = false; chosen.value = new Map(); selectionErrors.value = new Map(); selectionOpen.value = false;
  if (open) { rows.value = []; filters.value = emptyFilters(context.productDomainOptions.value[0] || ''); search.value = ''; page.value = 1; load(); }
}, { immediate: true });
watch([filters, search], () => {
  // Invalidate the previous query immediately, including during the debounce window.
  ++sequence; clearTimeout(timer); page.value = 1;
  if (props.open && !adding.value) { loading.value = true; rows.value = []; timer = setTimeout(load, 250); }
}, { flush: 'sync' });
watch([() => props.open, () => chosen.value.size], ([open, size]) => emit('dirty', open && size > 0), { immediate: true, flush: 'sync' });
watch([() => props.open, adding], ([open, value]) => emit('busy', open && value), { immediate: true, flush: 'sync' });
function canSelect(row) {
  const id = String(row.id);
  return !adding.value && !props.suspended && !excludedIds.value.has(id)
    && (chosen.value.has(id) || chosen.value.size + excludedIds.value.size < 200);
}
function toggle(row, checked = !chosen.value.has(String(row.id))) {
  if (!canSelect(row)) return;
  const id = String(row.id);
  const next = new Map(chosen.value); checked ? next.set(id, row) : next.delete(id); chosen.value = next;
  if (selectionErrors.value.has(id)) {
    const errors = new Map(selectionErrors.value); errors.delete(id); selectionErrors.value = errors;
    if (!errors.size && errorAction.value === 'add') error.value = '';
  }
}
function toggleRow(row) {
  if (window.getSelection()?.type === 'Range') return;
  toggle(row);
}
async function removeSelection(row, event) {
  if (adding.value || props.suspended) return;
  const buttons = [...(selectionList.value?.querySelectorAll('button') || [])];
  const index = buttons.indexOf(event.currentTarget);
  toggle(row, false);
  if (!chosen.value.size) selectionOpen.value = false;
  await nextTick();
  if (!props.open || props.suspended || disposed) return;
  const remaining = [...(selectionList.value?.querySelectorAll('button') || [])];
  (remaining[Math.min(index, remaining.length - 1)] || (chosen.value.size ? selectionToggle.value : searchInput.value))?.focus({ preventScroll: true });
}
function setFilter(key, value) {
  if (adding.value || props.suspended) return;
  const next = { ...filters.value, [key]: value };
  const keys = ['productDomain', 'levelTwo', 'category', 'levelFour'];
  keys.slice(keys.indexOf(key) + 1).forEach(child => { next[child] = ''; });
  filters.value = next;
}
function resetFilters() {
  if (adding.value || props.suspended) return;
  filters.value = emptyFilters(domain.value); search.value = '';
}
function close() { if (!adding.value && !props.suspended) emit('close'); }
function handleKeydown(event) {
  if (!props.open || props.suspended || !panel.value) return;
  // The shared filter owns its open menu, including the first Escape.
  const activeFilter = [...panel.value.querySelectorAll('[role="combobox"][aria-expanded="true"]')].find(control =>
    control === event.target || document.getElementById(control.getAttribute('aria-controls'))?.contains(event.target));
  if (activeFilter && ['Escape', 'Tab'].includes(event.key)) return;
  if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); close(); return; }
  if (event.key !== 'Tab') return;
  const items = [...panel.value.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), a[href], [tabindex="0"]')]
    .filter(element => element.tabIndex >= 0 && element.getClientRects().length);
  const first = items[0] || panel.value, last = items.at(-1) || panel.value;
  if (!panel.value.contains(document.activeElement) || document.activeElement === panel.value || (event.shiftKey ? document.activeElement === first : document.activeElement === last)) {
    event.preventDefault(); (event.shiftKey ? last : first).focus();
  }
}
watch(() => props.open, async open => {
  if (open) {
    previousFocus = document.activeElement;
    window.addEventListener('keydown', handleKeydown, true);
    await nextTick();
    if (!disposed && props.open && !props.suspended) searchInput.value?.focus();
  } else {
    window.removeEventListener('keydown', handleKeydown, true);
    const target = previousFocus; previousFocus = null;
    await nextTick();
    if (target?.isConnected && !target.closest('[inert]')) target.focus({ preventScroll: true });
  }
}, { immediate: true });
function scrollTable(event) {
  if (event.target !== event.currentTarget || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
  event.preventDefault(); event.currentTarget.scrollBy({ left: event.currentTarget.clientWidth / 2 * (event.key === 'ArrowLeft' ? -1 : 1) });
}
async function add() {
  if (!props.open || props.suspended || !chosen.value.size || loading.value || adding.value) return;
  clearTimeout(timer); const requestId = ++sequence; adding.value = true; error.value = ''; selectionErrors.value = new Map();
  try {
    const selected = [];
    // Read full, permission-filtered prices and current revisions before editing.
    const candidates = [...chosen.value.values()];
    for (let index = 0; index < candidates.length; index += 6) {
      const batchRows = candidates.slice(index, index + 6);
      const batch = await Promise.allSettled(batchRows.map(async row => {
        const response = await apiGet(context.archiveEndpoint(`/products/${row.id}/`));
        if (!response.item || response.item.deleted || response.item.deletedAt) throw new Error('产品已删除或不可用，请取消选择');
        return response.item;
      }));
      if (requestId !== sequence || !props.open) return;
      const failed = new Map();
      batch.forEach((result, offset) => {
        if (result.status === 'fulfilled') selected.push(result.value);
        else failed.set(String(batchRows[offset].id), context.formatApiError(result.reason));
      });
      if (failed.size) {
        selectionErrors.value = failed; selectionOpen.value = true;
        throw new Error('部分产品读取失败，请重试或取消选择对应产品');
      }
    }
    chosen.value = new Map();
    emit('add', selected);
  } catch (cause) { if (requestId === sequence) { error.value = context.formatApiError(cause); errorAction.value = 'add'; } }
  finally { if (requestId === sequence) adding.value = false; }
}
onBeforeUnmount(() => { disposed = true; ++sequence; clearTimeout(timer); window.removeEventListener('keydown', handleKeydown, true); emit('dirty', false); emit('busy', false); });
</script>
<template>
  <Teleport to="body">
    <div v-if="open" class="pc-settings-backdrop pc-product-picker-backdrop" v-backdrop-dismiss="close" :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined">
      <section ref="panel" class="pc-settings-modal pc-product-picker-modal" role="dialog" aria-modal="true" aria-labelledby="price-product-picker-title" :aria-busy="adding" tabindex="-1" @click.stop>
        <header class="pc-drawer-header"><span class="pc-drawer-icon"><PackagePlus :size="22" /></span><div class="flex-1"><h2 id="price-product-picker-title">选择产品</h2></div><button class="pc-icon-button" aria-label="关闭产品选择" :disabled="adding" @click="close"><X :size="20" /></button></header>
        <div class="pc-picker-filters">
          <div class="pc-picker-domains" role="group" aria-label="筛选产品域">
            <button v-for="name in context.productDomainOptions.value" :key="name" type="button" :aria-pressed="domain === name" :class="{ active: domain === name }" :disabled="adding" @click="setFilter('productDomain', name)">{{ name }}</button>
          </div>
          <label class="pc-search"><Search :size="16" /><input ref="searchInput" v-model="search" :disabled="adding" type="search" aria-label="搜索待选产品" placeholder="搜索产品名称、型号、代码" /></label>
          <button class="pc-button" :disabled="adding || !hasFilters" @click="resetFilters">重置筛选</button>
        </div>
        <div class="pc-table-scroll" role="region" aria-label="待选产品列表，可使用左右方向键滚动" tabindex="0" :aria-busy="loading || adding" @keydown="scrollTable">
          <table class="pc-table pc-picker-table" aria-label="选择流程产品">
            <thead><tr>
              <th scope="col" class="pc-check-col">选择</th>
              <th scope="col" class="pc-picker-product-col">产品名称 / 型号</th>
              <th v-for="field in categoryColumns" :key="field.key" scope="col" class="pc-picker-category-col">
                <span>{{ field.label }}</span>
                <PlatformTableFilterMenu :model-value="filters[field.key]" :options="field.options()" :aria-label="`筛选${field.label}`" :clear-button-label="`清除${field.label}筛选`" :disabled="adding || suspended || !filters[field.parent]" searchable placeholder="全部" :search-placeholder="`搜索${field.label}`" menu-width="200" @update:model-value="setFilter(field.key, $event)" />
              </th>
              <th v-for="field in priceFields" :key="field.key" scope="col" :class="{ 'pc-picker-number-heading': field.type !== 'text' }">{{ field.label }}</th>
            </tr></thead>
            <tbody>
              <tr v-if="loading"><td :colspan="2 + categoryColumns.length + priceFields.length"><p role="status" class="pc-empty">正在加载产品…</p></td></tr>
              <template v-else>
                <tr
                  v-for="row in rows"
                  :key="row.id"
                  :class="{ 'pc-picker-selected': excludedIds.has(String(row.id)) || chosen.has(String(row.id)), 'pc-picker-selectable': canSelect(row) }"
                  @click="toggleRow(row)"
                >
                  <td class="pc-check-col"><input type="checkbox" :aria-label="`选择${row.shortName || row.name || row.model}`" :checked="excludedIds.has(String(row.id)) || chosen.has(String(row.id))" :disabled="!canSelect(row)" @click.stop @change="toggle(row, $event.target.checked)" /></td>
                  <td class="pc-picker-product-col"><div class="pc-picker-product"><div v-if="context.productFieldVisible('imageData', row.productDomain)" class="pc-picker-product-image"><img v-if="context.productListImageSrc(row)" :src="context.productListImageSrc(row)" alt="" loading="lazy" @error="context.handleProductListImageError(row)" /><Package v-else :size="20" aria-hidden="true" /></div><div><strong>{{ row.shortName || row.name }}</strong><small v-if="context.productFieldVisible('model', row.productDomain)">{{ row.model || '—' }}</small><small v-if="context.productFieldVisible('kingdeeCode', row.productDomain) && row.kingdeeCode">{{ row.kingdeeCode }}</small></div></div></td>
                  <td v-for="field in categoryColumns" :key="field.key" class="pc-picker-category-col">{{ context.productFieldVisible(field.key, row.productDomain) ? row[field.key] || '—' : '—' }}</td>
                  <td v-for="field in priceFields" :key="field.key" class="pc-picker-price" :class="{ 'pc-picker-text': field.type === 'text' }"><span :title="priceText(row, field)">{{ priceText(row, field) }}</span></td>
                </tr>
                <tr v-if="!rows.length"><td :colspan="2 + categoryColumns.length + priceFields.length"><p class="pc-empty">{{ error ? '产品加载失败' : '没有匹配的产品' }}</p></td></tr>
              </template>
            </tbody>
          </table>
        </div>
        <ul v-if="selectionOpen && chosen.size" id="price-picker-selection" ref="selectionList" class="pc-picker-selection" aria-label="已选产品">
          <li v-for="row in selectedRows" :key="row.id" :class="{ 'pc-picker-selection-error': selectionErrors.has(String(row.id)) }">
            <span><strong>{{ selectionName(row) }}</strong><small v-if="selectionErrors.has(String(row.id))">{{ selectionErrors.get(String(row.id)) }}</small></span>
            <button type="button" class="pc-icon-button" :aria-label="`取消选择${selectionName(row)}`" :disabled="adding" @click="removeSelection(row, $event)"><X :size="16" /></button>
          </li>
        </ul>
        <p v-if="error" role="alert" class="pc-error">{{ error }}<button class="pc-link" :disabled="loading || adding" @click="errorAction === 'add' ? add() : load()">重试</button></p>
        <div class="pc-pagination"><span>共 {{ total }} 个产品 · <button ref="selectionToggle" type="button" class="pc-link" :aria-label="selectionOpen ? '收起已选产品' : '查看已选产品'" :aria-expanded="selectionOpen" aria-controls="price-picker-selection" :disabled="adding || !chosen.size" @click="selectionOpen = !selectionOpen">已选 {{ chosen.size }} 个</button></span><button class="pc-button" :disabled="loading || adding || page <= 1" @click="page--; load()">上一页</button><span>{{ page }} / {{ totalPages }}</span><button class="pc-button" :disabled="loading || adding || page >= totalPages" @click="page++; load()">下一页</button></div>
        <footer class="pc-drawer-footer"><button class="pc-button" :disabled="adding" @click="close">取消</button><button class="pc-button primary" :disabled="loading || adding || !chosen.size" @click="add">{{ adding ? '正在添加产品…' : `添加 ${chosen.size || ''} 个产品` }}</button></footer>
      </section>
    </div>
  </Teleport>
</template>
