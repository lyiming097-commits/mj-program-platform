<script setup>
import { Archive, AlertCircle, CalendarClock, CheckCircle2, ChevronRight, ClipboardList, Download, Eye, FileText, Pencil, Plus, ReceiptText, RefreshCcw, RotateCcw, Search, ShieldCheck, Trash2, Truck, X } from "@lucide/vue";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import ContractScanViewer from "@/components/contracts/ContractScanViewer.vue";
import CreateOrderDialog from "@/components/orders/CreateOrderDialog.vue";
import OrderDetailDrawer from "@/components/orders/OrderDetailDrawer.vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import StatusBadge from "@/components/ui/StatusBadge.vue";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import { hiddenOrderStepIds, stageTabs } from "@/constants";
import { useProductionOrderStore } from "@/stores/useProductionOrderStore";
import { exportCsv } from "@/utils/csvExport";

const props = defineProps({ completed: Boolean });
const store = useProductionOrderStore();
const createOpen = ref(false);
const recycleMode = ref(false);
const confirmAction = ref(null);
const confirmError = ref("");
const contractScanTarget = ref(null);
const contractScanError = ref("");
const contractScanLoading = ref(false);
const activeTab = ref(props.completed ? "done" : "");
const viewMode = ref("orders");
const opportunityRows = ref([]);
const opportunityLoading = ref(false);
const opportunityError = ref("");
const expandedOpportunityId = ref("");
const opportunityContextId = ref("");
const completedCustomer = ref("");
const completedFrom = ref("");
const completedTo = ref("");
const tableDrag = { active: false, startX: 0, startScrollLeft: 0, moved: false };
let searchTimer;
let opportunityRequestSequence = 0;
let orderUrlReady = false;
let completedWatchInitialized = false;
let contractScanRequestSequence = 0;
let detailOpeningPromise = null;
let detailReturnFocusTarget = null;
const orderRowRefs = new Map();
// Cross-module links (CRM, task center, workshop) can request a concrete
// order. Keep that request separate from the free-text list filter so the
// first successful list response can open the detail drawer deterministically.
const pendingOpenOrderNo = ref("");
// A list-row action carries a concrete destination into the detail drawer.
// Keeping the intent outside the order payload avoids mutating server data just
// to remember which tab the operator asked to open.
const detailInitialTab = ref("");
const detailInitialStep = ref("");
const detailOpeningOrderNo = ref("");
const detailFailedOrderNo = ref("");
const dashboard = computed(() => store.state.dashboard || {});
const stageCounts = computed(() => dashboard.value.stageCounts || {});
const stepCounts = computed(() => dashboard.value.stepCounts || {});
// Keep the create affordance in sync with the server's write boundary.  A
// production/finance-only account may still read order data, but the API
// intentionally rejects creating a demand for those roles.
const canCreateOrder = computed(() => {
  const roles = new Set(store.state.availableRoles || []);
  return ["sales", "handler", "manager"].some((role) => roles.has(role));
});
const runningOrderCount = computed(() => Object.entries(stageCounts.value)
  .filter(([stage]) => !["done", "void"].includes(stage))
  .reduce((sum, [, count]) => sum + Number(count || 0), 0));
const tabCount = (tab) => {
  if (tab.id === "done") return Number(stageCounts.value.done || 0);
  if (tab.id === "") return runningOrderCount.value;
  if (tab.id === "pool") return Number(stageCounts.value.pool || 0);
  if (tab.step) return Number(stepCounts.value[tab.step] || stageCounts.value[tab.id] || 0);
  return Number(stageCounts.value[tab.id] || 0);
};
const tabs = computed(() => {
  const source = props.completed ? [{ id: "done", label: "全部已完成" }] : stageTabs;
  return source.map((tab) => ({ ...tab, count: tabCount(tab) }));
});
const viewTabs = computed(() => [
  { id: "orders", label: "订单列表", controls: "orders-data-panel" },
  ...(!props.completed && !recycleMode.value
    ? [{ id: "opportunities", label: "CRM项目", controls: "orders-data-panel" }]
    : []),
]);
const isDoneView = computed(() => props.completed || activeTab.value === "done");
const confirmTitle = computed(() => confirmAction.value?.type === "restore" ? "恢复订单" : "删除订单");
const hasOrderFilters = computed(() => Boolean(
  store.mutable.filters.q || store.mutable.filters.sales || store.mutable.filters.owner || completedCustomer.value || completedFrom.value || completedTo.value,
));
const activeFilterCount = computed(() => [store.mutable.filters.q, store.mutable.filters.sales, store.mutable.filters.owner, completedCustomer.value, completedFrom.value, completedTo.value].filter(Boolean).length);

const ORDER_FINANCE_STEPS = new Set(["invoice", "payment", "expense"]);

function availableRole(...roles) {
  const assigned = new Set(store.state.availableRoles || []);
  return roles.some((role) => assigned.has(role));
}

function normalizeOrderStep(order) {
  const value = String(order?.currentStep || "").trim().toLowerCase();
  if (value === "shipped" || value === "delivered" || value === "outbound") return "shipping";
  return value;
}

function normalizedOrderType(order) {
  const value = String(order?.orderType || "").trim().toLowerCase();
  if (["internal", "内部", "内部订单"].includes(value)) return "internal";
  if (["preorder", "pre_order", "预订单", "预订单"].includes(value)) return "preorder";
  return value || "external";
}

function orderContractStatus(order) {
  return String(
    order?.contract?.status
    || order?.contractStatus
    || order?.crmContract?.status
    || order?.orderMeta?.contractStatus
    || "",
  ).trim().toLowerCase();
}

function preorderStatus(order) {
  return String(
    order?.preorderStatus
    || order?.preorderData?.status
    || order?.contract?.preorderStatus
    || "none",
  ).trim().toLowerCase();
}

function financeDone(value, kind) {
  const text = String(value || "").trim();
  if (!text) return false;
  if (kind === "invoice") return /已开票|开票完成|完成/.test(text);
  if (kind === "payment") return /已收款|全款|收款完成|完成/.test(text);
  return false;
}

function actionIconFor(id) {
  return {
    "contract-edit": Pencil,
    "contract-review": ShieldCheck,
    "preorder-review": ShieldCheck,
    accept: CheckCircle2,
    shipping: Truck,
    invoice: FileText,
    payment: ReceiptText,
    expense: ReceiptText,
    archive: Archive,
  }[id] || ChevronRight;
}

function makeOrderAction(id, label, options = {}) {
  return {
    id,
    label,
    icon: actionIconFor(id),
    kind: options.kind || "detail",
    tab: options.tab || "",
    step: options.step || "",
    disabled: Boolean(options.disabled),
    disabledReason: options.disabledReason || "",
  };
}

/**
 * Build the row's "当前操作" projection from the same workflow state used by
 * the detail drawer.  The list endpoint intentionally stays lightweight, so
 * this function accepts both summary fields and richer fields when a caller
 * supplies them; it never invents a business record or advances state.
 */
function orderActions(order) {
  if (!order || order.deleted || recycleMode.value || isDoneView.value) return [];
  const stage = String(order.stage || "").trim().toLowerCase();
  const currentStep = normalizeOrderStep(order);
  const type = normalizedOrderType(order);
  const contractStatus = orderContractStatus(order);
  const preorder = preorderStatus(order);
  const actions = [];
  const seen = new Set();
  const add = (id, label, options = {}) => {
    if (seen.has(id)) return;
    seen.add(id);
    actions.push(makeOrderAction(id, label, options));
  };

  const canEditContract = availableRole("sales", "handler", "manager")
    && !["signed", "void", "void_reviewing"].includes(contractStatus);
  const canReviewContract = availableRole("sales", "handler", "manager");
  const contractContext = stage === "contract" || currentStep === "contract" || stage === "pool";

  // Contract and pre-order actions remain visible while a demand is waiting
  // for acceptance.  The contract panel performs the final server-backed gate
  // (including approval-task ownership), so a stale summary cannot authorize a
  // write by itself.
  if (contractContext && type !== "internal") {
    if (canEditContract) add("contract-edit", "合同编辑", { tab: "contract" });
    if (canReviewContract && (contractStatus || stage === "contract" || stage === "pool")) {
      add("contract-review", "合同评审", { tab: "contract" });
    }
    if (preorder !== "none" || type === "preorder") {
      if (preorder === "approved" && stage === "pool") {
        add("accept", "预订单接单", { step: "pending" });
      } else if (preorder !== "approved") {
        add("preorder-review", "审预订单", { tab: "contract", step: "preorder" });
      }
    }
  }

  if (stage === "pool") {
    if (availableRole("handler", "manager")) {
      const acceptedByPreorder = preorder === "approved";
      // An explicit signed/approved state enables the button immediately. For
      // legacy summary rows without contract metadata we leave it enabled and
      // let the detail dialog/server explain the missing prerequisite.
      const blocked = Boolean(contractStatus)
        && !["signed", "approved"].includes(contractStatus)
        && !acceptedByPreorder;
      add("accept", acceptedByPreorder ? "预订单接单" : "去接单", {
        step: "pending",
        disabled: blocked,
        disabledReason: blocked ? "合同签订或预订单审批通过后才能接单" : "",
      });
    }
    return actions;
  }

  // A selected execution tab is a useful hint when the same order has several
  // products at different nodes. Otherwise use the server's current step.
  const tabStep = activeTab.value && !["", "done", "pool"].includes(activeTab.value)
    ? (activeTab.value === "contract" ? "contract" : activeTab.value)
    : "";
  const targetStep = tabStep || currentStep;

  if (targetStep === "contract" && type !== "internal") {
    if (canEditContract) add("contract-edit", "合同编辑", { tab: "contract" });
    if (canReviewContract) add("contract-review", "合同评审", { tab: "contract" });
  } else if (hiddenOrderStepIds.has(targetStep)) {
    // The workflow continues on the server, but these four execution screens
    // are temporarily hidden from the order-facing UI.
  } else if (targetStep === "shipping") {
    if (availableRole("sales", "handler", "manager")) add("shipping", "去发货", { kind: "module" });
  } else if (targetStep === "invoice") {
    if (availableRole("sales", "handler", "finance", "manager") && !financeDone(order.invoiceStatus, "invoice")) {
      add("invoice", "去开票", { kind: "module" });
    }
  } else if (targetStep === "payment") {
    if (availableRole("sales", "handler", "finance", "manager") && !financeDone(order.paymentStatus, "payment")) {
      add("payment", "去收款", { kind: "module" });
    }
  } else if (targetStep === "expense") {
    if (availableRole("handler", "finance", "manager")) add("expense", "登记费用", { kind: "module" });
  } else if (targetStep === "archive" || stage === "closing") {
    if (availableRole("handler", "manager")) add("archive", "归档完成", { step: "archive" });
  }

  // Closing orders can legitimately need more than one finishing action. Keep
  // the row useful even when the aggregate current step points at the first
  // unfinished financial item.
  if (stage === "closing") {
    if (availableRole("sales", "handler", "finance", "manager") && !financeDone(order.invoiceStatus, "invoice")) {
      add("invoice", "去开票", { kind: "module" });
    }
    if (availableRole("sales", "handler", "finance", "manager") && !financeDone(order.paymentStatus, "payment")) {
      add("payment", "去收款", { kind: "module" });
    }
    if (availableRole("handler", "finance", "manager") && !order.expensesConfirmedAt) {
      add("expense", "登记费用", { kind: "module" });
    }
    if (availableRole("handler", "manager")) add("archive", "归档完成", { step: "archive" });
  }

  return actions;
}

function syncOrderStateToUrl() {
  if (typeof window === "undefined" || !orderUrlReady) return;
  const url = new URL(window.location.href);
  const setOrDelete = (key, value) => {
    const normalized = String(value ?? "").trim();
    if (normalized) url.searchParams.set(key, normalized);
    else url.searchParams.delete(key);
  };

  // Keep list filters namespaced so links can move between modules without
  // leaking a generic query into an unrelated workspace.
  setOrDelete("orders-q", opportunityContextId.value ? "" : store.mutable.filters.q);
  setOrDelete("orders-sales", store.mutable.filters.sales);
  setOrDelete("orders-owner", store.mutable.filters.owner);
  setOrDelete("orders-customer", completedCustomer.value);
  setOrDelete("orders-from", completedFrom.value);
  setOrDelete("orders-to", completedTo.value);

  if (!props.completed && viewMode.value === "opportunities") url.searchParams.set("orders-view", "opportunities");
  else url.searchParams.delete("orders-view");
  if (!props.completed && recycleMode.value) url.searchParams.set("orders-recycle", "1");
  else url.searchParams.delete("orders-recycle");

  if (opportunityContextId.value) url.searchParams.set("orders-crm", opportunityContextId.value);
  else url.searchParams.delete("orders-crm");
  // Older CRM links used this alias. Canonicalize it as soon as the order
  // workspace is opened, while retaining the current project context.
  url.searchParams.delete("crmOpportunityId");
  url.searchParams.delete("orderNo");
  const selectedOrderNo = String(store.state.selectedOrder?.orderNo || pendingOpenOrderNo.value || "").trim();
  if (selectedOrderNo) url.searchParams.set("orders-open", selectedOrderNo);
  else url.searchParams.delete("orders-open");
  if (selectedOrderNo && detailInitialStep.value) url.searchParams.set("orders-detail-stage", detailInitialStep.value);
  else url.searchParams.delete("orders-detail-stage");

  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function restoreOrderStateFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  const contextId = params.get("orders-crm") || params.get("crmOpportunityId") || "";
  const genericOrderNo = params.get("orderNo") || "";
  pendingOpenOrderNo.value = params.get("orders-open") || genericOrderNo;
  detailInitialStep.value = pendingOpenOrderNo.value ? params.get("orders-detail-stage") || "" : "";
  opportunityContextId.value = contextId;
  store.mutable.filters.q = contextId || params.get("orders-q") || genericOrderNo;
  store.mutable.filters.sales = params.get("orders-sales") || "";
  store.mutable.filters.owner = params.get("orders-owner") || "";
  completedCustomer.value = params.get("orders-customer") || "";
  completedFrom.value = params.get("orders-from") || "";
  completedTo.value = params.get("orders-to") || "";
  viewMode.value = !props.completed && (params.get("orders-view") === "opportunities" || Boolean(contextId))
    ? "opportunities"
    : "orders";
  recycleMode.value = !props.completed && params.get("orders-recycle") === "1";
  if (viewMode.value === "opportunities") recycleMode.value = false;
  orderUrlReady = true;
  syncOrderStateToUrl();
}

function tableDragStart(event) {
  if (event.button !== 0) return;
  if (event.target.closest("button, input, select, textarea, a, [role='button'], [role='checkbox'], [role='menuitem']")) return;
  const element = event.currentTarget;
  tableDrag.active = true;
  tableDrag.moved = false;
  tableDrag.startX = event.clientX;
  tableDrag.startScrollLeft = element.scrollLeft;
  element.dataset.dragged = "false";
  element.classList.add("is-dragging");
}
function tableDragMove(event) {
  if (!tableDrag.active) return;
  const element = event.currentTarget;
  const distance = event.clientX - tableDrag.startX;
  if (Math.abs(distance) > 5) {
    tableDrag.moved = true;
    element.dataset.dragged = "true";
  }
  element.scrollLeft = tableDrag.startScrollLeft - distance;
}
function tableDragEnd(event) {
  tableDrag.active = false;
  event.currentTarget?.classList.remove("is-dragging");
}
function setOrderRowRef(orderNo, element) {
  const key = String(orderNo || "").trim();
  if (!key) return;
  if (element) orderRowRefs.set(key, element);
  else orderRowRefs.delete(key);
}
function handleOrderRowClick(event, order) {
  const container = event.currentTarget.closest(".table-scroll");
  if (container?.dataset.dragged === "true") {
    container.dataset.dragged = "false";
    return;
  }
  openOrder(order.orderNo, event.currentTarget);
}

function handleOrderRowKeydown(event, order) {
  if (event.target !== event.currentTarget) return;
  if (event.key !== "Enter" && event.key !== " ") return;
  event.preventDefault();
  openOrder(order.orderNo, event.currentTarget);
}

function handleOpportunityRowKeydown(event, item) {
  if (event.target !== event.currentTarget) return;
  if (event.key !== "Enter" && event.key !== " ") return;
  event.preventDefault();
  toggleOpportunity(item);
}

function listParams() {
  if (recycleMode.value) return { onlyDeleted: 1, stage: "", step: "" };
  return isDoneView.value ? { customer: completedCustomer.value, completedFrom: completedFrom.value, completedTo: completedTo.value } : {};
}
async function loadCurrentOrders() {
  let response;
  try {
    response = await store.loadOrders(listParams());
  } catch {
    // The store owns the persistent inline error. Resolve event handlers here
    // so a failed refresh does not also surface as an unhandled promise.
    return null;
  }
  const requested = String(pendingOpenOrderNo.value || "").trim();
  if (!requested || viewMode.value !== "orders" || opportunityContextId.value) return response;
  const rows = response?.items || store.state.orders || [];
  const target = rows.find((item) => String(item.orderNo || "") === requested);
  // Consume the handoff even when the order is outside the current filter. A
  // detail link from the task center/CRM must still open the record; otherwise
  // a valid order can appear to do nothing simply because the list is filtered
  // by stage, owner, or completion date.
  const opened = target ? await openOrder(target.orderNo) : await openOrder(requested);
  pendingOpenOrderNo.value = "";
  if (!opened) clearDetailIntent();
  syncOrderStateToUrl();
  return response;
}
async function loadOpportunities() {
  const sequence = ++opportunityRequestSequence;
  opportunityLoading.value = true;
  opportunityError.value = "";
  try {
    const response = await productionOrderApi.crmOpportunitiesView({
      q: store.mutable.filters.q,
      sales: store.mutable.filters.sales,
      owner: store.mutable.filters.owner,
    });
    if (sequence !== opportunityRequestSequence) return response;
    opportunityRows.value = response.items || [];
    if (opportunityContextId.value) {
      const match = opportunityRows.value.find((item) => String(item.opportunityId) === opportunityContextId.value);
      expandedOpportunityId.value = match?.opportunityId || opportunityContextId.value;
    }
  } catch (reason) {
    if (sequence === opportunityRequestSequence) {
      opportunityError.value = reason instanceof Error ? reason.message : "商机视图加载失败";
    }
  } finally {
    if (sequence === opportunityRequestSequence) opportunityLoading.value = false;
  }
}
function reloadActiveView() {
  return viewMode.value === "opportunities" ? loadOpportunities() : loadCurrentOrders();
}
function clearOpportunityContext() {
  const hadContext = viewMode.value === "opportunities" || Boolean(opportunityContextId.value);
  if (!hadContext) return false;
  opportunityContextId.value = "";
  // A CRM handoff uses the shared search field for the opportunity id. Do not
  // let that id become a misleading order search after returning to the list.
  store.mutable.filters.q = "";
  expandedOpportunityId.value = "";
  return true;
}
async function switchView(next) {
  if (isDoneView.value) return;
  if (next === "orders") clearOpportunityContext();
  viewMode.value = next;
  recycleMode.value = false;
  expandedOpportunityId.value = "";
  store.closeOrder();
  clearDetailIntent();
  syncOrderStateToUrl();
  await reloadActiveView();
}
function toggleOpportunity(item) {
  expandedOpportunityId.value = expandedOpportunityId.value === item.opportunityId ? "" : item.opportunityId;
}
function openOpportunityOrder(orderNo, trigger) { return openOrder(orderNo, trigger); }

function applyTab(item) {
  activeTab.value = item.id;
  // Keep the completed filter explicit so the tab is shareable and works from
  // both the dedicated completed-order workspace and the active-order view.
  store.mutable.filters.stage = item.id === "pool"
    ? "pool"
    : item.id === "contract"
      ? "contract"
      : item.id === "done" || props.completed
        ? "done"
        : "";
  store.mutable.filters.step = item.step || (item.id && !["pool", "contract", "done"].includes(item.id) ? item.id : "");
  syncOrderStateToUrl();
}
async function selectTab(item) {
  // Stage tabs describe order execution. If the user is currently browsing
  // CRM projects, move them to the order table before applying the stage so
  // the visible rows and the selected tab always describe the same dataset.
  if (!props.completed && viewMode.value === "opportunities") {
    clearOpportunityContext();
    viewMode.value = "orders";
    recycleMode.value = false;
    syncOrderStateToUrl();
  }
  applyTab(item);
  await loadCurrentOrders();
}
function selectTabById(id) {
  const item = tabs.value.find((tab) => String(tab.id) === String(id));
  if (item) selectTab(item);
}
function search() {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    syncOrderStateToUrl();
    reloadActiveView();
  }, 250);
}
function exportCurrentRows() {
  if (viewMode.value === "opportunities") {
    exportCsv("crm项目.csv", [
      { label: "项目", value: (row) => row.opportunityName },
      { label: "项目编号", value: (row) => row.opportunityId },
      { label: "客户", value: (row) => row.customerName },
      { label: "阶段", value: (row) => row.stage },
      { label: "锁单状态", value: (row) => row.lockStatusLabel },
      { label: "订单数", value: (row) => row.orderCount },
      { label: "项目金额", value: (row) => row.amount },
    ], opportunityRows.value);
    return;
  }
  exportCsv("生产订单.csv", [
    { label: "订单 / 客户", value: (row) => [row.title, row.customer].filter(Boolean).join(" / ") },
    { label: "订单编号", value: (row) => row.orderNo },
    { label: "客户", value: (row) => row.customer },
    { label: "当前节点", value: (row) => row.currentStepLabel },
    { label: "交付日期", value: (row) => row.shipDate },
    { label: "销售员", value: (row) => row.sales },
    { label: "负责人", value: (row) => row.owner },
    { label: "物流状态", value: (row) => row.logisticsStatus },
    { label: "开票状态", value: (row) => row.invoiceStatus },
    { label: "收款状态", value: (row) => row.paymentStatus },
  ], store.state.orders);
}
async function clearOrderFilters() {
  store.mutable.filters.q = "";
  store.mutable.filters.sales = "";
  store.mutable.filters.owner = "";
  completedCustomer.value = "";
  completedFrom.value = "";
  completedTo.value = "";
  opportunityContextId.value = "";
  syncOrderStateToUrl();
  await reloadActiveView();
}
// The reference flow returns to the order list after saving a demand.  Keep
// the list unobstructed so the user can continue creating another demand or
// choose the new row explicitly; opening a detail drawer here also intercepts
// the primary toolbar and makes the save action feel like a navigation.
async function created() {
  createOpen.value = false;
  store.closeOrder();
  clearDetailIntent();
  syncOrderStateToUrl();
  await store.refresh();
}
async function mutate(action) { return store.mutate(action); }
function rememberDetailTrigger(candidate) {
  if (typeof HTMLElement === "undefined") return;
  if (candidate instanceof HTMLElement && candidate.isConnected) detailReturnFocusTarget = candidate;
}

function restoreDetailTriggerFocus() {
  const target = detailReturnFocusTarget;
  detailReturnFocusTarget = null;
  if (!(target instanceof HTMLElement)) return;
  nextTick(() => {
    if (target.isConnected && !target.hasAttribute("disabled")) target.focus({ preventScroll: true });
  });
}

function openOrder(orderNo, trigger = null) {
  const normalized = String(orderNo || "").trim();
  if (!normalized) return Promise.resolve(null);
  if (detailOpeningPromise) {
    // Reuse the same request for a rapid double click. A different row waits
    // for the visible request to finish instead of racing the selected record.
    return detailOpeningOrderNo.value === normalized
      ? detailOpeningPromise
      : Promise.resolve(null);
  }
  const activeElement = typeof document !== "undefined" && document.activeElement !== document.body
    ? document.activeElement
    : null;
  const stableRow = orderRowRefs.get(normalized);
  rememberDetailTrigger(trigger || activeElement || stableRow);
  detailOpeningOrderNo.value = normalized;
  detailFailedOrderNo.value = "";
  let request;
  request = (async () => {
    try {
      const item = await store.selectOrder(normalized, recycleMode.value ? { includeDeleted: 1 } : {});
      if (item) syncOrderStateToUrl();
      return item || null;
    } catch {
      detailFailedOrderNo.value = normalized;
      return null;
    } finally {
      if (detailOpeningPromise === request) detailOpeningPromise = null;
      if (detailOpeningOrderNo.value === normalized) detailOpeningOrderNo.value = "";
    }
  })();
  detailOpeningPromise = request;
  return request;
}

async function retryOrderDetail(event) {
  const orderNo = detailFailedOrderNo.value;
  if (!orderNo || store.state.detailLoading) return;
  await openOrder(orderNo, orderRowRefs.get(orderNo) || event?.currentTarget);
}

async function retrySelectedOrderDetail() {
  const orderNo = String(store.state.selectedOrder?.orderNo || "").trim();
  if (!orderNo || store.state.detailLoading) return;
  await openOrder(orderNo, detailReturnFocusTarget || orderRowRefs.get(orderNo));
}

function clearDetailIntent() {
  detailInitialTab.value = "";
  detailInitialStep.value = "";
}

async function openOrderWithIntent(order, action) {
  const orderNo = String(order?.orderNo || "").trim();
  if (!orderNo || !action) return;
  detailInitialTab.value = action.tab || "basic";
  detailInitialStep.value = action.step || "";
  const opened = await openOrder(orderNo);
  // The store exposes a persistent retry surface. Clear this one-shot intent
  // so a later row click cannot unexpectedly reopen a stale tab or dialog.
  if (!opened) clearDetailIntent();
}

function navigateOrderModule(module, order) {
  if (typeof window === "undefined") return;
  const orderNo = String(order?.orderNo || "").trim();
  if (!orderNo) return;
  const url = new URL(window.location.href);
  const crmId = String(
    order?.crmCustomerId
    || order?.crmCustomerSnapshot?.id
    || order?.crmCustomerSnapshot?.customerId
    || "",
  ).trim();

  // Each destination owns its namespaced query state. Set the canonical key
  // alongside the legacy alias so both a fresh page and an already-mounted
  // workspace can consume the handoff without losing CRM identity.
  if (module === "shipping") {
    url.searchParams.set("shipping-view", "new");
    url.searchParams.set("shipping-order", orderNo);
    url.searchParams.set("shipping-order-no", orderNo);
    if (crmId) url.searchParams.set("shipping-crm-customer", crmId);
    else url.searchParams.delete("shipping-crm-customer");
    ["invoice-q", "invoice-order-no", "invoice-handoff", "payment-q", "payment-order-no", "payment-handoff", "expense-order", "tasks-q", "tasks-step"].forEach((key) => url.searchParams.delete(key));
  } else if (module === "invoice" || module === "payment") {
    url.searchParams.set(`${module}-q`, orderNo);
    // Keep the list search text for the destination table, but carry an
    // explicit handoff key so the finance create dialog can lock to this
    // exact order without mistaking an ordinary manual search for a handoff.
    url.searchParams.set(`${module}-order-no`, orderNo);
    url.searchParams.set(`${module}-handoff`, "1");
    url.searchParams.delete(`${module}-phase`);
    if (crmId) url.searchParams.set(`${module}-crm-customer`, crmId);
    else url.searchParams.delete(`${module}-crm-customer`);
    ["shipping-view", "shipping-order", "shipping-order-no", "expense-order", "tasks-q", "tasks-step", ...(module === "invoice" ? ["payment-q", "payment-order-no", "payment-handoff"] : ["invoice-q", "invoice-order-no", "invoice-handoff"])].forEach((key) => url.searchParams.delete(key));
  } else if (module === "expense") {
    url.searchParams.set("expense-order", orderNo);
    url.searchParams.set("expense-order-no", orderNo);
    if (crmId) url.searchParams.set("expense-crm-customer", crmId);
    else url.searchParams.delete("expense-crm-customer");
    ["shipping-view", "shipping-order", "shipping-order-no", "invoice-q", "invoice-order-no", "invoice-handoff", "payment-q", "payment-order-no", "payment-handoff", "tasks-q", "tasks-step"].forEach((key) => url.searchParams.delete(key));
  } else if (module === "tasks") {
    url.searchParams.set("tasks-q", orderNo);
    const taskStep = normalizeOrderStep(order);
    url.searchParams.set("tasks-step", hiddenOrderStepIds.has(taskStep) ? "" : (taskStep || "pending"));
    ["shipping-view", "shipping-order", "shipping-order-no", "invoice-q", "invoice-order-no", "invoice-handoff", "payment-q", "payment-order-no", "payment-handoff", "expense-order"].forEach((key) => url.searchParams.delete(key));
  }
  // Destination pages accept the generic aliases during their first mount;
  // clear them here to prevent a second module from accidentally consuming a
  // stale order after the handoff.
  url.searchParams.delete("orderNo");
  url.searchParams.delete("crmCustomerId");
  url.searchParams.delete("customerId");
  url.searchParams.delete("orders-open");
  url.searchParams.delete("orders-detail-stage");
  url.hash = `/${module}`;
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.pushState(null, "", next);
  window.dispatchEvent(new Event("popstate"));
  store.closeOrder();
  clearDetailIntent();
}

async function handleOrderAction(action, order, trigger) {
  if (!action || action.disabled || !order || detailOpeningPromise) return;
  if (action.kind === "module") {
    navigateOrderModule(action.id, order);
    return;
  }
  rememberDetailTrigger(trigger);
  await openOrderWithIntent(order, action);
}

function closeOrderDrawer() {
  store.closeOrder();
  clearDetailIntent();
  syncOrderStateToUrl();
  restoreDetailTriggerFocus();
}

function handleDetailStageChange(stepId) {
  detailInitialStep.value = String(stepId || "").trim();
  syncOrderStateToUrl();
}
async function openContractScan(orderNo) {
  const normalized = String(orderNo || "").trim();
  if (!normalized || contractScanLoading.value) return;
  const sequence = ++contractScanRequestSequence;
  contractScanError.value = "";
  contractScanLoading.value = true;
  try {
    const response = await productionOrderApi.order(normalized, recycleMode.value ? { includeDeleted: 1 } : {});
    if (sequence === contractScanRequestSequence) contractScanTarget.value = response.item || null;
  } catch (reason) {
    if (sequence === contractScanRequestSequence) contractScanError.value = reason instanceof Error ? reason.message : "合同附件读取失败";
  } finally {
    if (sequence === contractScanRequestSequence) contractScanLoading.value = false;
  }
}
function closeContractScan() {
  contractScanTarget.value = null;
  contractScanError.value = "";
}
async function toggleRecycle() {
  viewMode.value = "orders";
  recycleMode.value = !recycleMode.value;
  if (recycleMode.value) {
    // Recycle-bin records are independent of CRM project context. Clearing
    // the context prevents a stale project search from reappearing on reload.
    opportunityContextId.value = "";
    store.mutable.filters.q = "";
  }
  createOpen.value = false;
  store.closeOrder();
  clearDetailIntent();
  syncOrderStateToUrl();
  await loadCurrentOrders();
}
function requestAction(type, order) {
  confirmError.value = "";
  confirmAction.value = { type, order };
}
function closeConfirm() {
  if (!store.state.mutating) confirmAction.value = null;
}
async function confirmOrderAction() {
  const pending = confirmAction.value;
  if (!pending) return;
  confirmError.value = "";
  try {
    const action = pending.type === "restore"
      ? () => productionOrderApi.restoreOrder(pending.order.orderNo)
      : () => productionOrderApi.deleteOrder(pending.order.orderNo);
    await store.mutate(action, { refreshList: false, refreshDetail: false });
    store.closeOrder();
    clearDetailIntent();
    syncOrderStateToUrl();
    confirmAction.value = null;
    await Promise.all([store.loadDashboard(), loadCurrentOrders()]);
  } catch (reason) {
    confirmError.value = reason instanceof Error ? reason.message : "订单操作失败";
  }
}
// Restore shareable state before the initial tab watcher triggers its first
// request, preventing a default view from briefly replacing a pasted URL.
restoreOrderStateFromUrl();

watch(() => props.completed, () => {
  // Preserve a pasted/shared opportunities or recycle-bin URL on the first
  // render. Later prop changes (for example entering the completed workspace)
  // intentionally reset to the ordinary order view.
  const preserveInitialView = !completedWatchInitialized && !props.completed && orderUrlReady;
  completedWatchInitialized = true;
  if (!preserveInitialView) {
    viewMode.value = "orders";
    recycleMode.value = false;
  }
  store.closeOrder();
  const item = props.completed ? { id: "done" } : { id: "" };
  if (preserveInitialView && viewMode.value === "opportunities") applyTab(item);
  else selectTab(item);
}, { immediate: true });

function restoreOpportunityContextFromUrl() {
  // Kept as a named entry point for callers/tests from the previous flow.
  // State restoration now also covers non-CRM filters and view mode.
  restoreOrderStateFromUrl();
}

onMounted(() => {
  if (!orderUrlReady) restoreOpportunityContextFromUrl();
  if (opportunityContextId.value || viewMode.value === "opportunities") loadOpportunities();
});

onBeforeUnmount(() => {
  clearTimeout(searchTimer);
  orderRowRefs.clear();
});
</script>

<template>
  <div class="orders-page">
    <WorkspaceTabs :model-value="viewMode" :tabs="viewTabs" aria-label="订单数据视图" url-key="orders-view" :sync-url="false" @update:model-value="switchView" />
    <WorkspaceTabs v-if="viewMode === 'orders' && !recycleMode" :model-value="activeTab" :tabs="tabs" aria-label="订单执行阶段" url-key="orders-stage" inline variant="secondary" @update:model-value="selectTabById" />
    <section class="list-workspace">
      <div v-if="recycleMode" class="subnav-scroll recycle-subnav"><span><Trash2 /> 订单回收站</span></div>
      <div class="list-toolbar">
        <label class="search-box"><Search /><span class="sr-only">搜索订单编号、客户或产品</span><input v-model="store.mutable.filters.q" type="search" autocomplete="off" aria-label="搜索订单编号、客户或产品" placeholder="搜索订单编号、客户或产品" @input="search" /></label>
        <select v-model="store.mutable.filters.sales" aria-label="销售筛选" @change="syncOrderStateToUrl(); reloadActiveView()"><option value="">全部销售</option><option v-for="name in store.state.dashboard?.filters?.sales || []" :key="name">{{ name }}</option></select>
        <select v-model="store.mutable.filters.owner" aria-label="经办筛选" @change="syncOrderStateToUrl(); reloadActiveView()"><option value="">全部经办</option><option v-for="name in store.state.dashboard?.filters?.owners || []" :key="name">{{ name }}</option></select>
        <button class="secondary-button" type="button" title="导出当前筛选结果" aria-label="导出当前筛选结果" :disabled="viewMode === 'opportunities' ? !opportunityRows.length : !store.state.orders.length" data-ai-action="orders.export" @click="exportCurrentRows"><Download /> 导出</button>
        <select v-if="isDoneView" v-model="completedCustomer" aria-label="完成订单客户筛选" @change="syncOrderStateToUrl(); loadCurrentOrders()"><option value="">全部客户</option><option v-for="name in store.state.dashboard?.filters?.customers || []" :key="name">{{ name }}</option></select>
        <input v-if="isDoneView" v-model="completedFrom" aria-label="完成开始日期" title="完成开始日期" type="date" @change="syncOrderStateToUrl(); loadCurrentOrders()" />
        <input v-if="isDoneView" v-model="completedTo" aria-label="完成结束日期" title="完成结束日期" type="date" @change="syncOrderStateToUrl(); loadCurrentOrders()" />
        <button v-if="activeFilterCount" class="text-button clear-filter-button" type="button" @click="clearOrderFilters"><X /> 清除筛选</button>
        <button class="icon-button" type="button" :disabled="store.state.loading || opportunityLoading" :title="store.state.loading || opportunityLoading ? '正在刷新' : '刷新'" :aria-label="store.state.loading || opportunityLoading ? '正在刷新订单数据' : '刷新订单数据'" data-ai-action="orders.refresh" @click="reloadActiveView"><RefreshCcw :class="{ spinning: store.state.loading || opportunityLoading }" /></button>
        <div v-if="!isDoneView" class="toolbar-actions">
          <button v-if="viewMode === 'orders'" class="secondary-button recycle-button" :class="{ active: recycleMode }" type="button" @click="toggleRecycle"><Trash2 /> {{ recycleMode ? '退出回收站' : '回收站' }}</button>
          <button v-if="!recycleMode && canCreateOrder" class="primary-button" type="button" title="新增" aria-label="新增" data-ai-action="orders.create" @click="createOpen = true"><Plus /> 新增</button>
        </div>
      </div>
      <div v-if="store.state.error || opportunityError" class="inline-alert is-error" role="alert"><AlertCircle /><span>{{ opportunityError || store.state.error }}</span><button class="text-button" type="button" :disabled="store.state.loading || opportunityLoading" @click="reloadActiveView">重新读取</button></div>
      <div v-if="store.state.detailError && detailFailedOrderNo" class="inline-alert is-error" role="alert" data-ai-status="orders.detail.error"><AlertCircle /><span>{{ store.state.detailError }}</span><button class="text-button" type="button" :disabled="store.state.detailLoading" @click="retryOrderDetail">重新打开 {{ detailFailedOrderNo }}</button></div>
      <p v-if="contractScanError" class="inline-alert is-error" role="alert"><AlertCircle /> {{ contractScanError }}</p>
      <p v-else-if="contractScanLoading" class="inline-alert" role="status"><RefreshCcw class="spinning" /> 正在读取合同附件…</p>
      <div v-if="viewMode === 'orders' && !store.state.loading && !store.state.error && !store.state.orders.length" class="order-empty-state">
        <span class="order-empty-icon"><Trash2 v-if="recycleMode" /><ClipboardList v-else /></span>
        <strong>{{ recycleMode ? '回收站为空' : hasOrderFilters ? '没有符合条件的订单' : isDoneView ? '暂无已完成订单' : '暂无生产订单' }}</strong>
        <button v-if="hasOrderFilters" class="secondary-button" type="button" @click="clearOrderFilters">清除筛选</button>
        <button v-else-if="!isDoneView && !recycleMode && canCreateOrder" class="primary-button" type="button" @click="createOpen = true"><Plus /> 创建订单</button>
      </div>
      <div v-else-if="viewMode === 'orders' && !store.state.error" id="orders-data-panel" class="table-scroll order-table-wrap" role="tabpanel" :aria-label="viewMode === 'orders' ? '生产订单列表' : undefined" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
        <table class="data-table order-table">
          <thead><tr><th>订单 / 客户</th><th>产品</th><th>当前节点</th><th>交付日期</th><th>销售 / 经办</th><th>物流状态</th><th>开票 / 收款</th><th class="order-operation-heading">当前操作</th><th aria-label="打开详情" /></tr></thead>
          <tbody>
            <tr v-for="order in store.state.orders" :key="order.orderNo" :ref="(element) => setOrderRowRef(order.orderNo, element)" :class="{ selected: store.state.selectedOrder?.orderNo === order.orderNo }" tabindex="0" :aria-busy="store.state.detailLoading && detailOpeningOrderNo === order.orderNo || undefined" :aria-label="`打开订单 ${order.orderNo || ''}：${order.title || order.customer || '订单详情'}`" data-ai-action="orders.open" @click="handleOrderRowClick($event, order)" @keydown="handleOrderRowKeydown($event, order)">
              <td><strong>{{ order.title }}</strong><button class="order-id-link" type="button" :aria-label="`查看订单 ${order.orderNo} 合同扫描件`" title="查看合同扫描件" @click.stop="openContractScan(order.orderNo)">{{ order.orderNo }} · {{ order.customer }}</button></td>
              <td><b>{{ order.completedProductCount }}/{{ order.productCount }}</b><span>已交付</span></td>
              <td><StatusBadge :status="order.stage" :label="order.currentStepLabel" /></td>
              <td><span class="date-cell" :class="{ overdue: order.daysLeft < 0 && order.stage !== 'done' }"><CalendarClock /> {{ order.shipDate || '未设置' }}</span><small v-if="order.daysLeft !== null">{{ order.daysLeft >= 0 ? `剩余 ${order.daysLeft} 天` : `逾期 ${Math.abs(order.daysLeft)} 天` }}</small></td>
              <td><span>{{ order.sales || '-' }}</span><small>{{ order.owner || '-' }}</small></td>
              <td><span>{{ order.logisticsStatus }}</span></td>
              <td><span>{{ order.invoiceStatus }}</span><small>{{ order.paymentStatus }}</small></td>
              <td class="order-operation-cell">
                <div v-if="orderActions(order).length" class="order-operation-buttons" role="group" :aria-label="`${order.orderNo} 当前操作`">
                  <button
                    v-for="action in orderActions(order)"
                    :key="`${order.orderNo}-${action.id}`"
                    class="text-button order-operation-button"
                    type="button"
                    :disabled="action.disabled || store.state.detailLoading"
                    :title="action.disabledReason || action.label"
                    :aria-label="`${action.label}${action.disabledReason ? `：${action.disabledReason}` : ''}`"
                    :data-ai-action="`orders.action.${action.id}`"
                    @click.stop="handleOrderAction(action, order, $event.currentTarget)"
                  >
                    <component :is="action.icon" /> {{ action.label }}
                  </button>
                </div>
                <span v-else class="muted order-operation-empty">暂无当前操作</span>
              </td>
              <td class="order-detail-cell"><button class="icon-button compact-icon" type="button" :disabled="store.state.detailLoading && detailOpeningOrderNo === order.orderNo" :title="store.state.detailLoading && detailOpeningOrderNo === order.orderNo ? '正在读取订单详情' : '打开订单详情'" :aria-label="store.state.detailLoading && detailOpeningOrderNo === order.orderNo ? `正在打开 ${order.orderNo} 详情` : `打开 ${order.orderNo} 详情`" @click.stop="openOrder(order.orderNo, $event.currentTarget)"><RefreshCcw v-if="store.state.detailLoading && detailOpeningOrderNo === order.orderNo" class="spinning" /><ChevronRight v-else /></button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else id="orders-data-panel" class="table-scroll opportunity-table-wrap" role="tabpanel" aria-label="CRM项目列表" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
        <table class="data-table opportunity-table">
          <thead><tr><th>CRM项目 / 客户</th><th>项目阶段</th><th>锁单状态</th><th>关联订单</th><th>产品下单进度</th><th>项目金额</th><th aria-label="操作" /></tr></thead>
          <tbody>
            <template v-for="item in opportunityRows" :key="item.opportunityId">
              <tr tabindex="0" :aria-expanded="expandedOpportunityId === item.opportunityId" :aria-label="`${expandedOpportunityId === item.opportunityId ? '收起' : '展开'} CRM项目 ${item.opportunityName || item.opportunityId || ''}`" data-ai-action="orders.opportunity.toggle" @click="toggleOpportunity(item)" @keydown="handleOpportunityRowKeydown($event, item)">
                <td><strong>{{ item.opportunityName }}</strong><span>{{ item.opportunityId }} · {{ item.customerName }}</span><small v-if="item.owner">负责人：{{ item.owner }}</small></td>
                <td><span>{{ item.stage || '未设置' }}</span><small>{{ item.status || '跟进中' }}</small></td>
                <td><StatusBadge :status="item.lockStatus" :label="item.lockStatusLabel" /></td>
                <td><b>{{ item.orderCount }}</b><span>累计 {{ Number(item.totalAmount || 0).toLocaleString() }} 元</span></td>
                <td><div class="opportunity-product-summary"><span v-for="product in item.products" :key="product.itemId"><b>{{ product.label }}</b><small>{{ product.orderedQuantity }}/{{ product.referenceQuantity || '-' }} {{ product.unit }}</small></span></div></td>
                <td class="money-cell">¥{{ Number(item.amount || 0).toLocaleString() }}</td>
                <td><button class="icon-button compact-icon" type="button" :title="expandedOpportunityId === item.opportunityId ? '收起订单' : '查看订单'" @click.stop="toggleOpportunity(item)"><Eye v-if="expandedOpportunityId !== item.opportunityId" /><ChevronRight v-else /></button></td>
              </tr>
              <tr v-if="expandedOpportunityId === item.opportunityId" class="opportunity-orders-row">
                <td colspan="7">
                  <div class="opportunity-orders-panel">
                    <div class="opportunity-orders-heading"><strong>该商机下的生产订单</strong><span>{{ item.orderCount }} 张订单，可继续分批下单</span></div>
                    <button v-for="order in item.orders" :key="order.orderNo" class="opportunity-order-card" type="button" @click.stop="openOpportunityOrder(order.orderNo, $event.currentTarget)"><span><b>{{ order.title }}</b><small>{{ order.orderNo }} · {{ order.customer }}</small></span><StatusBadge :status="order.stage" :label="order.stageLabel" /><span><small>{{ order.currentStepLabel }}</small><small>{{ order.shipDate || '未设置交期' }}</small></span><ChevronRight /></button>
                  </div>
                </td>
              </tr>
            </template>
            <tr v-if="!opportunityLoading && !opportunityRows.length"><td colspan="7" class="empty-table">当前没有关联 CRM 商机的订单</td></tr>
          </tbody>
        </table>
      </div>
      <div class="table-footer"><span>{{ viewMode === 'orders' ? `共 ${store.state.total} 条订单` : `共 ${opportunityRows.length} 个商机` }}</span><span v-if="store.state.detailLoading" role="status">正在读取 {{ detailOpeningOrderNo || '订单' }} 详情</span><span v-else-if="store.state.loading || opportunityLoading">正在读取业务数据</span><span v-else class="drag-hint">按住表格拖动可查看全部字段</span></div>
    </section>
    <OrderDetailDrawer v-if="store.state.selectedOrder" :order="store.state.selectedOrder" :role="store.state.role" :roles="store.state.availableRoles" :busy="store.state.mutating" :mutate="mutate" :initial-tab="detailInitialTab" :initial-step="detailInitialStep" :refresh-error="store.state.detailError" @close="closeOrderDrawer" @stage-change="handleDetailStageChange" @retry-refresh="retrySelectedOrderDetail" @delete="requestAction('delete', $event)" @restore="requestAction('restore', $event)" @open-contract-scan="openContractScan($event.orderNo)" />
    <ContractScanViewer :open="Boolean(contractScanTarget)" :order="contractScanTarget" @close="closeContractScan" />
    <CreateOrderDialog v-if="createOpen" @close="createOpen = false" @created="created" />
    <ModalDialog v-if="confirmAction" :title="confirmTitle" :busy="store.state.mutating" @close="closeConfirm">
      <p v-if="confirmError" class="inline-alert is-error" role="alert">{{ confirmError }}</p>
      <p class="confirm-copy">{{ confirmAction.type === 'restore' ? `确认恢复订单 ${confirmAction.order.orderNo}？恢复后可继续办理原有业务。` : `确认删除订单 ${confirmAction.order.orderNo}？订单将移入回收站，所有关联数据会保留。` }}</p>
      <template #footer>
        <button class="secondary-button" type="button" :disabled="store.state.mutating" @click="closeConfirm">取消</button>
        <button :class="confirmAction.type === 'restore' ? 'primary-button' : 'danger-button'" type="button" :disabled="store.state.mutating" @click="confirmOrderAction">
          <RotateCcw v-if="confirmAction.type === 'restore'" />
          <Trash2 v-else />
          {{ store.state.mutating ? '处理中' : confirmAction.type === 'restore' ? '确认恢复' : '确认删除' }}
        </button>
      </template>
    </ModalDialog>
  </div>
</template>

<style scoped>
/* The action projection is intentionally dense, but each control keeps a
   stable hit target so a long label cannot resize the order row. */
.orders-page .order-table {
  min-width: 1450px;
}
.orders-page .order-table th:nth-child(1),
.orders-page .order-table td:nth-child(1) { width: 260px; }
.orders-page .order-table th:nth-child(2),
.orders-page .order-table td:nth-child(2) { width: 104px; }
.orders-page .order-table th:nth-child(3),
.orders-page .order-table td:nth-child(3) { width: 140px; }
.orders-page .order-table th:nth-child(4),
.orders-page .order-table td:nth-child(4) { width: 145px; }
.orders-page .order-table th:nth-child(5),
.orders-page .order-table td:nth-child(5) { width: 150px; }
.orders-page .order-table th:nth-child(6),
.orders-page .order-table td:nth-child(6) { width: 130px; }
.orders-page .order-table th:nth-child(7),
.orders-page .order-table td:nth-child(7) { width: 150px; }
.orders-page .order-table th:nth-child(8),
.orders-page .order-table td:nth-child(8) { width: 270px; padding: 8px 9px; }
.orders-page .order-table th:nth-child(9),
.orders-page .order-table td:nth-child(9) { width: 48px; padding-inline: 5px; }
.order-operation-cell { vertical-align: top !important; }
.order-operation-buttons {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}
.order-operation-button {
  min-width: 0;
  min-height: 28px;
  border: 1px solid #dbe5f1;
  border-radius: 6px;
  background: #f8fafc;
  padding: 0 7px;
  color: #1d4ed8;
  font-size: 11px;
  line-height: 1.2;
  white-space: nowrap;
}
.order-operation-button:hover:not(:disabled) {
  border-color: #93c5fd;
  background: #eff6ff;
  color: #1e40af;
}
.order-operation-button :deep(svg) {
  width: 13px;
  height: 13px;
}
.order-operation-empty {
  display: block;
  padding-top: 4px;
  color: #94a3b8;
  font-size: 11px;
  white-space: nowrap;
}
.order-detail-cell { text-align: center; }
@media (max-width: 760px) {
  .orders-page .order-table { min-width: 1397px; }
  .orders-page .order-table th:nth-child(8),
  .orders-page .order-table td:nth-child(8) { width: 238px; }
  .order-operation-button { min-height: 30px; }
}
</style>
