<script setup>
import { computed, nextTick, ref, watch } from "vue";
import {
  Boxes,
  CheckCircle2,
  ClipboardList,
  Loader2,
  PackageCheck,
  PackageOpen,
  Plus,
  ReceiptText,
  RefreshCw,
  WalletCards,
} from "@lucide/vue";

import {
  loadCrmExpenseRecords,
  loadCrmInvoiceApplications,
  loadCrmPaymentRecords,
  loadCrmShipmentContracts,
  loadCrmShipments,
} from "@/api/crmParityApi";
import OrderShipmentCreateDrawer from "@/components/orders/OrderShipmentCreateDrawer.vue";

const props = defineProps({
  contract: { type: Object, required: true },
  crmPermission: { type: Object, default: () => ({}) },
  kind: {
    type: String,
    required: true,
    validator: (value) => ["shipping", "invoice", "payment", "expense"].includes(value),
  },
});

const emit = defineEmits(["shipment-progress", "finance-progress", "finance-request"]);

const kindMeta = {
  shipping: { label: "发货", empty: "当前订单暂无发货流水" },
  invoice: { label: "开票", empty: "当前订单暂无开票流水" },
  payment: { label: "收款", empty: "当前订单暂无收款流水" },
  expense: { label: "费用", empty: "当前订单暂无费用流水" },
};

const shippingViewDefinitions = [
  { key: "all", label: "全部", icon: Boxes },
  { key: "pending", label: "未发", icon: PackageOpen },
  { key: "completed", label: "已发", icon: PackageCheck },
  { key: "ledger", label: "发货流水", icon: ClipboardList },
];

const financeViewDefinitions = computed(() => [
  {
    key: "pending",
    label: props.kind === "expense" ? "待登记" : props.kind === "payment" ? "待收款" : "待开票",
    icon: props.kind === "payment" ? WalletCards : ReceiptText,
  },
  {
    key: "completed",
    label: props.kind === "expense" ? "已登记" : props.kind === "payment" ? "已收款" : "已开票",
    icon: CheckCircle2,
  },
  {
    key: "ledger",
    label: props.kind === "expense" ? "费用流水" : props.kind === "payment" ? "收款流水" : "开票流水",
    icon: ClipboardList,
  },
]);

const rows = ref([]);
const loading = ref(false);
const error = ref("");
const shipmentSource = ref(null);
const shipmentSourceError = ref("");
const shipmentCreateOpen = ref(false);
const shipmentCreateSource = ref(null);
const shipmentCreateTriggerRef = ref(null);
const financeCreateTriggerRef = ref(null);
const refreshButtonRef = ref(null);
const ledgerTitleRef = ref(null);
const ledgerSectionRef = ref(null);
const shipmentDrawerRef = ref(null);
const successMessage = ref("");
const financeActionError = ref("");
const financeActionBusy = ref(false);
const financeDrawerOpen = ref(false);
const activeShippingView = ref("all");
const shippingTabRefs = new Map();
const activeFinanceView = ref("pending");
const financeTabRefs = new Map();
let requestSequence = 0;

const meta = computed(() => kindMeta[props.kind]);
const contractId = computed(() => String(props.contract?.contractId || props.contract?.id || "").trim());
const contractNo = computed(() => String(props.contract?.contractNo || "").trim());
const projectName = computed(() => String(props.contract?.name || props.contract?.projectName || "").trim());
const customerName = computed(() => String(props.contract?.customerName || "").trim());

function number(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function money(value) {
  return `¥${number(value).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function quantity(value) {
  return number(value).toLocaleString("zh-CN", { maximumFractionDigits: 3 });
}

function text(value) {
  return String(value ?? "").trim() || "-";
}

function formatTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  return Number.isFinite(date.getTime())
    ? date.toLocaleString("zh-CN", { hour12: false })
    : String(value);
}

function recordContractItems(record) {
  const items = record?.contractItems || record?.contracts || [];
  return Array.isArray(items) ? items : [];
}

function recordMatchesContract(record) {
  return recordContractItems(record).some((item) => (
    String(item?.contractId || item?.contract_id || item?.id || "") === contractId.value
  ));
}

function allocationContractId(allocation) {
  const level = String(allocation?.targetLevel || allocation?.target_level || allocation?.level || "").toLowerCase();
  return String(
    allocation?.contractId
    || allocation?.contract_id
    || (level === "contract" ? allocation?.targetId || allocation?.target_id : "")
    || "",
  );
}

function expenseAllocations(record) {
  return (Array.isArray(record?.allocations) ? record.allocations : [])
    .filter((item) => allocationContractId(item) === contractId.value);
}

function expenseAmount(record) {
  return expenseAllocations(record).reduce((sum, item) => sum + number(
    item.amount || item.allocatedAmount || item.allocated_amount,
  ), 0);
}

function recordAmount(record) {
  if (props.kind === "shipping") return number(record?.totalQuantity);
  if (props.kind === "expense") return expenseAmount(record);
  const matchingItems = recordContractItems(record)
    .filter((item) => String(item?.contractId || item?.contract_id || item?.id || "") === contractId.value);
  if (matchingItems.length) {
    return matchingItems.reduce((sum, item) => sum + number(item?.amount), 0);
  }
  return number(record?.totalAmount || record?.amount);
}

const totalAmount = computed(() => rows.value.reduce((sum, row) => sum + recordAmount(row), 0));
const isFinanceKind = computed(() => ["invoice", "payment", "expense"].includes(props.kind));
const financeNoun = computed(() => (
  props.kind === "expense" ? "费用" : props.kind === "payment" ? "收款" : "开票"
));
const contractAmount = computed(() => number(props.contract?.contractAmount ?? props.contract?.ourAmount));
const voidFinanceStatuses = new Set(["已作废", "作废", "void", "cancelled", "canceled"]);
const pendingInvoiceStatuses = new Set(["申请开票", "待财务开票", "待商务交接", "待开票", "pending"]);
const completedInvoiceStatuses = new Set(["已开票", "已完成", "completed", "issued", "confirmed"]);
const completedPaymentStatuses = new Set(["已收款", "已完成", "商务确认", "completed", "received", "confirmed"]);

function normalizedFinanceStatus(row) {
  return String(row?.status || "").trim().toLowerCase();
}

function financeRecordState(row) {
  const status = normalizedFinanceStatus(row);
  if (voidFinanceStatuses.has(status)) return "void";
  if (props.kind === "invoice") {
    if (completedInvoiceStatuses.has(status)) return "completed";
    if (pendingInvoiceStatuses.has(status)) return "pending";
    return "pending";
  }
  if (props.kind === "payment") {
    if (completedPaymentStatuses.has(status)) return "completed";
    return "pending";
  }
  if (props.kind === "expense") return "completed";
  return "pending";
}

const activeFinanceRows = computed(() => rows.value.filter((row) => financeRecordState(row) !== "void"));
const completedFinanceRows = computed(() => activeFinanceRows.value.filter((row) => (
  financeRecordState(row) === "completed" && recordAmount(row) > 0
)));
const expenseRegisteredAmount = computed(() => completedFinanceRows.value.reduce(
  (sum, row) => sum + recordAmount(row),
  0,
));
const financeSummary = computed(() => {
  let completed = 0;
  let pending = 0;
  activeFinanceRows.value.forEach((row) => {
    const amount = recordAmount(row);
    if (financeRecordState(row) === "completed") completed += amount;
    else pending += amount;
  });
  const total = contractAmount.value;
  const outstanding = Math.max(0, total - completed);
  const remaining = Math.max(0, total - completed - pending);
  return {
    total,
    completed,
    pending,
    outstanding,
    remaining,
    ratio: total > 0 ? Math.min(100, Math.max(0, completed / total * 100)) : 0,
    fullyCompleted: total > 0 && outstanding < 0.005,
  };
});

function emitFinanceProgress() {
  if (!["invoice", "payment", "expense"].includes(props.kind)) return;
  const summary = financeSummary.value;
  const completedAmount = props.kind === "expense" ? expenseRegisteredAmount.value : summary.completed;
  emit("finance-progress", {
    contractId: contractId.value,
    kind: props.kind,
    contractAmount: summary.total,
    completedAmount,
    ...(props.kind === "invoice"
      ? {
          invoiceCompletedAmount: summary.completed,
          invoicePendingAmount: summary.pending,
          pendingAmount: summary.pending,
        }
      : props.kind === "payment"
        ? { paymentCompletedAmount: summary.completed }
        : { expenseCompletedAmount: expenseRegisteredAmount.value }),
  });
}
const financeMetrics = computed(() => {
  if (props.kind === "expense") {
    return [
      { label: "已登记记录", value: `${completedFinanceRows.value.length} 条` },
      { label: "订单分摊", value: money(expenseRegisteredAmount.value), tone: "text-blue-700" },
      { label: "费用流水", value: `${rows.value.length} 条` },
    ];
  }
  if (props.kind === "invoice") {
    return [
      { label: "合同金额", value: money(financeSummary.value.total) },
      { label: "申请中", value: money(financeSummary.value.pending), tone: "text-amber-700" },
      { label: "已开票", value: money(financeSummary.value.completed), tone: "text-blue-700" },
      { label: "可开票", value: money(financeSummary.value.remaining), tone: "text-emerald-700" },
      { label: "已开比例", value: `${financeSummary.value.ratio.toFixed(2)}%` },
    ];
  }
  return [
    { label: "合同金额", value: money(financeSummary.value.total) },
    { label: "已收款", value: money(financeSummary.value.completed), tone: "text-blue-700" },
    { label: "待收款", value: money(financeSummary.value.remaining), tone: "text-amber-700" },
    { label: "已收比例", value: `${financeSummary.value.ratio.toFixed(2)}%` },
  ];
});
const shipmentProducts = computed(() => (
  Array.isArray(shipmentSource.value?.shipmentProducts) ? shipmentSource.value.shipmentProducts : []
));
const pendingShipmentProducts = computed(() => (
  shipmentProducts.value.filter((row) => number(row?.remainingQuantity) > 0)
));
const completedShipmentProducts = computed(() => (
  shipmentProducts.value.filter((row) => row?.fullyShipped === true)
));
const visibleShipmentProducts = computed(() => {
  if (activeShippingView.value === "pending") return pendingShipmentProducts.value;
  if (activeShippingView.value === "completed") return completedShipmentProducts.value;
  return shipmentProducts.value;
});
const shippingViews = computed(() => shippingViewDefinitions.map((view) => ({
  ...view,
  count: view.key === "all"
    ? shipmentProducts.value.length
    : view.key === "pending"
      ? pendingShipmentProducts.value.length
      : view.key === "completed"
        ? completedShipmentProducts.value.length
        : rows.value.length,
  countUnit: view.key === "ledger" ? "条" : "项",
})));
const showingShipmentLedger = computed(() => activeShippingView.value === "ledger");
const financeViews = computed(() => financeViewDefinitions.value.map((view) => ({
  ...view,
  count: view.key === "pending"
    ? (props.kind === "expense" ? 1 : financeSummary.value.outstanding >= 0.005 ? 1 : 0)
    : view.key === "completed"
      ? completedFinanceRows.value.length
      : rows.value.length,
  countUnit: view.key === "pending" ? "项" : "条",
})));
const showingFinanceLedger = computed(() => activeFinanceView.value === "ledger");
const showingFinancePending = computed(() => activeFinanceView.value === "pending");
const visibleFinanceRows = computed(() => (
  activeFinanceView.value === "completed" ? completedFinanceRows.value : rows.value
));
const financeStatusLabel = computed(() => {
  if (props.kind === "expense") return "待登记";
  if (financeSummary.value.outstanding < 0.005 && financeSummary.value.total > 0) {
    return props.kind === "payment" ? "已收款" : "已开票";
  }
  if (financeSummary.value.completed > 0) return props.kind === "payment" ? "部分收款" : "部分开票";
  if (props.kind === "invoice" && financeSummary.value.pending > 0) return "申请中";
  return props.kind === "payment" ? "待收款" : "待开票";
});
const ledgerHeading = computed(() => (
  props.kind === "shipping" && !showingShipmentLedger.value
    ? "发货产品"
    : isFinanceKind.value
      ? financeViewDefinitions.value.find((view) => view.key === activeFinanceView.value)?.label || `${meta.value.label}流水`
      : `${meta.value.label}流水`
));
const headerRowCount = computed(() => (
  props.kind === "shipping" && !showingShipmentLedger.value
    ? visibleShipmentProducts.value.length
    : isFinanceKind.value
      ? financeViews.value.find((view) => view.key === activeFinanceView.value)?.count || 0
    : rows.value.length
));
const headerRowUnit = computed(() => (
  props.kind === "shipping" && !showingShipmentLedger.value
    ? "项"
    : isFinanceKind.value && activeFinanceView.value === "pending"
      ? "项"
      : "条"
));
const visibleShippedQuantity = computed(() => visibleShipmentProducts.value.reduce(
  (sum, row) => sum + number(row?.shippedQuantity),
  0,
));
const visibleRemainingQuantity = computed(() => visibleShipmentProducts.value.reduce(
  (sum, row) => sum + number(row?.remainingQuantity),
  0,
));
const shippingProductEmptyText = computed(() => {
  if (activeShippingView.value === "pending") return "当前订单暂无未发产品";
  if (activeShippingView.value === "completed") return "当前订单暂无已发产品";
  return "当前订单暂无拆单产品";
});
const financeEmptyText = computed(() => {
  if (showingFinancePending.value) {
    if (props.kind === "expense") return "当前订单可继续登记费用";
    return financeSummary.value.total <= 0
      ? "当前订单未填写合同金额"
      : `当前订单已全部${financeNoun.value}`;
  }
  if (activeFinanceView.value === "completed") return `当前订单暂无已${financeNoun.value}记录`;
  return meta.value.empty;
});
const shipmentCreateDisabledReason = computed(() => {
  if (shipmentSource.value && shipmentSource.value.canEdit === false) return "当前账号无发货权限";
  if (loading.value) return "正在读取可发货的拆单产品";
  if (error.value) return "发货数据读取失败，请先刷新";
  if (shipmentSourceError.value) return "拆单产品读取失败，请先刷新";
  if (!shipmentSource.value || !shipmentProducts.value.length) return "暂无可发货的拆单产品";
  if (number(shipmentSource.value.remainingProductQuantity) <= 0) return "拆单产品已全部发货";
  if (shipmentSource.value.canShip === false) {
    return String(shipmentSource.value.shipmentDisabledReason || "").trim()
      || "当前订单暂不可新增发货";
  }
  return "";
});
const canCreateShipment = computed(() => props.kind === "shipping" && !shipmentCreateDisabledReason.value);
const financeCreateDisabledReason = computed(() => {
  if (!isFinanceKind.value) return "";
  if (props.crmPermission?.canAccessCrm === false) return `当前账号无登记${financeNoun.value}权限`;
  if (loading.value) return `正在读取${financeNoun.value}数据`;
  if (error.value) return `${financeNoun.value}数据读取失败，请先刷新`;
  if (!contractId.value) return "当前订单缺少订单标识";
  if (props.kind === "expense") return "";
  if (contractAmount.value <= 0) return "当前订单未填写合同金额";
  if (financeSummary.value.remaining < 0.005) return `当前订单暂无可${financeNoun.value}余额`;
  return "";
});
const canCreateFinance = computed(() => isFinanceKind.value && !financeCreateDisabledReason.value);

function setShippingTabRef(key, element) {
  if (element) shippingTabRefs.set(key, element);
  else shippingTabRefs.delete(key);
}

function selectShippingView(key, { focus = false } = {}) {
  if (!shippingViewDefinitions.some((view) => view.key === key)) return;
  activeShippingView.value = key;
  if (!focus) return;
  nextTick(() => shippingTabRefs.get(key)?.focus?.({ preventScroll: true }));
}

function handleShippingTabKeydown(event, currentKey) {
  const currentIndex = shippingViewDefinitions.findIndex((view) => view.key === currentKey);
  let nextIndex = -1;
  if (event.key === "Home") nextIndex = 0;
  else if (event.key === "End") nextIndex = shippingViewDefinitions.length - 1;
  else if (["ArrowRight", "ArrowDown"].includes(event.key)) {
    nextIndex = (currentIndex + 1) % shippingViewDefinitions.length;
  } else if (["ArrowLeft", "ArrowUp"].includes(event.key)) {
    nextIndex = (currentIndex - 1 + shippingViewDefinitions.length) % shippingViewDefinitions.length;
  }
  if (nextIndex < 0) return;
  event.preventDefault();
  selectShippingView(shippingViewDefinitions[nextIndex].key, { focus: true });
}

function setFinanceTabRef(key, element) {
  if (element) financeTabRefs.set(key, element);
  else financeTabRefs.delete(key);
}

function selectFinanceView(key, { focus = false } = {}) {
  if (!financeViewDefinitions.value.some((view) => view.key === key)) return;
  activeFinanceView.value = key;
  if (!focus) return;
  nextTick(() => financeTabRefs.get(key)?.focus?.({ preventScroll: true }));
}

function handleFinanceTabKeydown(event, currentKey) {
  const definitions = financeViewDefinitions.value;
  const currentIndex = definitions.findIndex((view) => view.key === currentKey);
  let nextIndex = -1;
  if (event.key === "Home") nextIndex = 0;
  else if (event.key === "End") nextIndex = definitions.length - 1;
  else if (["ArrowRight", "ArrowDown"].includes(event.key)) {
    nextIndex = (currentIndex + 1) % definitions.length;
  } else if (["ArrowLeft", "ArrowUp"].includes(event.key)) {
    nextIndex = (currentIndex - 1 + definitions.length) % definitions.length;
  }
  if (nextIndex < 0) return;
  event.preventDefault();
  selectFinanceView(definitions[nextIndex].key, { focus: true });
}

function shipmentProductStatus(row) {
  if (row?.fullyShipped === true) return "已发完";
  if (number(row?.shippedQuantity) > 0) return "部分发货";
  return "未发货";
}

function shipmentProductStatusClass(row) {
  if (row?.fullyShipped === true) return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (number(row?.shippedQuantity) > 0) return "border-amber-200 bg-amber-50 text-amber-700";
  return "border-slate-200 bg-slate-50 text-slate-600";
}

function financeStatusClass(status) {
  const value = String(status || "").trim();
  if (["已作废", "作废", "void", "cancelled", "canceled"].includes(value.toLowerCase())) {
    return "border-slate-200 bg-slate-100 text-slate-500";
  }
  if (["已开票", "已收款", "已登记", "已归集", "已完成", "completed", "confirmed"].includes(value.toLowerCase())) {
    return "border-emerald-200 bg-emerald-50 text-emerald-700";
  }
  if (["部分开票", "部分收款", "分摊中"].includes(value)) {
    return "border-blue-200 bg-blue-50 text-blue-700";
  }
  return "border-amber-200 bg-amber-50 text-amber-700";
}

async function loadAllPages(loader, params = {}) {
  const first = await loader({ ...params, page: 1, pageSize: 100 });
  const items = [...(first.items || [])];
  const pages = Math.min(100, Math.max(1, Number(first.totalPages || 1)));
  for (let page = 2; page <= pages; page += 1) {
    const response = await loader({ ...params, page, pageSize: 100 });
    items.push(...(response.items || []));
  }
  return items;
}

async function loadRows() {
  const sequence = ++requestSequence;
  rows.value = [];
  error.value = "";
  shipmentSourceError.value = "";
  shipmentSource.value = null;
  if (!contractId.value) {
    error.value = "当前订单缺少合同标识，无法读取业务流水";
    return;
  }
  loading.value = true;
  try {
    let result = [];
    if (props.kind === "shipping") {
      const [shipmentRows, sourceResult] = await Promise.all([
        loadAllPages(loadCrmShipments, { contractId: contractId.value }),
        loadAllPages(loadCrmShipmentContracts, { contractId: contractId.value }).catch((reason) => {
          if (sequence === requestSequence) {
            shipmentSourceError.value = reason instanceof Error ? reason.message : "拆单产品读取失败";
          }
          return [];
        }),
      ]);
      result = shipmentRows;
      if (sequence === requestSequence) {
        shipmentSource.value = sourceResult.find(item => (
          String(item?.id || item?.contractId || "") === contractId.value
        )) || null;
        if (shipmentSource.value) {
          emit("shipment-progress", {
            contractId: contractId.value,
            totalProductQuantity: shipmentSource.value.totalProductQuantity,
            shippedProductQuantity: shipmentSource.value.shippedProductQuantity,
            remainingProductQuantity: shipmentSource.value.remainingProductQuantity,
            shipmentCount: shipmentSource.value.shipmentCount,
            fullyShipped: shipmentSource.value.fullyShipped,
          });
        }
      }
    } else if (props.kind === "invoice") {
      result = await loadAllPages(loadCrmInvoiceApplications, {
        contractId: contractId.value,
        customerId: props.contract?.customerId || "",
      });
      result = result.filter(recordMatchesContract);
    } else if (props.kind === "payment") {
      result = await loadAllPages(loadCrmPaymentRecords, {
        contractId: contractId.value,
        customerId: props.contract?.customerId || "",
      });
      result = result.filter(recordMatchesContract);
    } else {
      result = await loadAllPages(loadCrmExpenseRecords, {
        contractId: contractId.value,
      });
      result = result.filter((record) => expenseAllocations(record).length > 0);
    }
    if (sequence === requestSequence) {
      rows.value = result;
      emitFinanceProgress();
    }
  } catch (reason) {
    if (sequence === requestSequence) {
      error.value = reason instanceof Error ? reason.message : `${meta.value.label}数据读取失败`;
    }
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function requestFinanceAction(action, record = null) {
  if (!isFinanceKind.value || financeActionBusy.value) return;
  if (action === "create" && !canCreateFinance.value) return;
  const returnTarget = typeof document !== "undefined" && document.activeElement instanceof HTMLElement
    ? document.activeElement
    : null;
  financeActionBusy.value = true;
  financeActionError.value = "";
  successMessage.value = "";
  let refreshPromise = Promise.resolve();
  emit("finance-request", {
    action,
    kind: props.kind,
    contract: props.contract,
    record,
    onOpened: () => {
      financeActionBusy.value = false;
      financeDrawerOpen.value = true;
    },
    onSaved: (saved) => {
      const recordDate = props.kind === "expense"
        ? saved?.expenseDate
        : props.kind === "payment"
          ? saved?.paymentDate
          : saved?.invoiceDate;
      successMessage.value = recordDate
        ? `${recordDate} 的${financeNoun.value}记录已保存`
        : `${financeNoun.value}记录已保存`;
      refreshPromise = loadRows();
    },
    onClosed: async () => {
      await refreshPromise;
      financeActionBusy.value = false;
      financeDrawerOpen.value = false;
      await nextTick();
      const refreshedRow = action === "detail" ? refreshedFinanceRow(record) : null;
      const target = returnTarget?.isConnected && !returnTarget.hasAttribute("disabled")
        ? returnTarget
        : refreshedRow
          ? refreshedRow
          : financeCreateTriggerRef.value && !financeCreateTriggerRef.value.disabled
            ? financeCreateTriggerRef.value
            : ledgerTitleRef.value;
      target?.focus?.({ preventScroll: true });
    },
    onError: async (reason) => {
      financeActionBusy.value = false;
      financeDrawerOpen.value = false;
      financeActionError.value = reason instanceof Error
        ? reason.message
        : String(reason || `${financeNoun.value}页面打开失败`);
      await nextTick();
      const target = returnTarget?.isConnected && !returnTarget.hasAttribute("disabled")
        ? returnTarget
        : financeCreateTriggerRef.value && !financeCreateTriggerRef.value.disabled
          ? financeCreateTriggerRef.value
          : ledgerTitleRef.value;
      target?.focus?.({ preventScroll: true });
    },
  });
}

function openFinanceCreate() {
  requestFinanceAction("create");
}

function openFinanceRecord(row) {
  requestFinanceAction("detail", row);
}

function handleFinanceRowKeydown(event, row) {
  if (!["Enter", " "].includes(event.key)) return;
  event.preventDefault();
  openFinanceRecord(row);
}

function financeRecordIdentity(record) {
  return String(record?.id || record?.applicationId || record?.recordId || "").trim();
}

function refreshedFinanceRow(record) {
  const identity = financeRecordIdentity(record);
  if (!identity) return null;
  return Array.from(ledgerSectionRef.value?.querySelectorAll("[data-finance-record-id]") || [])
    .find((element) => element.dataset.financeRecordId === identity) || null;
}

function openShipmentCreate() {
  if (!canCreateShipment.value) return;
  successMessage.value = "";
  shipmentCreateSource.value = shipmentSource.value;
  shipmentCreateOpen.value = true;
}

async function handleShipmentSaved(saved) {
  successMessage.value = saved?.shipmentDate
    ? `${saved.shipmentDate} 的发货记录已新增`
    : "发货记录已新增";
  await loadRows();
  if (!shipmentCreateOpen.value) {
    await focusShipmentReturnTarget();
  }
}

async function closeShipmentCreate() {
  shipmentCreateOpen.value = false;
  shipmentCreateSource.value = null;
  await focusShipmentReturnTarget();
}

async function focusShipmentReturnTarget() {
  await nextTick();
  const createButton = shipmentCreateTriggerRef.value;
  const refreshButton = refreshButtonRef.value;
  const target = createButton && !createButton.disabled
    ? createButton
    : refreshButton && !refreshButton.disabled
      ? refreshButton
      : ledgerTitleRef.value;
  target?.focus?.({ preventScroll: true });
}

function hasPendingChanges() {
  return Boolean(shipmentDrawerRef.value?.hasPendingChanges?.());
}

defineExpose({ hasPendingChanges, loadRows });

watch(() => [props.kind, contractId.value], loadRows, { immediate: true });
watch(() => [props.kind, contractId.value], () => {
  activeShippingView.value = "all";
  activeFinanceView.value = "pending";
});
</script>

<template>
  <nav
    v-if="kind === 'shipping'"
    class="sales-order-detail-secondary-tabs mb-4 flex h-12 shrink-0 items-stretch overflow-x-auto border-b border-slate-200 bg-white"
    data-ai-component="sales-order-detail-secondary-tabs"
    aria-label="发货视图"
  >
    <div class="flex min-w-0 items-stretch gap-1" role="tablist" aria-label="发货视图" aria-orientation="horizontal">
      <button
        v-for="view in shippingViews"
        :id="`order-shipping-view-tab-${view.key}`"
        :key="view.key"
        :ref="(element) => setShippingTabRef(view.key, element)"
        type="button"
        role="tab"
        class="relative inline-flex min-w-[112px] shrink-0 items-center justify-center gap-2 px-3 text-sm font-semibold transition-colors after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:rounded-t"
        :class="activeShippingView === view.key ? 'text-blue-700 after:bg-[#002FA7]' : 'text-slate-500 after:bg-transparent hover:bg-slate-50 hover:text-slate-800'"
        :aria-label="view.label"
        :aria-describedby="`order-shipping-view-count-${view.key}`"
        :aria-selected="activeShippingView === view.key"
        aria-controls="order-shipping-view-panel"
        :tabindex="activeShippingView === view.key ? 0 : -1"
        :data-ai-action="`orders.ledger.shipping.view.${view.key}`"
        @click="selectShippingView(view.key)"
        @keydown="handleShippingTabKeydown($event, view.key)"
      >
        <component :is="view.icon" class="h-4 w-4" aria-hidden="true" />
        <span>{{ view.label }}</span>
        <span
          class="inline-flex min-w-6 items-center justify-center rounded px-1.5 py-0.5 text-xs tabular-nums"
          :class="activeShippingView === view.key ? 'bg-blue-50 text-blue-700' : 'bg-slate-100 text-slate-500'"
          aria-hidden="true"
        >{{ view.count }}</span>
        <span :id="`order-shipping-view-count-${view.key}`" class="sr-only">共 {{ view.count }} {{ view.countUnit }}</span>
      </button>
    </div>
  </nav>

  <nav
    v-else-if="isFinanceKind"
    class="sales-order-detail-secondary-tabs mb-4 flex h-12 shrink-0 items-stretch overflow-x-auto border-b border-slate-200 bg-white"
    data-ai-component="sales-order-detail-secondary-tabs"
    :aria-label="`${financeNoun}视图`"
  >
    <div class="flex min-w-0 items-stretch gap-1" role="tablist" :aria-label="`${financeNoun}视图`" aria-orientation="horizontal">
      <button
        v-for="view in financeViews"
        :id="`order-${kind}-view-tab-${view.key}`"
        :key="view.key"
        :ref="(element) => setFinanceTabRef(view.key, element)"
        type="button"
        role="tab"
        class="relative inline-flex min-w-[112px] shrink-0 items-center justify-center gap-2 px-3 text-sm font-semibold transition-colors after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:rounded-t"
        :class="activeFinanceView === view.key ? 'text-blue-700 after:bg-[#002FA7]' : 'text-slate-500 after:bg-transparent hover:bg-slate-50 hover:text-slate-800'"
        :aria-label="view.label"
        :aria-describedby="`order-${kind}-view-count-${view.key}`"
        :aria-selected="activeFinanceView === view.key"
        :aria-controls="`order-${kind}-view-panel`"
        :tabindex="activeFinanceView === view.key ? 0 : -1"
        :data-ai-action="`orders.ledger.${kind}.view.${view.key}`"
        @click="selectFinanceView(view.key)"
        @keydown="handleFinanceTabKeydown($event, view.key)"
      >
        <component :is="view.icon" class="h-4 w-4" aria-hidden="true" />
        <span>{{ view.label }}</span>
        <span
          class="inline-flex min-w-6 items-center justify-center rounded px-1.5 py-0.5 text-xs tabular-nums"
          :class="activeFinanceView === view.key ? 'bg-blue-50 text-blue-700' : 'bg-slate-100 text-slate-500'"
          aria-hidden="true"
        >{{ view.count }}</span>
        <span :id="`order-${kind}-view-count-${view.key}`" class="sr-only">共 {{ view.count }} {{ view.countUnit }}</span>
      </button>
    </div>
  </nav>

  <section ref="ledgerSectionRef" class="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm" :aria-labelledby="`order-${kind}-ledger-title`">
    <header class="flex min-h-16 flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-3">
      <div class="min-w-0">
        <h3 ref="ledgerTitleRef" :id="`order-${kind}-ledger-title`" tabindex="-1" class="text-sm font-semibold text-slate-900 outline-none">{{ ledgerHeading }}</h3>
        <p class="mt-1 truncate text-xs text-slate-500">
          {{ projectName || '未命名项目' }}<span v-if="contractNo"> · {{ contractNo }}</span><span v-if="customerName"> · {{ customerName }}</span>
        </p>
      </div>
      <div class="flex shrink-0 items-center gap-3">
        <span class="text-xs text-slate-500">共 {{ headerRowCount }} {{ headerRowUnit }}</span>
        <span v-if="kind === 'expense'" class="text-sm font-semibold tabular-nums text-slate-800">{{ money(expenseRegisteredAmount) }}</span>
        <template v-else-if="kind === 'shipping' && !showingShipmentLedger">
          <span class="text-xs tabular-nums text-blue-700">已发 {{ quantity(visibleShippedQuantity) }}</span>
          <span class="text-xs font-semibold tabular-nums text-amber-700">待发 {{ quantity(visibleRemainingQuantity) }}</span>
        </template>
        <span v-else-if="kind === 'shipping'" class="text-sm font-semibold tabular-nums text-slate-800">{{ quantity(totalAmount) }}</span>
        <button ref="refreshButtonRef" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:opacity-60" :aria-label="`刷新${meta.label}数据`" :title="`刷新${meta.label}数据`" :disabled="loading" :data-ai-action="`orders.ledger.${kind}.refresh`" @click="loadRows"><RefreshCw class="h-4 w-4" :class="loading ? 'animate-spin' : ''" /></button>
        <div v-if="kind === 'shipping'" class="flex items-center gap-2">
          <span v-if="shipmentCreateDisabledReason" id="order-shipment-create-disabled-reason" class="max-w-44 text-right text-[11px] leading-4 text-slate-400">{{ shipmentCreateDisabledReason }}</span>
          <button
            ref="shipmentCreateTriggerRef"
            type="button"
            data-ai-action="orders.ledger.shipping.create"
            class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white shadow-sm hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:shadow-none"
            :disabled="!canCreateShipment"
            :aria-describedby="shipmentCreateDisabledReason ? 'order-shipment-create-disabled-reason' : undefined"
            @click="openShipmentCreate"
          ><Plus class="h-3.5 w-3.5" />新增发货</button>
        </div>
        <div v-else-if="isFinanceKind && showingFinancePending" class="flex items-center gap-2">
          <span
            v-if="financeCreateDisabledReason"
            :id="`order-${kind}-create-disabled-reason`"
            class="max-w-44 text-right text-[11px] leading-4 text-slate-400"
          >{{ financeCreateDisabledReason }}</span>
          <button
            ref="financeCreateTriggerRef"
            type="button"
            :data-ai-action="`orders.ledger.${kind}.create`"
            class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white shadow-sm hover:bg-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:shadow-none"
            :disabled="financeActionBusy || !canCreateFinance"
            :aria-describedby="financeCreateDisabledReason ? `order-${kind}-create-disabled-reason` : undefined"
            :aria-busy="financeActionBusy"
            :aria-disabled="financeActionBusy || !canCreateFinance"
            aria-haspopup="dialog"
            :aria-expanded="financeDrawerOpen"
            @click="openFinanceCreate"
          ><Plus class="h-3.5 w-3.5" />{{ financeActionBusy ? '准备中...' : `登记${financeNoun}` }}</button>
        </div>
      </div>
    </header>

    <div v-if="successMessage" class="border-b border-emerald-100 bg-emerald-50 px-5 py-2 text-xs font-medium text-emerald-700" role="status">{{ successMessage }}</div>
    <div v-if="financeActionError" class="border-b border-red-100 bg-red-50 px-5 py-2 text-xs font-medium text-red-600" role="alert">{{ financeActionError }}</div>

    <dl
      v-if="isFinanceKind"
      :data-ai-summary="`orders.ledger.${kind}.summary`"
      class="grid border-b border-slate-200 bg-slate-50/70"
      :class="kind === 'invoice' ? 'grid-cols-5' : kind === 'expense' ? 'grid-cols-3' : 'grid-cols-4'"
    >
      <div v-for="metric in financeMetrics" :key="metric.label" class="min-w-0 border-r border-slate-200 px-4 py-3 last:border-r-0">
        <dt class="text-[11px] font-medium text-slate-500">{{ metric.label }}</dt>
        <dd class="mt-1 truncate text-sm font-semibold tabular-nums text-slate-800" :class="metric.tone" :title="metric.value">{{ metric.value }}</dd>
      </div>
    </dl>

    <div
      v-if="kind === 'shipping'"
      id="order-shipping-view-panel"
      role="tabpanel"
      :aria-labelledby="`order-shipping-view-tab-${activeShippingView}`"
      class="min-h-52"
    >
      <div v-if="loading" class="flex min-h-52 items-center justify-center text-sm text-slate-500" role="status"><Loader2 class="mr-2 h-4 w-4 animate-spin" />正在读取发货数据...</div>
      <div v-else-if="error" class="flex min-h-52 flex-col items-center justify-center gap-3 px-6 text-center text-sm text-red-600" role="alert"><span>{{ error }}</span><button type="button" class="h-8 rounded-md bg-blue-600 px-3 text-white hover:bg-blue-700" @click="loadRows">重新读取</button></div>
      <div v-else-if="!showingShipmentLedger && shipmentSourceError" class="flex min-h-52 flex-col items-center justify-center gap-3 px-6 text-center text-sm text-red-600" role="alert"><span>{{ shipmentSourceError }}</span><button type="button" class="h-8 rounded-md bg-blue-600 px-3 text-white hover:bg-blue-700" @click="loadRows">重新读取</button></div>
      <div v-else-if="!showingShipmentLedger && !visibleShipmentProducts.length" class="flex min-h-52 items-center justify-center px-6 text-sm text-slate-400" role="status">{{ shippingProductEmptyText }}</div>
      <div v-else-if="showingShipmentLedger && !rows.length" class="flex min-h-52 items-center justify-center px-6 text-sm text-slate-400" role="status">{{ meta.empty }}</div>

      <div v-else class="max-h-[520px] overflow-auto overscroll-contain">
        <table v-if="!showingShipmentLedger" class="w-full min-w-[980px] border-separate border-spacing-0 text-sm">
          <caption class="sr-only">当前订单拆单产品发货状态</caption>
          <thead class="sticky top-0 z-10 bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">拆单产品</th><th scope="col" class="w-36 border-b border-r border-slate-200 px-3 py-2.5 text-left">金蝶代码</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">规格型号</th><th scope="col" class="w-20 border-b border-r border-slate-200 px-3 py-2.5 text-center">单位</th><th scope="col" class="w-28 border-b border-r border-slate-200 px-3 py-2.5 text-right">拆单数量</th><th scope="col" class="w-28 border-b border-r border-slate-200 px-3 py-2.5 text-right">已发数量</th><th scope="col" class="w-28 border-b border-r border-slate-200 px-3 py-2.5 text-right">待发数量</th><th scope="col" class="w-28 border-b border-slate-200 px-3 py-2.5 text-center">发货状态</th></tr></thead>
          <tbody>
            <tr v-for="(row, index) in visibleShipmentProducts" :key="row.productLineId || row.splitProductLineId || row.id || index" class="hover:bg-blue-50/30">
              <td class="border-b border-r border-slate-100 px-3 py-3"><strong class="block font-semibold text-slate-800">{{ text(row.productName) }}</strong><small v-if="row.brandModel" class="mt-0.5 block text-xs text-slate-400">{{ row.brandModel }}</small></td>
              <td class="break-all border-b border-r border-slate-100 px-3 py-3 font-mono text-xs text-slate-600">{{ text(row.kingdeeCode) }}</td>
              <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-600">{{ text(row.specModel) }}</td>
              <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.unit) }}</td>
              <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ quantity(row.splitQuantity ?? row.contractQuantity) }}</td>
              <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ quantity(row.shippedQuantity) }}</td>
              <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-amber-700">{{ quantity(row.remainingQuantity) }}</td>
              <td class="border-b border-slate-100 px-3 py-3 text-center"><span class="inline-flex min-w-16 justify-center rounded border px-2 py-1 text-xs font-semibold" :class="shipmentProductStatusClass(row)">{{ shipmentProductStatus(row) }}</span></td>
            </tr>
          </tbody>
        </table>

        <table v-else class="w-full min-w-[1120px] border-separate border-spacing-0 text-sm">
          <caption class="sr-only">当前订单发货流水</caption>
          <thead class="sticky top-0 z-10 bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">发货日期</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">发货产品</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-right">发货数量</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">物流公司</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">物流单号</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-right">实际运费</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">登记人</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-center">状态</th><th scope="col" class="border-b border-slate-200 px-3 py-2.5 text-left">更新时间</th></tr></thead>
          <tbody><tr v-for="row in rows" :key="row.id || row.shipmentId"><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.shipmentDate) }}</td><td class="border-b border-r border-slate-100 px-3 py-3"><span v-for="(item, index) in row.items || []" :key="item.productLineId || index" class="block">{{ text(item.productName) }}<small v-if="item.shippedQuantity" class="ml-1 text-slate-400">{{ quantity(item.shippedQuantity) }} {{ item.unit || '' }}</small></span></td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums">{{ quantity(row.totalQuantity) }}</td><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.logisticsCompany) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 font-mono">{{ text(row.trackingNo) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums">{{ money(row.actualFreight) }}</td><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.registrar || row.createdByName || row.createdBy) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-center">{{ text(row.status) }}</td><td class="border-b border-slate-100 px-3 py-3 text-xs text-slate-500">{{ formatTime(row.updatedAt) }}</td></tr></tbody>
        </table>
      </div>
    </div>

    <div
      v-else-if="isFinanceKind"
      :id="`order-${kind}-view-panel`"
      role="tabpanel"
      :aria-labelledby="`order-${kind}-view-tab-${activeFinanceView}`"
      class="min-h-52"
    >
      <div v-if="loading" class="flex min-h-52 items-center justify-center text-sm text-slate-500" role="status"><Loader2 class="mr-2 h-4 w-4 animate-spin" />正在读取{{ meta.label }}数据...</div>
      <div v-else-if="error" class="flex min-h-52 flex-col items-center justify-center gap-3 px-6 text-center text-sm text-red-600" role="alert"><span>{{ error }}</span><button type="button" class="h-8 rounded-md bg-blue-600 px-3 text-white hover:bg-blue-700" @click="loadRows">重新读取</button></div>
      <div v-else-if="kind !== 'expense' && showingFinancePending && financeSummary.outstanding < 0.005" class="flex min-h-52 flex-col items-center justify-center gap-3 px-6 text-center" role="status">
        <span class="inline-flex h-10 w-10 items-center justify-center rounded-full border border-slate-200 bg-slate-50 text-slate-400" aria-hidden="true">
          <WalletCards v-if="kind === 'payment'" class="h-5 w-5" />
          <ReceiptText v-else class="h-5 w-5" />
        </span>
        <span class="text-sm text-slate-500">{{ financeEmptyText }}</span>
      </div>
      <div v-else-if="!showingFinancePending && !visibleFinanceRows.length" class="flex min-h-52 items-center justify-center px-6 text-sm text-slate-400" role="status">{{ financeEmptyText }}</div>

      <div v-else class="max-h-[520px] overflow-auto overscroll-contain">
      <table v-if="showingFinancePending && kind === 'expense'" class="w-full min-w-[900px] border-separate border-spacing-0 text-sm">
        <caption class="sr-only">当前订单费用待办</caption>
        <thead class="sticky top-0 z-10 bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">项目名称</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">客户名称</th><th scope="col" class="w-36 border-b border-r border-slate-200 px-3 py-2.5 text-left">合同编号</th><th scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-right">合同金额</th><th scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-right">已登记费用</th><th scope="col" class="w-28 border-b border-r border-slate-200 px-3 py-2.5 text-right">已登记记录</th><th scope="col" class="w-28 border-b border-slate-200 px-3 py-2.5 text-center">状态</th></tr></thead>
        <tbody><tr data-ai-row="orders.ledger.expense.pending" class="hover:bg-blue-50/30"><td class="border-b border-r border-slate-100 px-3 py-3 font-semibold text-slate-800">{{ projectName || '未命名项目' }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-slate-600">{{ text(customerName) }}</td><td class="break-all border-b border-r border-slate-100 px-3 py-3 font-mono text-xs text-slate-600">{{ text(contractNo) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ money(contractAmount) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ money(expenseRegisteredAmount) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ completedFinanceRows.length }}</td><td class="border-b border-slate-100 px-3 py-3 text-center"><span class="inline-flex rounded border border-amber-200 bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-700">待登记</span></td></tr></tbody>
      </table>

      <table v-else-if="showingFinancePending" class="w-full min-w-[1040px] border-separate border-spacing-0 text-sm">
        <caption class="sr-only">当前订单{{ financeNoun }}待办</caption>
        <thead class="sticky top-0 z-10 bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">项目名称</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">客户名称</th><th scope="col" class="w-36 border-b border-r border-slate-200 px-3 py-2.5 text-left">合同编号</th><th scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-right">合同金额</th><th v-if="kind === 'invoice'" scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-right">申请中金额</th><th scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-right">已{{ financeNoun }}金额</th><th scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-right">待{{ financeNoun }}金额</th><th v-if="kind === 'invoice'" scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-right">可开票金额</th><th scope="col" class="w-28 border-b border-r border-slate-200 px-3 py-2.5 text-right">完成比例</th><th scope="col" class="w-28 border-b border-slate-200 px-3 py-2.5 text-center">状态</th></tr></thead>
        <tbody><tr :data-ai-row="`orders.ledger.${kind}.pending`" class="hover:bg-blue-50/30"><td class="border-b border-r border-slate-100 px-3 py-3 font-semibold text-slate-800">{{ projectName || '未命名项目' }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-slate-600">{{ text(customerName) }}</td><td class="break-all border-b border-r border-slate-100 px-3 py-3 font-mono text-xs text-slate-600">{{ text(contractNo) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ money(financeSummary.total) }}</td><td v-if="kind === 'invoice'" class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-amber-700">{{ money(financeSummary.pending) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ money(financeSummary.completed) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-amber-700">{{ money(financeSummary.outstanding) }}</td><td v-if="kind === 'invoice'" class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-emerald-700">{{ money(financeSummary.remaining) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ financeSummary.ratio.toFixed(2) }}%</td><td class="border-b border-slate-100 px-3 py-3 text-center"><span class="inline-flex rounded border px-2 py-0.5 text-xs font-semibold" :class="financeStatusClass(financeStatusLabel)">{{ financeStatusLabel }}</span></td></tr></tbody>
      </table>

      <table v-else-if="kind === 'invoice'" class="w-full min-w-[820px] border-separate border-spacing-0 text-sm">
        <caption class="sr-only">{{ showingFinanceLedger ? '当前订单开票流水' : '当前订单已开票记录' }}</caption>
        <thead class="sticky top-0 z-10 bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">申请编号</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">开票日期</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">发票号码</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-right">订单金额</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">我司主体</th><th scope="col" class="border-b border-slate-200 px-3 py-2.5 text-center">状态</th></tr></thead>
        <tbody><tr v-for="row in visibleFinanceRows" :key="row.id || row.applicationId" tabindex="0" class="cursor-pointer hover:bg-blue-50/50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-blue-500" :aria-label="`查看${showingFinanceLedger ? '开票流水' : '已开票记录'}：${row.applicationId || row.id || ''}`" aria-haspopup="dialog" data-ai-action="orders.ledger.invoice.record.open" :data-finance-record-id="financeRecordIdentity(row)" @click="openFinanceRecord(row)" @keydown="handleFinanceRowKeydown($event, row)"><td class="border-b border-r border-slate-100 px-3 py-3 font-mono font-semibold text-blue-700">{{ text(row.applicationId || row.id) }}</td><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.invoiceDate) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 font-mono">{{ text(row.invoiceNumber) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums">{{ money(recordAmount(row)) }}</td><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.companyName) }}</td><td class="border-b border-slate-100 px-3 py-3 text-center"><span class="inline-flex rounded border px-2 py-0.5 text-xs font-semibold" :class="financeStatusClass(row.status)">{{ text(row.status) }}</span></td></tr></tbody>
      </table>

      <table v-else-if="kind === 'payment'" class="w-full min-w-[820px] border-separate border-spacing-0 text-sm">
        <caption class="sr-only">{{ showingFinanceLedger ? '当前订单收款流水' : '当前订单已收款记录' }}</caption>
        <thead class="sticky top-0 z-10 bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">收款编号</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">收款日期</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">收款方式</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-right">订单金额</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">我司主体</th><th scope="col" class="border-b border-slate-200 px-3 py-2.5 text-center">状态</th></tr></thead>
        <tbody><tr v-for="row in visibleFinanceRows" :key="row.id || row.recordId" tabindex="0" class="cursor-pointer hover:bg-blue-50/50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-blue-500" :aria-label="`查看${showingFinanceLedger ? '收款流水' : '已收款记录'}：${row.paymentNumber || row.recordId || row.id || ''}`" aria-haspopup="dialog" data-ai-action="orders.ledger.payment.record.open" :data-finance-record-id="financeRecordIdentity(row)" @click="openFinanceRecord(row)" @keydown="handleFinanceRowKeydown($event, row)"><td class="border-b border-r border-slate-100 px-3 py-3 font-mono font-semibold text-blue-700">{{ text(row.paymentNumber || row.recordId || row.id) }}</td><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.paymentDate) }}</td><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.paymentMethod) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums">{{ money(recordAmount(row)) }}</td><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.companyName) }}</td><td class="border-b border-slate-100 px-3 py-3 text-center"><span class="inline-flex rounded border px-2 py-0.5 text-xs font-semibold" :class="financeStatusClass(row.status)">{{ text(row.status) }}</span></td></tr></tbody>
      </table>

      <table v-else class="w-full min-w-[900px] border-separate border-spacing-0 text-sm">
        <caption class="sr-only">{{ showingFinanceLedger ? '当前订单费用流水' : '当前订单已登记费用' }}</caption>
        <thead class="sticky top-0 z-10 bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">费用名称</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">费用类型</th><th scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-left">费用日期</th><th scope="col" class="w-32 border-b border-r border-slate-200 px-3 py-2.5 text-right">订单分摊</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">我司主体</th><th scope="col" class="w-28 border-b border-slate-200 px-3 py-2.5 text-center">状态</th></tr></thead>
        <tbody><tr v-for="row in visibleFinanceRows" :key="row.id || row.expenseId" tabindex="0" class="cursor-pointer hover:bg-blue-50/50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-blue-500" :aria-label="`查看${showingFinanceLedger ? '费用流水' : '已登记费用'}：${row.name || row.expenseId || row.id || ''}`" aria-haspopup="dialog" data-ai-action="orders.ledger.expense.record.open" :data-finance-record-id="financeRecordIdentity(row)" @click="openFinanceRecord(row)" @keydown="handleFinanceRowKeydown($event, row)"><td class="border-b border-r border-slate-100 px-3 py-3 font-semibold text-blue-700">{{ text(row.name) }}</td><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.expenseType) }}</td><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.expenseDate) }}</td><td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums">{{ money(expenseAmount(row)) }}</td><td class="border-b border-r border-slate-100 px-3 py-3">{{ text(row.companyName) }}</td><td class="border-b border-slate-100 px-3 py-3 text-center"><span class="inline-flex rounded border px-2 py-0.5 text-xs font-semibold" :class="financeStatusClass(row.status)">{{ text(row.status) }}</span></td></tr></tbody>
      </table>
      </div>
    </div>
  </section>

  <OrderShipmentCreateDrawer
    v-if="shipmentCreateOpen && shipmentCreateSource"
    ref="shipmentDrawerRef"
    :contract="contract"
    :source="shipmentCreateSource"
    @close="closeShipmentCreate"
    @saved="handleShipmentSaved"
  />
</template>
