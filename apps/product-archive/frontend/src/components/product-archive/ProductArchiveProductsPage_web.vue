<script>
import { computed } from "vue";
import {
  Check,
  Copy,
  Edit3,
  GripVertical,
  Loader2,
  Package,
  Plus,
  Save,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from "@lucide/vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";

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
  ...PRICE_HEADER_GROUP_DEFINITIONS.flatMap(group => group.columnKeys.map(key => [key, group.key])),
]);

export default {
  name: "ProductArchiveProductsPage",
  components: {
    Check,
    Copy,
    Edit3,
    GripVertical,
    Loader2,
    Package,
    Plus,
    Save,
    Search,
    ShieldCheck,
    Trash2,
    X,
  },
  setup() {
    const context = useProductArchiveWorkspaceContext();
    const productListPriceHeaderGroups = computed(() => {
      const groups = [];
      for (const column of context.productListColumns.value || []) {
        const definition = PRICE_HEADER_GROUP_BY_COLUMN.get(column.key);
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
      for (const column of context.productListColumns.value || []) {
        const groupKey = PRICE_COLUMN_GROUP_KEY_BY_COLUMN.get(column.key);
        if (!groupKey) continue;
        const groupColumns = positions.get(groupKey) || [];
        groupColumns.push(column.key);
        positions.set(groupKey, groupColumns);
      }
      return Object.fromEntries(
        [...positions.entries()].flatMap(([groupKey, columnKeys]) => columnKeys.map((columnKey, index) => [
          columnKey,
          [
            `product-list-price-group-${groupKey}`,
            index === 0 ? "product-list-price-group-start" : "",
            index === columnKeys.length - 1 ? "product-list-price-group-end" : "",
          ].filter(Boolean).join(" "),
        ])),
      );
    });
    const productListPriceColumnClass = column => productListPriceColumnDecorations.value[column?.key] || "";

    return {
      ...context,
      productListPriceHeaderGroups,
      productListPriceColumnClass,
      Check,
      Copy,
      Edit3,
      GripVertical,
      Loader2,
      Package,
      Plus,
      Save,
      Search,
      ShieldCheck,
      Trash2,
      X,
    };
  },
};
</script>

<template>
  <div class="min-h-0 flex flex-1 flex-col">
          <p v-if="['developmentVersions', 'developmentMaterials'].includes(productView) && !productMaterialFilesSupported" role="status" class="shrink-0 border-b border-blue-100 bg-blue-50 px-3 py-2 text-xs text-blue-700">{{ productView === 'developmentMaterials' ? '开发资料' : '测试文件' }}附件功能待正式发布后启用。</p>
          <div v-if="recycleMode && (recycleLoading || recycleError)" class="shrink-0 border-b border-slate-100 px-3 py-2 text-xs font-semibold" :class="recycleError ? 'bg-red-50 text-red-600' : 'bg-blue-50 text-blue-600'">
            <span v-if="recycleLoading" class="inline-flex items-center gap-1.5"><Loader2 class="h-3.5 w-3.5 animate-spin" />正在加载{{ activeArchiveTargetMeta.recycleTitle }}</span>
            <span v-else>{{ recycleError }}</span>
          </div>
          <div
            class="crm-data-scroll product-table-drag-scroll product-list-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing"
            @pointerdown="startTableLongDrag"
            @scroll="hideProductParameterTooltip"
            @click.capture="captureTableLongDragClick"
          >
          <table class="visit-grid-table customer-list-table product-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" :style="{ minWidth: productListTableMinWidth }">
            <colgroup>
              <col :style="{ width: `${PRODUCT_LIST_INDEX_COLUMN_WIDTH}px` }" />
              <col v-for="column in productListColumns" :key="`${column.key}-col`" :style="{ width: `${column.width || 160}px` }" />
            </colgroup>
            <thead class="sticky top-0 z-30 bg-white">
              <template v-if="productView === 'prices'">
                <tr class="product-list-price-group-row">
                  <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 text-center font-semibold" rowspan="2">序号</th>
                  <template v-for="header in productListPriceHeaderGroups" :key="`price-header-group-${header.key}`">
                    <th
                      v-if="header.kind === 'group'"
                      :colspan="header.columns.length"
                      class="product-list-price-group-header border-b border-r border-gray-100 bg-gray-50 px-2 text-center font-bold"
                      :class="`product-list-price-group-${header.key}`"
                    >
                      {{ header.label }}
                    </th>
                    <th
                      v-else
                      rowspan="2"
                      class="product-list-price-standalone-header whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 font-semibold"
                      :class="[
                        productListPriceColumnClass(header.column),
                        header.column.align === 'right' ? 'text-right' : 'text-center',
                        header.column.frozen ? 'sticky z-40' : '',
                        header.column.frozenEdge ? 'border-r border-slate-300' : '',
                      ]"
                      :style="header.column.frozen ? { left: `${header.column.frozenLeft}px` } : undefined"
                    >
                      <div>{{ header.column.label }}</div>
                      <div v-if="header.column.filter === 'name'" class="product-table-search-filter mt-1" :class="{ 'is-active': productFilters.name }">
                        <input v-model.trim="productFilters.name" class="product-table-search-input" placeholder="搜索名称" />
                        <button v-if="productFilters.name" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearProductFilter('name')">×</button>
                      </div>
                      <div v-else-if="header.column.filter === 'model'" class="product-table-search-filter mt-1" :class="{ 'is-active': productFilters.model }">
                        <input v-model.trim="productFilters.model" class="product-table-search-input" placeholder="搜索型号" />
                        <button v-if="productFilters.model" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearProductFilter('model')">×</button>
                      </div>
                      <div v-else-if="header.column.filter === 'code'" class="product-table-search-filter mt-1" :class="{ 'is-active': productFilters.code }">
                        <input v-model.trim="productFilters.code" class="product-table-search-input" placeholder="搜索代码" />
                        <button v-if="productFilters.code" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearProductFilter('code')">×</button>
                      </div>
                      <div v-else-if="header.column.filter === 'levelTwo'" class="product-table-filter relative mt-1" data-product-table-filter-surface data-product-table-filter-key="levelTwo" @mousedown.stop @click.stop>
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('levelTwo')" @click="toggleProductTableFilter('levelTwo')">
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
                      <div v-else-if="header.column.filter === 'category'" class="product-table-filter relative mt-1" data-product-table-filter-surface data-product-table-filter-key="category" @mousedown.stop @click.stop>
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('category')" :disabled="!productFilters.levelTwo" @click="toggleProductTableFilter('category')">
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
                      <div v-else-if="header.column.filter === 'levelFour'" class="product-table-filter relative mt-1" data-product-table-filter-surface data-product-table-filter-key="levelFour" @mousedown.stop @click.stop>
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('levelFour')" :disabled="!productFilters.category" @click="toggleProductTableFilter('levelFour')">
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
                      <div v-else-if="header.column.filter === 'status'" class="product-table-filter relative mt-1" data-product-table-filter-surface data-product-table-filter-key="status" @mousedown.stop @click.stop>
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('status')" @click="toggleProductTableFilter('status')">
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
                </tr>
                <tr class="product-list-price-subheader-row">
                  <template v-for="header in productListPriceHeaderGroups" :key="`price-header-subgroup-${header.key}`">
                    <template v-if="header.kind === 'group'">
                      <th
                        v-for="column in header.columns"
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
              <template v-else>
                <tr>
                  <th scope="col" class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold">序号</th>
                  <th
                    v-for="column in productListColumns"
                    :key="`${column.key}-head`"
                    scope="col"
                    class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold"
                    :class="[
                      column.align === 'right' ? 'text-right' : 'text-center',
                      column.frozen ? 'sticky z-40' : '',
                      column.frozenEdge ? 'border-r border-slate-300' : '',
                    ]"
                    :style="column.frozen ? { left: `${column.frozenLeft}px` } : undefined"
                  >
                    {{ column.label }}
                  </th>
                </tr>
                <tr v-if="!desktopProductListReadonly || productListColumns.some(column => column.filter)">
                  <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 text-center"></th>
                  <th
                    v-for="column in productListColumns"
                    :key="`${column.key}-filter`"
                    class="border-b border-r border-gray-100 bg-white px-2.5 py-1"
                    :class="[
                      column.frozen ? 'sticky z-40' : '',
                      column.frozenEdge ? 'border-r border-slate-300' : '',
                    ]"
                    :style="column.frozen ? { left: `${column.frozenLeft}px` } : undefined"
                  >
                    <div v-if="column.filter === 'name'" class="product-table-search-filter" :class="{ 'is-active': productFilters.name }">
                      <input v-model.trim="productFilters.name" class="product-table-search-input" placeholder="搜索名称" />
                      <button v-if="productFilters.name" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearProductFilter('name')">×</button>
                    </div>
                    <div v-else-if="column.filter === 'model'" class="product-table-search-filter" :class="{ 'is-active': productFilters.model }">
                      <input v-model.trim="productFilters.model" class="product-table-search-input" placeholder="搜索型号" />
                      <button v-if="productFilters.model" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearProductFilter('model')">×</button>
                    </div>
                    <div v-else-if="column.filter === 'code'" class="product-table-search-filter" :class="{ 'is-active': productFilters.code }">
                      <input v-model.trim="productFilters.code" class="product-table-search-input" placeholder="搜索代码" />
                      <button v-if="productFilters.code" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearProductFilter('code')">×</button>
                    </div>
                    <div v-else-if="column.filter === 'parameter'" class="product-table-search-filter" :class="{ 'is-active': productFilters.parameter }">
                      <input v-model.trim="productFilters.parameter" class="product-table-search-input" placeholder="搜索参数" />
                      <button v-if="productFilters.parameter" type="button" class="crm-filter-clear product-table-filter-clear" @click.stop="clearProductFilter('parameter')">×</button>
                    </div>
                    <div v-else-if="column.filter === 'levelTwo'" class="product-table-filter relative" data-product-table-filter-surface data-product-table-filter-key="levelTwo" @mousedown.stop @click.stop>
                      <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('levelTwo')" @click="toggleProductTableFilter('levelTwo')">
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
                    <div v-else-if="column.filter === 'category'" class="product-table-filter relative" data-product-table-filter-surface data-product-table-filter-key="category" @mousedown.stop @click.stop>
                      <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('category')" :disabled="productListCategoryFilterDisabled('category')" @click="toggleProductTableFilter('category')">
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
                    <div v-else-if="column.filter === 'levelFour'" class="product-table-filter relative" data-product-table-filter-surface data-product-table-filter-key="levelFour" @mousedown.stop @click.stop>
                      <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('levelFour')" :disabled="productListCategoryFilterDisabled('levelFour')" @click="toggleProductTableFilter('levelFour')">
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
                    <div v-else-if="column.filter === 'status'" class="product-table-filter relative" data-product-table-filter-surface data-product-table-filter-key="status" @mousedown.stop @click.stop>
                      <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('status')" @click="toggleProductTableFilter('status')">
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
                </tr>
              </template>
            </thead>
            <tbody>
              <tr v-for="row in pagedProductRows" :key="row.product.id" class="customer-list-row group cursor-pointer" @click="hideProductParameterTooltip(); openProductDrawer(row.product)">
                <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 group-hover:bg-blue-50/40">
                  <button
                    v-if="desktopProductListReadonly"
                    type="button"
                    :aria-label="`查看第 ${row.rowNumber} 行产品详情`"
                    class="inline-flex h-7 min-w-7 items-center justify-center rounded text-slate-600 hover:bg-blue-100 hover:text-blue-700 focus-visible:outline-blue-600"
                    @click.stop="hideProductParameterTooltip(); openProductDrawer(row.product)"
                  >{{ row.rowNumber }}</button>
                  <template v-else>{{ row.rowNumber }}</template>
                </td>
                <td
                  v-for="column in productListColumns"
                  :key="`${row.product.id}-${column.key}`"
                  class="whitespace-normal break-words px-2.5 py-1.5"
                  :class="[
                    productListCellClass(column),
                    productView === 'prices' ? productListPriceColumnClass(column) : '',
                    column.frozen ? 'sticky z-20 bg-white group-hover:bg-blue-50/40' : '',
                    column.frozenEdge ? 'border-r border-slate-300' : '',
                  ]"
                  :style="column.frozen ? { left: `${column.frozenLeft}px` } : undefined"
                >
                  <span v-if="column.type === 'image'" class="mx-auto flex h-10 w-10 items-center justify-center overflow-hidden rounded-md border border-slate-200 text-blue-600" :style="{ background: row.product.imageTone }">
                    <img v-if="row.imageSrc" :src="row.imageSrc" alt="" loading="lazy" decoding="async" class="h-full w-full object-cover" @error="handleProductListImageError(row.product)" />
                    <Package v-else class="h-5 w-5" />
                  </span>
                  <span v-else-if="column.type === 'detailImage'" class="relative mx-auto flex h-10 w-10 items-center justify-center overflow-hidden rounded-md border border-slate-200 bg-slate-50 text-slate-400">
                    <Package class="h-4 w-4" />
                    <img
                      v-if="row.cells[column.key]"
                      :src="row.cells[column.key]"
                      :alt="column.label"
                      loading="lazy"
                      decoding="async"
                      class="absolute inset-0 h-full w-full object-cover"
                      @error="$event.currentTarget.classList.add('hidden')"
                    />
                  </span>
                  <div
                    v-else-if="column.type === 'name'"
                    class="product-list-name-preview text-left"
                    :class="{ 'has-short-name': row.shortName }"
                  >
                    <div
                      class="product-list-primary-name text-[13px] font-semibold leading-5 text-blue-700"
                      :class="row.shortName ? 'truncate' : 'crm-line-clamp-2'"
                      :title="row.shortName || row.cells[column.key]"
                    >{{ row.shortName || row.cells[column.key] || '-' }}</div>
                    <div
                      v-if="row.shortName"
                      class="product-list-secondary-name mt-0.5 truncate text-[11px] font-medium leading-4 text-slate-400"
                      :title="row.cells[column.key]"
                    >{{ row.cells[column.key] || '-' }}</div>
                  </div>
                  <span v-else-if="column.type === 'lifecycle'" class="inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-semibold" :class="row.lifecycleClass">{{ row.lifecycle || '-' }}</span>
                  <div v-else-if="column.type === 'optionalGroup'" class="min-w-0 text-left text-xs leading-5" :title="row.optionalGroups[column.groupIndex]?.description || ''">
                    <span v-if="!row.optionalVisible && column.groupIndex === 0" class="text-slate-400">无权限</span>
                    <template v-else-if="row.optionalGroups[column.groupIndex]">
                      <div class="flex flex-wrap items-baseline gap-x-1.5 font-semibold text-slate-700">
                        <span class="break-words">{{ row.optionalGroups[column.groupIndex].name }}</span>
                        <span class="font-normal text-slate-400">{{ row.optionalGroups[column.groupIndex].mode }} · {{ row.optionalGroups[column.groupIndex].required ? '必选' : '可选' }}</span>
                      </div>
                      <div v-for="(item, itemIndex) in row.optionalGroups[column.groupIndex].items" :key="itemIndex" class="flex min-w-0 items-start justify-between gap-2 border-t border-slate-100 py-0.5 text-slate-600">
                        <span class="min-w-0 break-words">{{ item.label }}</span>
                        <span class="shrink-0 tabular-nums text-slate-500">×{{ item.quantity }}</span>
                      </div>
                      <div v-if="!row.optionalGroups[column.groupIndex].items.length" class="text-slate-400">未绑定产品</div>
                    </template>
                    <span v-else-if="!row.optionalGroups.length && column.groupIndex === 0" class="text-slate-400">未设置</span>
                  </div>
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
                  <div v-else-if="column.type === 'versionBranch'" class="text-center">
                    <template v-if="row.cells[column.key] && !recycleMode">
                      <button
                        v-if="developmentVersionState(row.product.id, column.kind) === 'error'"
                        type="button"
                        class="text-xs text-amber-700 hover:underline"
                        :aria-label="`重新读取${row.actionLabel}的${column.label}状态`"
                        @pointerdown.stop
                        @click.stop="retryDevelopmentVersionAvailability(row.product.id)"
                      >读取失败，重试</button>
                      <button
                        v-else
                        type="button"
                        class="text-xs font-medium text-blue-600 hover:underline disabled:cursor-default disabled:text-slate-400 disabled:no-underline"
                        :disabled="developmentVersionState(row.product.id, column.kind) !== 'available'"
                        :title="developmentVersionState(row.product.id, column.kind) === 'empty' ? '暂无版本' : undefined"
                        :aria-label="`${developmentVersionState(row.product.id, column.kind) === 'empty' ? '暂无' : '查看'}${row.actionLabel}的${column.label}`"
                        @pointerdown.stop
                        @click.stop="openProductDevelopmentVersions(row.product, column.kind)"
                      >{{ developmentVersionState(row.product.id, column.kind) === 'loading' ? '读取中…' : '查看版本' }}</button>
                    </template>
                    <span v-else class="text-xs text-slate-400">—</span>
                  </div>
                  <div v-else-if="column.type === 'attachments'" class="text-center text-xs">
                    <button v-if="productFieldVisibleForProduct(row.product, column.key)" type="button" class="font-medium text-blue-600 hover:underline" :aria-label="`查看${row.actionLabel}的${column.label}`" @pointerdown.stop @click.stop="openProductMaterialFiles(row.product, column.key)">{{ (row.product[`${column.key}Summary`] || row.product[column.key] || []).length ? `${(row.product[`${column.key}Summary`] || row.product[column.key]).length} 个附件` : '暂无附件' }}</button>
                    <span v-else class="text-slate-400">—</span>
                  </div>
                  <div v-else-if="column.type === 'resource' || column.type === 'attachment'" class="min-w-0 text-center text-xs">
                    <a
                      v-if="row.resourceCells[column.key]?.available"
                      :href="row.resourceCells[column.key].value"
                      target="_blank"
                      rel="noopener noreferrer"
                      class="block truncate font-medium text-blue-700 underline decoration-blue-200 underline-offset-2 hover:text-blue-800 hover:decoration-blue-500"
                      :title="row.resourceCells[column.key].text"
                      @pointerdown.stop
                      @click.stop
                    >{{ row.resourceCells[column.key].text }}</a>
                    <span
                      v-else
                      class="block truncate"
                      :class="row.resourceCells[column.key]?.notProvided ? 'text-amber-600 line-through decoration-amber-300' : (row.resourceCells[column.key]?.present ? 'text-slate-700' : 'text-slate-400')"
                      :title="row.resourceCells[column.key]?.text"
                    >{{ row.resourceCells[column.key]?.text || '-' }}</span>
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
                  <div v-else class="crm-line-clamp-2" :title="row.cells[column.key]">{{ row.cells[column.key] || '-' }}</div>
                </td>
              </tr>
              <tr v-if="!pagedProducts.length">
                <td :colspan="productListTableColspan" class="px-4 py-16 text-center text-sm text-slate-400">{{ archiveLoading || productListLoading || recycleLoading ? '正在加载产品数据...' : (recycleMode ? '产品回收站暂无记录' : '暂无产品数据') }}</td>
              </tr>
            </tbody>
          </table>
          </div>

          <div class="product-list-pagination relative flex shrink-0 items-center justify-center rounded-b-lg border-t border-gray-100 bg-white px-4 py-2">
            <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">
              共 <span class="font-medium text-gray-700">{{ productListTotal }}</span> 条 · 每页 {{ PRODUCT_PAGE_SIZE }} 条
            </div>
            <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
              <button
                type="button"
                class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40"
                :disabled="productListPage <= 1"
                @click="productListPage = Math.max(1, productListPage - 1)"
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
                  @click="productListPage = page"
                >
                  {{ page }}
                </button>
              </template>
              <button
                type="button"
                class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40"
                :disabled="productListPage >= productListTotalPages"
                @click="productListPage = Math.min(productListTotalPages, productListPage + 1)"
              >
                下一页
              </button>
            </div>
          </div>
          <div
            v-if="productParameterTooltip.visible"
            data-product-parameter-tooltip
            class="pointer-events-none fixed z-[1200] rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-xs text-slate-700 shadow-xl shadow-slate-900/15"
          >
            <div class="mb-2 flex items-center justify-between gap-4 border-b border-slate-100 pb-1.5">
              <div class="min-w-0 truncate font-semibold text-slate-900">{{ productParameterTooltip.title }}</div>
              <div v-if="productParameterTooltip.loading" class="shrink-0 text-[11px] font-medium text-blue-500">加载中</div>
            </div>
            <div v-if="productParameterTooltip.rows.length" class="space-y-2">
              <div
                v-for="line in productParameterTooltip.rows"
                :key="line.id"
                class="grid grid-cols-[34px_minmax(0,1fr)] gap-2"
              >
                <div class="pt-0.5 text-right font-mono text-[11px] font-semibold text-slate-400">{{ line.number }}</div>
                <div class="min-w-0">
                  <div v-if="line.tags.length" class="mb-0.5 flex flex-wrap gap-1">
                    <span v-for="tag in line.tags" :key="`${line.id}-${tag}`" class="rounded bg-blue-50 px-1.5 py-0.5 text-[11px] font-semibold text-blue-600">{{ tag }}</span>
                  </div>
                  <div class="whitespace-pre-wrap break-words leading-5">
                    <span
                      v-for="(segment, segmentIndex) in parameterSensitiveTextSegments(line.text)"
                      :key="`${line.id}-${segmentIndex}`"
                      :class="productParameterDiffClass(segment)"
                    >{{ segment.text }}</span>
                  </div>
                </div>
              </div>
            </div>
            <div v-else class="text-slate-400">{{ productParameterTooltip.loading ? '正在加载参数...' : '暂无参数' }}</div>
          </div>
  </div>
</template>
