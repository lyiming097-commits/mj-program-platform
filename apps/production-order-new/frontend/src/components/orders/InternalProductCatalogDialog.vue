<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import {
  Check,
  LoaderCircle,
  PackageOpen,
  RefreshCw,
  Search,
  X,
} from "@lucide/vue";
import { computed, onBeforeUnmount, reactive, ref, useId, watch } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import { useDialogFocus } from "@/composables/useDialogFocus";
import OrderFormSelect from "@/components/ui/OrderFormSelect.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  pageSize: { type: Number, default: 12 },
  existingProductIds: { type: Array, default: () => [] },
  maxSelections: { type: Number, default: 0 },
});

const emit = defineEmits(["add", "close"]);

const dialogRef = ref(null);
const titleId = `internal-product-catalog-title-${useId()}`;
const { handleKeydown } = useDialogFocus(dialogRef, {
  open: computed(() => props.open),
  initialSelector: "[data-product-catalog-search]",
  onEscape: () => emit("close"),
  lockScroll: true,
});

const keyword = ref("");
const appliedKeyword = ref("");
const headerFilters = reactive({
  name: "",
  model: "",
  categoryA: "",
  categoryB: "",
  kingdeeCode: "",
  lifecycle: "",
});
const items = ref([]);
const loading = ref(false);
const error = ref("");
const page = ref(1);
const total = ref(0);
const responsePageSize = ref(12);
const categoriesA = ref([]);
const categoriesB = ref([]);
const responseProductDomains = ref([]);
const selectedProductDomain = ref("");
const selections = reactive({});
let requestSequence = 0;
let filterTimer = null;

function textValue(value) {
  return String(value ?? "").trim();
}

function itemIdentity(item) {
  return textValue(
    item?.id
    || item?.productId
    || item?.itemId
    || item?.kingdeeCode
    || item?.productCode
    || item?.code,
  );
}

function productName(item) {
  return textValue(item?.label || item?.name || item?.productName) || "未命名产品";
}

function productAbbr(item) {
  return textValue(item?.abbr || item?.shortName || item?.short_name);
}

function productModel(item) {
  return textValue(
    item?.product_model
    || item?.model
    || item?.spec_text
    || item?.specification,
  );
}

function productCode(item) {
  return textValue(item?.kingdeeCode || item?.productCode || item?.code || item?.itemCode);
}

function productCategoryA(item) {
  return textValue(item?.categoryA || item?.category_a);
}

function productCategoryB(item) {
  return textValue(item?.categoryB || item?.category_b);
}

function productDomain(item) {
  return textValue(item?.productDomain || item?.product_domain);
}

function productLifecycle(item) {
  const explicit = textValue(item?.lifecycle || item?.lifecycleLabel);
  if (explicit) return explicit;
  const active = item?.is_active ?? item?.isActive;
  return active === false || item?.isEliminated ? "淘汰产品" : "成熟产品";
}

function productThumb(item) {
  const images = item?.product_images || item?.productImages;
  return textValue(
    item?.productThumb
    || item?.thumbnail
    || item?.imageUrl
    || (Array.isArray(images) ? images[0] : ""),
  );
}

function normalizeOptions(values) {
  return [...new Set((values || []).map(textValue).filter(Boolean))]
    .sort((left, right) => left.localeCompare(right, "zh-CN"))
    .map((value) => ({ value, label: value }));
}

const categoryAOptions = computed(() => normalizeOptions([
  ...categoriesA.value,
  ...items.value.map(productCategoryA),
]));

const categoryBOptions = computed(() => normalizeOptions([
  ...categoriesB.value,
  ...items.value
    .filter((item) => !headerFilters.categoryA || productCategoryA(item) === headerFilters.categoryA)
    .map(productCategoryB),
]));

const lifecycleOptions = computed(() => normalizeOptions(
  items.value.map(productLifecycle),
));

const productDomainOptions = computed(() => normalizeOptions([
  ...responseProductDomains.value,
  ...items.value.map(productDomain),
]));

const existingIdentitySet = computed(() => new Set(
  props.existingProductIds.map(textValue).filter(Boolean),
));

function contains(source, expected) {
  const filter = textValue(expected).toLocaleLowerCase();
  return !filter || textValue(source).toLocaleLowerCase().includes(filter);
}

const visibleItems = computed(() => {
  const broadKeyword = appliedKeyword.value.toLocaleLowerCase();
  return items.value.filter((item) => {
    const searchText = [
      productName(item),
      productAbbr(item),
      productModel(item),
      productCode(item),
      productCategoryA(item),
      productCategoryB(item),
      productDomain(item),
    ].join(" ").toLocaleLowerCase();
    return (!broadKeyword || searchText.includes(broadKeyword))
      && contains(`${productName(item)} ${productAbbr(item)}`, headerFilters.name)
      && contains(productModel(item), headerFilters.model)
      && (!selectedProductDomain.value || productDomain(item) === selectedProductDomain.value)
      && (!headerFilters.categoryA || productCategoryA(item) === headerFilters.categoryA)
      && (!headerFilters.categoryB || productCategoryB(item) === headerFilters.categoryB)
      && contains(productCode(item), headerFilters.kingdeeCode)
      && (!headerFilters.lifecycle || productLifecycle(item) === headerFilters.lifecycle);
  });
});

const selectionCount = computed(() => Object.keys(selections).length);
const normalizedMaxSelections = computed(() => Math.max(0, Math.floor(Number(props.maxSelections) || 0)));
const normalizedPageSize = computed(() => Math.max(1, Number(responsePageSize.value) || 12));
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / normalizedPageSize.value)));

function resetState() {
  keyword.value = "";
  appliedKeyword.value = "";
  Object.assign(headerFilters, {
    name: "",
    model: "",
    categoryA: "",
    categoryB: "",
    kingdeeCode: "",
    lifecycle: "",
  });
  items.value = [];
  error.value = "";
  page.value = 1;
  total.value = 0;
  categoriesA.value = [];
  categoriesB.value = [];
  responseProductDomains.value = [];
  selectedProductDomain.value = "";
  Object.keys(selections).forEach((key) => delete selections[key]);
}

async function loadCatalog(nextPage = 1) {
  if (!props.open) return;
  const sequence = ++requestSequence;
  loading.value = true;
  error.value = "";
  try {
    const response = await productionOrderApi.productCatalog({
      q: appliedKeyword.value,
      name: headerFilters.name,
      model: headerFilters.model,
      productDomain: selectedProductDomain.value,
      categoryA: headerFilters.categoryA,
      categoryB: headerFilters.categoryB,
      kingdeeCode: headerFilters.kingdeeCode,
      lifecycle: headerFilters.lifecycle,
      excludeEliminated: 1,
      page: nextPage,
      pageSize: Math.max(1, Number(props.pageSize) || 12),
    });
    if (sequence !== requestSequence || !props.open) return;
    items.value = Array.isArray(response?.items) ? response.items : [];
    total.value = Math.max(0, Number(response?.total ?? items.value.length) || 0);
    page.value = Math.max(1, Number(response?.page ?? nextPage) || nextPage);
    responsePageSize.value = Math.max(
      1,
      Number(response?.pageSize ?? props.pageSize) || 12,
    );
    categoriesA.value = Array.isArray(response?.categoriesA) ? response.categoriesA : [];
    categoriesB.value = Array.isArray(response?.categoriesB) ? response.categoriesB : [];
    responseProductDomains.value = Array.isArray(response?.productDomains)
      ? response.productDomains
      : [];
  } catch (cause) {
    if (sequence !== requestSequence) return;
    items.value = [];
    total.value = 0;
    error.value = cause?.message || "产品库加载失败，请稍后重试";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function applyFilters() {
  window.clearTimeout(filterTimer);
  appliedKeyword.value = keyword.value.trim();
  loadCatalog(1);
}

function scheduleFilters() {
  window.clearTimeout(filterTimer);
  filterTimer = window.setTimeout(applyFilters, 260);
}

function changeCategoryA(value) {
  headerFilters.categoryA = value;
  headerFilters.categoryB = "";
  applyFilters();
}

function selectProductDomain(value) {
  selectedProductDomain.value = textValue(value);
  headerFilters.categoryA = "";
  headerFilters.categoryB = "";
  applyFilters();
}

function isSelected(item) {
  const key = itemIdentity(item);
  return Boolean(key && selections[key]);
}

function isAlreadyAdded(item) {
  const candidates = [
    itemIdentity(item),
    textValue(item?.id),
    textValue(item?.productId),
    productCode(item),
  ].filter(Boolean);
  return candidates.some((value) => existingIdentitySet.value.has(value));
}

function selectionLimitReached(item) {
  return normalizedMaxSelections.value > 0
    && !isSelected(item)
    && selectionCount.value >= normalizedMaxSelections.value;
}

function toggleItem(item) {
  const key = itemIdentity(item);
  if (!key || isAlreadyAdded(item)) return;
  error.value = "";
  if (selections[key]) {
    delete selections[key];
    return;
  }
  if (selectionLimitReached(item)) {
    error.value = `最多选择 ${normalizedMaxSelections.value} 个产品`;
    return;
  }
  selections[key] = { item: { ...item }, quantity: 1 };
}

function updateQuantity(item, value) {
  const key = itemIdentity(item);
  if (!key || !selections[key]) return;
  const parsed = Math.floor(Number(value));
  selections[key].quantity = Number.isFinite(parsed) && parsed > 0 ? parsed : 1;
}

function normalizedSelectionItem(item) {
  return {
    ...item,
    productId: textValue(item?.productId || item?.id || item?.itemId),
    kingdeeCode: productCode(item),
    label: productName(item),
    model: productModel(item),
    categoryA: productCategoryA(item),
    categoryB: productCategoryB(item),
    productDomain: productDomain(item),
    lifecycle: productLifecycle(item),
    productThumb: productThumb(item),
  };
}

function addSelections() {
  const selectedItems = Object.values(selections).map(({ item, quantity }) => ({
    item: normalizedSelectionItem(item),
    quantity: Math.max(1, Number(quantity) || 1),
  }));
  if (!selectedItems.length) {
    error.value = "请至少选择一个产品";
    return;
  }
  emit("add", selectedItems);
  emit("close");
}

function hideBrokenImage(event) {
  event.currentTarget.hidden = true;
  event.currentTarget.nextElementSibling?.removeAttribute("hidden");
}

watch(() => props.open, (open) => {
  requestSequence += 1;
  window.clearTimeout(filterTimer);
  if (!open) {
    loading.value = false;
    return;
  }
  resetState();
  responsePageSize.value = Math.max(1, Number(props.pageSize) || 12);
  loadCatalog(1);
}, { immediate: true });

onBeforeUnmount(() => {
  requestSequence += 1;
  window.clearTimeout(filterTimer);
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="internal-product-catalog-layer"
      data-ai-component="internal-product-catalog-dialog"
      v-backdrop-dismiss="($event) => { emit('close') }"
    >
      <section
        ref="dialogRef"
        class="internal-product-catalog-dialog"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-busy="loading || undefined"
        tabindex="-1"
        @keydown="handleKeydown"
      >
        <header class="catalog-header">
          <div>
            <h2 :id="titleId">选择产品</h2>
            <p>从产品库选择后加入当前订单</p>
          </div>
          <button
            type="button"
            class="catalog-icon-button"
            aria-label="关闭产品库"
            title="关闭"
            @click="emit('close')"
          >
            <X aria-hidden="true" />
          </button>
        </header>

        <nav class="catalog-domain-tabs" aria-label="产品领域">
          <button
            type="button"
            :class="{ 'is-active': !selectedProductDomain }"
            :aria-pressed="!selectedProductDomain"
            @click="selectProductDomain('')"
          >全部产品</button>
          <button
            v-for="option in productDomainOptions"
            :key="option.value"
            type="button"
            :class="{ 'is-active': selectedProductDomain === option.value }"
            :aria-pressed="selectedProductDomain === option.value"
            @click="selectProductDomain(option.value)"
          >{{ option.label }}</button>
        </nav>

        <form class="catalog-search-bar" role="search" @submit.prevent="applyFilters">
          <label class="catalog-search-field">
            <Search aria-hidden="true" />
            <input
              v-model="keyword"
              type="search"
              data-product-catalog-search
              data-ai-field="product-catalog-keyword"
              aria-label="搜索产品库"
              placeholder="搜索产品名称、简称、型号或金蝶代码"
            />
          </label>
          <button type="submit" class="catalog-secondary-button">查询</button>
          <span class="catalog-total" aria-live="polite">共 {{ total }} 条</span>
        </form>

        <div class="catalog-table-region">
          <table class="catalog-table" aria-label="产品库">
            <thead>
              <tr>
                <th class="catalog-check-column" scope="col">选择</th>
                <th class="catalog-image-column" scope="col">图片</th>
                <th class="catalog-name-column" scope="col">产品名称</th>
                <th class="catalog-model-column" scope="col">产品型号</th>
                <th class="catalog-category-column" scope="col">二级分类</th>
                <th class="catalog-category-column" scope="col">三级分类</th>
                <th class="catalog-code-column" scope="col">金蝶代码</th>
                <th class="catalog-life-column" scope="col">生命周期</th>
                <th class="catalog-quantity-column" scope="col">数量</th>
              </tr>
              <tr class="catalog-filter-row">
                <th></th>
                <th></th>
                <th>
                  <input
                    v-model.trim="headerFilters.name"
                    type="search"
                    aria-label="按产品名称筛选"
                    placeholder="搜索产品名称"
                    @input="scheduleFilters"
                    @keydown.enter.prevent="applyFilters"
                  />
                </th>
                <th>
                  <input
                    v-model.trim="headerFilters.model"
                    type="search"
                    aria-label="按产品型号筛选"
                    placeholder="搜索型号"
                    @input="scheduleFilters"
                    @keydown.enter.prevent="applyFilters"
                  />
                </th>
                <th>
                  <OrderFormSelect
                    :model-value="headerFilters.categoryA"
                    :options="categoryAOptions"
                    placeholder="全部二级分类"
                    aria-label="按二级分类筛选"
                    :searchable="false"
                    @update:model-value="changeCategoryA"
                  />
                </th>
                <th>
                  <OrderFormSelect
                    v-model="headerFilters.categoryB"
                    :options="categoryBOptions"
                    placeholder="全部三级分类"
                    aria-label="按三级分类筛选"
                    :searchable="false"
                    @change="applyFilters"
                  />
                </th>
                <th>
                  <input
                    v-model.trim="headerFilters.kingdeeCode"
                    type="search"
                    aria-label="按金蝶代码筛选"
                    placeholder="搜索代码"
                    @input="scheduleFilters"
                    @keydown.enter.prevent="applyFilters"
                  />
                </th>
                <th>
                  <OrderFormSelect
                    v-model="headerFilters.lifecycle"
                    :options="lifecycleOptions"
                    placeholder="全部生命周期"
                    aria-label="按生命周期筛选"
                    :searchable="false"
                    @change="applyFilters"
                  />
                </th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="loading">
                <td colspan="9" class="catalog-state-cell" role="status">
                  <LoaderCircle class="catalog-spinner" aria-hidden="true" />
                  <span>正在加载产品...</span>
                </td>
              </tr>
              <tr v-else-if="error && !items.length">
                <td colspan="9" class="catalog-state-cell catalog-error-state" role="alert">
                  <span>{{ error }}</span>
                  <button type="button" class="catalog-inline-button" @click="loadCatalog(page)">
                    <RefreshCw aria-hidden="true" />
                    重试
                  </button>
                </td>
              </tr>
              <tr v-else-if="!visibleItems.length">
                <td colspan="9" class="catalog-state-cell">
                  <PackageOpen aria-hidden="true" />
                  <span>暂无符合条件的产品</span>
                </td>
              </tr>
              <tr
                v-for="item in visibleItems"
                v-else
                :key="itemIdentity(item)"
                class="catalog-product-row"
                :class="{ 'is-selected': isSelected(item), 'is-disabled': isAlreadyAdded(item) }"
                @click="toggleItem(item)"
              >
                <td class="catalog-check-cell">
                  <span class="catalog-checkbox" :class="{ 'is-checked': isSelected(item) }">
                    <input
                      type="checkbox"
                      :checked="isSelected(item)"
                      :disabled="isAlreadyAdded(item) || selectionLimitReached(item)"
                      :aria-label="isAlreadyAdded(item) ? `${productName(item)}已添加` : `${isSelected(item) ? '取消选择' : '选择'}${productName(item)}`"
                      @click.stop="toggleItem(item)"
                    />
                    <Check aria-hidden="true" />
                  </span>
                </td>
                <td class="catalog-image-cell">
                  <img
                    v-if="productThumb(item)"
                    :src="productThumb(item)"
                    :alt="`${productName(item)}产品图片`"
                    loading="lazy"
                    @error="hideBrokenImage"
                  />
                  <span :hidden="Boolean(productThumb(item))">无图</span>
                </td>
                <td class="catalog-name-cell">
                  <strong :title="productName(item)">{{ productName(item) }}</strong>
                  <small :title="productAbbr(item)">{{ productAbbr(item) || "-" }}</small>
                </td>
                <td class="catalog-centered-cell" :title="productModel(item)">{{ productModel(item) || "-" }}</td>
                <td class="catalog-centered-cell" :title="productCategoryA(item)">{{ productCategoryA(item) || "-" }}</td>
                <td class="catalog-centered-cell" :title="productCategoryB(item)">{{ productCategoryB(item) || "-" }}</td>
                <td class="catalog-code-cell" :title="productCode(item)">{{ productCode(item) || "-" }}</td>
                <td class="catalog-centered-cell">
                  <span
                    class="catalog-lifecycle"
                    :class="{ 'is-inactive': productLifecycle(item) === '淘汰产品' }"
                  >{{ productLifecycle(item) }}</span>
                </td>
                <td class="catalog-quantity-cell">
                  <input
                    v-if="isSelected(item) && !isAlreadyAdded(item)"
                    :value="selections[itemIdentity(item)].quantity"
                    type="number"
                    min="1"
                    step="1"
                    inputmode="numeric"
                    :aria-label="`${productName(item)}数量`"
                    @click.stop
                    @change="updateQuantity(item, $event.target.value)"
                    @input="updateQuantity(item, $event.target.value)"
                  />
                  <span v-else>{{ isAlreadyAdded(item) ? "已添加" : "-" }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <footer class="catalog-footer">
          <div class="catalog-feedback" :class="{ 'is-error': error }" aria-live="polite">
            {{ error || `已选 ${selectionCount} 项，可跨页继续选择` }}
          </div>
          <div class="catalog-footer-actions">
            <button
              type="button"
              class="catalog-secondary-button"
              :disabled="loading || page <= 1"
              @click="loadCatalog(page - 1)"
            >上一页</button>
            <span class="catalog-page-indicator">{{ page }} / {{ pageCount }}</span>
            <button
              type="button"
              class="catalog-secondary-button"
              :disabled="loading || page >= pageCount"
              @click="loadCatalog(page + 1)"
            >下一页</button>
            <button
              type="button"
              class="catalog-primary-button"
              :disabled="!selectionCount || loading"
              @click="addSelections"
            >加入（{{ selectionCount }}）</button>
          </div>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.internal-product-catalog-layer {
  position: fixed;
  inset: 0;
  z-index: var(--layer-modal, 1400);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgb(15 23 42 / 38%);
}

.internal-product-catalog-dialog {
  display: flex;
  width: min(1240px, 100%);
  max-height: min(820px, calc(100vh - 48px));
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 24px 64px rgb(15 23 42 / 22%);
  color: #111827;
  outline: none;
}

.catalog-header,
.catalog-domain-tabs,
.catalog-search-bar,
.catalog-footer {
  flex: 0 0 auto;
}

.catalog-header {
  display: flex;
  min-height: 64px;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 20px;
  border-bottom: 1px solid #eef0f3;
}

.catalog-header h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  line-height: 24px;
}

.catalog-header p {
  margin: 2px 0 0;
  color: #9ca3af;
  font-size: 12px;
  font-weight: 500;
  line-height: 18px;
}

.catalog-icon-button {
  display: inline-flex;
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #9ca3af;
  cursor: pointer;
}

.catalog-icon-button:hover {
  background: #f3f4f6;
  color: #374151;
}

.catalog-icon-button svg {
  width: 19px;
  height: 19px;
}

.catalog-domain-tabs {
  display: flex;
  min-height: 48px;
  align-items: center;
  gap: 8px;
  overflow-x: auto;
  padding: 7px 20px;
  border-bottom: 1px solid #eef0f3;
  background: #fff;
  scrollbar-width: thin;
}

.catalog-domain-tabs button {
  height: 32px;
  flex: 0 0 auto;
  border: 1px solid #dfe3e8;
  border-radius: 6px;
  padding: 0 12px;
  background: #fff;
  color: #4b5563;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.catalog-domain-tabs button:hover:not(.is-active) {
  border-color: #bfd2f7;
  background: #f5f9ff;
  color: #1d4ed8;
}

.catalog-domain-tabs button.is-active {
  border-color: #2563eb;
  background: #2563eb;
  color: #fff;
}

.catalog-search-bar {
  display: flex;
  min-height: 56px;
  align-items: center;
  gap: 8px;
  padding: 10px 20px;
  border-bottom: 1px solid #eef0f3;
}

.catalog-search-field {
  position: relative;
  width: min(360px, 100%);
}

.catalog-search-field svg {
  position: absolute;
  top: 50%;
  left: 10px;
  width: 16px;
  height: 16px;
  color: #c4c9d1;
  pointer-events: none;
  transform: translateY(-50%);
}

.catalog-search-field input {
  padding-left: 34px;
}

.catalog-search-bar input,
.catalog-filter-row input,
.catalog-quantity-cell input {
  width: 100%;
  border: 1px solid #dfe3e8;
  border-radius: 6px;
  background: #fff;
  color: #374151;
  font: inherit;
  outline: none;
}

.catalog-search-bar input {
  height: 34px;
  padding-right: 10px;
  font-size: 13px;
}

.catalog-search-bar input:focus,
.catalog-filter-row input:focus,
.catalog-quantity-cell input:focus {
  border-color: #7da5ef;
  box-shadow: 0 0 0 3px rgb(37 99 235 / 10%);
}

.catalog-total {
  margin-left: auto;
  color: #9ca3af;
  font-size: 12px;
  font-weight: 500;
}

.catalog-table-region {
  min-height: 260px;
  flex: 1 1 auto;
  overflow: auto;
  overscroll-behavior: contain;
}

.catalog-table {
  width: 100%;
  min-width: 1180px;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
  font-size: 13px;
}

.catalog-table thead {
  position: sticky;
  top: 0;
  z-index: 5;
}

.catalog-table th {
  height: 36px;
  padding: 7px 10px;
  border-bottom: 1px solid #e5e7eb;
  background: #f7f8fa;
  color: #6b7280;
  font-size: 12px;
  font-weight: 600;
  text-align: center;
}

.catalog-filter-row th {
  height: 40px;
  padding: 5px 7px;
  background: #fff;
}

.catalog-filter-row input {
  height: 30px;
  padding: 0 8px;
  font-size: 12px;
  font-weight: 400;
}

.catalog-filter-row :deep(.order-form-select) {
  min-width: 0;
}

.catalog-filter-row :deep(.app-detail-combo-input) {
  height: 30px;
  min-height: 30px;
  padding-right: 22px;
  font-size: 12px;
}

.catalog-check-column {
  width: 58px;
}

.catalog-image-column {
  width: 72px;
}

.catalog-name-column {
  width: 220px;
  text-align: left !important;
}

.catalog-model-column {
  width: 150px;
}

.catalog-category-column {
  width: 140px;
}

.catalog-code-column {
  width: 126px;
}

.catalog-life-column {
  width: 112px;
}

.catalog-quantity-column {
  width: 92px;
}

.catalog-product-row {
  cursor: pointer;
}

.catalog-product-row:hover td {
  background: #f7faff;
}

.catalog-product-row.is-selected td {
  background: #eff6ff;
}

.catalog-product-row.is-disabled {
  cursor: default;
}

.catalog-product-row.is-disabled td {
  color: #9ca3af;
}

.catalog-product-row.is-disabled:hover td {
  background: #fff;
}

.catalog-product-row.is-disabled .catalog-checkbox {
  border-color: #e5e7eb;
  background: #f3f4f6;
}

.catalog-product-row.is-disabled .catalog-checkbox input {
  cursor: not-allowed;
}

.catalog-product-row td {
  height: 58px;
  padding: 8px 10px;
  overflow: hidden;
  border-bottom: 1px solid #f0f1f3;
  background: #fff;
  color: #4b5563;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.catalog-check-cell,
.catalog-image-cell,
.catalog-centered-cell,
.catalog-code-cell,
.catalog-quantity-cell {
  text-align: center;
}

.catalog-checkbox {
  position: relative;
  display: inline-flex;
  width: 18px;
  height: 18px;
  align-items: center;
  justify-content: center;
  border: 1px solid #cbd0d8;
  border-radius: 4px;
  background: #fff;
  color: transparent;
}

.catalog-checkbox.is-checked {
  border-color: #2563eb;
  background: #2563eb;
  color: #fff;
}

.catalog-checkbox input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  margin: 0;
  opacity: 0;
  cursor: pointer;
}

.catalog-checkbox svg {
  width: 13px;
  height: 13px;
  pointer-events: none;
}

.catalog-checkbox:focus-within {
  box-shadow: 0 0 0 3px rgb(37 99 235 / 15%);
}

.catalog-image-cell img,
.catalog-image-cell span {
  display: inline-flex;
  width: 42px;
  height: 42px;
  align-items: center;
  justify-content: center;
  border: 1px solid #edf0f3;
  border-radius: 5px;
  background: #f8fafc;
  color: #c0c5ce;
  font-size: 10px;
  font-weight: 600;
  object-fit: cover;
  vertical-align: middle;
}

.catalog-image-cell [hidden] {
  display: none;
}

.catalog-name-cell strong,
.catalog-name-cell small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.catalog-name-cell strong {
  color: #1d4ed8;
  font-size: 13px;
  font-weight: 650;
  line-height: 20px;
}

.catalog-name-cell small {
  margin-top: 1px;
  color: #9ca3af;
  font-size: 11px;
  line-height: 16px;
}

.catalog-code-cell {
  color: #374151 !important;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
}

.catalog-lifecycle {
  display: inline-flex;
  min-height: 24px;
  align-items: center;
  border: 1px solid #d1fae5;
  border-radius: 999px;
  padding: 2px 9px;
  background: #ecfdf5;
  color: #059669;
  font-size: 11px;
  font-weight: 650;
}

.catalog-lifecycle.is-inactive {
  border-color: #fecaca;
  background: #fef2f2;
  color: #dc2626;
}

.catalog-quantity-cell input {
  width: 68px;
  height: 32px;
  padding: 0 6px;
  border-color: #b7cdf8;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  text-align: center;
}

.catalog-quantity-cell > span {
  color: #d1d5db;
}

.catalog-state-cell {
  height: 220px;
  padding: 32px !important;
  background: #fff !important;
  color: #9ca3af !important;
  text-align: center;
  white-space: normal !important;
}

.catalog-state-cell > svg {
  display: block;
  width: 24px;
  height: 24px;
  margin: 0 auto 8px;
}

.catalog-state-cell .catalog-spinner {
  animation: catalog-spin 800ms linear infinite;
}

.catalog-error-state {
  color: #dc2626 !important;
}

.catalog-inline-button {
  display: inline-flex;
  height: 30px;
  align-items: center;
  gap: 5px;
  margin-left: 10px;
  border: 1px solid #e5e7eb;
  border-radius: 5px;
  padding: 0 10px;
  background: #fff;
  color: #4b5563;
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}

.catalog-inline-button svg {
  width: 14px;
  height: 14px;
}

.catalog-footer {
  display: flex;
  min-height: 58px;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 10px 20px;
  border-top: 1px solid #eef0f3;
  background: #fff;
}

.catalog-feedback {
  min-width: 0;
  color: #6b7280;
  font-size: 12px;
  font-weight: 500;
}

.catalog-feedback.is-error {
  color: #dc2626;
}

.catalog-footer-actions {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 8px;
}

.catalog-secondary-button,
.catalog-primary-button {
  display: inline-flex;
  height: 34px;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  padding: 0 12px;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.catalog-secondary-button {
  border: 1px solid #dfe3e8;
  background: #fff;
  color: #4b5563;
}

.catalog-secondary-button:hover:not(:disabled) {
  background: #f8fafc;
}

.catalog-primary-button {
  min-width: 92px;
  border: 1px solid #2563eb;
  background: #2563eb;
  color: #fff;
}

.catalog-primary-button:hover:not(:disabled) {
  border-color: #1d4ed8;
  background: #1d4ed8;
}

.catalog-secondary-button:disabled,
.catalog-primary-button:disabled {
  cursor: not-allowed;
  opacity: 0.48;
}

.catalog-page-indicator {
  min-width: 60px;
  color: #9ca3af;
  font-size: 12px;
  font-weight: 500;
  text-align: center;
}

@keyframes catalog-spin {
  to { transform: rotate(360deg); }
}

@media (max-width: 700px) {
  .internal-product-catalog-layer {
    align-items: stretch;
    padding: 0;
  }

  .internal-product-catalog-dialog {
    width: 100%;
    max-height: none;
    border: 0;
    border-radius: 0;
  }

  .catalog-header {
    min-height: 58px;
    padding: 9px 14px;
  }

  .catalog-domain-tabs {
    min-height: 44px;
    padding: 6px 12px;
  }

  .catalog-search-bar {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    padding: 9px 12px;
  }

  .catalog-search-field {
    width: 100%;
  }

  .catalog-total {
    grid-column: 1 / -1;
    margin: 0;
  }

  .catalog-table-region {
    min-height: 0;
  }

  .catalog-footer {
    flex-wrap: wrap;
    gap: 8px;
    padding: 9px 12px;
  }

  .catalog-feedback {
    width: 100%;
  }

  .catalog-footer-actions {
    width: 100%;
  }

  .catalog-footer-actions .catalog-secondary-button,
  .catalog-primary-button {
    flex: 1 1 0;
  }

  .catalog-page-indicator {
    min-width: 48px;
  }
}
</style>
