<script>
import { computed, ref, shallowRef } from "vue";
import PriceRemarks from "./ProductArchivePriceRemarks_web.vue";
import PriceRemarksPopover from "./ProductArchivePriceRemarksPopover_web.vue";
import { Check, Loader2, Package } from "@lucide/vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import { useBomPriceSelection } from "./useBomPriceSelection.js";

// 独立硬复制：此页面及其分组样式不引用价格审核页面。
const PRICE_HEADER_GROUP_DEFINITIONS = [
  {
    key: "a0",
    label: "A0价格",
    columnKeys: ["priceInfo.a0Factor", "priceInfo.a0Auto"],
  },
  {
    key: "a1",
    label: "A1价格",
    columnKeys: ["priceInfo.a1Factor", "priceInfo.a1Auto", "priceInfo.a1Approved"],
  },
  {
    key: "salesperson",
    label: "业务员价格",
    columnKeys: ["priceInfo.salespersonFactor", "priceInfo.salespersonAuto"],
  },
  {
    key: "dealer",
    label: "经销商价",
    columnKeys: ["priceInfo.dealerFactor", "priceInfo.dealerAuto"],
  },
  {
    key: "budget",
    label: "预算价格",
    columnKeys: ["priceInfo.budgetFactor", "priceInfo.budgetAuto"],
  },
  {
    key: "market",
    label: "市场参考价",
    columnKeys: ["priceInfo.marketFactor", "priceInfo.marketAuto"],
  },
];

const PRICE_HEADER_GROUP_BY_COLUMN = new Map(
  PRICE_HEADER_GROUP_DEFINITIONS.flatMap(group => group.columnKeys.map(key => [key, group])),
);

const PRICE_COLUMN_GROUP_KEY_BY_COLUMN = new Map([
  ["priceInfo.bomPrice", "bom"],
  ["priceModification.grossMarginRate", "gross-margin"],
  ...PRICE_HEADER_GROUP_DEFINITIONS.flatMap(group => group.columnKeys.map(key => [key, group.key])),
]);
const PRICE_MODIFICATION_OPERATION_COLUMN_WIDTH = 292;
const PRICE_SUBMISSION_COLUMN_WIDTH = 88;
const PRICE_MODIFICATION_VALUE_COLUMN_MIN_WIDTH = 136;
const PRICE_MODIFICATION_VALUE_COLUMN_TYPES = new Set(["money", "number", "grossMarginRate"]);
const PRICE_VALIDATION_VALUE_COLUMN_KEYS = new Set([
  "priceInfo.bomPrice", "priceInfo.a0Factor", "priceInfo.a0Auto",
  "priceInfo.a1Factor", "priceInfo.a1Auto", "priceInfo.a1Approved",
]);
const PRICE_RELEASE_EDITABLE_KEYS = new Set(["bomPrice", "a0Factor", "a1Factor", "a1Approved", "salespersonFactor", "dealerFactor", "budgetFactor", "marketFactor"]);

export default {
  name: "ProductArchivePriceModificationPage",
  components: { Check, Loader2, Package, PriceRemarks, PriceRemarksPopover },
  props: {
    bomOnly: { type: Boolean, default: false },
    reviewSelection: { type: String, default: "" },
    remarkStage: { type: String, default: "modification" },
    releaseItems: { type: Array, default: null },
    releaseDomain: { type: String, default: "" },
    releaseEditable: { type: Boolean, default: false },
    tableLabel: { type: String, default: "发版价格变动" },
    releaseEditLabel: { type: String, default: "核验" },
    releaseEditingProductId: { type: [Number, String], default: null },
    releaseBusy: { type: Boolean, default: false },
    releaseAllDomains: { type: Boolean, default: false },
    catalogMode: { type: Boolean, default: false },
  },
  emits: ["review-select", "remarks-saved", "release-price-change", "release-edit", "release-save", "release-cancel", "release-reset"],
  setup(props, { emit }) {
    const context = useProductArchiveWorkspaceContext();
    const bomSelection = useBomPriceSelection(context, computed(() => props.bomOnly));
    const operationWidth = computed(() => props.bomOnly ? 100 : PRICE_MODIFICATION_OPERATION_COLUMN_WIDTH);
    const releasePreview = computed(() => props.releaseItems !== null);
    const showSubmissionColumn = computed(() => Boolean(props.reviewSelection));
    const validationSelection = computed(() => props.remarkStage === "validation");
    const submissionMarked = product => props.reviewSelection === "exclude" || Boolean(releasePreview.value ? product.reviewReady : context.priceModificationState(product)?.reviewReady);
    function toggleReviewSelection(product, event) {
      const checked = event.target.checked;
      event.target.checked = submissionMarked(product);
      emit("review-select", product, checked ? "include" : "exclude", event.currentTarget);
    }
    const showOperation = computed(() => !releasePreview.value || props.catalogMode || props.releaseEditable || props.releaseItems.some(item => Object.keys(item.remarks || {}).length));
    const remarkItem = ref(null);
    const remarkAnchor = shallowRef(null);
    const remarkCanEdit = ref(false);
    const remarksFor = product => releasePreview.value ? product.remarks || {} : context.priceModificationState(product)?.remarks || {};
    const hasRemarks = product => Object.entries(remarksFor(product)).some(([stage, item]) => item.text && (props.remarkStage !== "approval" || ["modification", "validation"].includes(stage)));
    function openRemarks(product, event) {
      if (props.releaseBusy || context.priceModificationInlineSaving.value) return;
      const anchor = event.currentTarget;
      if (props.remarkStage === "approval") {
        remarkAnchor.value = anchor;
        remarkItem.value = remarkItem.value?.productId === product.id ? null : { ...product, productId: product.id };
        return;
      }
      context.requestNavigationWithDiscard(() => {
        remarkAnchor.value = anchor;
        const data = releasePreview.value ? product : context.priceModificationState(product);
        remarkItem.value = { ...product, ...data, productId: product.id, productRevision: releasePreview.value ? product.productRevision : product.revision };
        remarkCanEdit.value = releasePreview.value ? props.releaseEditable && product.canEdit !== false
          && [...PRICE_RELEASE_EDITABLE_KEYS].some(key => context.productFieldEditable(`priceInfo.${key}`, product.productDomain)) : context.priceModificationProductCanEdit(product);
      });
    }
    function remarksSaved(item) {
      if (props.bomOnly) bomSelection.remarksSaved(item, remarkItem.value?.revision);
      remarkItem.value = { ...remarkItem.value, ...item };
      emit("remarks-saved", item);
    }
    const catalogControls = computed(() => !releasePreview.value || props.catalogMode);
    const releaseProducts = computed(() => (props.releaseItems || []).map(item => ({
      ...item, id: item.productId, productDomain: item.productDomain || props.releaseDomain,
      priceInfo: item.before, releaseAfter: item.after,
    })));
    const releaseRows = computed(() => releaseProducts.value.map((product, index) => ({
      product, rowNumber: (props.catalogMode ? (context.productListPage.value - 1) * context.PRODUCT_PAGE_SIZE : 0) + index + 1,
      imageSrc: context.productFieldVisible("imageData", product.productDomain) ? context.productListImageSrc(product) : "",
      lifecycle: context.productLifecycleOf(product), lifecycleClass: context.productLifecycleBadgeClass(product),
      cells: Object.fromEntries(baseColumns.value.map(column => [column.key, context.productListCellValue(product, column)])),
      documentCells: {}, parameterCells: {},
    })));
    const releaseValue = (product, column, proposed = false) => context.productListCellValue(
      proposed ? { ...product, priceInfo: product.releaseAfter } : product,
      { ...column, key: column.priceModificationSourceKey || column.key },
    );
    const cellChanged = (product, column) => releasePreview.value
      ? Boolean(column.priceModificationSourceKey) && String(releaseValue(product, column) ?? "") !== String(releaseValue(product, column, true) ?? "")
      : context.priceModificationCellChanged(product, column);
    const displayValue = (product, column) => {
      if (!releasePreview.value) return context.priceModificationInlineDisplayValue(product, column);
      if (column.priceModificationSourceKey && !cellChanged(product, column)) return "";
      const value = releaseValue(product, column, Boolean(column.priceModificationSourceKey));
      return value !== "" && value != null ? value : column.priceModificationSourceKey ? "清空" : "-";
    };
    const direction = (product, column) => {
      if (!releasePreview.value) return context.priceModificationCellDirection(product, column);
      if (!cellChanged(product, column)) return "";
      const numeric = value => value == null || value === "" ? null : Number(String(value).replace(/,/g, "").replace(/%$/, ""));
      const before = numeric(releaseValue(product, column));
      const after = numeric(releaseValue(product, column, true));
      if (before === null || after === null || !Number.isFinite(before) || !Number.isFinite(after) || before === after) return "";
      return after > before ? "up" : "down";
    };
    const baseColumns = computed(() => {
      if (!props.releaseAllDomains) return context.productListColumns.value
        .map(column => props.releaseEditable ? { ...column, frozen: false, frozenEdge: false } : column);
      const columns = context.priceModificationColumnsForDomains([...new Set(releaseProducts.value.map(product => product.productDomain))]);
      const index = columns.findIndex(column => column.key === "model");
      return [...columns.slice(0, index + 1), { key: "productDomain", label: "产品域", width: 136 }, ...columns.slice(index + 1)]
        .map(column => props.releaseEditable ? { ...column, frozen: false, frozenEdge: false } : column);
    });
    const priceModificationColumns = computed(() => (baseColumns.value || []).flatMap(sourceColumn => {
      if (props.bomOnly && PRICE_MODIFICATION_VALUE_COLUMN_TYPES.has(sourceColumn.type) && sourceColumn.key !== "priceInfo.bomPrice") return [];
      if (props.remarkStage === "validation" && (sourceColumn.key.startsWith("priceInfo.") || sourceColumn.type === "grossMarginRate") && !PRICE_VALIDATION_VALUE_COLUMN_KEYS.has(sourceColumn.key)) return [];
      const column = showSubmissionColumn.value && sourceColumn.frozen
        ? { ...sourceColumn, frozenLeft: sourceColumn.frozenLeft + PRICE_SUBMISSION_COLUMN_WIDTH } : sourceColumn;
      if (!PRICE_MODIFICATION_VALUE_COLUMN_TYPES.has(column.type)) return [column];
      return [column, {
        ...column,
        key: `${column.key}.proposed`,
        label: `修改后${column.label}`,
        width: Math.max(column.width || 160, PRICE_MODIFICATION_VALUE_COLUMN_MIN_WIDTH),
        priceModificationSourceKey: column.key,
        frozen: false,
        frozenEdge: false,
      }];
    }));
    const productListPriceHeaderGroups = computed(() => {
      const groups = [];
      for (const column of priceModificationColumns.value) {
        const definition = PRICE_HEADER_GROUP_BY_COLUMN.get(column.priceModificationSourceKey || column.key);
        if (!definition) {
          groups.push({ kind: "standalone", key: column.key, column });
          continue;
        }
        const previous = groups[groups.length - 1];
        if (previous?.kind === "group" && previous.key === definition.key) {
          previous.columns.push(column);
        } else {
          groups.push({
            kind: "group",
            key: definition.key,
            label: definition.label,
            columns: [column],
          });
        }
      }
      return groups;
    });
    const productListPriceColumnDecorations = computed(() => {
      const positions = new Map();
      for (const column of priceModificationColumns.value) {
        const groupKey = PRICE_COLUMN_GROUP_KEY_BY_COLUMN.get(column.priceModificationSourceKey || column.key);
        if (!groupKey) continue;
        const groupColumns = positions.get(groupKey) || [];
        groupColumns.push(column.key);
        positions.set(groupKey, groupColumns);
      }
      return Object.fromEntries(
        [...positions.entries()].flatMap(([groupKey, columnKeys]) => columnKeys.map((columnKey, index) => [
          columnKey,
          [
            `price-modification-price-group-${groupKey}`,
            index === 0 ? "price-modification-price-group-start" : "",
            index === columnKeys.length - 1 ? "price-modification-price-group-end" : "",
          ].filter(Boolean).join(" "),
        ])),
      );
    });
    const productListPriceColumnClass = column => productListPriceColumnDecorations.value[column?.key] || "";
    const priceModificationTableMinWidth = computed(() => {
      const columnsWidth = priceModificationColumns.value.reduce((sum, column) => sum + Number(column.width || 160), 0);
      return `${context.PRODUCT_LIST_INDEX_COLUMN_WIDTH + (showSubmissionColumn.value ? PRICE_SUBMISSION_COLUMN_WIDTH : 0) + columnsWidth + (showOperation.value ? operationWidth.value : 0)}px`;
    });
    const priceModificationTableColspan = computed(() => priceModificationColumns.value.length + (showSubmissionColumn.value ? 1 : 0) + (showOperation.value ? 2 : 1));

    return {
      ...context,
      bomSelection,
      contextBomSaving: context.priceModificationInlineSaving,
      remarkItem, remarkAnchor, remarkCanEdit, hasRemarks, openRemarks, remarksSaved,
      showSubmissionColumn, validationSelection, submissionMarked, toggleReviewSelection, PRICE_SUBMISSION_COLUMN_WIDTH,
      releasePreview,
      catalogControls,
      showOperation,
      priceModificationInlineEditing: product => releasePreview.value ? props.releaseEditingProductId === product.id : context.priceModificationInlineEditing(product),
      priceModificationInlineSaving: computed(() => releasePreview.value ? props.releaseBusy : context.priceModificationInlineSaving.value || bomSelection.dirty.value || bomSelection.selecting.value),
      priceModificationProductCanEdit: product => releasePreview.value
        ? props.releaseEditable && product.canEdit !== false && !product.selectionNeedsRefresh && (props.releaseEditingProductId === null || props.releaseEditingProductId === product.id)
          && [...PRICE_RELEASE_EDITABLE_KEYS].some(key => context.productFieldEditable(`priceInfo.${key}`, product.productDomain))
        : context.priceModificationProductCanEdit(product),
      startPriceModificationInlineEdit: product => releasePreview.value ? emit("release-edit", product.id) : context.startPriceModificationInlineEdit(product),
      savePriceModificationInlineEdit: product => releasePreview.value ? emit("release-save") : context.savePriceModificationInlineEdit(product),
      cancelPriceModificationInlineEdit: () => releasePreview.value ? emit("release-cancel") : context.cancelPriceModificationInlineEdit(),
      resetPriceModificationInlineEdit: product => releasePreview.value ? emit("release-reset")
        : context.resetPriceModificationInlineEdit(product, props.bomOnly ? ["priceInfo.bomPrice"] : undefined),
      releaseFieldEditable: (product, column) => props.releaseEditable && props.releaseEditingProductId === product.id && column.priceModificationSourceKey
        && PRICE_RELEASE_EDITABLE_KEYS.has(column.priceModificationSourceKey.split(".").pop())
        && context.productFieldEditable(column.priceModificationSourceKey, product.productDomain),
      pagedProductRows: computed(() => releasePreview.value ? releaseRows.value : context.pagedProductRows.value),
      pagedProducts: computed(() => releasePreview.value ? releaseProducts.value : context.pagedProducts.value),
      priceModificationInlineFieldEditable: (product, key) => !releasePreview.value && context.priceModificationInlineFieldEditable(product, key),
      priceModificationCellDirection: direction,
      priceModificationInlineDisplayValue: displayValue,
      priceModificationCellTitle: (product, column) => !releasePreview.value ? context.priceModificationCellTitle(product, column)
        : cellChanged(product, column) ? `正式：${releaseValue(product, column) || '-'}；修改后：${displayValue(product, column)}` : displayValue(product, column),
      priceModificationColumns,
      productListPriceHeaderGroups,
      productListPriceColumnClass,
      priceModificationTableMinWidth,
      priceModificationTableColspan,
      PRICE_MODIFICATION_OPERATION_COLUMN_WIDTH: operationWidth,
    };
  },
};
</script>

<template>
  <div :data-product-view="releasePreview ? 'price-release' : 'price-modification'" class="min-h-0 min-w-0 flex flex-1 flex-col">
          <div v-if="!releasePreview && priceModificationPreviewEnabled" class="shrink-0 border-b border-slate-100 px-3 py-1.5 text-xs text-slate-500" role="status">
            交互预览 · 本视图操作仅在当前页面生效，刷新后重置
          </div>
          <div v-if="!releasePreview && priceModificationStatesError && !recycleMode" role="alert" class="flex shrink-0 items-center justify-between border-b border-red-100 bg-red-50 px-3 py-2 text-xs text-red-700">
            <span>{{ priceModificationStatesError }}</span>
            <button type="button" class="rounded border border-red-200 bg-white px-2 py-1 font-semibold disabled:opacity-50" :disabled="productListLoading" @click="loadProductListData(true)">重试</button>
          </div>
          <div v-if="recycleMode && (recycleLoading || recycleError)" class="shrink-0 border-b border-slate-100 px-3 py-2 text-xs font-semibold" :class="recycleError ? 'bg-red-50 text-red-600' : 'bg-blue-50 text-blue-600'">
            <span v-if="recycleLoading" class="inline-flex items-center gap-1.5"><Loader2 class="h-3.5 w-3.5 animate-spin" />正在加载{{ activeArchiveTargetMeta.recycleTitle }}</span>
            <span v-else>{{ recycleError }}</span>
          </div>
          <div
            class="crm-data-scroll product-table-drag-scroll product-list-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing"
            tabindex="0"
            role="region"
            :aria-label="releasePreview ? '发版价格表格，可左右滚动' : '价格修改表格，可左右滚动'"
            @keydown.left.self.prevent="$event.currentTarget.scrollBy({ left: -160 })"
            @keydown.right.self.prevent="$event.currentTarget.scrollBy({ left: 160 })"
            @pointerdown="startTableLongDrag"
            @scroll="hideProductParameterTooltip"
            @click.capture="captureTableLongDragClick"
          >
          <table :aria-label="releasePreview ? tableLabel : '产品价格修改'" class="visit-grid-table customer-list-table product-list-table price-modification-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" :style="{ minWidth: priceModificationTableMinWidth }">
            <colgroup>
              <col :style="{ width: `${PRODUCT_LIST_INDEX_COLUMN_WIDTH}px` }" />
              <col v-if="showSubmissionColumn" :style="{ width: `${PRICE_SUBMISSION_COLUMN_WIDTH}px` }" />
              <col v-for="column in priceModificationColumns" :key="`${column.key}-col`" :style="{ width: `${column.width || 160}px` }" />
              <col v-if="showOperation" :style="{ width: `${PRICE_MODIFICATION_OPERATION_COLUMN_WIDTH}px` }" />
            </colgroup>
            <thead class="sticky top-0 z-40 bg-white">
              <template v-if="productView === 'priceModification'">
                <tr class="price-modification-price-group-row">
                  <th scope="col" class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 text-center font-semibold" rowspan="2">序号</th>
                  <th v-if="showSubmissionColumn" scope="col" rowspan="2" data-column-key="reviewReady" :style="{ left: `${PRODUCT_LIST_INDEX_COLUMN_WIDTH}px` }" class="sticky z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2 text-center font-semibold">{{ bomOnly || validationSelection ? '选择' : '是否提交' }}</th>
                  <template v-for="header in productListPriceHeaderGroups" :key="`price-header-group-${header.key}`">
                    <th
                      v-if="header.kind === 'group'"
                      scope="colgroup"
                      :colspan="header.columns.length"
                      class="price-modification-price-group-header border-b border-r border-gray-100 bg-gray-50 px-2 text-center font-bold"
                      :class="`price-modification-price-group-${header.key}`"
                    >
                      {{ header.label }}
                    </th>
                    <th
                      v-else
                      scope="col"
                      rowspan="2"
                      class="price-modification-price-standalone-header whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 font-semibold"
                      :class="[
                        productListPriceColumnClass(header.column),
                        header.column.align === 'right' ? 'text-right' : 'text-center',
                        header.column.frozen ? 'sticky z-40' : '',
                        header.column.frozenEdge ? 'border-r border-slate-300' : '',
                      ]"
                      :style="header.column.frozen ? { left: `${header.column.frozenLeft}px` } : undefined"
                    >
                      <div>{{ header.column.label }}</div>
                      <div v-if="catalogControls && header.column.filter === 'name'" class="product-table-search-filter mt-1" :class="{ 'is-active': productFilters.name }">
                        <input v-model.trim="productFilters.name" class="product-table-search-input" placeholder="搜索名称" :disabled="(Boolean(priceModificationEditingProductId) || releaseEditingProductId !== null || priceModificationInlineSaving || productListLoading)" />
                        <button v-if="productFilters.name" type="button" class="crm-filter-clear product-table-filter-clear" :disabled="(Boolean(priceModificationEditingProductId) || releaseEditingProductId !== null || priceModificationInlineSaving || productListLoading)" @click.stop="clearProductFilter('name')">×</button>
                      </div>
                      <div v-else-if="catalogControls && header.column.filter === 'model'" class="product-table-search-filter mt-1" :class="{ 'is-active': productFilters.model }">
                        <input v-model.trim="productFilters.model" class="product-table-search-input" placeholder="搜索型号" :disabled="(Boolean(priceModificationEditingProductId) || releaseEditingProductId !== null || priceModificationInlineSaving || productListLoading)" />
                        <button v-if="productFilters.model" type="button" class="crm-filter-clear product-table-filter-clear" :disabled="(Boolean(priceModificationEditingProductId) || releaseEditingProductId !== null || priceModificationInlineSaving || productListLoading)" @click.stop="clearProductFilter('model')">×</button>
                      </div>
                      <div v-else-if="catalogControls && header.column.filter === 'code'" class="product-table-search-filter mt-1" :class="{ 'is-active': productFilters.code }">
                        <input v-model.trim="productFilters.code" class="product-table-search-input" placeholder="搜索代码" :disabled="(Boolean(priceModificationEditingProductId) || releaseEditingProductId !== null || priceModificationInlineSaving || productListLoading)" />
                        <button v-if="productFilters.code" type="button" class="crm-filter-clear product-table-filter-clear" :disabled="(Boolean(priceModificationEditingProductId) || releaseEditingProductId !== null || priceModificationInlineSaving || productListLoading)" @click.stop="clearProductFilter('code')">×</button>
                      </div>
                      <div v-else-if="catalogControls && header.column.filter === 'levelTwo'" class="product-table-filter relative mt-1" data-product-table-filter-surface data-product-table-filter-key="levelTwo" @mousedown.stop @click.stop>
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('levelTwo')" :disabled="(Boolean(priceModificationEditingProductId) || releaseEditingProductId !== null || priceModificationInlineSaving || productListLoading)" @click="toggleProductTableFilter('levelTwo')">
                          <span class="crm-filter-value">{{ productTableFilterLabel('levelTwo', '一级') }}</span>
                          <span v-if="productFilters.levelTwo" class="crm-filter-clear" @click.stop="clearProductTableFilter('levelTwo')">×</span>
                        </button>
                        <div v-if="productTableFilterOpen === 'levelTwo'" class="crm-filter-menu product-table-filter-menu w-full min-w-[138px]">
                          <button v-for="option in productTableFilteredLevelTwoOptions" :key="option" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': productFilters.levelTwo === option }" :title="option" @click="selectProductTableFilter('levelTwo', option)">
                            <span class="truncate">{{ option }}</span>
                          </button>
                          <div v-if="!productTableFilteredLevelTwoOptions.length" class="crm-filter-empty">{{ productTableFilterEmptyText('levelTwo') }}</div>
                        </div>
                      </div>
                      <div v-else-if="catalogControls && header.column.filter === 'category'" class="product-table-filter relative mt-1" data-product-table-filter-surface data-product-table-filter-key="category" @mousedown.stop @click.stop>
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('category')" :disabled="(Boolean(priceModificationEditingProductId) || releaseEditingProductId !== null || priceModificationInlineSaving || productListLoading) || !productFilters.levelTwo" @click="toggleProductTableFilter('category')">
                          <span class="crm-filter-value">{{ productTableFilterLabel('category', '二级') }}</span>
                          <span v-if="productFilters.category" class="crm-filter-clear" @click.stop="clearProductTableFilter('category')">×</span>
                        </button>
                        <div v-if="productTableFilterOpen === 'category'" class="crm-filter-menu product-table-filter-menu w-full min-w-[138px]">
                          <button v-for="option in productTableFilteredCategoryOptions" :key="option" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': productFilters.category === option }" :title="option" @click="selectProductTableFilter('category', option)">
                            <span class="truncate">{{ option }}</span>
                          </button>
                          <div v-if="!productTableFilteredCategoryOptions.length" class="crm-filter-empty">{{ productTableFilterEmptyText('category') }}</div>
                        </div>
                      </div>
                      <div v-else-if="catalogControls && header.column.filter === 'levelFour'" class="product-table-filter relative mt-1" data-product-table-filter-surface data-product-table-filter-key="levelFour" @mousedown.stop @click.stop>
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('levelFour')" :disabled="(Boolean(priceModificationEditingProductId) || releaseEditingProductId !== null || priceModificationInlineSaving || productListLoading) || !productFilters.category" @click="toggleProductTableFilter('levelFour')">
                          <span class="crm-filter-value">{{ productTableFilterLabel('levelFour', '三级') }}</span>
                          <span v-if="productFilters.levelFour" class="crm-filter-clear" @click.stop="clearProductTableFilter('levelFour')">×</span>
                        </button>
                        <div v-if="productTableFilterOpen === 'levelFour'" class="crm-filter-menu product-table-filter-menu w-full min-w-[138px]">
                          <button v-for="option in productTableFilteredFourthCategoryOptions" :key="option" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': productFilters.levelFour === option }" :title="option" @click="selectProductTableFilter('levelFour', option)">
                            <span class="truncate">{{ option }}</span>
                          </button>
                          <div v-if="!productTableFilteredFourthCategoryOptions.length" class="crm-filter-empty">{{ productTableFilterEmptyText('levelFour') }}</div>
                        </div>
                      </div>
                      <div v-else-if="catalogControls && header.column.filter === 'status'" class="product-table-filter relative mt-1" data-product-table-filter-surface data-product-table-filter-key="status" @mousedown.stop @click.stop>
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('status')" :disabled="(Boolean(priceModificationEditingProductId) || releaseEditingProductId !== null || priceModificationInlineSaving || productListLoading)" @click="toggleProductTableFilter('status')">
                          <span class="crm-filter-value">{{ productTableFilterLabel('status', '生命周期') }}</span>
                          <span v-if="productLifecycleFilterCanReset()" class="crm-filter-clear" @click.stop="clearProductTableFilter('status')">×</span>
                        </button>
                        <div v-if="productTableFilterOpen === 'status'" class="crm-filter-menu product-table-filter-menu product-lifecycle-filter-menu w-full min-w-[136px]">
                          <button type="button" class="crm-filter-option product-lifecycle-filter-option justify-between gap-2" :class="{ 'is-selected': productLifecycleFilterIsAllSelected() }" @click="selectAllProductLifecycleFilters">
                            <span>全部</span>
                            <Check v-if="productLifecycleFilterIsAllSelected()" class="h-3 w-3" />
                          </button>
                          <button v-for="option in productTableFilteredStatusOptions" :key="option" type="button" class="crm-filter-option product-lifecycle-filter-option justify-between gap-2" :class="{ 'is-selected': productLifecycleFilterOptionSelected(option) }" @click="toggleProductLifecycleFilter(option)">
                            <span>{{ option }}</span>
                            <Check v-if="productLifecycleFilterOptionSelected(option)" class="h-3 w-3" />
                          </button>
                          <div v-if="!productTableFilteredStatusOptions.length" class="crm-filter-empty">{{ productTableFilterEmptyText('status') }}</div>
                        </div>
                      </div>
                    </th>
                  </template>
                  <th
                    v-if="showOperation"
                    scope="col"
                    rowspan="2"
                    class="price-modification-operation-head sticky right-0 top-0 z-50 whitespace-nowrap border-b border-l border-slate-200 bg-gray-50 px-2 text-center font-semibold shadow-[-5px_0_12px_-7px_rgba(15,23,42,0.45)]"
                  >
                    操作
                  </th>
                </tr>
                <tr class="price-modification-price-subheader-row">
                  <template v-for="header in productListPriceHeaderGroups" :key="`price-header-subgroup-${header.key}`">
                    <template v-if="header.kind === 'group'">
                      <th
                        v-for="column in header.columns"
                        scope="col"
                        :key="`${column.key}-price-subheader`"
                        class="whitespace-normal border-b border-r border-gray-100 bg-white px-2.5 py-1 text-center font-semibold"
                        :class="[
                          productListPriceColumnClass(column),
                          column.frozen ? 'sticky z-40' : '',
                          column.frozenEdge ? 'border-r border-slate-300' : '',
                        ]"
                        :style="column.frozen ? { left: `${column.frozenLeft}px` } : undefined"
                      >
                        {{ column.label }}
                      </th>
                    </template>
                  </template>
                </tr>
              </template>
            </thead>
            <tbody>
              <tr
                v-for="row in pagedProductRows"
                :key="row.product.id"
                class="customer-list-row group"
                :class="{ 'cursor-pointer': !releasePreview, 'price-modification-row-editing': priceModificationInlineEditing(row.product) }"
                @click="!releasePreview && (hideProductParameterTooltip(), openProductDrawer(row.product))"
              >
                <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 group-hover:bg-blue-50/40">{{ row.rowNumber }}</td>
                <td v-if="showSubmissionColumn" data-column-key="reviewReady" :style="{ left: `${PRODUCT_LIST_INDEX_COLUMN_WIDTH}px` }" class="sticky z-20 whitespace-nowrap border-r border-gray-50 bg-white px-2 py-2 text-center group-hover:bg-blue-50/40">
                  <input v-if="bomOnly" type="checkbox" :checked="bomSelection.selected(row.product)" :aria-label="`选择${row.product.shortName || row.product.name || row.product.model}提交BOM修改`" class="h-4 w-4 cursor-pointer rounded border-slate-300 bg-slate-100 accent-blue-600 disabled:cursor-not-allowed disabled:opacity-50" :disabled="bomSelection.selecting.value || contextBomSaving || !bomSelection.editable(row.product)" @pointerdown.stop @click.stop @change="bomSelection.toggle(row.product, $event)" />
                  <input v-else-if="validationSelection" type="checkbox" :checked="submissionMarked(row.product)" :aria-label="`选择${row.product.shortName || row.product.name || row.product.model}提交价格审核`" class="h-4 w-4 cursor-pointer rounded border-slate-300 bg-slate-100 accent-blue-600 disabled:cursor-not-allowed disabled:opacity-50" :disabled="priceModificationInlineSaving || !priceModificationProductCanEdit(row.product) || releaseEditingProductId !== null || Boolean(priceModificationEditingProductId)" @pointerdown.stop @click.stop @change="toggleReviewSelection(row.product, $event)" />
                  <span v-else-if="submissionMarked(row.product)" title="已标记，等待统一提交" class="inline-flex items-center rounded-full border border-blue-200 bg-blue-50 px-2 py-0.5 text-xs font-semibold text-blue-700">提交</span>
                </td>
                <td
                  v-for="column in priceModificationColumns"
                  :key="`${row.product.id}-${column.key}`"
                  :data-column-key="column.key"
                  class="whitespace-normal break-words px-2.5 py-1.5"
                  :class="[
                    productListCellClass(column),
                    productView === 'priceModification' ? productListPriceColumnClass(column) : '',
                    column.frozen ? 'sticky z-20 bg-white group-hover:bg-blue-50/40' : '',
                    column.frozenEdge ? 'border-r border-slate-300' : '',
                  ]"
                  :style="column.frozen ? { left: `${column.frozenLeft}px` } : undefined"
                >
                  <div v-if="bomOnly && column.priceModificationSourceKey === 'priceInfo.bomPrice'" class="space-y-1" @pointerdown.stop @click.stop>
                    <input v-if="bomSelection.selected(row.product) && bomSelection.editable(row.product)" :value="bomSelection.value(row.product)" type="number" step="0.01" inputmode="decimal" :aria-label="`修改后BOM价格：${row.product.shortName || row.product.name || row.product.model}`" :aria-invalid="Boolean(bomSelection.error(row.product))" :aria-describedby="`bom-save-${row.product.id}`" :disabled="bomSelection.selecting.value" class="price-modification-inline-input h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-right font-mono text-xs text-slate-800 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100" @input="bomSelection.input(row.product, $event)" @keydown.enter.stop.prevent="bomSelection.flush()" />
                    <span v-else data-price-value>{{ priceModificationInlineDisplayValue(row.product, column) }}</span>
                    <div :id="`bom-save-${row.product.id}`" class="text-xs leading-5">
                      <template v-if="bomSelection.error(row.product)">
                        <p role="alert" class="text-red-600">{{ bomSelection.error(row.product) }}</p>
                        <div class="flex flex-wrap justify-end gap-x-2 text-blue-700">
                          <button v-if="bomSelection.selected(row.product) && bomSelection.editable(row.product)" type="button" :disabled="contextBomSaving || bomSelection.selecting.value" @click="bomSelection.retry(row.product)">{{ priceModificationState(row.product)?.sourceChanged ? '核对价格' : '重试保存' }}</button>
                          <button type="button" :disabled="contextBomSaving || bomSelection.selecting.value" @click="bomSelection.reload(row.product)">重新加载</button>
                          <button type="button" :disabled="contextBomSaving || bomSelection.selecting.value" @click="bomSelection.restore(row.product)">放弃修改</button>
                        </div>
                      </template>
                      <span v-else-if="bomSelection.rowState(row.product)?.status" role="status" class="text-slate-500">{{ bomSelection.rowState(row.product).status }}</span>
                    </div>
                  </div>
                  <div v-else-if="releasePreview && releaseFieldEditable(row.product, column)" class="flex items-center gap-1"
                    :class="{ 'text-emerald-700': priceModificationCellDirection(row.product, column) === 'up', 'text-orange-700': priceModificationCellDirection(row.product, column) === 'down' }">
                    <span v-if="priceModificationCellDirection(row.product, column)" role="img" :aria-label="priceModificationCellDirection(row.product, column) === 'up' ? '上升' : '下降'" class="font-bold">{{ priceModificationCellDirection(row.product, column) === 'up' ? '↑' : '↓' }}</span>
                    <input
                    :value="row.product.releaseAfter[column.priceModificationSourceKey.split('.').pop()] ?? ''"
                    type="number" step="0.01" inputmode="decimal"
                    class="price-modification-inline-input h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-right font-mono text-xs text-inherit outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                    :aria-label="`${releaseEditLabel}${row.product.shortName || row.product.name || row.product.id}${column.label}`"
                    :disabled="releaseBusy"
                    @pointerdown.stop @click.stop
                    @input="$emit('release-price-change', { productId: row.product.id, key: column.priceModificationSourceKey.split('.').pop(), value: $event.target.value })"
                  />
                  </div>
                  <input
                    v-else-if="column.priceModificationSourceKey && priceModificationInlineFieldEditable(row.product, column.priceModificationSourceKey)"
                    :value="priceModificationInlineInputValue(column.priceModificationSourceKey)"
                    type="number"
                    step="0.01"
                    inputmode="decimal"
                    class="price-modification-inline-input h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-right font-mono text-xs text-slate-800 outline-none transition-colors focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                    :aria-label="`编辑${column.label}`"
                    :disabled="priceModificationInlineSaving"
                    @pointerdown.stop
                    @click.stop
                    @input="setPriceModificationInlineValue(row.product, column.priceModificationSourceKey, $event)"
                    @keydown.enter.stop.prevent="savePriceModificationInlineEdit(row.product)"
                    @keydown.esc.stop.prevent="cancelPriceModificationInlineEdit"
                  />
                  <span v-else-if="column.type === 'image'" class="mx-auto flex h-10 w-10 items-center justify-center overflow-hidden rounded-md border border-slate-200 text-blue-600" :style="{ background: row.product.imageTone }">
                    <img v-if="row.imageSrc" :src="row.imageSrc" alt="" loading="lazy" decoding="async" class="h-full w-full object-cover" @error="handleProductListImageError(row.product)" />
                    <Package v-else class="h-5 w-5" />
                  </span>
                  <div
                    v-else-if="column.type === 'name'"
                    class="product-list-name-preview text-left"
                    :class="{ 'has-short-name': productListShortNameVisible && row.product.shortName }"
                  >
                    <div
                      :role="releasePreview ? undefined : 'button'"
                      :tabindex="releasePreview ? undefined : 0"
                      :aria-label="releasePreview ? undefined : `查看${row.product.shortName || row.product.name}详情`"
                      @keydown.enter.stop.prevent="!releasePreview && openProductDrawer(row.product)"
                      @keydown.space.stop.prevent="!releasePreview && openProductDrawer(row.product)"
                      class="product-list-primary-name text-[13px] font-semibold leading-5 text-blue-700"
                      :class="productListShortNameVisible && row.product.shortName ? 'truncate' : 'crm-line-clamp-2'"
                      :title="productListShortNameVisible && row.product.shortName ? row.product.shortName : row.cells[column.key]"
                    >{{ productListShortNameVisible && row.product.shortName ? row.product.shortName : (row.cells[column.key] || '-') }}</div>
                    <div
                      v-if="productListShortNameVisible && row.product.shortName"
                      class="product-list-secondary-name mt-0.5 truncate text-[11px] font-medium leading-4 text-slate-400"
                      :title="row.cells[column.key]"
                    >{{ row.cells[column.key] || '-' }}</div>
                  </div>
                  <span v-else-if="column.type === 'lifecycle'" class="inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-semibold" :class="row.lifecycleClass">{{ row.lifecycle || '-' }}</span>
                  <div
                    v-else-if="column.type === 'documents'"
                    class="flex max-h-9 flex-wrap items-center gap-x-2 gap-y-0.5 overflow-hidden text-left text-[12px] leading-4"
                  >
                    <template v-if="row.documentCells[column.key]?.length">
                      <template v-for="item in row.documentCells[column.key]" :key="`${row.product.id}-${column.key}-${item.key}`">
                        <a
                          v-if="item.available"
                          :href="item.value"
                          target="_blank"
                          rel="noopener noreferrer"
                          class="whitespace-nowrap font-medium text-blue-700 underline decoration-blue-200 underline-offset-2 hover:text-blue-800 hover:decoration-blue-500"
                          :title="`打开${item.label}`"
                          @pointerdown.stop
                          @click.stop
                        >{{ item.label }}</a>
                        <span
                          v-else
                          class="whitespace-nowrap"
                          :class="item.notProvided ? 'text-amber-600 line-through decoration-amber-300' : 'text-slate-400'"
                          :title="item.notProvided ? `${item.label}：不准备提供` : `${item.label}：暂无资料`"
                        >{{ item.label }}</span>
                      </template>
                    </template>
                    <span v-else>-</span>
                  </div>
                  <div
                    v-else-if="column.type === 'parameter'"
                    class="space-y-0.5 text-left text-[12px] leading-4"
                    @mouseenter="showProductParameterTooltip(row.product, column, $event)"
                    @mousemove="moveProductParameterTooltip($event)"
                    @mouseleave="hideProductParameterTooltip"
                  >
                    <template v-if="row.parameterCells[column.key]?.length">
                      <div
                        v-for="line in row.parameterCells[column.key]"
                        :key="`${row.product.id}-${column.key}-${line.id}`"
                        class="block max-w-full overflow-hidden text-ellipsis whitespace-nowrap"
                      >
                        <span
                          v-for="(segment, segmentIndex) in parameterSensitiveTextSegments(line.text)"
                          :key="`${row.product.id}-${column.key}-${line.id}-${segmentIndex}`"
                          :class="productParameterDiffClass(segment)"
                        >{{ segment.text }}</span>
                      </div>
                    </template>
                    <template v-else>-</template>
                  </div>
                  <div
                    v-else
                    class="crm-line-clamp-2 rounded px-1"
                    :class="{
                      'bg-emerald-50 text-emerald-700': priceModificationCellDirection(row.product, column) === 'up',
                      'bg-orange-50 text-orange-700': priceModificationCellDirection(row.product, column) === 'down',
                    }"
                    :title="priceModificationCellTitle(row.product, column)"
                  ><span
                    v-if="priceModificationCellDirection(row.product, column)"
                    class="mr-1 font-bold"
                    role="img"
                    :aria-label="priceModificationCellDirection(row.product, column) === 'up' ? '上升' : '下降'"
                  >{{ priceModificationCellDirection(row.product, column) === 'up' ? '↑' : '↓' }}</span><span data-price-value>{{ priceModificationInlineDisplayValue(row.product, column) }}</span></div>
                </td>
                <td
                  v-if="showOperation"
                  class="price-modification-operation-cell sticky right-0 z-30 border-b border-l border-slate-200 bg-white px-2 py-1.5 text-center shadow-[-5px_0_12px_-7px_rgba(15,23,42,0.45)]"
                  @pointerdown.stop
                  @click.stop
                >
                  <div class="flex items-center justify-center gap-1.5">
                  <div v-if="!bomOnly && priceModificationInlineEditing(row.product)" class="flex items-center justify-center gap-1.5">
                    <button
                      type="button"
                      class="inline-flex h-7 whitespace-nowrap min-w-[56px] items-center justify-center rounded-md bg-blue-600 px-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-wait disabled:bg-blue-300"
                      :disabled="priceModificationInlineSaving"
                      :aria-busy="priceModificationInlineSaving"
                      @click="savePriceModificationInlineEdit(row.product)"
                    >
                      保存
                    </button>
                    <button
                      type="button"
                      class="inline-flex h-7 whitespace-nowrap min-w-[56px] items-center justify-center rounded-md border border-slate-200 bg-white px-2 text-xs font-semibold text-slate-600 transition-colors hover:bg-slate-50 hover:text-slate-800 disabled:cursor-wait disabled:opacity-50"
                      :disabled="priceModificationInlineSaving"
                      @click="cancelPriceModificationInlineEdit"
                    >
                      取消
                    </button>
                    <button
                      type="button"
                      class="inline-flex h-7 whitespace-nowrap min-w-[56px] items-center justify-center rounded-md border border-slate-200 bg-white px-2 text-xs font-semibold text-slate-600 transition-colors hover:bg-slate-50 hover:text-slate-800 disabled:cursor-wait disabled:opacity-50"
                      :disabled="priceModificationInlineSaving"
                      :title="bomOnly ? '将修改后BOM价格恢复为原值，保存后保留重置结果' : '将本行可编辑的修改值恢复为原值，保存后保留重置结果'"
                      @click="resetPriceModificationInlineEdit(row.product)"
                    >
                      重置
                    </button>
                  </div>
                  <button v-if="!bomOnly && !validationSelection && reviewSelection && !priceModificationInlineEditing(row.product)" type="button" data-review-submit class="inline-flex h-7 whitespace-nowrap min-w-[64px] items-center justify-center rounded-md border px-2 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-50" :class="submissionMarked(row.product) ? 'border-red-200 bg-red-50 text-red-700 hover:border-red-300 hover:bg-red-100' : 'border-blue-200 bg-blue-50 text-blue-700 hover:border-blue-300 hover:bg-blue-100'" :title="submissionMarked(row.product) ? '取消本阶段提交标记，保留已保存的价格和备注' : '标记加入本阶段提交汇总，整理后统一交给下一阶段'" :disabled="priceModificationInlineSaving || !priceModificationProductCanEdit(row.product) || Boolean(releaseEditingProductId) || Boolean(priceModificationEditingProductId)" @click="$emit('review-select', row.product, submissionMarked(row.product) ? 'exclude' : 'include')">{{ submissionMarked(row.product) ? '取消提交' : '标记提交' }}</button>
                  <button
                    v-if="!bomOnly && !priceModificationInlineEditing(row.product) && (!releasePreview || releaseEditable || catalogMode)"
                    type="button"
                    class="inline-flex h-7 whitespace-nowrap min-w-[64px] items-center justify-center rounded-md border border-blue-200 bg-blue-50 px-2.5 text-xs font-semibold text-blue-700 transition-colors hover:border-blue-300 hover:bg-blue-100 disabled:cursor-not-allowed disabled:border-slate-200 disabled:bg-slate-100 disabled:text-slate-400"
                    :disabled="priceModificationInlineSaving || !priceModificationProductCanEdit(row.product)"
                    :title="priceModificationProductCanEdit(row.product) ? '编辑该产品价格' : (recycleMode ? '回收站产品不可编辑' : '当前账号没有可编辑的价格字段')"
                    @click="startPriceModificationInlineEdit(row.product)"
                  >
                    编辑
                  </button>
                  <button v-if="!priceModificationInlineEditing(row.product)" type="button" class="inline-flex h-7 whitespace-nowrap min-w-[64px] items-center justify-center rounded-md border px-2 text-xs font-semibold hover:border-blue-300 hover:text-blue-700 disabled:opacity-50" :class="hasRemarks(row.product) ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-slate-200 bg-white text-slate-600'" :title="remarkStage === 'approval' ? '查看价格修改和价格校验备注' : hasRemarks(row.product) ? '已有备注，点击查看' : '填写备注'" :disabled="priceModificationInlineSaving || row.product.selectionNeedsRefresh || Boolean(releaseEditingProductId) || Boolean(priceModificationEditingProductId)" aria-haspopup="dialog" :aria-expanded="remarkItem?.productId === row.product.id" @click="openRemarks(row.product, $event)">
                    备注
                  </button>
                  </div>
                </td>
              </tr>
              <tr v-if="!pagedProducts.length">
                <td :colspan="priceModificationTableColspan" class="px-4 py-16 text-center text-sm text-slate-400">{{ archiveLoading || productListLoading || recycleLoading ? '正在加载产品数据...' : (recycleMode ? '产品回收站暂无记录' : priceWorkflowSubmittedStage ? '暂无已标记提交的产品' : '暂无产品数据') }}</td>
              </tr>
            </tbody>
          </table>
          </div>

          <div v-if="catalogControls" class="product-list-pagination relative flex shrink-0 items-center justify-center rounded-b-lg border-t border-gray-100 bg-white px-4 py-2">
            <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">
              共 <span class="font-medium text-gray-700">{{ productListTotal }}</span> 条 · 每页 {{ PRODUCT_PAGE_SIZE }} 条
            </div>
            <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
              <button
                type="button"
                class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40"
                :disabled="productListPage <= 1 || priceModificationInlineSaving || productListLoading"
                @click="setProductListPage(productListPage - 1)"
              >
                上一页
              </button>
              <template v-for="(page, index) in pageNumbers(productListTotalPages, productListPage)" :key="`${page}-${index}`">
                <span v-if="page === '...'" class="px-1.5 py-1 text-xs text-gray-400">...</span>
                <button
                  v-else
                  type="button"
                  class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all"
                  :class="page === productListPage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-gray-200/50' : 'text-gray-600 hover:bg-white hover:text-blue-600'"
                  :disabled="priceModificationInlineSaving || productListLoading"
                  @click="setProductListPage(page)"
                >
                  {{ page }}
                </button>
              </template>
              <button
                type="button"
                class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40"
                :disabled="productListPage >= productListTotalPages || priceModificationInlineSaving || productListLoading"
                @click="setProductListPage(productListPage + 1)"
              >
                下一页
              </button>
            </div>
          </div>
  </div>
  <PriceRemarksPopover v-if="remarkItem && remarkStage === 'approval'" :key="remarkItem.productId" :item="remarkItem" :anchor="remarkAnchor" @close="remarkItem = null" />
  <PriceRemarks v-else-if="remarkItem" :key="`${remarkStage}-${remarkItem.productId}`" :item="remarkItem" :anchor="remarkAnchor" :stage="remarkStage" :can-edit="remarkCanEdit" @close="remarkItem = null" @saved="remarksSaved" />
</template>

<style scoped>
.price-modification-table .price-modification-price-group-row th {
  background: linear-gradient(180deg, #f8fafc 0%, #eef3f8 100%);
  color: #1f2937;
  font-size: 12px;
  line-height: 1.25;
  padding: 6px 8px;
  text-align: center;
  vertical-align: middle;
}

.price-modification-table .price-modification-price-group-row .price-modification-price-standalone-header {
  vertical-align: top;
}

.price-modification-table .price-modification-price-subheader-row th {
  background: #fbfdff;
  color: #475569;
  font-size: 12px;
  line-height: 1.25;
  padding: 5px 8px;
  overflow: visible;
  text-align: center;
  vertical-align: middle;
}

/* Keep price groups readable across the full numeric area, not just in the header. */
.price-modification-table .price-modification-price-group-bom {
  --price-group-header: #e2e8f0;
  --price-group-subheader: #f8fafc;
  --price-group-body: #fbfcfe;
  --price-group-hover: #f1f5f9;
  --price-group-border: #94a3b8;
}

.price-modification-table .price-modification-price-group-a0 {
  --price-group-header: #dbeafe;
  --price-group-subheader: #eff6ff;
  --price-group-body: #f8fbff;
  --price-group-hover: #e7f1ff;
  --price-group-border: #93c5fd;
}

.price-modification-table .price-modification-price-group-a1 {
  --price-group-header: #d1fae5;
  --price-group-subheader: #ecfdf5;
  --price-group-body: #f5fcf8;
  --price-group-hover: #e4f8ee;
  --price-group-border: #86efac;
}

.price-modification-table .price-modification-price-group-gross-margin {
  --price-group-header: #e2e8f0;
  --price-group-subheader: #f8fafc;
  --price-group-body: #fbfcfe;
  --price-group-hover: #f1f5f9;
  --price-group-border: #94a3b8;
}

.price-modification-table .price-modification-price-group-salesperson {
  --price-group-header: #fce7f3;
  --price-group-subheader: #fdf2f8;
  --price-group-body: #fff8fc;
  --price-group-hover: #fcebf5;
  --price-group-border: #f9a8d4;
}

.price-modification-table .price-modification-price-group-dealer {
  --price-group-header: #fef3c7;
  --price-group-subheader: #fffbeb;
  --price-group-body: #fffdf6;
  --price-group-hover: #fff7df;
  --price-group-border: #fbbf24;
}

.price-modification-table .price-modification-price-group-market {
  --price-group-header: #cffafe;
  --price-group-subheader: #ecfeff;
  --price-group-body: #f5fdff;
  --price-group-hover: #e2f9fc;
  --price-group-border: #67e8f9;
}

.price-modification-table .price-modification-price-group-header {
  background: var(--price-group-header) !important;
  border-left: 2px solid var(--price-group-border) !important;
  border-right: 2px solid var(--price-group-border) !important;
  color: #1e293b;
}

.price-modification-table .price-modification-price-group-row .price-modification-price-standalone-header[class*="price-modification-price-group-"] {
  background: var(--price-group-header) !important;
}

.price-modification-table .price-modification-price-subheader-row th[class*="price-modification-price-group-"] {
  background: var(--price-group-subheader) !important;
}

.price-modification-table .price-modification-price-group-start {
  border-left: 2px solid var(--price-group-border) !important;
}

.price-modification-table .price-modification-price-group-end {
  border-right: 2px solid var(--price-group-border) !important;
}

.price-modification-table .customer-list-row > td[class*="price-modification-price-group-"] {
  background: var(--price-group-body) !important;
  font-variant-numeric: tabular-nums;
}

.price-modification-table .customer-list-row:hover > td[class*="price-modification-price-group-"] {
  background: var(--price-group-hover) !important;
}

</style>
