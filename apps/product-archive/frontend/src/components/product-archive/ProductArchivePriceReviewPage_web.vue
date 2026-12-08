<script>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  Check,
  CheckCircle2,
  Clock3,
  Copy,
  Edit3,
  GripVertical,
  History,
  Loader2,
  MessageSquareText,
  Package,
  Plus,
  RefreshCw,
  Save,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from "@lucide/vue";
import {
  loadPlatformFeedbackSourceSummaries,
  PLATFORM_FEEDBACK_CREATED_EVENT,
} from "@platform-ui";
import { useProductArchiveApi } from '@/api';
import ProductArchiveA1FeedbackDrawers from "./ProductArchiveA1FeedbackDrawers_web.vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import { vFloatingLayer } from "./floatingLayerDirective";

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
  ["priceReview.grossMarginRate", "gross-margin"],
  ...PRICE_HEADER_GROUP_DEFINITIONS.flatMap(group => group.columnKeys.map(key => [key, group.key])),
]);
const PRICE_REVIEW_OPERATION_COLUMN_WIDTH = 152;

export default {
  name: "ProductArchivePriceReviewPage",
  components: {
    Check,
    CheckCircle2,
    Clock3,
    Copy,
    Edit3,
    GripVertical,
    History,
    Loader2,
    MessageSquareText,
    Package,
    Plus,
    RefreshCw,
    Save,
    Search,
    ShieldCheck,
    Trash2,
    X,
    ProductArchiveA1FeedbackDrawers,
  },
  directives: { backdropDismiss: vBackdropDismiss,
    floatingLayer: vFloatingLayer,
  },
  setup() {
    const { apiGet, apiPost } = useProductArchiveApi();
    const context = useProductArchiveWorkspaceContext();
    const a1FeedbackCounts = ref({});
    const a1FeedbackSummaryLoading = ref(false);
    const a1FeedbackSummaryError = ref("");
    const a1FeedbackRecordsOpen = ref(false);
    const a1FeedbackRecordsProduct = ref(null);
    let a1FeedbackSummaryRequestSequence = 0;
    let a1FeedbackSummaryTimer = null;
    const bomPriceHistoryOpen = ref(false);
    const bomPriceHistoryProduct = ref(null);
    const bomPriceHistoryRows = ref([]);
    const bomPriceHistorySummary = ref(null);
    const bomPriceHistoryReadAt = ref("");
    const bomPriceHistoryLoading = ref(false);
    const bomPriceHistoryMarkingRead = ref(false);
    const bomPriceHistoryError = ref("");
    const bomPriceHistoryDrawerRef = ref(null);
    const bomPriceHistoryNoteEditingId = ref(null);
    const bomPriceHistoryNoteDraft = ref("");
    const bomPriceHistoryNoteSaving = ref(false);
    const bomPriceHistoryNoteError = ref("");
    let bomPriceHistoryRequestSequence = 0;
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
    const priceReviewTableMinWidth = computed(() => {
      const currentWidth = Number.parseFloat(context.productListTableMinWidth.value) || 0;
      return `${currentWidth + PRICE_REVIEW_OPERATION_COLUMN_WIDTH}px`;
    });
    const priceReviewTableColspan = computed(() => Number(context.productListTableColspan.value || 0) + 1);

    const a1FeedbackSourceId = product => {
      const productId = String(product?.id ?? "").trim();
      return productId ? `price-review:product:${productId}:priceInfo.a1Approved` : "";
    };
    const visibleA1FeedbackSourceIds = computed(() => {
      const a1ColumnVisible = (context.productListColumns.value || [])
        .some(column => column?.key === "priceInfo.a1Approved");
      if (!a1ColumnVisible) return [];
      return [...new Set(
        (context.pagedProductRows.value || [])
          .map(row => a1FeedbackSourceId(row?.product))
          .filter(Boolean),
      )];
    });
    const selectedA1FeedbackSourceId = computed(() => a1FeedbackSourceId(a1FeedbackRecordsProduct.value));
    const a1FeedbackCount = product => {
      const sourceId = a1FeedbackSourceId(product);
      return Math.max(0, Number(a1FeedbackCounts.value[sourceId] || 0));
    };
    const a1FeedbackButtonLabel = product => {
      const count = a1FeedbackCount(product);
      const productName = String(product?.shortName || product?.name || "当前产品").trim();
      const loadState = a1FeedbackSummaryError.value ? "，记录数量加载失败" : "";
      return `查看${productName}的A1价格提议，未完成${count}条${loadState}`;
    };
    const a1FeedbackCountButtonClass = product => (
      a1FeedbackCount(product) > 0
        ? "border-orange-300 bg-orange-50 text-orange-700 hover:border-orange-400 hover:bg-orange-100 hover:text-orange-800 focus:ring-orange-200"
        : "border-slate-200 bg-white text-slate-500 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 focus:ring-blue-200"
    );
    const updateA1FeedbackCount = ({ sourceId, count } = {}) => {
      const normalizedSourceId = String(sourceId || "").trim();
      if (!normalizedSourceId) return;
      a1FeedbackCounts.value = {
        ...a1FeedbackCounts.value,
        [normalizedSourceId]: Math.max(0, Number(count || 0)),
      };
    };
    const loadA1FeedbackSummaries = async () => {
      const sourceIds = visibleA1FeedbackSourceIds.value;
      if (!sourceIds.length) {
        a1FeedbackSummaryRequestSequence += 1;
        a1FeedbackSummaryLoading.value = false;
        a1FeedbackSummaryError.value = "";
        return;
      }
      const sequence = ++a1FeedbackSummaryRequestSequence;
      a1FeedbackSummaryLoading.value = true;
      a1FeedbackSummaryError.value = "";
      try {
        const data = await loadPlatformFeedbackSourceSummaries(apiGet, {
          appId: "product-archive",
          sourceIds,
        });
        if (sequence !== a1FeedbackSummaryRequestSequence) return;
        const nextCounts = { ...a1FeedbackCounts.value };
        for (const sourceId of sourceIds) nextCounts[sourceId] = 0;
        for (const item of Array.isArray(data?.items) ? data.items : []) {
          const sourceId = String(item?.sourceId || "").trim();
          if (sourceId) nextCounts[sourceId] = Math.max(0, Number(item?.openCount || 0));
        }
        a1FeedbackCounts.value = nextCounts;
      } catch (error) {
        if (sequence !== a1FeedbackSummaryRequestSequence) return;
        a1FeedbackSummaryError.value = context.formatApiError(error);
      } finally {
        if (sequence === a1FeedbackSummaryRequestSequence) a1FeedbackSummaryLoading.value = false;
      }
    };
    const openA1FeedbackRecords = product => {
      if (!a1FeedbackSourceId(product)) return;
      a1FeedbackRecordsProduct.value = product;
      a1FeedbackRecordsOpen.value = true;
    };
    const handleA1FeedbackRecordsOpenChange = value => {
      a1FeedbackRecordsOpen.value = Boolean(value);
      if (!a1FeedbackRecordsOpen.value) a1FeedbackRecordsProduct.value = null;
    };
    const handleA1FeedbackCreated = event => {
      const item = event?.detail || {};
      if (item.appId !== "product-archive") return;
      const sourceId = String(item.sourceId || "").trim();
      if (!visibleA1FeedbackSourceIds.value.includes(sourceId)) return;
      loadA1FeedbackSummaries();
    };
    const handleA1FeedbackWindowFocus = () => loadA1FeedbackSummaries();

    const normalizedBomPriceChangeSummary = value => {
      const source = value && typeof value === "object" ? value : {};
      const hasHistory = source.hasHistory === true;
      const direction = hasHistory && source.direction === "up"
        ? "up"
        : (hasHistory && source.direction === "down" ? "down" : "none");
      return {
        hasHistory,
        latestChangeId: source.latestChangeId ?? null,
        direction,
        deltaAmount: hasHistory ? String(source.deltaAmount ?? "").trim() : "",
        unread: hasHistory && source.unread === true,
        changedAt: String(source.changedAt || ""),
      };
    };
    const productBomPriceChangeSummary = product => normalizedBomPriceChangeSummary(product?.bomPriceChange);
    const formatBomPriceAmount = value => {
      const number = Number(value);
      if (!Number.isFinite(number)) return String(value || "-");
      return number.toLocaleString("zh-CN", { minimumFractionDigits: 0, maximumFractionDigits: 2 });
    };
    const bomPriceChangeBubbleText = product => {
      const summary = productBomPriceChangeSummary(product);
      if (!summary.hasHistory) return "-";
      return formatBomPriceAmount(summary.deltaAmount);
    };
    const bomPriceChangeBubbleSymbol = product => {
      const direction = productBomPriceChangeSummary(product).direction;
      return direction === "up" ? "↑" : (direction === "down" ? "↓" : "");
    };
    const bomPriceChangeBubbleClass = product => {
      const summary = productBomPriceChangeSummary(product);
      if (!summary.unread) return "border-slate-200 bg-slate-100 text-slate-500 hover:border-slate-300 hover:bg-slate-200";
      if (summary.direction === "up") return "border-red-200 bg-red-50 text-red-600 hover:border-red-300 hover:bg-red-100";
      return "border-emerald-200 bg-emerald-50 text-emerald-700 hover:border-emerald-300 hover:bg-emerald-100";
    };
    const bomPriceChangeBubbleLabel = product => {
      const summary = productBomPriceChangeSummary(product);
      const productName = String(product?.shortName || product?.name || "当前产品").trim();
      if (!summary.hasHistory) return `查看${productName}的BOM价格历史，暂无变动记录`;
      const direction = summary.direction === "up" ? "上涨" : "下降";
      const readState = summary.unread ? "未读" : "已读";
      return `查看${productName}的BOM价格历史，最近${direction}${formatBomPriceAmount(summary.deltaAmount)}，${readState}`;
    };
    const updateBomPriceChangeSummary = (productId, summary) => {
      const normalized = normalizedBomPriceChangeSummary(summary);
      const id = String(productId || "").trim();
      const collections = [context.productListRows, context.products, context.deletedProducts];
      for (const collectionRef of collections) {
        const rows = Array.isArray(collectionRef?.value) ? collectionRef.value : [];
        for (const product of rows) {
          if (String(product?.id || "").trim() === id) product.bomPriceChange = { ...normalized };
        }
      }
      if (String(bomPriceHistoryProduct.value?.id || "").trim() === id) {
        bomPriceHistoryProduct.value.bomPriceChange = { ...normalized };
      }
      bomPriceHistorySummary.value = normalized;
    };
    const bomPriceHistoryEndpoint = (product, suffix = "") => context.archiveEndpoint(
      `/products/${context.pathSegment(product?.id)}/bom-price-history/${suffix}`,
    );
    const bomPriceHistoryNoteDirty = computed(() => (
      bomPriceHistoryNoteEditingId.value !== null
      && bomPriceHistoryNoteDraft.value.trim().length > 0
    ));
    const resetBomPriceHistoryNoteEditor = () => {
      bomPriceHistoryNoteEditingId.value = null;
      bomPriceHistoryNoteDraft.value = "";
      bomPriceHistoryNoteSaving.value = false;
      bomPriceHistoryNoteError.value = "";
    };
    const beginBomPriceHistoryNoteEdit = item => {
      if (String(bomPriceHistoryNoteEditingId.value) === String(item?.id)) return;
      const begin = () => {
        bomPriceHistoryNoteEditingId.value = item?.id ?? null;
        bomPriceHistoryNoteDraft.value = "";
        bomPriceHistoryNoteError.value = "";
        nextTick(() => document.getElementById(`bom-price-history-note-${item?.id}`)?.focus());
      };
      if (
        bomPriceHistoryNoteDirty.value
        && String(bomPriceHistoryNoteEditingId.value) !== String(item?.id)
      ) {
        context.askConfirm({
          title: "是否放弃修改",
          message: "当前变化说明尚未保存，放弃后填写的内容不会保留。",
          cancelText: "继续填写",
          cancelTone: "primary",
          confirmText: "确认放弃",
          tone: "danger",
          action: begin,
        });
        return;
      }
      begin();
    };
    const cancelBomPriceHistoryNoteEdit = () => resetBomPriceHistoryNoteEditor();
    const saveBomPriceHistoryNote = async item => {
      const product = bomPriceHistoryProduct.value;
      if (
        !product?.id
        || !item?.id
        || bomPriceHistoryNoteSaving.value
        || !bomPriceHistoryNoteDirty.value
      ) return;
      bomPriceHistoryNoteSaving.value = true;
      bomPriceHistoryNoteError.value = "";
      try {
        const response = await apiPost(
          bomPriceHistoryEndpoint(product, `${context.pathSegment(item.id)}/notes/`),
          { changeNote: bomPriceHistoryNoteDraft.value },
        );
        const savedNote = response?.item;
        if (savedNote?.id) {
          bomPriceHistoryRows.value = bomPriceHistoryRows.value.map(row => (
            String(row?.id) === String(item.id)
              ? { ...row, notes: [savedNote, ...(Array.isArray(row.notes) ? row.notes : [])] }
              : row
          ));
        }
        resetBomPriceHistoryNoteEditor();
        context.notify("变化说明已添加");
      } catch (error) {
        bomPriceHistoryNoteError.value = context.formatApiError(error);
      } finally {
        bomPriceHistoryNoteSaving.value = false;
      }
    };
    const loadBomPriceHistory = async product => {
      if (!product?.id) return;
      const requestSequence = ++bomPriceHistoryRequestSequence;
      bomPriceHistoryLoading.value = true;
      bomPriceHistoryError.value = "";
      try {
        const response = await apiGet(bomPriceHistoryEndpoint(product));
        if (requestSequence !== bomPriceHistoryRequestSequence || !bomPriceHistoryOpen.value) return;
        bomPriceHistoryProduct.value = { ...product, ...(response?.product || {}) };
        bomPriceHistoryRows.value = Array.isArray(response?.items) ? response.items : [];
        bomPriceHistoryReadAt.value = String(response?.readAt || "");
        updateBomPriceChangeSummary(product.id, response?.summary);
      } catch (error) {
        if (requestSequence !== bomPriceHistoryRequestSequence || !bomPriceHistoryOpen.value) return;
        bomPriceHistoryError.value = context.formatApiError(error);
      } finally {
        if (requestSequence === bomPriceHistoryRequestSequence) bomPriceHistoryLoading.value = false;
      }
    };
    const openBomPriceHistory = product => {
      if (!product?.id) return;
      resetBomPriceHistoryNoteEditor();
      bomPriceHistoryProduct.value = product;
      bomPriceHistoryRows.value = [];
      bomPriceHistorySummary.value = productBomPriceChangeSummary(product);
      bomPriceHistoryReadAt.value = "";
      bomPriceHistoryError.value = "";
      bomPriceHistoryOpen.value = true;
      loadBomPriceHistory(product);
      nextTick(() => bomPriceHistoryDrawerRef.value?.focus?.());
    };
    const closeBomPriceHistory = () => {
      bomPriceHistoryRequestSequence += 1;
      bomPriceHistoryOpen.value = false;
      bomPriceHistoryLoading.value = false;
      bomPriceHistoryMarkingRead.value = false;
      bomPriceHistoryError.value = "";
      resetBomPriceHistoryNoteEditor();
    };
    const requestCloseBomPriceHistory = () => {
      if (!bomPriceHistoryNoteDirty.value) {
        closeBomPriceHistory();
        return;
      }
      context.askConfirm({
        title: "是否放弃修改",
        message: "当前变化说明尚未保存，关闭后填写的内容不会保留。",
        cancelText: "继续填写",
        cancelTone: "primary",
        confirmText: "确认放弃",
        tone: "danger",
        action: closeBomPriceHistory,
      });
    };
    const markBomPriceHistoryRead = async () => {
      const product = bomPriceHistoryProduct.value;
      const summary = normalizedBomPriceChangeSummary(bomPriceHistorySummary.value);
      if (!product?.id || !summary.hasHistory || !summary.unread || bomPriceHistoryMarkingRead.value) return;
      bomPriceHistoryMarkingRead.value = true;
      try {
        const response = await apiPost(bomPriceHistoryEndpoint(product, "read/"), {});
        bomPriceHistoryReadAt.value = String(response?.readAt || "");
        updateBomPriceChangeSummary(product.id, response?.summary);
        if (context.priceReviewUnreadOnly.value) await context.loadProductListData(true);
      } catch (error) {
        context.notify(`标记已阅失败：${context.formatApiError(error)}`);
      } finally {
        bomPriceHistoryMarkingRead.value = false;
      }
    };
    const formatBomPriceHistoryTime = value => {
      const date = new Date(value);
      if (Number.isNaN(date.getTime())) return "-";
      return date.toLocaleString("zh-CN", {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      });
    };
    const bomPriceHistoryDirectionLabel = row => row?.direction === "up" ? "上涨" : "下降";
    const bomPriceHistoryDirectionClass = row => row?.direction === "up"
      ? "border-red-200 bg-red-50 text-red-600"
      : "border-emerald-200 bg-emerald-50 text-emerald-700";
    const bomPriceHistoryProductTitle = computed(() => String(
      bomPriceHistoryProduct.value?.shortName
      || bomPriceHistoryProduct.value?.name
      || "产品",
    ).trim());
    const bomPriceHistoryProductSubtitle = computed(() => [
      bomPriceHistoryProduct.value?.kingdeeCode,
      bomPriceHistoryProduct.value?.model,
    ].map(value => String(value || "").trim()).filter(Boolean).join(" · "));

    watch(visibleA1FeedbackSourceIds, () => loadA1FeedbackSummaries(), { immediate: true });
    watch(bomPriceHistoryNoteDirty, value => {
      context.setBomPriceHistoryNoteDraftDirty?.(value);
    }, { immediate: true, flush: "sync" });
    context.setBomPriceHistoryNoteDraftDiscardHandler?.(closeBomPriceHistory);
    onMounted(() => {
      window.addEventListener("focus", handleA1FeedbackWindowFocus);
      window.addEventListener(PLATFORM_FEEDBACK_CREATED_EVENT, handleA1FeedbackCreated);
      a1FeedbackSummaryTimer = window.setInterval(loadA1FeedbackSummaries, 60_000);
    });
    onBeforeUnmount(() => {
      a1FeedbackSummaryRequestSequence += 1;
      window.clearInterval(a1FeedbackSummaryTimer);
      window.removeEventListener("focus", handleA1FeedbackWindowFocus);
      window.removeEventListener(PLATFORM_FEEDBACK_CREATED_EVENT, handleA1FeedbackCreated);
      context.setBomPriceHistoryNoteDraftDirty?.(false);
      context.setBomPriceHistoryNoteDraftDiscardHandler?.(null);
    });

    return {
      ...context,
      productListPriceHeaderGroups,
      productListPriceColumnClass,
      priceReviewTableMinWidth,
      priceReviewTableColspan,
      a1FeedbackCounts,
      a1FeedbackSummaryLoading,
      a1FeedbackSummaryError,
      a1FeedbackRecordsOpen,
      a1FeedbackRecordsProduct,
      selectedA1FeedbackSourceId,
      a1FeedbackCount,
      a1FeedbackButtonLabel,
      a1FeedbackCountButtonClass,
      updateA1FeedbackCount,
      openA1FeedbackRecords,
      handleA1FeedbackRecordsOpenChange,
      bomPriceHistoryOpen,
      bomPriceHistoryProduct,
      bomPriceHistoryRows,
      bomPriceHistorySummary,
      bomPriceHistoryReadAt,
      bomPriceHistoryLoading,
      bomPriceHistoryMarkingRead,
      bomPriceHistoryError,
      bomPriceHistoryDrawerRef,
      bomPriceHistoryNoteEditingId,
      bomPriceHistoryNoteDraft,
      bomPriceHistoryNoteSaving,
      bomPriceHistoryNoteError,
      bomPriceHistoryNoteDirty,
      bomPriceHistoryProductTitle,
      bomPriceHistoryProductSubtitle,
      productBomPriceChangeSummary,
      bomPriceChangeBubbleText,
      bomPriceChangeBubbleSymbol,
      bomPriceChangeBubbleClass,
      bomPriceChangeBubbleLabel,
      openBomPriceHistory,
      closeBomPriceHistory,
      requestCloseBomPriceHistory,
      loadBomPriceHistory,
      markBomPriceHistoryRead,
      beginBomPriceHistoryNoteEdit,
      cancelBomPriceHistoryNoteEdit,
      saveBomPriceHistoryNote,
      formatBomPriceAmount,
      formatBomPriceHistoryTime,
      bomPriceHistoryDirectionLabel,
      bomPriceHistoryDirectionClass,
      PRICE_REVIEW_OPERATION_COLUMN_WIDTH,
      Check,
      CheckCircle2,
      Clock3,
      Copy,
      Edit3,
      GripVertical,
      History,
      Loader2,
      MessageSquareText,
      Package,
      Plus,
      RefreshCw,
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
  <div data-product-view="price-review" class="min-h-0 flex flex-1 flex-col">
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
          <table class="visit-grid-table customer-list-table product-list-table price-review-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" :style="{ minWidth: priceReviewTableMinWidth }">
            <colgroup>
              <col :style="{ width: `${PRODUCT_LIST_INDEX_COLUMN_WIDTH}px` }" />
              <col v-for="column in productListColumns" :key="`${column.key}-col`" :style="{ width: `${column.width || 160}px` }" />
              <col :style="{ width: `${PRICE_REVIEW_OPERATION_COLUMN_WIDTH}px` }" />
            </colgroup>
            <thead class="sticky top-0 z-30 bg-white">
              <template v-if="productView === 'priceReview'">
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
                      <button
                        v-if="header.column.key === 'priceInfo.bomPrice'"
                        type="button"
                        data-testid="price-review-unread-filter"
                        class="mt-1 inline-flex h-7 min-w-[86px] items-center justify-center rounded-md border px-2.5 text-xs font-semibold transition-colors focus:outline-none focus:ring-2 focus:ring-blue-200 disabled:cursor-not-allowed disabled:opacity-50"
                        :class="priceReviewUnreadOnly ? 'border-blue-600 bg-blue-600 text-white hover:bg-blue-700' : 'border-slate-200 bg-white text-slate-500 hover:border-blue-300 hover:text-blue-700'"
                        :aria-pressed="priceReviewUnreadOnly"
                        :disabled="priceReviewInlineSaving || recycleMode"
                        title="筛选当前账号尚未阅读的BOM价格变动"
                        @pointerdown.stop
                        @click.stop="togglePriceReviewUnreadOnly"
                      >只看未阅</button>
                      <div v-if="header.column.filter === 'name'" class="product-table-search-filter mt-1" :class="{ 'is-active': productFilters.name }">
                        <input v-model.trim="productFilters.name" class="product-table-search-input" placeholder="搜索名称" :disabled="Boolean(priceReviewEditingProductId)" />
                        <button v-if="productFilters.name" type="button" class="crm-filter-clear product-table-filter-clear" :disabled="Boolean(priceReviewEditingProductId)" @click.stop="clearProductFilter('name')">×</button>
                      </div>
                      <div v-else-if="header.column.filter === 'model'" class="product-table-search-filter mt-1" :class="{ 'is-active': productFilters.model }">
                        <input v-model.trim="productFilters.model" class="product-table-search-input" placeholder="搜索型号" :disabled="Boolean(priceReviewEditingProductId)" />
                        <button v-if="productFilters.model" type="button" class="crm-filter-clear product-table-filter-clear" :disabled="Boolean(priceReviewEditingProductId)" @click.stop="clearProductFilter('model')">×</button>
                      </div>
                      <div v-else-if="header.column.filter === 'code'" class="product-table-search-filter mt-1" :class="{ 'is-active': productFilters.code }">
                        <input v-model.trim="productFilters.code" class="product-table-search-input" placeholder="搜索代码" :disabled="Boolean(priceReviewEditingProductId)" />
                        <button v-if="productFilters.code" type="button" class="crm-filter-clear product-table-filter-clear" :disabled="Boolean(priceReviewEditingProductId)" @click.stop="clearProductFilter('code')">×</button>
                      </div>
                      <div v-else-if="header.column.filter === 'levelTwo'" class="product-table-filter relative mt-1" data-product-table-filter-surface data-product-table-filter-key="levelTwo" @mousedown.stop @click.stop>
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('levelTwo')" :disabled="Boolean(priceReviewEditingProductId)" @click="toggleProductTableFilter('levelTwo')">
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
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('category')" :disabled="Boolean(priceReviewEditingProductId) || !productFilters.levelTwo" @click="toggleProductTableFilter('category')">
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
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('levelFour')" :disabled="Boolean(priceReviewEditingProductId) || !productFilters.category" @click="toggleProductTableFilter('levelFour')">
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
                        <button type="button" class="crm-filter-trigger product-table-filter-trigger w-full px-2 text-xs" :class="productTableFilterButtonClass('status')" :disabled="Boolean(priceReviewEditingProductId)" @click="toggleProductTableFilter('status')">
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
                    rowspan="2"
                    class="price-review-operation-head sticky right-0 top-0 z-50 whitespace-nowrap border-b border-l border-slate-200 bg-gray-50 px-2 text-center font-semibold shadow-[-5px_0_12px_-7px_rgba(15,23,42,0.45)]"
                  >
                    操作
                  </th>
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
                  <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold">序号</th>
                  <th
                    v-for="column in productListColumns"
                    :key="`${column.key}-head`"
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
                <tr>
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
                    <div v-else-if="column.filter === 'levelFour'" class="product-table-filter relative" data-product-table-filter-surface data-product-table-filter-key="levelFour" @mousedown.stop @click.stop>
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
              <tr
                v-for="row in pagedProductRows"
                :key="row.product.id"
                class="customer-list-row group cursor-pointer"
                :class="{ 'price-review-row-editing': priceReviewInlineEditing(row.product) }"
                @click="hideProductParameterTooltip(); openProductDrawer(row.product)"
              >
                <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 group-hover:bg-blue-50/40">{{ row.rowNumber }}</td>
                <td
                  v-for="column in productListColumns"
                  :key="`${row.product.id}-${column.key}`"
                  class="whitespace-normal break-words px-2.5 py-1.5"
                  :class="[
                    productListCellClass(column),
                    productView === 'priceReview' ? productListPriceColumnClass(column) : '',
                    column.frozen ? 'sticky z-20 bg-white group-hover:bg-blue-50/40' : '',
                    column.frozenEdge ? 'border-r border-slate-300' : '',
                  ]"
                  :style="column.frozen ? { left: `${column.frozenLeft}px` } : undefined"
                >
                  <div
                    v-if="column.key === 'priceInfo.bomPrice'"
                    class="flex min-w-0 items-center justify-between gap-2"
                  >
                    <button
                      type="button"
                      class="grid h-7 w-[82px] shrink-0 grid-cols-[14px_minmax(0,1fr)] items-center rounded-full border px-2 text-[11px] font-bold tabular-nums transition-colors focus:outline-none focus:ring-2 focus:ring-blue-200"
                      :class="bomPriceChangeBubbleClass(row.product)"
                      :title="bomPriceChangeBubbleLabel(row.product)"
                      :aria-label="bomPriceChangeBubbleLabel(row.product)"
                      @pointerdown.stop
                      @click.stop="openBomPriceHistory(row.product)"
                    >
                      <span class="text-left text-[13px] leading-none" aria-hidden="true">{{ bomPriceChangeBubbleSymbol(row.product) }}</span>
                      <span class="min-w-0 truncate text-right">{{ bomPriceChangeBubbleText(row.product) }}</span>
                    </button>
                    <input
                      v-if="priceReviewInlineFieldEditable(row.product, column.key)"
                      :value="priceReviewInlineInputValue(column.key)"
                      type="number"
                      step="0.01"
                      inputmode="decimal"
                      class="price-review-inline-input h-8 min-w-0 flex-1 rounded-md border border-blue-300 bg-white px-2 text-right font-mono text-xs text-slate-800 outline-none transition-colors focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                      :aria-label="`编辑${column.label}`"
                      :disabled="priceReviewInlineSaving"
                      @pointerdown.stop
                      @click.stop
                      @input="setPriceReviewInlineValue(row.product, column.key, $event)"
                      @keydown.enter.stop.prevent="savePriceReviewInlineEdit(row.product)"
                      @keydown.esc.stop.prevent="cancelPriceReviewInlineEdit"
                    />
                    <span v-else class="min-w-0 flex-1 truncate text-right" :title="priceReviewInlineCellValue(row.product, column)">{{ priceReviewInlineDisplayValue(row.product, column) }}</span>
                  </div>
                  <div
                    v-else-if="column.key === 'priceInfo.a1Approved'"
                    class="flex min-w-0 items-center justify-end gap-1.5"
                  >
                    <input
                      v-if="priceReviewInlineFieldEditable(row.product, column.key)"
                      :value="priceReviewInlineInputValue(column.key)"
                      type="number"
                      step="0.01"
                      inputmode="decimal"
                      class="price-review-inline-input h-8 min-w-0 flex-1 rounded-md border border-blue-300 bg-white px-2 text-right font-mono text-xs text-slate-800 outline-none transition-colors focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                      :aria-label="`编辑${column.label}`"
                      :disabled="priceReviewInlineSaving"
                      @pointerdown.stop
                      @click.stop
                      @input="setPriceReviewInlineValue(row.product, column.key, $event)"
                      @keydown.enter.stop.prevent="savePriceReviewInlineEdit(row.product)"
                      @keydown.esc.stop.prevent="cancelPriceReviewInlineEdit"
                    />
                    <span v-else class="min-w-0 flex-1 truncate text-right tabular-nums" :title="priceReviewInlineCellValue(row.product, column)">{{ priceReviewInlineDisplayValue(row.product, column) }}</span>
                    <button
                      type="button"
                      class="inline-flex h-7 min-w-[42px] shrink-0 items-center justify-center gap-1 rounded-md border px-1.5 text-[11px] font-semibold tabular-nums transition-colors focus:outline-none focus:ring-2"
                      :class="a1FeedbackCountButtonClass(row.product)"
                      :title="a1FeedbackButtonLabel(row.product)"
                      :aria-label="a1FeedbackButtonLabel(row.product)"
                      :aria-busy="a1FeedbackSummaryLoading"
                      data-testid="a1-feedback-count"
                      @pointerdown.stop
                      @click.stop="openA1FeedbackRecords(row.product)"
                    >
                      <MessageSquareText class="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{{ a1FeedbackCount(row.product) }}</span>
                    </button>
                  </div>
                  <input
                    v-else-if="priceReviewInlineFieldEditable(row.product, column.key)"
                    :value="priceReviewInlineInputValue(column.key)"
                    type="number"
                    step="0.01"
                    inputmode="decimal"
                    class="price-review-inline-input h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-right font-mono text-xs text-slate-800 outline-none transition-colors focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                    :aria-label="`编辑${column.label}`"
                    :disabled="priceReviewInlineSaving"
                    @pointerdown.stop
                    @click.stop
                    @input="setPriceReviewInlineValue(row.product, column.key, $event)"
                    @keydown.enter.stop.prevent="savePriceReviewInlineEdit(row.product)"
                    @keydown.esc.stop.prevent="cancelPriceReviewInlineEdit"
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
                  <div v-else class="crm-line-clamp-2" :title="priceReviewInlineCellValue(row.product, column)">{{ priceReviewInlineDisplayValue(row.product, column) }}</div>
                </td>
                <td
                  class="price-review-operation-cell sticky right-0 z-30 border-b border-l border-slate-200 bg-white px-2 py-1.5 text-center shadow-[-5px_0_12px_-7px_rgba(15,23,42,0.45)]"
                  @pointerdown.stop
                  @click.stop
                >
                  <div v-if="priceReviewInlineEditing(row.product)" class="flex items-center justify-center gap-1.5">
                    <button
                      type="button"
                      class="inline-flex h-7 min-w-[56px] items-center justify-center gap-1 rounded-md bg-blue-600 px-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-wait disabled:bg-blue-300"
                      :disabled="priceReviewInlineSaving"
                      @click="savePriceReviewInlineEdit(row.product)"
                    >
                      <Loader2 v-if="priceReviewInlineSaving" class="h-3.5 w-3.5 animate-spin" />
                      <Save v-else class="h-3.5 w-3.5" />
                      保存
                    </button>
                    <button
                      type="button"
                      class="inline-flex h-7 min-w-[56px] items-center justify-center gap-1 rounded-md border border-slate-200 bg-white px-2 text-xs font-semibold text-slate-600 transition-colors hover:bg-slate-50 hover:text-slate-800 disabled:cursor-wait disabled:opacity-50"
                      :disabled="priceReviewInlineSaving"
                      @click="cancelPriceReviewInlineEdit"
                    >
                      <X class="h-3.5 w-3.5" />
                      取消
                    </button>
                  </div>
                  <button
                    v-else
                    type="button"
                    class="inline-flex h-7 min-w-[64px] items-center justify-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2.5 text-xs font-semibold text-blue-700 transition-colors hover:border-blue-300 hover:bg-blue-100 disabled:cursor-not-allowed disabled:border-slate-200 disabled:bg-slate-100 disabled:text-slate-400"
                    :disabled="priceReviewInlineSaving || !priceReviewProductCanEdit(row.product)"
                    :title="priceReviewProductCanEdit(row.product) ? '编辑该产品价格' : (recycleMode ? '回收站产品不可编辑' : '当前账号没有可编辑的价格字段')"
                    @click="startPriceReviewInlineEdit(row.product)"
                  >
                    <Edit3 class="h-3.5 w-3.5" />
                    编辑
                  </button>
                </td>
              </tr>
              <tr v-if="!pagedProducts.length">
                <td :colspan="priceReviewTableColspan" class="px-4 py-16 text-center text-sm text-slate-400">{{ archiveLoading || productListLoading || recycleLoading ? '正在加载产品数据...' : (recycleMode ? '产品回收站暂无记录' : '暂无产品数据') }}</td>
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
                  @click="setProductListPage(page)"
                >
                  {{ page }}
                </button>
              </template>
              <button
                type="button"
                class="rounded-[4px] px-2.5 py-1 text-xs text-gray-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40"
                :disabled="productListPage >= productListTotalPages"
                @click="setProductListPage(productListPage + 1)"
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

          <Teleport to="body">
            <div
              v-if="bomPriceHistoryOpen"
              v-floating-layer="floatingLayerBinding('bomPriceHistoryDrawer')"
              class="fixed inset-0 flex justify-end"
              role="presentation"
            >
              <div class="absolute inset-0 bg-slate-950/25" v-backdrop-dismiss="requestCloseBomPriceHistory" />
              <section
                ref="bomPriceHistoryDrawerRef"
                class="crm-drawer-slide-in relative flex h-full w-[460px] max-w-[94vw] flex-col bg-white shadow-2xl outline-none"
                role="dialog"
                aria-modal="true"
                aria-labelledby="bom-price-history-title"
                tabindex="-1"
                @click.stop
                @keydown.esc.stop.prevent="requestCloseBomPriceHistory"
              >
                <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-4">
                  <div class="min-w-0 flex-1">
                    <div class="flex items-center gap-2 text-xs font-semibold text-slate-400">
                      <History class="h-3.5 w-3.5" />BOM价格历史
                    </div>
                    <h2 id="bom-price-history-title" class="mt-1 truncate text-base font-bold text-slate-900">{{ bomPriceHistoryProductTitle }}</h2>
                    <div v-if="bomPriceHistoryProductSubtitle" class="mt-0.5 truncate text-xs text-slate-500">{{ bomPriceHistoryProductSubtitle }}</div>
                  </div>
                  <div class="flex shrink-0 items-center gap-2">
                    <button
                      type="button"
                      class="inline-flex h-8 min-w-[72px] items-center justify-center gap-1.5 rounded-md px-3 text-xs font-semibold transition-colors"
                      :class="bomPriceHistorySummary?.hasHistory && bomPriceHistorySummary?.unread ? 'bg-blue-600 text-white hover:bg-blue-700' : 'border border-slate-200 bg-slate-100 text-slate-400'"
                      :disabled="bomPriceHistoryLoading || bomPriceHistoryMarkingRead || !bomPriceHistorySummary?.hasHistory || !bomPriceHistorySummary?.unread"
                      @click="markBomPriceHistoryRead"
                    >
                      <Loader2 v-if="bomPriceHistoryMarkingRead" class="h-3.5 w-3.5 animate-spin" />
                      <CheckCircle2 v-else class="h-3.5 w-3.5" />
                      已阅
                    </button>
                    <button
                      type="button"
                      class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
                      title="关闭"
                      aria-label="关闭BOM价格历史"
                      @click="requestCloseBomPriceHistory"
                    >
                      <X class="h-4.5 w-4.5" />
                    </button>
                  </div>
                </header>

                <div class="min-h-0 flex-1 overflow-y-auto bg-slate-50 px-5 py-5">
                  <div v-if="bomPriceHistoryLoading" class="flex h-40 items-center justify-center gap-2 text-sm font-semibold text-slate-400">
                    <Loader2 class="h-4 w-4 animate-spin" />正在加载历史...
                  </div>
                  <div v-else-if="bomPriceHistoryError" class="flex h-40 flex-col items-center justify-center gap-3 rounded-md border border-red-100 bg-red-50 px-5 text-center text-sm font-semibold text-red-600">
                    <span>{{ bomPriceHistoryError }}</span>
                    <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-red-200 bg-white px-3 text-xs text-red-600 hover:bg-red-50" @click="loadBomPriceHistory(bomPriceHistoryProduct)">
                      <RefreshCw class="h-3.5 w-3.5" />重新加载
                    </button>
                  </div>
                  <div v-else-if="!bomPriceHistoryRows.length" class="flex h-48 flex-col items-center justify-center rounded-md border border-dashed border-slate-300 bg-white px-6 text-center">
                    <History class="h-7 w-7 text-slate-300" />
                    <div class="mt-3 text-sm font-semibold text-slate-500">暂无BOM价格变动</div>
                    <div class="mt-1 text-xs text-slate-400">下一次BOM价格发生变化后会记录在这里</div>
                  </div>
                  <div v-else class="space-y-3">
                    <article
                      v-for="item in bomPriceHistoryRows"
                      :key="item.id"
                      class="rounded-md border border-slate-200 bg-white p-4 shadow-sm"
                    >
                      <div class="flex items-start justify-between gap-3">
                        <span class="inline-flex h-7 min-w-[86px] items-center justify-center rounded-full border px-2.5 text-xs font-bold tabular-nums" :class="bomPriceHistoryDirectionClass(item)">
                          {{ item.direction === 'up' ? '↑' : '↓' }}{{ formatBomPriceAmount(item.deltaAmount) }}
                        </span>
                        <span class="inline-flex shrink-0 items-center gap-1 text-[11px] text-slate-400">
                          <Clock3 class="h-3.5 w-3.5" />{{ formatBomPriceHistoryTime(item.changedAt) }}
                        </span>
                      </div>
                      <div class="mt-4 grid grid-cols-[minmax(0,1fr)_24px_minmax(0,1fr)] items-center rounded-md border border-slate-100 bg-slate-50 px-3 py-3 text-center">
                        <div class="min-w-0">
                          <div class="text-[11px] text-slate-400">调整前</div>
                          <div class="mt-1 truncate font-mono text-sm font-semibold text-slate-700" :title="item.previousPrice">¥{{ formatBomPriceAmount(item.previousPrice) }}</div>
                        </div>
                        <span class="text-slate-300">→</span>
                        <div class="min-w-0">
                          <div class="text-[11px] text-slate-400">调整后</div>
                          <div class="mt-1 truncate font-mono text-sm font-bold text-slate-900" :title="item.currentPrice">¥{{ formatBomPriceAmount(item.currentPrice) }}</div>
                        </div>
                      </div>
                      <div v-if="item.notes?.length" class="mt-3 border-t border-slate-100 pt-3">
                        <div class="flex items-center justify-between text-[11px] font-semibold text-blue-600">
                          <span>变化说明</span>
                          <span class="font-normal text-slate-400">{{ item.notes.length }} 条</span>
                        </div>
                        <div class="mt-2 space-y-3">
                          <div
                            v-for="note in item.notes"
                            :key="note.id"
                            class="border-l-2 border-blue-200 py-0.5 pl-3"
                          >
                            <p class="whitespace-pre-wrap break-words text-xs leading-5 text-slate-700">{{ note.content }}</p>
                            <div class="mt-1.5 flex items-center justify-between gap-3 text-[11px] text-slate-400">
                              <span class="min-w-0 truncate" :title="note.createdByName || note.createdBy || '系统'">填写人：{{ note.createdByName || note.createdBy || '系统' }}</span>
                              <span class="inline-flex shrink-0 items-center gap-1"><Clock3 class="h-3 w-3" />{{ formatBomPriceHistoryTime(note.createdAt) }}</span>
                            </div>
                          </div>
                        </div>
                      </div>
                      <div
                        v-if="String(bomPriceHistoryNoteEditingId) === String(item.id)"
                        class="mt-3 rounded-md border border-blue-200 bg-blue-50/70 px-3 py-3"
                      >
                        <label :for="`bom-price-history-note-${item.id}`" class="text-[11px] font-semibold text-blue-600">变化说明</label>
                        <textarea
                          :id="`bom-price-history-note-${item.id}`"
                          v-model="bomPriceHistoryNoteDraft"
                          data-testid="bom-price-history-note-input"
                          class="mt-2 min-h-24 w-full resize-y rounded-md border border-slate-200 bg-white px-3 py-2 text-sm leading-5 text-slate-800 outline-none transition focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                          maxlength="1000"
                          placeholder="新增一条BOM价格变化说明"
                          :disabled="bomPriceHistoryNoteSaving"
                        />
                        <div v-if="bomPriceHistoryNoteError" class="mt-1.5 text-xs font-medium text-red-600">{{ bomPriceHistoryNoteError }}</div>
                        <div class="mt-2 flex justify-end gap-2">
                          <button
                            type="button"
                            class="inline-flex h-8 items-center justify-center rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 transition hover:bg-slate-50"
                            :disabled="bomPriceHistoryNoteSaving"
                            @click="cancelBomPriceHistoryNoteEdit"
                          >取消</button>
                          <button
                            type="button"
                            data-testid="bom-price-history-note-save"
                            class="inline-flex h-8 min-w-[68px] items-center justify-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
                            :disabled="bomPriceHistoryNoteSaving || !bomPriceHistoryNoteDirty"
                            @click="saveBomPriceHistoryNote(item)"
                          >
                            <Loader2 v-if="bomPriceHistoryNoteSaving" class="h-3.5 w-3.5 animate-spin" />
                            <Save v-else class="h-3.5 w-3.5" />保存
                          </button>
                        </div>
                      </div>
                      <div class="mt-3 grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-3 text-xs text-slate-500">
                        <span class="min-w-0 truncate">{{ bomPriceHistoryDirectionLabel(item) }} {{ formatBomPriceAmount(item.deltaAmount) }}</span>
                        <button
                          type="button"
                          data-testid="bom-price-history-note-action"
                          class="inline-flex h-7 items-center justify-center gap-1 rounded-md px-2 text-xs font-semibold text-blue-600 transition hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:text-slate-300"
                          aria-label="新增一条BOM价格变化说明"
                          :disabled="bomPriceHistoryNoteSaving"
                          @click="beginBomPriceHistoryNoteEdit(item)"
                        >
                          <Edit3 class="h-3.5 w-3.5" />填写
                        </button>
                        <span class="min-w-0 truncate text-right" :title="item.changedByName || item.changedBy || '系统'">操作人：{{ item.changedByName || item.changedBy || '系统' }}</span>
                      </div>
                    </article>
                  </div>
                </div>
              </section>
            </div>
          </Teleport>
          <ProductArchiveA1FeedbackDrawers
            :open="a1FeedbackRecordsOpen"
            :product="a1FeedbackRecordsProduct"
            :source-id="selectedA1FeedbackSourceId"
            @update:open="handleA1FeedbackRecordsOpenChange"
            @count-change="updateA1FeedbackCount"
          />
  </div>
</template>
