<script>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, reactive, ref } from "vue";
import { Check, Loader2, Upload, X } from "@lucide/vue";
import { useProductArchiveApi } from '@/api';
import ProductArchiveTableFilterMenu from "./ProductArchiveTableFilterMenu_web.vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import { vFloatingLayer } from "./floatingLayerDirective";
import {
  buildProductExportFields,
  defaultProductExportFieldKeys,
  productExportFilename,
} from "./productExport";

export default {
  name: "ProductArchiveProductExport",
  components: { Check, Loader2, ProductArchiveTableFilterMenu, Upload, X },
  directives: { backdropDismiss: vBackdropDismiss, floatingLayer: vFloatingLayer },
  setup() {
    const { apiFetchRaw } = useProductArchiveApi();
    const context = useProductArchiveWorkspaceContext();
    const modalOpen = ref(false);
    const modalRef = ref(null);
    const selectedFieldKeys = ref([]);
    const exporting = ref(false);
    const exportError = ref("");
    const exportCategoryFilters = reactive({ productDomain: "", levelTwo: "", category: "", levelFour: "" });
    const fixedProductDomain = context.moduleDomainName;

    const exportProductDomainOptions = computed(() => context.productDomainOptions.value || []);
    const exportLevelOneOptions = computed(() => context.archiveCategoryLevelTwoOptions(exportCategoryFilters));
    const exportLevelTwoOptions = computed(() => context.archiveCategoryThirdOptions(exportCategoryFilters));
    const exportFourthOptions = computed(() => context.archiveCategoryFourthOptions(exportCategoryFilters));
    const exportPermissionDomains = computed(() => (
      exportCategoryFilters.productDomain
        ? [exportCategoryFilters.productDomain]
        : exportProductDomainOptions.value
    ));
    const exportCategoryFieldVisible = computed(() => (
      Boolean(exportCategoryFilters.productDomain)
      && context.productFieldVisible("categoryInfo", exportCategoryFilters.productDomain)
    ));
    const exportScopeLabel = computed(() => [
      exportCategoryFilters.productDomain || "全部产品域",
      exportCategoryFilters.levelTwo || "全部一级分类",
      exportCategoryFilters.category || "全部二级分类",
      exportCategoryFilters.levelFour || "全部三级分类",
    ].join(" / "));

    const fields = computed(() => buildProductExportFields(
      context.productFieldDefinitions.value,
      permissionKey => exportPermissionDomains.value.length > 0 && exportPermissionDomains.value.every(
        productDomain => context.productFieldVisible(permissionKey, productDomain),
      ),
    ));
    const defaultFieldKeys = computed(() => defaultProductExportFieldKeys(fields.value));
    const selectedKeySet = computed(() => new Set(selectedFieldKeys.value));
    const selectedFields = computed(() => fields.value.filter(field => selectedKeySet.value.has(field.key)));
    const groups = computed(() => {
      const grouped = new Map();
      fields.value.forEach(field => {
        if (!grouped.has(field.group)) grouped.set(field.group, []);
        grouped.get(field.group).push(field);
      });
      return [...grouped.entries()].map(([name, groupFields]) => ({ name, fields: groupFields }));
    });
    const allSelected = computed(() => fields.value.length > 0 && selectedFields.value.length === fields.value.length);
    const exportDisabled = computed(() => (
      context.archiveLoading.value
      || context.productListLoading.value
      || !String(context.productFilters.productDomain || "").trim()
    ));

    const replaceSelection = keys => {
      const allowed = new Set(fields.value.map(field => field.key));
      selectedFieldKeys.value = [...new Set(keys)].filter(key => allowed.has(key));
    };
    const restoreDefaultSelection = () => replaceSelection(defaultFieldKeys.value);
    const syncCurrentCategoryFilters = () => {
      const requestParams = context.productListRequestParams();
      Object.assign(exportCategoryFilters, {
        productDomain: fixedProductDomain.value || String(requestParams.productDomain || "").trim(),
        levelTwo: String(requestParams.levelTwo || "").trim(),
        category: String(requestParams.category || "").trim(),
        levelFour: String(requestParams.levelFour || "").trim(),
      });
    };
    const setExportCategoryFilter = (level, value) => {
      const nextValue = String(value || "").trim();
      if (level === "productDomain") {
        exportCategoryFilters.productDomain = nextValue;
        exportCategoryFilters.levelTwo = "";
        exportCategoryFilters.category = "";
        exportCategoryFilters.levelFour = "";
      } else if (level === "levelTwo") {
        exportCategoryFilters.levelTwo = nextValue;
        exportCategoryFilters.category = "";
        exportCategoryFilters.levelFour = "";
      } else if (level === "category") {
        exportCategoryFilters.category = nextValue;
        exportCategoryFilters.levelFour = "";
      } else if (level === "levelFour") {
        exportCategoryFilters.levelFour = nextValue;
      }
      replaceSelection(selectedFieldKeys.value);
    };
    const productExportRequestFilters = () => {
      const {
        page: _page,
        pageSize: _pageSize,
        includeBomPriceChanges: _includeBomPriceChanges,
        onlyUnreadBomPriceChanges: _onlyUnreadBomPriceChanges,
        ...filters
      } = context.productListRequestParams();
      return {
        ...filters,
        productDomain: exportCategoryFilters.productDomain,
        levelTwo: exportCategoryFilters.levelTwo,
        category: exportCategoryFilters.category,
        levelFour: exportCategoryFilters.levelFour,
      };
    };
    const openModal = () => {
      syncCurrentCategoryFilters();
      restoreDefaultSelection();
      exportError.value = "";
      modalOpen.value = true;
      nextTick(() => modalRef.value?.focus?.());
    };
    const closeModal = () => {
      if (exporting.value) return;
      modalOpen.value = false;
      exportError.value = "";
    };
    const fieldSelected = key => selectedKeySet.value.has(key);
    const toggleField = key => {
      const next = new Set(selectedFieldKeys.value);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      replaceSelection([...next]);
    };
    const groupSelectedCount = group => group.fields.filter(field => fieldSelected(field.key)).length;
    const groupFullySelected = group => group.fields.length > 0 && groupSelectedCount(group) === group.fields.length;
    const groupPartiallySelected = group => groupSelectedCount(group) > 0 && !groupFullySelected(group);
    const toggleGroup = group => {
      const next = new Set(selectedFieldKeys.value);
      const shouldSelect = !groupFullySelected(group);
      group.fields.forEach(field => {
        if (shouldSelect) next.add(field.key);
        else next.delete(field.key);
      });
      replaceSelection([...next]);
    };
    const toggleAll = () => {
      replaceSelection(allSelected.value ? [] : fields.value.map(field => field.key));
    };

    const downloadExport = async () => {
      if (!selectedFields.value.length || exporting.value) return;
      exporting.value = true;
      exportError.value = "";
      try {
        const response = await apiFetchRaw(
          context.archiveEndpoint("/products/export/"),
          {},
          {
            ...productExportRequestFilters(),
            fields: selectedFields.value.map(field => field.key).join(","),
          },
          { timeoutMs: 120000 },
        );
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = productExportFilename(response.headers.get("Content-Disposition"));
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 0);
        const count = Number(response.headers.get("X-Product-Count") || 0);
        context.notify(`已导出 ${count} 条产品档案`);
        modalOpen.value = false;
      } catch (error) {
        exportError.value = context.formatApiError(error);
        context.notify(`产品档案导出失败：${exportError.value}`);
      } finally {
        exporting.value = false;
      }
    };

    return {
      modalOpen,
      modalRef,
      selectedFields,
      exporting,
      exportError,
      fields,
      groups,
      allSelected,
      exportDisabled,
      exportCategoryFilters,
      fixedProductDomain,
      exportProductDomainOptions,
      exportLevelOneOptions,
      exportLevelTwoOptions,
      exportFourthOptions,
      exportCategoryFieldVisible,
      exportScopeLabel,
      floatingLayerBinding: context.floatingLayerBinding,
      fieldSelected,
      groupSelectedCount,
      groupFullySelected,
      groupPartiallySelected,
      openModal,
      closeModal,
      toggleField,
      toggleGroup,
      toggleAll,
      setExportCategoryFilter,
      restoreDefaultSelection,
      downloadExport,
    };
  },
};
</script>

<template>
  <button
    type="button"
    class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:border-slate-200 disabled:bg-slate-100 disabled:text-slate-400"
    aria-haspopup="dialog"
    data-testid="product-export-button"
    :disabled="exportDisabled"
    @click="openModal"
  >
    <Upload class="h-3.5 w-3.5" />
    导出
  </button>

  <div
    v-if="modalOpen"
    v-floating-layer="floatingLayerBinding('productExportModal')"
    class="fixed inset-0 flex items-center justify-center bg-slate-950/40 p-4"
    role="dialog"
    aria-modal="true"
    aria-labelledby="product-export-title"
    data-testid="product-export-modal"
    v-backdrop-dismiss="closeModal"
    @keydown.esc.stop.prevent="closeModal"
  >
    <section ref="modalRef" tabindex="-1" class="flex max-h-[82vh] w-full max-w-4xl flex-col overflow-hidden rounded-lg bg-white shadow-2xl outline-none">
      <header class="flex shrink-0 items-center justify-between border-b border-slate-200 px-5 py-4">
        <div>
          <h2 id="product-export-title" class="text-base font-bold text-slate-900">导出产品档案</h2>
          <p class="mt-1 text-xs text-slate-500">{{ exportScopeLabel }}</p>
        </div>
        <button type="button" class="flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-40" aria-label="关闭" :disabled="exporting" @click="closeModal">
          <X class="h-4 w-4" />
        </button>
      </header>

      <div class="shrink-0 border-b border-slate-200 bg-white px-5 py-3" data-testid="product-export-category-filters">
        <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <div class="min-w-0">
            <span class="mb-1.5 block text-xs font-semibold text-slate-500">产品域</span>
            <p v-if="fixedProductDomain" class="flex min-h-8 items-center text-sm text-slate-700">{{ fixedProductDomain }}</p>
            <ProductArchiveTableFilterMenu
              v-else
              :model-value="exportCategoryFilters.productDomain"
              :options="exportProductDomainOptions"
              placeholder="全部产品域"
              menu-width-class="w-full min-w-44"
              aria-label="导出产品域"
              @change="setExportCategoryFilter('productDomain', $event)"
            />
          </div>
          <div class="min-w-0">
            <span class="mb-1.5 block text-xs font-semibold text-slate-500">一级分类</span>
            <ProductArchiveTableFilterMenu
              :model-value="exportCategoryFilters.levelTwo"
              :options="exportLevelOneOptions"
              placeholder="全部一级分类"
              menu-width-class="w-full min-w-44"
              aria-label="导出一级分类"
              :disabled="!exportCategoryFieldVisible"
              @change="setExportCategoryFilter('levelTwo', $event)"
            />
          </div>
          <div class="min-w-0">
            <span class="mb-1.5 block text-xs font-semibold text-slate-500">二级分类</span>
            <ProductArchiveTableFilterMenu
              :model-value="exportCategoryFilters.category"
              :options="exportLevelTwoOptions"
              placeholder="全部二级分类"
              menu-width-class="w-full min-w-44"
              aria-label="导出二级分类"
              :disabled="!exportCategoryFieldVisible || !exportCategoryFilters.levelTwo"
              @change="setExportCategoryFilter('category', $event)"
            />
          </div>
          <div class="min-w-0">
            <span class="mb-1.5 block text-xs font-semibold text-slate-500">三级分类</span>
            <ProductArchiveTableFilterMenu
              :model-value="exportCategoryFilters.levelFour"
              :options="exportFourthOptions"
              placeholder="全部三级分类"
              menu-width-class="w-full min-w-44"
              aria-label="导出三级分类"
              :disabled="!exportCategoryFieldVisible || !exportCategoryFilters.category"
              @change="setExportCategoryFilter('levelFour', $event)"
            />
          </div>
        </div>
      </div>

      <div class="flex shrink-0 items-center justify-between border-b border-slate-100 bg-slate-50 px-5 py-2.5">
        <span class="text-xs font-medium text-slate-500">已选择 {{ selectedFields.length }} / {{ fields.length }} 个字段</span>
        <div class="flex items-center gap-2">
          <button type="button" class="h-7 rounded-md px-2.5 text-xs font-semibold text-slate-600 hover:bg-slate-200" @click="restoreDefaultSelection">恢复默认</button>
          <button type="button" class="h-7 rounded-md px-2.5 text-xs font-semibold text-blue-700 hover:bg-blue-100" @click="toggleAll">{{ allSelected ? '取消全选' : '全部选择' }}</button>
        </div>
      </div>

      <div class="min-h-0 flex-1 overflow-y-auto px-5 py-2">
        <section v-for="group in groups" :key="group.name" class="border-b border-slate-100 py-3 last:border-b-0" data-testid="product-export-group" :data-export-group="group.name">
          <label class="flex cursor-pointer items-center gap-2 text-sm font-bold text-slate-800">
            <input
              type="checkbox"
              class="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
              :checked="groupFullySelected(group)"
              :indeterminate="groupPartiallySelected(group)"
              @change="toggleGroup(group)"
            />
            <span>{{ group.name }}</span>
            <span class="text-xs font-medium text-slate-400">{{ groupSelectedCount(group) }}/{{ group.fields.length }}</span>
          </label>
          <div class="mt-2 grid grid-cols-2 gap-x-5 gap-y-1 sm:grid-cols-3">
            <label v-for="field in group.fields" :key="field.key" class="flex min-h-8 cursor-pointer items-center gap-2 rounded-md px-2 text-sm text-slate-600 hover:bg-slate-50 hover:text-slate-900">
              <input
                type="checkbox"
                :data-export-field="field.key"
                class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                :checked="fieldSelected(field.key)"
                @change="toggleField(field.key)"
              />
              <span class="min-w-0 break-words">{{ field.label }}</span>
            </label>
          </div>
        </section>
        <div v-if="!fields.length" class="py-14 text-center text-sm text-slate-400">当前没有可导出的字段</div>
      </div>

      <footer class="flex shrink-0 items-center justify-between border-t border-slate-200 bg-white px-5 py-3">
        <p class="min-h-5 text-xs text-red-600" role="alert">{{ exportError }}</p>
        <div class="flex items-center gap-2">
          <button type="button" class="h-8 rounded-md border border-slate-200 bg-white px-4 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-40" :disabled="exporting" @click="closeModal">取消</button>
          <button type="button" class="inline-flex h-8 min-w-28 items-center justify-center gap-1.5 rounded-md bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="exporting || !selectedFields.length" @click="downloadExport">
            <Loader2 v-if="exporting" class="h-3.5 w-3.5 animate-spin" />
            <Check v-else class="h-3.5 w-3.5" />
            {{ exporting ? '正在导出' : '导出 Excel' }}
          </button>
        </div>
      </footer>
    </section>
  </div>
</template>
