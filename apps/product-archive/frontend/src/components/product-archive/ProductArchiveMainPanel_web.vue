<script>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Columns3, Eye, Plus, Search, ShieldAlert, SlidersHorizontal, Trash2, X } from "@lucide/vue";
import { normalizeProductListHiddenFields } from "./productListDetailColumns.js";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import { vFloatingLayer } from "./floatingLayerDirective";

const ProductArchiveSystemSettingsPage = defineAsyncComponent(() => import("./ProductArchiveSystemSettingsPage_web.vue"));
const ProductArchiveProductsPage = defineAsyncComponent(() => import("./ProductArchiveProductsPage_web.vue"));
const ProductArchivePriceReviewPage = defineAsyncComponent(() => import("./ProductArchivePriceReviewPage_web.vue"));
const ProductArchivePriceWorkflow = defineAsyncComponent(() => import("./ProductArchivePriceChangeFlows_web.vue"));
const ProductArchivePriceModificationPage = defineAsyncComponent(() => import("./ProductArchivePriceModificationPage_web.vue"));
const ProductArchiveParametersPage = defineAsyncComponent(() => import("./ProductArchiveParametersPage_web.vue"));
const ProductArchiveSensitiveWordsPage = defineAsyncComponent(() => import("./ProductArchiveSensitiveWordsPage_web.vue"));
const ProductArchiveCertificatesPage = defineAsyncComponent(() => import("./ProductArchiveCertificatesPage_web.vue"));
const ProductArchiveBaseBomPage = defineAsyncComponent(() => import("./ProductArchiveBaseBomPage_web.vue"));
const ProductArchiveCommodityManagementPage = defineAsyncComponent(() => import("./ProductArchiveCommodityManagementPage_web.vue"));
const ProductArchiveProductExport = defineAsyncComponent(() => import("./ProductArchiveProductExport_web.vue"));
const ProductArchivePriceReleaseActions = defineAsyncComponent(() => import("./ProductArchivePriceReleaseActions_web.vue"));

export default {
  name: "ProductArchiveMainPanel",
  components: {
    ProductArchivePriceReleaseActions,
    ProductArchiveSystemSettingsPage,
    ProductArchiveProductsPage,
    ProductArchivePriceReviewPage,
    ProductArchivePriceModificationPage,
    ProductArchivePriceWorkflow,
    ProductArchiveParametersPage,
    ProductArchiveSensitiveWordsPage,
    ProductArchiveCertificatesPage,
    ProductArchiveBaseBomPage,
    ProductArchiveCommodityManagementPage,
    ProductArchiveProductExport,
    Columns3,
    Eye,
    Plus,
    Search,
    ShieldAlert,
    SlidersHorizontal,
    Trash2,
    X,
  },
  directives: { backdropDismiss: vBackdropDismiss,
    floatingLayer: vFloatingLayer,
  },
  setup() {
    const context = useProductArchiveWorkspaceContext();
    const productListViewNav = ref(null);
    watch([() => context.selectedProductListView.value?.id, productListViewNav], () => {
      productListViewNav.value?.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
    }, { flush: "post" });
    const archiveToolbarFilterOpen = ref("");
    const sensitiveWordsModalOpen = ref(false);
    const sensitiveWordsModalRef = ref(null);
    const priceReviewColumnsModalOpen = ref(false);
    const priceReviewColumnsModalRef = ref(null);
    const priceReviewHiddenFieldsDraft = ref([]);
    const productListColumnsModalOpen = ref(false);
    const productListColumnsModalRef = ref(null);
    const productListHiddenFieldsDraft = ref([]);
    const productListColumnSearch = ref("");
    const priceFactorDefaultsModalOpen = ref(false);
    const priceFactorDefaultsModalRef = ref(null);
    const priceFactorDefaultsDraft = ref({});
    const priceFactorDefaultsSnapshot = ref("");
    const archiveToolbarFilterKey = (scope, level) => `${scope}:${level}`;
    const closeArchiveToolbarFilter = () => {
      archiveToolbarFilterOpen.value = "";
    };
    const toggleArchiveToolbarFilter = (scope, level, disabled = false) => {
      if (disabled) return;
      const key = archiveToolbarFilterKey(scope, level);
      archiveToolbarFilterOpen.value = archiveToolbarFilterOpen.value === key ? "" : key;
    };
    const archiveToolbarFilterIsOpen = (scope, level) => archiveToolbarFilterOpen.value === archiveToolbarFilterKey(scope, level);
    const archiveToolbarFilterLabel = (filters, level, placeholder) => filters?.[level] || placeholder;
    const selectArchiveToolbarFilter = (scope, level, value) => {
      if (scope === "parameter") context.setParameterCategoryFilter(level, value);
      if (scope === "certificate") context.setCertificateCategoryFilter(level, value);
      closeArchiveToolbarFilter();
    };
    const archiveToolbarFilterOptions = (scope, level) => {
      const filters = scope === "certificate" ? context.certificateFilters
        : context.domainMaterialsScoped.value
          ? { ...context.parameterFilters, productDomain: context.moduleDomainName.value }
          : context.parameterFilters;
      if (level === "productDomain") return context.archiveCategoryDomainOptions.value || context.archiveCategoryDomainOptions || [];
      if (level === "levelTwo") return context.archiveCategoryLevelTwoOptions(filters);
      if (level === "levelFour") return context.archiveCategoryFourthOptions(filters);
      return context.archiveCategoryThirdOptions(filters);
    };
    const closeArchiveToolbarFilterOnOutside = event => {
      if (event.target?.closest?.(".archive-category-filter")) return;
      closeArchiveToolbarFilter();
    };
    const openSensitiveWordsModal = () => {
      closeArchiveToolbarFilter();
      sensitiveWordsModalOpen.value = true;
      context.loadSensitiveWords();
      nextTick(() => sensitiveWordsModalRef.value?.focus?.());
    };
    const forceCloseSensitiveWordsModal = () => {
      sensitiveWordsModalOpen.value = false;
    };
    const requestCloseSensitiveWordsModal = () => {
      context.requestNavigationWithDiscard(forceCloseSensitiveWordsModal);
    };
    const normalizePriceReviewHiddenFields = value => {
      const hiddenFields = new Set(Array.isArray(value) ? value : []);
      return context.PRICE_REVIEW_COLUMN_VISIBILITY_GROUPS
        .flatMap(group => group.fields)
        .map(field => field.key)
        .filter(key => hiddenFields.has(key));
    };
    const priceReviewColumnsDirty = () => (
      JSON.stringify(normalizePriceReviewHiddenFields(priceReviewHiddenFieldsDraft.value))
      !== JSON.stringify(normalizePriceReviewHiddenFields(context.priceReviewHiddenFields.value))
    );
    const setPriceReviewFieldVisible = (fieldKey, visible) => {
      const hiddenFields = new Set(priceReviewHiddenFieldsDraft.value);
      if (visible) hiddenFields.delete(fieldKey);
      else hiddenFields.add(fieldKey);
      priceReviewHiddenFieldsDraft.value = normalizePriceReviewHiddenFields([...hiddenFields]);
    };
    const showAllPriceReviewFields = () => {
      priceReviewHiddenFieldsDraft.value = [];
    };
    const refreshPriceReviewColumnsDraft = () => {
      priceReviewHiddenFieldsDraft.value = normalizePriceReviewHiddenFields(context.priceReviewHiddenFields.value);
    };
    const loadPriceReviewColumnsDraft = async force => {
      const loaded = await context.loadPriceReviewColumnPreferences(Boolean(force));
      if (loaded && priceReviewColumnsModalOpen.value) refreshPriceReviewColumnsDraft();
    };
    const openPriceReviewColumnsModal = () => {
      context.requestPriceReviewTransition(() => {
        closeArchiveToolbarFilter();
        refreshPriceReviewColumnsDraft();
        priceReviewColumnsModalOpen.value = true;
        nextTick(() => priceReviewColumnsModalRef.value?.focus?.());
        loadPriceReviewColumnsDraft(false);
      });
    };
    const forceClosePriceReviewColumnsModal = () => {
      priceReviewColumnsModalOpen.value = false;
    };
    const requestClosePriceReviewColumnsModal = () => {
      if (context.priceReviewPreferencesSaving.value) return;
      if (!priceReviewColumnsDirty()) {
        forceClosePriceReviewColumnsModal();
        return;
      }
      context.askConfirm({
        title: "放弃价格字段修改？",
        message: "尚未保存的价格字段显隐设置将丢失。",
        confirmText: "放弃修改",
        cancelText: "继续编辑",
        tone: "danger",
        action: forceClosePriceReviewColumnsModal,
      });
    };
    const savePriceReviewColumns = async () => {
      const saved = await context.savePriceReviewColumnPreferences(priceReviewHiddenFieldsDraft.value);
      if (saved) forceClosePriceReviewColumnsModal();
    };
    const productListColumnsFingerprint = value => JSON.stringify(
      normalizeProductListHiddenFields(value).sort((left, right) => left.localeCompare(right)),
    );
    const productListColumnsDirty = () => (
      productListColumnsFingerprint(productListHiddenFieldsDraft.value)
      !== productListColumnsFingerprint(context.productListHiddenFields.value)
    );
    const filteredProductListColumnVisibilityGroups = computed(() => {
      const keyword = String(productListColumnSearch.value || "").trim().toLocaleLowerCase();
      const groups = context.productListColumnVisibilityGroups.value || [];
      if (!keyword) return groups;
      return groups
        .map(group => ({
          ...group,
          fields: group.fields.filter(field => String(field.label || field.key).toLocaleLowerCase().includes(keyword)),
        }))
        .filter(group => group.fields.length);
    });
    const productListAvailableFieldKeys = computed(() => (
      (context.productListColumnVisibilityGroups.value || []).flatMap(group => group.fields.map(field => field.key))
    ));
    const productListSelectedFieldCount = computed(() => {
      const hidden = new Set(productListHiddenFieldsDraft.value);
      return productListAvailableFieldKeys.value.filter(key => !hidden.has(key)).length;
    });
    const setProductListFieldVisible = (fieldKey, visible) => {
      const hiddenFields = new Set(productListHiddenFieldsDraft.value);
      if (visible) hiddenFields.delete(fieldKey);
      else hiddenFields.add(fieldKey);
      productListHiddenFieldsDraft.value = normalizeProductListHiddenFields([...hiddenFields]);
    };
    const setProductListGroupVisible = (group, visible) => {
      (group?.fields || []).forEach(field => setProductListFieldVisible(field.key, visible));
    };
    const showAllProductListFields = () => {
      productListHiddenFieldsDraft.value = [];
    };
    const refreshProductListColumnsDraft = () => {
      productListHiddenFieldsDraft.value = normalizeProductListHiddenFields(context.productListHiddenFields.value);
      context.setProductListPreferencesDraftDirty(false);
    };
    const loadProductListColumnsDraft = async force => {
      const loaded = await context.loadProductListColumnPreferences(Boolean(force));
      if (loaded && productListColumnsModalOpen.value) refreshProductListColumnsDraft();
    };
    const openProductListColumnsModal = () => {
      closeArchiveToolbarFilter();
      productListColumnSearch.value = "";
      refreshProductListColumnsDraft();
      productListColumnsModalOpen.value = true;
      nextTick(() => productListColumnsModalRef.value?.focus?.());
      loadProductListColumnsDraft(false);
    };
    const forceCloseProductListColumnsModal = () => {
      productListColumnsModalOpen.value = false;
      productListColumnSearch.value = "";
      context.setProductListPreferencesDraftDirty(false);
    };
    const requestCloseProductListColumnsModal = () => {
      if (context.productListPreferencesSaving.value) return;
      if (!productListColumnsDirty()) {
        forceCloseProductListColumnsModal();
        return;
      }
      context.askConfirm({
        title: "是否放弃修改",
        message: "尚未保存的产品列表字段设置将丢失。",
        confirmText: "确认放弃",
        cancelText: "继续编辑",
        tone: "danger",
        action: forceCloseProductListColumnsModal,
      });
    };
    const saveProductListColumns = async () => {
      const saved = await context.saveProductListColumnPreferences(productListHiddenFieldsDraft.value);
      if (saved) forceCloseProductListColumnsModal();
    };
    const priceFactorDefaultsFingerprint = value => JSON.stringify(
      context.PRICE_FACTOR_DEFAULT_FIELDS.map(field => String(value?.[field.key] ?? "").trim()),
    );
    const priceFactorDefaultsDirty = () => (
      priceFactorDefaultsFingerprint(priceFactorDefaultsDraft.value) !== priceFactorDefaultsSnapshot.value
    );
    const priceFactorDefaultsDraftValid = computed(() => context.PRICE_FACTOR_DEFAULT_FIELDS.every(field => {
      const raw = priceFactorDefaultsDraft.value?.[field.key];
      const valueText = String(raw ?? "").trim();
      const number = Number(valueText);
      return valueText !== ""
        && Number.isFinite(number)
        && number > 0
        && number <= 100
        && !/^[-+]?\d+\.\d{3,}$/.test(valueText);
    }));
    const refreshPriceFactorDefaultsDraft = () => {
      priceFactorDefaultsDraft.value = Object.fromEntries(
        context.PRICE_FACTOR_DEFAULT_FIELDS.map(field => [
          field.key,
          context.priceFactorDefaults.factors?.[field.key] ?? "",
        ]),
      );
      priceFactorDefaultsSnapshot.value = priceFactorDefaultsFingerprint(priceFactorDefaultsDraft.value);
      context.setPriceFactorDefaultsDraftDirty(false);
    };
    const loadPriceFactorDefaultsDraft = async force => {
      const loaded = await context.loadPriceFactorDefaults(Boolean(force));
      if (loaded && priceFactorDefaultsModalOpen.value) refreshPriceFactorDefaultsDraft();
    };
    const openPriceFactorDefaultsModal = () => {
      context.requestPriceReviewTransition(() => {
        closeArchiveToolbarFilter();
        refreshPriceFactorDefaultsDraft();
        priceFactorDefaultsModalOpen.value = true;
        nextTick(() => priceFactorDefaultsModalRef.value?.focus?.());
        loadPriceFactorDefaultsDraft(true);
      });
    };
    const forceClosePriceFactorDefaultsModal = () => {
      priceFactorDefaultsModalOpen.value = false;
      context.setPriceFactorDefaultsDraftDirty(false);
    };
    const requestClosePriceFactorDefaultsModal = () => {
      if (context.priceFactorDefaultsSaving.value) return;
      if (!priceFactorDefaultsDirty()) {
        forceClosePriceFactorDefaultsModal();
        return;
      }
      context.askConfirm({
        title: "放弃默认系数修改？",
        message: "尚未保存的默认系数将丢失。",
        confirmText: "放弃修改",
        cancelText: "继续编辑",
        tone: "danger",
        action: forceClosePriceFactorDefaultsModal,
      });
    };
    const savePriceFactorDefaultsDraft = async () => {
      const saved = await context.savePriceFactorDefaults(priceFactorDefaultsDraft.value);
      if (saved) forceClosePriceFactorDefaultsModal();
    };
    watch(priceFactorDefaultsDraft, () => {
      context.setPriceFactorDefaultsDraftDirty(
        priceFactorDefaultsModalOpen.value && priceFactorDefaultsDirty(),
      );
    }, { deep: true });
    watch(productListHiddenFieldsDraft, () => {
      context.setProductListPreferencesDraftDirty(
        productListColumnsModalOpen.value && productListColumnsDirty(),
      );
    }, { deep: true });
    onMounted(() => {
      document.addEventListener("pointerdown", closeArchiveToolbarFilterOnOutside, true);
    });
    onBeforeUnmount(() => {
      document.removeEventListener("pointerdown", closeArchiveToolbarFilterOnOutside, true);
      context.setProductListPreferencesDraftDirty(false);
    });
    watch(
      () => context.activeModule.value,
      moduleId => {
        if (moduleId !== "parameters") forceCloseSensitiveWordsModal();
      },
    );
    watch(
      () => [context.activeModule.value, context.productView.value],
      ([moduleId, viewId]) => {
        if (moduleId !== "products" || viewId !== "list") {
          forceCloseProductListColumnsModal();
        }
        if (moduleId !== "products" || viewId !== "priceReview") {
          forceClosePriceReviewColumnsModal();
          forceClosePriceFactorDefaultsModal();
        }
      },
    );
    return {
      ...context,
      productListViewNav,
      Columns3,
      Eye,
      Plus,
      ShieldAlert,
      Trash2,
      X,
      archiveToolbarFilterOpen,
      archiveToolbarFilterIsOpen,
      archiveToolbarFilterLabel,
      toggleArchiveToolbarFilter,
      selectArchiveToolbarFilter,
      archiveToolbarFilterOptions,
      sensitiveWordsModalOpen,
      sensitiveWordsModalRef,
      openSensitiveWordsModal,
      requestCloseSensitiveWordsModal,
      priceReviewColumnsModalOpen,
      priceReviewColumnsModalRef,
      priceReviewHiddenFieldsDraft,
      openPriceReviewColumnsModal,
      requestClosePriceReviewColumnsModal,
      setPriceReviewFieldVisible,
      showAllPriceReviewFields,
      loadPriceReviewColumnsDraft,
      savePriceReviewColumns,
      productListColumnsModalOpen,
      productListColumnsModalRef,
      productListHiddenFieldsDraft,
      productListColumnSearch,
      filteredProductListColumnVisibilityGroups,
      productListAvailableFieldKeys,
      productListSelectedFieldCount,
      openProductListColumnsModal,
      requestCloseProductListColumnsModal,
      setProductListFieldVisible,
      setProductListGroupVisible,
      showAllProductListFields,
      loadProductListColumnsDraft,
      saveProductListColumns,
      priceFactorDefaultsModalOpen,
      priceFactorDefaultsModalRef,
      priceFactorDefaultsDraft,
      priceFactorDefaultsDraftValid,
      openPriceFactorDefaultsModal,
      requestClosePriceFactorDefaultsModal,
      loadPriceFactorDefaultsDraft,
      savePriceFactorDefaultsDraft,
    };
  },
};
</script>

<template>
        <div class="flex h-full min-h-0 flex-col gap-3">
          <section class="customer-list-panel flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div v-if="!(activeModule === 'products' && productView === 'priceModification' && developmentVersionsDesktop) && !['systemSettings', 'baseBom', 'commodities'].includes(activeModule) && !(activeModule === 'parameters' && parameterView === 'sensitiveWords')" class="customer-list-toolbar relative z-50 flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-3 py-2">
          <nav v-if="desktopProductListReadonly" ref="productListViewNav" class="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto" aria-label="产品列表视图">
            <button
              v-for="view in productListViews"
              :key="view.id"
              type="button"
              :aria-pressed="selectedProductListView?.id === view.id"
              class="inline-flex h-8 max-w-48 shrink-0 items-center rounded-md px-3 text-sm font-medium transition-colors focus-visible:-outline-offset-2 focus-visible:outline-blue-600"
              :class="selectedProductListView?.id === view.id ? 'bg-blue-50 text-blue-700' : 'text-slate-600 hover:bg-slate-100'"
              :title="view.name"
              @click="selectProductListView(view)"
            >
              <span class="truncate">{{ view.name }}</span>
            </button>
          </nav>
          <div v-else-if="!moduleDomainName && activeModule === 'products' && productGlobalFieldVisible('productDomain') && productDomainOptions.length" class="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            <button
              v-for="option in productDomainOptions"
              :key="option"
              type="button"
              class="inline-flex h-8 shrink-0 items-center rounded-md border px-3 text-xs font-semibold transition-colors"
              :class="productFilters.productDomain === option ? 'border-blue-600 bg-blue-600 text-white shadow-sm' : 'border-slate-200 bg-white text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700'"
              @click="selectProductDomain(option)"
            >
              {{ option }}
            </button>
          </div>
          <div v-else-if="activeModule === 'parameters' && parameterView === 'list'" class="flex min-w-0 flex-1 flex-wrap items-center gap-2">
            <div
              v-for="filter in [
                { level: 'productDomain', label: '产品域', placeholder: '全部产品域', disabled: false },
                { level: 'levelTwo', label: '一级分类', placeholder: '全部一级分类', disabled: !domainMaterialsScoped && !parameterFilters.productDomain },
                { level: 'category', label: '二级分类', placeholder: '全部二级分类', disabled: !parameterFilters.levelTwo },
                { level: 'levelFour', label: '三级分类', placeholder: '全部三级分类', disabled: !parameterFilters.category },
              ].filter(filter => !domainMaterialsScoped || filter.level !== 'productDomain')"
              :key="`parameter-toolbar-filter-${filter.level}`"
              class="archive-category-filter relative w-[150px]"
              @mousedown.stop
              @click.stop
            >
              <button
                type="button"
                class="archive-category-trigger"
                :class="{ 'is-active': parameterFilters[filter.level], 'is-open': archiveToolbarFilterIsOpen('parameter', filter.level), 'has-clear': parameterFilters[filter.level] }"
                :disabled="filter.disabled"
                @click="toggleArchiveToolbarFilter('parameter', filter.level, filter.disabled)"
              >
                <span class="truncate" :class="{ 'archive-category-trigger__placeholder': !parameterFilters[filter.level] }">{{ archiveToolbarFilterLabel(parameterFilters, filter.level, filter.placeholder) }}</span>
                <span v-if="!parameterFilters[filter.level]" class="archive-category-trigger__chevron">⌄</span>
              </button>
              <button
                v-if="parameterFilters[filter.level]"
                type="button"
                class="archive-category-trigger__clear"
                :aria-label="`清除${filter.label}筛选`"
                title="清除筛选"
                @click.stop="selectArchiveToolbarFilter('parameter', filter.level, '')"
              >
                <X class="h-3.5 w-3.5" />
              </button>
              <div v-if="archiveToolbarFilterIsOpen('parameter', filter.level)" class="archive-category-menu">
                <button
                  v-for="option in archiveToolbarFilterOptions('parameter', filter.level)"
                  :key="`parameter-${filter.level}-${option}`"
                  type="button"
                  class="archive-category-option"
                  :class="{ 'is-selected': parameterFilters[filter.level] === option }"
                  @click="selectArchiveToolbarFilter('parameter', filter.level, option)"
                >
                  {{ option }}
                </button>
                <div v-if="!archiveToolbarFilterOptions('parameter', filter.level).length" class="archive-category-empty">暂无可选项</div>
              </div>
            </div>
          </div>
          <div v-else-if="activeModule === 'certificates'" class="flex min-w-0 flex-1 flex-wrap items-center gap-2">
            <div
              v-for="filter in [
                { level: 'productDomain', label: '产品域', placeholder: '全部产品域', disabled: false },
                { level: 'levelTwo', label: '一级分类', placeholder: '全部一级分类', disabled: !certificateFilters.productDomain },
                { level: 'category', label: '二级分类', placeholder: '全部二级分类', disabled: !certificateFilters.levelTwo },
                { level: 'levelFour', label: '三级分类', placeholder: '全部三级分类', disabled: !certificateFilters.category },
              ]"
              :key="`certificate-toolbar-filter-${filter.level}`"
              class="archive-category-filter relative w-[150px]"
              @mousedown.stop
              @click.stop
            >
              <button
                type="button"
                class="archive-category-trigger"
                :class="{ 'is-active': certificateFilters[filter.level], 'is-open': archiveToolbarFilterIsOpen('certificate', filter.level), 'has-clear': certificateFilters[filter.level] }"
                :disabled="filter.disabled"
                @click="toggleArchiveToolbarFilter('certificate', filter.level, filter.disabled)"
              >
                <span class="truncate" :class="{ 'archive-category-trigger__placeholder': !certificateFilters[filter.level] }">{{ archiveToolbarFilterLabel(certificateFilters, filter.level, filter.placeholder) }}</span>
                <span v-if="!certificateFilters[filter.level]" class="archive-category-trigger__chevron">⌄</span>
              </button>
              <button
                v-if="certificateFilters[filter.level]"
                type="button"
                class="archive-category-trigger__clear"
                :aria-label="`清除${filter.label}筛选`"
                title="清除筛选"
                @click.stop="selectArchiveToolbarFilter('certificate', filter.level, '')"
              >
                <X class="h-3.5 w-3.5" />
              </button>
              <div v-if="archiveToolbarFilterIsOpen('certificate', filter.level)" class="archive-category-menu">
                <button
                  v-for="option in archiveToolbarFilterOptions('certificate', filter.level)"
                  :key="`certificate-${filter.level}-${option}`"
                  type="button"
                  class="archive-category-option"
                  :class="{ 'is-selected': certificateFilters[filter.level] === option }"
                  @click="selectArchiveToolbarFilter('certificate', filter.level, option)"
                >
                  {{ option }}
                </button>
                <div v-if="!archiveToolbarFilterOptions('certificate', filter.level).length" class="archive-category-empty">暂无可选项</div>
              </div>
            </div>
          </div>
          <div v-else class="min-w-0 flex-1"></div>
          <div class="flex shrink-0 items-center gap-2">
            <ProductArchivePriceReleaseActions v-if="activeModule === 'products' && productView === 'priceModification'" />
            <button
              v-if="!recycleMode && activeModule === 'parameters' && parameterView === 'list'"
              type="button"
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
              @click="openSensitiveWordsModal"
            >
              <ShieldAlert class="h-3.5 w-3.5" />
              敏感词设置
            </button>
            <button
              v-if="activeModule === 'products' && productView === 'priceReview' && productFieldPermissions.canManage"
              type="button"
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
              aria-haspopup="dialog"
              data-testid="price-factor-defaults-button"
              @click="openPriceFactorDefaultsModal"
            >
              <SlidersHorizontal class="h-3.5 w-3.5" />
              默认系数设置
            </button>
            <button
              v-if="activeModule === 'products' && productView === 'priceReview'"
              type="button"
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
              aria-haspopup="dialog"
              @click="openPriceReviewColumnsModal"
            >
              <Columns3 class="h-3.5 w-3.5" />
              价格字段显隐
            </button>
            <button
              v-if="canManageProductListViews"
              type="button"
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:opacity-60"
              aria-haspopup="dialog"
              data-testid="product-list-view-management-button"
              :disabled="productListViewsLoading || archiveLoading"
              @click="openProductListViewManagement"
            >
              <Columns3 class="h-3.5 w-3.5" aria-hidden="true" />
              视图管理
            </button>
            <button
              v-if="!(moduleDomainName && developmentVersionsDesktop) && !recycleMode && activeModule === 'products' && productView === 'list'"
              type="button"
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
              aria-haspopup="dialog"
              data-testid="product-list-field-settings-button"
              @click="openProductListColumnsModal"
            >
              <Columns3 class="h-3.5 w-3.5" />
              字段设置
            </button>
            <ProductArchiveProductExport
              v-if="!recycleMode && activeModule === 'products' && productView === 'list'"
            />
            <button
              v-if="recycleAvailable"
              type="button"
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-xs font-semibold transition-colors disabled:cursor-wait disabled:opacity-70"
              :class="recycleMode ? 'border-red-200 bg-red-50 text-red-600 hover:bg-red-100' : 'border-slate-200 bg-white text-slate-600 hover:border-red-200 hover:bg-red-50 hover:text-red-600'"
              :disabled="recycleLoading"
              @click="toggleRecycleMode"
            >
              <Trash2 class="h-3.5 w-3.5" />
              {{ recycleMode ? '退出回收站' : '回收站' }}
            </button>
            <button
              v-if="activeListFilterCount > 0"
              type="button"
              class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600"
              @click="resetActiveListFilters"
            >
              <X class="h-4 w-4" /> 重置
            </button>
            <button
              v-if="!recycleMode && activeModule === 'products' && productView !== 'priceModification' && canManageProductCreateDelete"
              type="button"
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300"
              :disabled="!canCreateProductWithDomain"
              :title="canCreateProductWithDomain ? '' : '当前没有可新增产品的产品域'"
              @click="openProductDrawer(null, true)"
            >
              <Plus class="h-3.5 w-3.5" />
              新增产品
            </button>
            <button
              v-else-if="!recycleMode && activeModule === 'parameters' && parameterView === 'list' && canManageParameterManagement"
              type="button"
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700"
              @click="openParameterDrawer('create')"
            >
              <Plus class="h-3.5 w-3.5" />
              新增参数
            </button>
            <button
              v-else-if="!recycleMode && activeModule === 'certificates' && canManageCertificateManagement"
              type="button"
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700"
              @click="openCertificateDrawer('create')"
            >
              <Plus class="h-3.5 w-3.5" />
              新增证书
            </button>
          </div>
        </div>

        <div v-if="desktopProductListReadonly && productListViewsLoadError" class="flex shrink-0 flex-wrap items-center gap-2 border-b border-red-100 bg-red-50 px-3 py-2 text-xs text-red-700">
          <p role="status">产品视图加载失败，{{ productListViewsLoadError }}</p>
          <button type="button" class="rounded px-1 py-0.5 font-medium underline underline-offset-2" @click="loadProductListViews(true)">重试</button>
        </div>
        <ProductArchiveSystemSettingsPage v-if="activeModule === 'systemSettings'" />
        <ProductArchivePriceWorkflow v-else-if="activeModule === 'products' && productView === 'priceModification' && developmentVersionsDesktop" />
        <ProductArchivePriceModificationPage v-else-if="activeModule === 'products' && productView === 'priceModification'" />
        <ProductArchivePriceReviewPage v-else-if="activeModule === 'products' && productView === 'priceReview'" />
        <ProductArchiveProductsPage v-else-if="activeModule === 'products'" />
        <ProductArchiveParametersPage v-else-if="activeModule === 'parameters' && parameterView === 'list'" />
        <ProductArchiveCertificatesPage v-else-if="activeModule === 'certificates'" />
        <ProductArchiveBaseBomPage v-else-if="activeModule === 'baseBom'" />
        <ProductArchiveCommodityManagementPage v-else-if="activeModule === 'commodities'" />
        <div v-else class="flex min-h-[320px] flex-1 items-center justify-center text-sm font-medium text-slate-400">请选择功能页面</div>
          </section>
        </div>

        <Teleport to="body">
          <div
            v-if="sensitiveWordsModalOpen"
            v-floating-layer="floatingLayerBinding('sensitiveWordsModal')"
            class="fixed inset-0 flex items-center justify-center bg-slate-950/35 p-4"
            v-backdrop-dismiss="requestCloseSensitiveWordsModal"
          >
            <section
              ref="sensitiveWordsModalRef"
              role="dialog"
              aria-modal="true"
              aria-labelledby="sensitive-words-modal-title"
              tabindex="-1"
              class="flex h-[720px] max-h-[calc(100vh-64px)] w-[920px] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-lg bg-white shadow-2xl outline-none"
              @click.stop
              @keydown.esc.stop.prevent="requestCloseSensitiveWordsModal"
            >
              <header class="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-4">
                <h2 id="sensitive-words-modal-title" class="truncate text-base font-semibold text-slate-900">敏感词设置</h2>
                <button
                  type="button"
                  class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
                  title="关闭"
                  aria-label="关闭敏感词设置"
                  @click="requestCloseSensitiveWordsModal"
                >
                  <X class="h-5 w-5" />
                </button>
              </header>
              <div class="flex min-h-0 flex-1">
                <ProductArchiveSensitiveWordsPage />
              </div>
            </section>
          </div>
        </Teleport>

        <Teleport to="body">
          <div
            v-if="productListColumnsModalOpen"
            v-floating-layer="floatingLayerBinding('productListColumnsModal')"
            class="fixed inset-0 flex items-center justify-center bg-slate-950/35 p-4"
            data-testid="product-list-field-settings-modal"
            v-backdrop-dismiss="requestCloseProductListColumnsModal"
          >
            <section
              ref="productListColumnsModalRef"
              role="dialog"
              aria-modal="true"
              aria-labelledby="product-list-columns-modal-title"
              tabindex="-1"
              class="flex h-[720px] max-h-[calc(100vh-48px)] w-[920px] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-lg bg-white shadow-2xl outline-none"
              @click.stop
              @keydown.esc.stop.prevent="requestCloseProductListColumnsModal"
            >
              <header class="flex min-h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-5 py-2.5">
                <div class="min-w-0">
                  <h2 id="product-list-columns-modal-title" class="truncate text-base font-semibold text-slate-900">产品列表字段设置</h2>
                  <p class="mt-0.5 text-xs text-slate-500">仅影响你自己的产品清单；无权限字段不会在这里出现。</p>
                </div>
                <button
                  type="button"
                  class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
                  title="关闭"
                  aria-label="关闭产品列表字段设置"
                  @click="requestCloseProductListColumnsModal"
                >
                  <X class="h-5 w-5" />
                </button>
              </header>

              <div class="shrink-0 border-b border-slate-100 px-5 py-3">
                <label class="relative block">
                  <Search class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    v-model.trim="productListColumnSearch"
                    type="search"
                    class="h-9 w-full rounded-md border border-slate-200 bg-white pl-9 pr-3 text-sm text-slate-800 outline-none transition focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                    placeholder="搜索字段"
                    aria-label="搜索产品列表字段"
                  />
                </label>
              </div>

              <div class="min-h-0 flex-1 overflow-y-auto px-5 py-4">
                <div v-if="productListPreferencesLoading && !productListPreferencesLoaded" class="flex min-h-48 items-center justify-center text-sm text-slate-500">正在加载个人设置...</div>
                <div v-else-if="productListPreferencesError && !productListPreferencesLoaded" class="flex min-h-48 flex-col items-center justify-center gap-3 text-sm text-red-600">
                  <span>{{ productListPreferencesError }}</span>
                  <button type="button" class="h-8 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-700 hover:bg-slate-50" @click="loadProductListColumnsDraft(true)">重新加载</button>
                </div>
                <div v-else-if="filteredProductListColumnVisibilityGroups.length" class="grid grid-cols-1 items-start gap-x-8 gap-y-5 md:grid-cols-2 lg:grid-cols-3">
                  <fieldset
                    v-for="group in filteredProductListColumnVisibilityGroups"
                    :key="group.id"
                    class="min-w-0 border-t border-slate-200 pt-3"
                  >
                    <legend class="w-full pr-1">
                      <span class="flex items-center justify-between gap-3">
                        <span class="text-sm font-semibold text-slate-800">{{ group.label }}</span>
                        <span class="flex shrink-0 items-center gap-1 text-[11px] font-medium">
                          <button type="button" class="rounded px-1.5 py-1 text-blue-600 hover:bg-blue-50" @click="setProductListGroupVisible(group, true)">全选</button>
                          <button type="button" class="rounded px-1.5 py-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600" @click="setProductListGroupVisible(group, false)">清空</button>
                        </span>
                      </span>
                    </legend>
                    <div class="mt-2 space-y-0.5">
                      <label
                        v-for="field in group.fields"
                        :key="field.key"
                        class="flex min-h-8 cursor-pointer items-center gap-2.5 rounded-md px-2 text-sm text-slate-700 hover:bg-slate-50"
                      >
                        <input
                          type="checkbox"
                          class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                          :checked="!productListHiddenFieldsDraft.includes(field.key)"
                          @change="setProductListFieldVisible(field.key, $event.target.checked)"
                        />
                        <span class="min-w-0 break-words">{{ field.label }}</span>
                      </label>
                    </div>
                  </fieldset>
                </div>
                <div v-else class="flex min-h-48 items-center justify-center text-sm text-slate-400">没有匹配的字段</div>
              </div>

              <footer class="flex min-h-14 shrink-0 items-center justify-between gap-4 border-t border-slate-200 px-5 py-2.5">
                <div class="flex min-w-0 items-center gap-3">
                  <button
                    type="button"
                    class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md px-2.5 text-xs font-semibold text-blue-600 hover:bg-blue-50 disabled:cursor-not-allowed disabled:text-slate-300"
                    :disabled="!productListPreferencesLoaded || productListPreferencesSaving"
                    @click="showAllProductListFields"
                  >
                    <Eye class="h-3.5 w-3.5" />
                    全部显示
                  </button>
                  <span class="truncate text-xs text-slate-500">已显示 {{ productListSelectedFieldCount }} / {{ productListAvailableFieldKeys.length }} 个字段</span>
                </div>
                <div class="flex shrink-0 items-center gap-2">
                  <button type="button" class="h-8 rounded-md border border-slate-200 bg-white px-4 text-xs font-semibold text-slate-700 hover:bg-slate-50" :disabled="productListPreferencesSaving" @click="requestCloseProductListColumnsModal">取消</button>
                  <button type="button" class="h-8 rounded-md bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-wait disabled:bg-blue-300" :disabled="!productListPreferencesLoaded || productListPreferencesSaving" @click="saveProductListColumns">
                    {{ productListPreferencesSaving ? '正在保存...' : '保存' }}
                  </button>
                </div>
              </footer>
            </section>
          </div>
        </Teleport>

        <Teleport to="body">
          <div
            v-if="priceReviewColumnsModalOpen"
            v-floating-layer="floatingLayerBinding('priceReviewColumnsModal')"
            class="fixed inset-0 flex items-center justify-center bg-slate-950/35 p-4"
            v-backdrop-dismiss="requestClosePriceReviewColumnsModal"
          >
            <section
              ref="priceReviewColumnsModalRef"
              role="dialog"
              aria-modal="true"
              aria-labelledby="price-review-columns-modal-title"
              tabindex="-1"
              class="flex max-h-[calc(100vh-48px)] w-[760px] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-lg bg-white shadow-2xl outline-none"
              @click.stop
              @keydown.esc.stop.prevent="requestClosePriceReviewColumnsModal"
            >
              <header class="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-5">
                <h2 id="price-review-columns-modal-title" class="text-base font-semibold text-slate-900">价格字段显隐</h2>
                <button
                  type="button"
                  class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
                  title="关闭"
                  aria-label="关闭价格字段显隐"
                  @click="requestClosePriceReviewColumnsModal"
                >
                  <X class="h-5 w-5" />
                </button>
              </header>

              <div class="min-h-0 flex-1 overflow-y-auto px-5 py-4">
                <div v-if="priceReviewPreferencesLoading && !priceReviewPreferencesLoaded" class="flex min-h-48 items-center justify-center text-sm text-slate-500">正在加载个人设置...</div>
                <div v-else-if="priceReviewPreferencesError && !priceReviewPreferencesLoaded" class="flex min-h-48 flex-col items-center justify-center gap-3 text-sm text-red-600">
                  <span>{{ priceReviewPreferencesError }}</span>
                  <button type="button" class="h-8 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-700 hover:bg-slate-50" @click="loadPriceReviewColumnsDraft(true)">重新加载</button>
                </div>
                <div v-else class="grid grid-cols-1 gap-x-6 gap-y-5 sm:grid-cols-2 lg:grid-cols-3">
                  <fieldset
                    v-for="group in PRICE_REVIEW_COLUMN_VISIBILITY_GROUPS"
                    :key="group.id"
                    class="min-w-0 border-t border-slate-200 pt-3"
                  >
                    <legend class="pr-2 text-sm font-semibold text-slate-800">{{ group.label }}</legend>
                    <div class="mt-2 space-y-1">
                      <label
                        v-for="field in group.fields"
                        :key="field.key"
                        class="flex min-h-9 cursor-pointer items-center gap-2.5 rounded-md px-2 text-sm text-slate-700 hover:bg-slate-50"
                      >
                        <input
                          type="checkbox"
                          class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                          :checked="!priceReviewHiddenFieldsDraft.includes(field.key)"
                          @change="setPriceReviewFieldVisible(field.key, $event.target.checked)"
                        />
                        <span>{{ field.label }}</span>
                      </label>
                    </div>
                  </fieldset>
                </div>
              </div>

              <footer class="flex h-14 shrink-0 items-center justify-between border-t border-slate-200 px-5">
                <button
                  type="button"
                  class="inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs font-semibold text-blue-600 hover:bg-blue-50 disabled:cursor-not-allowed disabled:text-slate-300"
                  :disabled="!priceReviewPreferencesLoaded || priceReviewPreferencesSaving"
                  @click="showAllPriceReviewFields"
                >
                  <Eye class="h-3.5 w-3.5" />
                  全部显示
                </button>
                <div class="flex items-center gap-2">
                  <button type="button" class="h-8 rounded-md border border-slate-200 bg-white px-4 text-xs font-semibold text-slate-700 hover:bg-slate-50" :disabled="priceReviewPreferencesSaving" @click="requestClosePriceReviewColumnsModal">取消</button>
                  <button type="button" class="h-8 rounded-md bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-wait disabled:bg-blue-300" :disabled="!priceReviewPreferencesLoaded || priceReviewPreferencesSaving" @click="savePriceReviewColumns">
                    {{ priceReviewPreferencesSaving ? '正在保存...' : '保存' }}
                  </button>
                </div>
              </footer>
            </section>
          </div>
        </Teleport>

        <Teleport to="body">
          <div
            v-if="priceFactorDefaultsModalOpen"
            v-floating-layer="floatingLayerBinding('priceFactorDefaultsModal')"
            class="fixed inset-0 flex items-center justify-center bg-slate-950/35 p-4"
            data-testid="price-factor-defaults-modal"
            v-backdrop-dismiss="requestClosePriceFactorDefaultsModal"
          >
            <section
              ref="priceFactorDefaultsModalRef"
              role="dialog"
              aria-modal="true"
              aria-labelledby="price-factor-defaults-modal-title"
              tabindex="-1"
              class="flex max-h-[calc(100vh-48px)] w-[620px] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-lg bg-white shadow-2xl outline-none"
              @click.stop
              @keydown.esc.stop.prevent="requestClosePriceFactorDefaultsModal"
            >
              <header class="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-5">
                <h2 id="price-factor-defaults-modal-title" class="text-base font-semibold text-slate-900">默认系数设置</h2>
                <button
                  type="button"
                  class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
                  title="关闭"
                  aria-label="关闭默认系数设置"
                  @click="requestClosePriceFactorDefaultsModal"
                >
                  <X class="h-5 w-5" />
                </button>
              </header>

              <form class="flex min-h-0 flex-1 flex-col" @submit.prevent="savePriceFactorDefaultsDraft">
                <div class="min-h-0 flex-1 overflow-y-auto px-5 py-5">
                  <div v-if="priceFactorDefaultsLoading" class="flex min-h-52 items-center justify-center text-sm text-slate-500">正在加载默认系数...</div>
                  <div v-else-if="priceFactorDefaultsError && !priceFactorDefaultsLoaded" class="flex min-h-52 flex-col items-center justify-center gap-3 text-sm text-red-600">
                    <span>{{ priceFactorDefaultsError }}</span>
                    <button type="button" class="h-8 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-700 hover:bg-slate-50" @click="loadPriceFactorDefaultsDraft(true)">重新加载</button>
                  </div>
                  <div v-else class="grid grid-cols-1 gap-x-5 gap-y-4 sm:grid-cols-2">
                    <label
                      v-for="field in PRICE_FACTOR_DEFAULT_FIELDS"
                      :key="field.key"
                      class="flex min-w-0 flex-col gap-1.5 text-sm font-medium text-slate-700"
                    >
                      <span>{{ field.label }}</span>
                      <input
                        v-model="priceFactorDefaultsDraft[field.key]"
                        type="number"
                        inputmode="decimal"
                        min="0.01"
                        max="100"
                        step="0.01"
                        :aria-label="field.label"
                        class="h-10 min-w-0 rounded-md border border-slate-200 bg-white px-3 text-right font-mono text-sm text-slate-900 outline-none transition-colors focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                      />
                    </label>
                  </div>
                  <p v-if="priceFactorDefaultsError && priceFactorDefaultsLoaded" class="mt-4 text-sm text-red-600">{{ priceFactorDefaultsError }}</p>
                </div>

                <footer class="flex h-14 shrink-0 items-center justify-end gap-2 border-t border-slate-200 px-5">
                  <button
                    type="button"
                    class="h-8 rounded-md border border-slate-200 bg-white px-4 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-wait disabled:opacity-60"
                    :disabled="priceFactorDefaultsSaving"
                    @click="requestClosePriceFactorDefaultsModal"
                  >
                    取消
                  </button>
                  <button
                    type="submit"
                    class="h-8 rounded-md bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
                    :disabled="!priceFactorDefaultsLoaded || !priceFactorDefaultsDraftValid || priceFactorDefaultsSaving"
                  >
                    {{ priceFactorDefaultsSaving ? '正在保存...' : '保存' }}
                  </button>
                </footer>
              </form>
            </section>
          </div>
        </Teleport>
</template>
