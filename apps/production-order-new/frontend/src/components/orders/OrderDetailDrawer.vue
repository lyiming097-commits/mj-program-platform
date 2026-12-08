<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { Archive, CalendarClock, CheckCircle2, ChevronRight, ClipboardCheck, ClipboardList, CircleDollarSign, ExternalLink, Eye, FileImage, FileText, Pencil, Plus, RotateCcw, Save, Send, Split, Trash2, Truck, X } from "@lucide/vue";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, useId, watch } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import ArchiveDialog from "@/components/orders/ArchiveDialog.vue";
import ContractPreviewDialog from "@/components/contracts/ContractPreviewDialog.vue";
import ContractScanViewer from "@/components/contracts/ContractScanViewer.vue";
import ContractPanel from "@/components/orders/ContractPanel.vue";
import ProductSplitDialog from "@/components/orders/ProductSplitDialog.vue";
import ProductEditDialog from "@/components/orders/ProductEditDialog.vue";
import StageExecutionDialog from "@/components/orders/StageExecutionDialog.vue";
import StagePlanDialog from "@/components/orders/StagePlanDialog.vue";
import StatusBadge from "@/components/ui/StatusBadge.vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { hiddenOrderStepIds, orderSteps, productSteps } from "@/constants";
import { useBusinessSettings } from "@/composables/useBusinessSettings";
import { useDialogFocus } from "@/composables/useDialogFocus";
import {
  shouldBypassPageUnload,
  useUnsavedChangesGuard,
} from "@/composables/useUnsavedChangesGuard";
import CrmCustomerPicker from "@/components/orders/CrmCustomerPicker.vue";
import {
  buildCrmCustomerSnapshot,
  crmCustomerFromRecord,
  crmCustomerId,
  normalizeCrmCustomer,
} from "@/utils/crmCustomer";

const props = defineProps({
  order: { type: Object, required: true },
  // `role` is kept for callers that render this drawer in isolation.  The
  // workspace passes the complete assignment list so a multi-role account
  // receives the union of its business permissions.
  role: { type: String, default: "" },
  roles: { type: Array, default: () => [] },
  busy: Boolean,
  mutate: { type: Function, required: true },
  // List-row shortcuts can open the drawer on a concrete workflow surface.
  // These props are intentionally optional so CRM/customer-relations callers
  // retain the ordinary basic-information entry point.
  initialTab: { type: String, default: "" },
  initialStep: { type: String, default: "" },
  refreshError: { type: String, default: "" },
});
const emit = defineEmits(["close", "delete", "restore", "open-contract-scan", "stage-change", "retry-refresh"]);
const visibleOrderStepIds = new Set(["contract", "pending", "shipping", "invoice", "payment", "expense", "archive"]);
const selectedFlowStepId = ref("");
const detailDialogRef = ref(null);
const contractPanelComponentRef = ref(null);
const detailErrorRef = ref(null);
const flowStepRefs = new Map();
const detailScrollRef = ref(null);
const detailDialogTitleId = `order-detail-title-${useId()}`;
const { handleKeydown: handleDetailDialogKeydown } = useDialogFocus(detailDialogRef, {
  initialSelector: "[data-dialog-initial]",
  onEscape: requestDetailClose,
  lockScroll: true,
});
const error = ref("");
const splitTarget = ref(null);
const productEditTarget = ref(null);
const executionTarget = ref(null);
const planTarget = ref(null);
const archiveOpen = ref(false);
const acceptOpen = ref(false);
const recordOpen = ref(false);
const acceptError = ref("");
const recordError = ref("");
const expenseError = ref("");
const drawingTarget = ref(null);
const productAttachmentTarget = ref(null);
const recordAttachmentTarget = ref(null);
const shipmentRows = ref([]);
const shippingLoading = ref(false);
const shippingLoadError = ref("");
const shipmentsLoadedFor = ref("");
const contractPreviewOpen = ref(false);
const contractEditorOpen = ref(false);
const ledgerRows = reactive({ invoice: [], paymentTasks: [], receipts: [], expenses: [] });
const ledgerLoading = reactive({ invoice: false, payment: false, expense: false });
const ledgerLoadError = reactive({ invoice: "", payment: "", expense: "" });
const ledgerLoadedFor = reactive({ invoice: "", payment: "", expense: "" });
const discardConfirmOpen = ref(false);
const pendingDiscardAction = ref(null);
const editBaseline = ref("");
const recordForm = reactive({ productNo: "", stepId: props.order.currentStep, visibility: "internal", note: "", attachmentsText: "" });
const editOpen = ref(false);
const expenseOpen = ref(false);
const expenseForm = reactive({ productNo: "", category: "运输费用", subject: "物流运费", amount: 0, incurredAt: new Date().toISOString().slice(0, 16), note: "", attachmentsText: "" });
const acceptForm = reactive({ urgency: "正常", note: "", attachmentsText: "" });
const employees = ref([]);
const employeeDirectoryLoading = ref(false);
const employeeDirectoryError = ref("");
const editForm = reactive({ title: "", customer: "", sales: "", salesId: "", owner: "", ownerId: "", urgency: "正常", paymentTerms: "", shipDate: "", note: "", shippingRequirements: {} });
const selectedCrmCustomer = ref(null);
const { values, loadBusinessSettings } = useBusinessSettings();
const deliveryProgress = computed(() => props.order.productCount ? Math.round((props.order.completedProductCount / props.order.productCount) * 100) : 0);
const isDeleted = computed(() => Boolean(props.order.deleted));
const roleSet = computed(() => new Set([props.role, ...(Array.isArray(props.roles) ? props.roles : [])].filter(Boolean)));
const hasRole = (...allowed) => allowed.some((item) => roleSet.value.has(item));
// Keep each affordance aligned with the corresponding endpoint instead of
// treating every non-sales role as a generic "operator".
const canAcceptOrder = computed(() => !isDeleted.value && hasRole("handler", "manager"));
const canAdvanceProducts = computed(() => !isDeleted.value && hasRole("handler", "production", "manager"));
const canPlanStages = computed(() => !isDeleted.value && hasRole("handler", "production", "finance", "manager"));
const canArchiveOrder = computed(() => !isDeleted.value && hasRole("handler", "manager"));
const canViewShipping = computed(() => hasRole("sales", "handler", "manager"));
const canSeeFinancials = computed(() => hasRole("sales", "handler", "finance", "manager"));
const canEditOrder = computed(() => !isDeleted.value && hasRole("sales", "handler", "manager"));
const canManageOrderLifecycle = computed(() => hasRole("handler", "manager"));
const canViewWorkshop = computed(() => hasRole("production", "manager"));
const canRegisterExpense = computed(() => !isDeleted.value && hasRole("handler", "finance", "manager"));
const canViewInternalRecords = computed(() => hasRole("handler", "production", "manager"));
const acceptanceBasisLabel = computed(() => {
  if (props.order.orderType === "internal") return "内部订单依据";
  if (props.order.contract?.status === "signed") return "正式合同";
  if (props.order.preorderStatus === "approved") return "预订单审批";
  return "待确认";
});
const acceptButtonLabel = computed(() => props.order.preorderStatus === "approved" && props.order.contract?.status !== "signed" ? "预订单接单" : "接单并开始");
const crmProject = computed(() => props.order.extra?.crmProject || null);
const isInternalOrder = computed(() => props.order.orderType === "internal");
const recentRecords = computed(() => (props.order.records || []).slice().sort((left, right) => String(right.createdAt || "").localeCompare(String(left.createdAt || ""))));
const totalAmountLabel = computed(() => props.order.totalAmount === null || props.order.totalAmount === undefined ? "未设置" : `¥${Number(props.order.totalAmount || 0).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const totalCostLabel = computed(() => props.order.costAmount === null || props.order.costAmount === undefined ? "未设置" : `¥${Number(props.order.costAmount || 0).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);

function editFormSnapshot() {
  return JSON.stringify({
    form: editForm,
    crmCustomerId: crmCustomerId(selectedCrmCustomer.value),
  });
}

const editHasPendingChanges = computed(() => Boolean(
  editOpen.value
  && editBaseline.value
  && editFormSnapshot() !== editBaseline.value
));

function contractHasPendingChanges() {
  return Boolean(contractPanelComponentRef.value?.hasPendingChanges?.());
}

function detailHasPendingChanges() {
  return editHasPendingChanges.value || contractHasPendingChanges();
}

useUnsavedChangesGuard(
  () => detailHasPendingChanges() || props.busy,
  { message: "当前订单资料尚未保存，离开后本次修改不会保留。" },
);

function setFlowStepRef(id, element) {
  const key = String(id);
  if (element) flowStepRefs.set(key, element);
  else flowStepRefs.delete(key);
}

function focusFlowStep(id) {
  nextTick(() => flowStepRefs.get(String(id))?.focus({ preventScroll: true }));
}

function focusDetailError(selector = "") {
  nextTick(() => {
    const target = (selector ? detailScrollRef.value?.querySelector(selector) : null) || detailErrorRef.value;
    if (!target) return;
    const scroll = detailScrollRef.value;
    if (scroll) {
      const scrollRect = scroll.getBoundingClientRect();
      const targetRect = target.getBoundingClientRect();
      const padding = 16;
      if (targetRect.top < scrollRect.top + padding) scroll.scrollTop += targetRect.top - scrollRect.top - padding;
      else if (targetRect.bottom > scrollRect.bottom - padding) scroll.scrollTop += targetRect.bottom - scrollRect.bottom + padding;
    }
    target.focus?.({ preventScroll: true });
  });
}

function handleFlowStepKeydown(event, currentStep) {
  const direction = ["ArrowRight", "ArrowDown"].includes(event.key)
    ? 1
    : ["ArrowLeft", "ArrowUp"].includes(event.key)
      ? -1
      : 0;
  let targetIndex = -1;
  if (event.key === "Home") targetIndex = 0;
  else if (event.key === "End") targetIndex = visibleFlowProgress.value.length - 1;
  else if (direction) {
    const currentIndex = visibleFlowProgress.value.findIndex((item) => item.id === currentStep.id);
    targetIndex = (Math.max(0, currentIndex) + direction + visibleFlowProgress.value.length) % visibleFlowProgress.value.length;
  }
  if (targetIndex < 0 || !visibleFlowProgress.value.length) return;
  event.preventDefault();
  const target = visibleFlowProgress.value[targetIndex];
  requestFlowStep(target.id, { focus: true });
}

function orderStepForProduct(product) {
  const step = ["shipped", "delivered"].includes(product?.currentStep) ? "shipping" : String(product?.currentStep || "pending");
  const index = orderSteps.findIndex((item) => item.id === step);
  return index < 0 ? 1 : index;
}
function stageQuantityPercent(product, stepId) {
  const stage = product?.workflowStages?.find((item) => item.stepId === stepId);
  const total = Number(product?.quantity || 0);
  const completed = Number(stage?.completedQuantity || 0);
  if (total > 0 && completed > 0) return Math.max(0, Math.min(100, Math.round((completed / total) * 100)));
  return stage?.status === "completed" ? 100 : stage?.status === "in_progress" ? 50 : 0;
}
function productStepPercent(product, stepId, stepIndex) {
  const currentIndex = orderStepForProduct(product);
  if (currentIndex > stepIndex) return 100;
  if (currentIndex < stepIndex) return 0;
  if (stepId === "shipping" && product?.currentStep === "delivered") return 100;
  if (stepId === "shipping" && Number(product?.quantity || 0) > 0 && Number(product?.shippedQuantity || 0) > 0) {
    return Math.max(0, Math.min(100, Math.round((Number(product.shippedQuantity) / Number(product.quantity)) * 100)));
  }
  return stageQuantityPercent(product, stepId);
}
function financialStepPercent(stepId) {
  const products = Array.isArray(props.order.products) ? props.order.products : [];
  const total = products.reduce((sum, item) => sum + Number(item.amount || 0), 0);
  if (stepId === "invoice") {
    const completed = products.reduce((sum, item) => sum + Number(item.invoiceCompletedAmount || 0), 0);
    if (total > 0 && completed > 0) return Math.max(0, Math.min(100, Math.round((completed / total) * 100)));
    return /(已开票|完成)/.test(String(props.order.invoiceStatus || "")) ? 100 : 0;
  }
  if (stepId === "payment") {
    const completed = products.reduce((sum, item) => sum + Number(item.paymentCompletedAmount || 0), 0);
    if (total > 0 && completed > 0) return Math.max(0, Math.min(100, Math.round((completed / total) * 100)));
    return /(已收款|完成|全款)/.test(String(props.order.paymentStatus || "")) ? 100 : 0;
  }
  if (stepId === "expense") return props.order.expensesConfirmedAt ? 100 : (props.order.expenses?.length ? 50 : 0);
  if (stepId === "archive") return props.order.stage === "done" ? 100 : (props.order.workflowStages?.find((item) => item.stepId === "archive")?.status === "completed" ? 100 : 0);
  return 0;
}
const flowProgress = computed(() => {
  const products = Array.isArray(props.order.products) ? props.order.products : [];
  const values = orderSteps.map((step, index) => {
    let percent = 0;
    if (props.order.stage === "done") percent = 100;
    else if (["invoice", "payment", "expense", "archive"].includes(step.id)) percent = financialStepPercent(step.id);
    else if (step.id === "contract") {
      // The API uses `reviewing` for the in-review state. Keep the legacy
      // `under_review` alias readable for migrated payloads so the progress
      // step does not incorrectly render as untouched during approval.
      percent = props.order.contract?.status === "signed" || Boolean(props.order.acceptedAt && props.order.acceptanceBasis === "preorder")
        ? 100
        : ["reviewing", "under_review"].includes(props.order.contract?.status)
          ? 50
          : 0;
    } else if (products.length) {
      percent = Math.round(products.reduce((sum, product) => sum + productStepPercent(product, step.id, index), 0) / products.length);
    } else {
      const stage = props.order.workflowStages?.find((item) => item.stepId === step.id);
      percent = stage?.status === "completed" ? 100 : stage?.status === "in_progress" ? 50 : 0;
    }
    return { ...step, percent, state: percent >= 100 ? "done" : percent > 0 ? "current" : "pending" };
  });
  return values;
});
const visibleFlowProgress = computed(() => flowProgress.value.filter((item) => visibleOrderStepIds.has(item.id)));
const overallFlowProgress = computed(() => visibleFlowProgress.value.length ? Math.round(visibleFlowProgress.value.reduce((sum, item) => sum + item.percent, 0) / visibleFlowProgress.value.length) : 0);
const flowCurrentStep = computed(() => {
  const authoritative = normalizeFlowStepId(props.order.currentStep);
  return flowProgress.value.find((item) => item.id === authoritative)
    || flowProgress.value.find((item) => item.state === "current")
    || flowProgress.value.find((item) => item.percent < 100)
    || flowProgress.value.at(-1);
});
const displayedCurrentStepLabel = computed(() => {
  const current = normalizeFlowStepId(props.order.currentStep);
  if (!visibleOrderStepIds.has(current)) return "生产履约中";
  return flowProgress.value.find((item) => item.id === current)?.label || props.order.currentStepLabel || "待接单";
});
const activeFlowStepId = computed(() => {
  const selected = normalizeFlowStepId(selectedFlowStepId.value);
  if (visibleOrderStepIds.has(selected)) return selected;
  const current = normalizeFlowStepId(props.order.currentStep);
  if (visibleOrderStepIds.has(current)) return current;
  return "pending";
});
const activeFlowStep = computed(() => visibleFlowProgress.value.find((item) => item.id === activeFlowStepId.value) || visibleFlowProgress.value[0]);
const activeDetailPanel = computed(() => {
  if (activeFlowStepId.value === "contract") return "contract";
  if (activeFlowStepId.value === "pending") return "acceptance";
  return activeFlowStepId.value;
});
const activeStageRecords = computed(() => {
  if (activeFlowStepId.value === "archive") return recentRecords.value;
  return recentRecords.value.filter((record) => normalizeFlowStepId(record.stepId) === activeFlowStepId.value);
});
const orderShipments = computed(() => {
  if (shipmentsLoadedFor.value === String(props.order.orderNo || "")) return shipmentRows.value;
  return Array.isArray(props.order.shipments) ? props.order.shipments : [];
});
const shippingDataReady = computed(() => shipmentsLoadedFor.value === String(props.order.orderNo || "") || Array.isArray(props.order.shipments));
const shippingTotals = computed(() => {
  const products = Array.isArray(props.order.products) ? props.order.products : [];
  return {
    ordered: products.reduce((sum, product) => sum + Number(product.quantity || 0), 0),
    shipped: products.reduce((sum, product) => sum + Number(product.shippedQuantity || 0), 0),
    delivered: products.reduce((sum, product) => sum + Number(product.deliveredQuantity || 0), 0),
    batches: orderShipments.value.length,
    closedBatches: orderShipments.value.filter((shipment) => shipment.status === "closed").length,
  };
});
const financeTotals = computed(() => (props.order.products || []).reduce((totals, product) => {
  const amount = Number(product.amount || 0);
  const invoiceCompleted = Number(product.invoiceCompletedAmount || 0);
  const paymentCompleted = Number(product.paymentCompletedAmount || 0);
  totals.amount += amount;
  totals.invoiceCompleted += invoiceCompleted;
  totals.invoiceRemaining += Number(product.invoiceRemainingAmount ?? Math.max(0, amount - invoiceCompleted));
  totals.paymentCompleted += paymentCompleted;
  totals.paymentRemaining += Number(product.paymentRemainingAmount ?? Math.max(0, amount - paymentCompleted));
  return totals;
}, { amount: 0, invoiceCompleted: 0, invoiceRemaining: 0, paymentCompleted: 0, paymentRemaining: 0 }));
const activeFinanceCompleted = computed(() => activeFlowStepId.value === "invoice" ? financeTotals.value.invoiceCompleted : financeTotals.value.paymentCompleted);
const activeFinanceRemaining = computed(() => activeFlowStepId.value === "invoice" ? financeTotals.value.invoiceRemaining : financeTotals.value.paymentRemaining);
const financialProductsAvailable = computed(() => (
  canSeeFinancials.value
  && Array.isArray(props.order.products)
  && props.order.products.length > 0
  && props.order.products.every((product) => (
    product.amount !== null
    && product.amount !== undefined
    && product.invoiceCompletedAmount !== null
    && product.invoiceCompletedAmount !== undefined
    && product.paymentCompletedAmount !== null
    && product.paymentCompletedAmount !== undefined
  ))
));
const contractSource = computed(() => props.order.contract && typeof props.order.contract === "object" ? props.order.contract : null);
const hasContractData = computed(() => Boolean(
  contractSource.value
  || props.order.contractReference
  || props.order.orderMeta?.contract,
));
const contractSummary = computed(() => {
  const contract = contractSource.value || {};
  const details = contract.contractDetails && typeof contract.contractDetails === "object" ? contract.contractDetails : {};
  const delivery = contract.deliveryInfo || contract.delivery || details.delivery || {};
  const first = (...items) => items.find((item) => String(item ?? "").trim()) || "";
  const rawStatus = first(contract.statusLabel, contract.status, hasContractData.value ? "已登记" : "未创建");
  const rawType = first(contract.contractTypeLabel, contract.contractType, contract.type);
  const statusLabels = { draft: "草稿", reviewing: "审批中", under_review: "审批中", rejected: "已退回", signed: "已签订", void: "已作废" };
  const typeLabels = { standard: "标准合同", modified: "标准合同（改）", nonstandard: "非标合同" };
  return {
    no: first(contract.contractNo, contract.no, props.order.contractReference, props.order.orderMeta?.contract),
    status: statusLabels[rawStatus] || rawStatus,
    type: typeLabels[rawType] || rawType,
    signingUnit: first(contract.signingUnit, contract.signingCompany, contract.sellerName),
    customer: first(contract.customerName, typeof contract.customer === "string" ? contract.customer : contract.customer?.name, props.order.customerName, props.order.customer),
    project: first(contract.projectName, props.order.projectName, props.order.title),
    signDate: first(contract.signingDate, contract.signDate, contract.proposedSignDate),
    deliveryDate: first(contract.deliveryDate, delivery.date, props.order.shipDate),
    amount: first(contract.amount, contract.contractAmount, contract.totalAmount, props.order.totalAmount),
  };
});
const contractLines = computed(() => {
  const contract = contractSource.value || {};
  const details = contract.contractDetails && typeof contract.contractDetails === "object" ? contract.contractDetails : {};
  const rows = contract.lines || details.productLines || contract.products || props.order.products || [];
  return Array.isArray(rows) ? rows : [];
});
const invoiceComplete = computed(() => financialProductsAvailable.value && props.order.products.every((product) => Number(product.invoiceCompletedAmount) >= Number(product.amount)));
const paymentComplete = computed(() => financialProductsAvailable.value && props.order.products.every((product) => Number(product.paymentCompletedAmount) >= Number(product.amount)));
const contractArchiveDataComplete = computed(() => {
  if (isInternalOrder.value) return true;
  const contract = props.order.contract;
  if (!contract || contract.status !== "signed") return false;
  const internalData = contract.internalData && typeof contract.internalData === "object" ? contract.internalData : {};
  const feeBudgetsComplete = (contract.fees || []).every((fee) => fee.owner !== "我方承担" || fee.amount !== null);
  return Boolean(String(internalData.grossProfit || "").trim() && String(internalData.reviewNote || "").trim() && feeBudgetsComplete);
});
const archiveEvidenceLabels = {
  contract: "合同签订凭证",
  inspection: "检验凭证",
  logistics: "物流凭证",
  invoice: "开票凭证",
  payment: "收款凭证",
  acceptance: "验收凭证",
};
const archiveEvidenceChecks = computed(() => Object.entries(archiveEvidenceLabels).map(([key, label]) => ({
  key,
  label,
  complete: Boolean(String(props.order.archiveEvidence?.[key] || "").trim()),
})));
const archiveChecks = computed(() => [
  { label: "合同", complete: isInternalOrder.value || props.order.contract?.status === "signed", detail: isInternalOrder.value ? "内部订单" : (props.order.contract?.statusLabel || props.order.contract?.status || "未签订") },
  { label: "产品交付", complete: Number(props.order.completedProductCount || 0) >= Number(props.order.productCount || 0) && Number(props.order.productCount || 0) > 0, detail: `${props.order.completedProductCount || 0}/${props.order.productCount || 0} 项已签收` },
  { label: "发货批次", complete: shippingDataReady.value && orderShipments.value.length > 0 && orderShipments.value.every((shipment) => shipment.status === "closed"), detail: shippingLoading.value ? "正在读取" : shippingLoadError.value ? "读取失败" : `${shippingTotals.value.closedBatches}/${shippingTotals.value.batches} 批已关闭` },
  { label: "开票", complete: invoiceComplete.value, detail: canSeeFinancials.value ? (props.order.invoiceStatus || "未登记") : "无权查看" },
  { label: "收款", complete: paymentComplete.value, detail: canSeeFinancials.value ? (props.order.paymentStatus || "未登记") : "无权查看" },
  { label: "费用", complete: Boolean(props.order.expensesConfirmedAt), detail: props.order.expensesConfirmedAt ? `已于 ${formatDateTime(props.order.expensesConfirmedAt)} 确认` : "待确认" },
  { label: "合同内部资料", complete: contractArchiveDataComplete.value, detail: isInternalOrder.value ? "无需填写" : (contractArchiveDataComplete.value ? "已完整" : "待补齐") },
]);
const archiveReady = computed(() => archiveChecks.value.every((item) => item.complete) && archiveEvidenceChecks.value.every((item) => item.complete));

function normalizeFlowStepId(value) {
  const step = String(value || "").trim().toLowerCase();
  if (["preorder", "under_review", "reviewing"].includes(step)) return "contract";
  if (["shipped", "delivered", "outbound"].includes(step)) return "shipping";
  return step;
}

function selectFlowStep(stepId, { focus = false, scroll = true, notify = true } = {}) {
  const normalized = normalizeFlowStepId(stepId);
  if (!visibleOrderStepIds.has(normalized)) return;
  const changed = selectedFlowStepId.value !== normalized;
  selectedFlowStepId.value = normalized;
  error.value = "";
  if (notify && changed) emit("stage-change", normalized);
  if (["shipping", "archive"].includes(normalized)) loadOrderShipments();
  if (["invoice", "payment", "expense"].includes(normalized)) loadOrderLedger(normalized);
  nextTick(() => {
    if (scroll) detailScrollRef.value?.scrollTo({ top: 0, behavior: "auto" });
    if (focus) focusFlowStep(normalized);
  });
}

function closeBasicEdit() {
  editOpen.value = false;
  editBaseline.value = "";
  acceptError.value = "";
  recordError.value = "";
  expenseError.value = "";
  error.value = "";
}

function requestDiscard(action) {
  pendingDiscardAction.value = action;
  discardConfirmOpen.value = true;
}

function requestFlowStep(stepId, options = {}) {
  const normalized = normalizeFlowStepId(stepId);
  if (!visibleOrderStepIds.has(normalized) || props.busy) return;
  if (normalized === activeFlowStepId.value) {
    if (options.focus) focusFlowStep(normalized);
    return;
  }
  if (detailHasPendingChanges()) {
    requestDiscard({ type: "stage", stepId: normalized, options });
    return;
  }
  if (editOpen.value) closeBasicEdit();
  selectFlowStep(normalized, options);
}

function requestDetailClose() {
  if (props.busy) return;
  if (detailHasPendingChanges()) {
    requestDiscard({ type: "close" });
    return;
  }
  emit("close");
}

function requestCancelBasicEdit() {
  if (props.busy) return;
  if (editHasPendingChanges.value) {
    requestDiscard({ type: "cancel-basic" });
    return;
  }
  closeBasicEdit();
}

function requestContractFormToggle() {
  if (!contractEditorOpen.value) {
    contractEditorOpen.value = true;
    return;
  }
  if (contractHasPendingChanges()) {
    requestDiscard({ type: "contract-toggle" });
    return;
  }
  contractEditorOpen.value = false;
}

function continueEditing() {
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = null;
}

function confirmDiscardChanges() {
  const action = pendingDiscardAction.value;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = null;
  if (!action) return;
  if (editOpen.value) closeBasicEdit();
  if (action.type === "close") {
    emit("close");
    return;
  }
  if (action.type === "contract-toggle") {
    contractEditorOpen.value = false;
    return;
  }
  if (action.type === "stage") selectFlowStep(action.stepId, action.options || {});
}

function handleBeforeUnload(event) {
  if (shouldBypassPageUnload()) return;
  if (!detailHasPendingChanges()) return;
  event.preventDefault();
  event.returnValue = "";
}

watch(() => props.order.orderNo, () => {
  selectedFlowStepId.value = "";
  error.value = "";
  editOpen.value = false;
  acceptOpen.value = false;
  shipmentRows.value = [];
  shipmentsLoadedFor.value = "";
  shippingLoadError.value = "";
  contractPreviewOpen.value = false;
  contractEditorOpen.value = false;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = null;
  editBaseline.value = "";
  Object.assign(ledgerRows, { invoice: [], paymentTasks: [], receipts: [], expenses: [] });
  Object.assign(ledgerLoading, { invoice: false, payment: false, expense: false });
  Object.assign(ledgerLoadError, { invoice: "", payment: "", expense: "" });
  Object.assign(ledgerLoadedFor, { invoice: "", payment: "", expense: "" });
  selectedCrmCustomer.value = crmCustomerFromRecord(props.order);
  applyInitialIntent();
});

/**
 * Consume a list-row navigation intent after the detail payload is available.
 * Product transitions are still server-gated; the drawer only selects the
 * first product currently waiting at the requested node and opens the same
 * dialog used by the regular "办理节点" button.
 */
function applyInitialIntent() {
  const requestedTab = String(props.initialTab || "").trim();
  const requestedStep = String(props.initialStep || "").trim().toLowerCase();
  const legacyTabStep = {
    basic: "pending",
    products: normalizeFlowStepId(props.order.currentStep) || "purchase",
    contract: "contract",
    expenses: "expense",
    records: normalizeFlowStepId(props.order.currentStep) || "archive",
  }[requestedTab];
  selectFlowStep(requestedStep || legacyTabStep || normalizeFlowStepId(props.order.currentStep) || flowCurrentStep.value?.id || "pending", { scroll: false, notify: false });

  if (requestedStep === "contract" || requestedStep === "preorder") {
    return;
  }
  if (requestedStep === "pending") {
    nextTick(() => openAccept());
    return;
  }
  if (hiddenOrderStepIds.has(requestedStep)) {
    // Stale links may still carry an internal execution step. Keep the order
    // drawer open, but do not expose the temporarily hidden execution dialog.
    return;
  }
  if (requestedStep === "archive") {
    nextTick(() => openArchive());
  }
}

watch([() => props.initialTab, () => props.initialStep], () => {
  const requestedStep = normalizeFlowStepId(props.initialStep);
  // A user stage change is mirrored back through the URL prop. The panel is
  // already selected, so do not replay one-shot handoff actions such as opening
  // the acceptance or archive dialog.
  if (requestedStep && requestedStep === activeFlowStepId.value) return;
  applyInitialIntent();
});

async function run(action) {
  error.value = "";
  try { return await props.mutate(action); } catch (reason) { error.value = reason instanceof Error ? reason.message : "操作失败"; throw reason; }
}
async function loadAllPages(loader, params = {}) {
  const pageSize = 300;
  const first = await loader({ ...params, page: 1, pageSize });
  const rows = Array.isArray(first.items) ? [...first.items] : [];
  const totalPages = Math.max(1, Number(first.totalPages || Math.ceil(Number(first.total || rows.length) / pageSize) || 1));
  for (let page = 2; page <= totalPages; page += 1) {
    const response = await loader({ ...params, page, pageSize });
    if (Array.isArray(response.items)) rows.push(...response.items);
  }
  return rows;
}
async function loadOrderShipments({ force = false } = {}) {
  const orderNo = String(props.order.orderNo || "").trim();
  if (!orderNo || !canViewShipping.value || shippingLoading.value) return;
  if (!force && shipmentsLoadedFor.value === orderNo) return;
  if (!force && Array.isArray(props.order.shipments)) {
    shipmentRows.value = props.order.shipments;
    shipmentsLoadedFor.value = orderNo;
    shippingLoadError.value = "";
    return;
  }
  shippingLoading.value = true;
  shippingLoadError.value = "";
  try {
    const rows = await loadAllPages((params) => productionOrderApi.shipments(params), { orderNo });
    shipmentRows.value = rows.filter((shipment) => shipment.orderNo === orderNo);
    shipmentsLoadedFor.value = orderNo;
  } catch (reason) {
    shippingLoadError.value = reason instanceof Error ? reason.message : "发货批次读取失败";
  } finally {
    shippingLoading.value = false;
  }
}
async function loadOrderLedger(stepId, { force = false } = {}) {
  const stage = String(stepId || "");
  const orderNo = String(props.order.orderNo || "").trim();
  if (!orderNo || !canSeeFinancials.value || !["invoice", "payment", "expense"].includes(stage)) return;
  if (ledgerLoading[stage] || (!force && ledgerLoadedFor[stage] === orderNo)) return;
  ledgerLoading[stage] = true;
  ledgerLoadError[stage] = "";
  try {
    if (stage === "invoice") {
      const rows = await loadAllPages((params) => productionOrderApi.financeTasks("invoice", params), { orderNo });
      if (String(props.order.orderNo || "") !== orderNo) return;
      ledgerRows.invoice = rows;
    } else if (stage === "payment") {
      const [taskRows, receiptRows] = await Promise.all([
        loadAllPages((params) => productionOrderApi.financeTasks("payment", params), { orderNo }),
        loadAllPages((params) => productionOrderApi.receipts(params), { orderNo }),
      ]);
      if (String(props.order.orderNo || "") !== orderNo) return;
      ledgerRows.paymentTasks = taskRows;
      ledgerRows.receipts = receiptRows;
    } else {
      const rows = await loadAllPages((params) => productionOrderApi.expenses(params), { orderNo });
      if (String(props.order.orderNo || "") !== orderNo) return;
      ledgerRows.expenses = rows;
    }
    ledgerLoadedFor[stage] = orderNo;
  } catch (reason) {
    ledgerLoadError[stage] = reason instanceof Error ? reason.message : `${stage === "invoice" ? "开票" : stage === "payment" ? "收款" : "费用"}流水读取失败`;
  } finally {
    ledgerLoading[stage] = false;
  }
}
function stageDone(product, step) { return productSteps.findIndex((item) => item.id === step) < product.stepIndex; }
function currentStage(product) { const stepId = ["shipped", "delivered"].includes(product.currentStep) ? "shipping" : product.currentStep; return product.workflowStages?.find((item) => item.stepId === stepId) || null; }
function stageState(product, step) {
  if (stageDone(product, step.id)) return "done";
  const current = product.currentStep === "shipping" ? "shipped" : product.currentStep;
  return current === step.id ? "current" : "pending";
}
function stageStateLabel(product, step) {
  const state = stageState(product, step);
  if (state === "done") return "已完成";
  if (state === "current") return product.currentStepLabel || "办理中";
  return "待办理";
}
function productAtActiveStage(product) {
  return normalizeFlowStepId(product?.currentStep) === activeFlowStepId.value;
}
function formatDateTime(value) { return value ? String(value).replace("T", " ").slice(0, 16) : "未登记"; }
function formatMoney(value) {
  if (value === null || value === undefined || value === "") return "-";
  return `¥${Number(value || 0).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
function financeProductCompleted(product) {
  return activeFlowStepId.value === "invoice" ? product.invoiceCompletedAmount : product.paymentCompletedAmount;
}
function financeProductRemaining(product) {
  return activeFlowStepId.value === "invoice" ? product.invoiceRemainingAmount : product.paymentRemainingAmount;
}
function financeProductPercent(product) {
  const amount = Number(product.amount || 0);
  if (amount <= 0) return 0;
  return Math.max(0, Math.min(100, Math.round((Number(financeProductCompleted(product) || 0) / amount) * 100)));
}
function taskOrderItems(task) {
  const orderNo = String(props.order.orderNo || "");
  return (Array.isArray(task?.items) ? task.items : []).filter((item) => String(item.orderNo || "") === orderNo);
}
function taskOrderAmount(task, field = "amount") {
  const items = taskOrderItems(task);
  if (items.length) return items.reduce((sum, item) => sum + Number(item?.[field] || 0), 0);
  return field === "amount" ? Number(task?.amount || 0) : 0;
}
function receiptOrderAllocations(receipt) {
  const orderNo = String(props.order.orderNo || "");
  return (Array.isArray(receipt?.allocations) ? receipt.allocations : []).filter((item) => String(item.orderNo || "") === orderNo);
}
function receiptOrderAmount(receipt) {
  return receiptOrderAllocations(receipt).reduce((sum, item) => sum + Math.max(0, Number(item.amount || 0) - Number(item.refundedAmount || 0)), 0);
}
function expenseOrderAllocations(expense) {
  const orderNo = String(props.order.orderNo || "");
  return (Array.isArray(expense?.allocations) ? expense.allocations : []).filter((item) => String(item.orderNo || "") === orderNo);
}
function expenseOrderAmount(expense) {
  return expenseOrderAllocations(expense).reduce((sum, item) => sum + Number(item.amount || 0), 0);
}
function financeReference(task) {
  return task?.invoiceNo || task?.receiptNo || task?.detail?.invoiceNo || task?.detail?.receiptNo || "-";
}
function financeRecordDate(item) {
  return formatDateTime(item?.invoiceDate || item?.receivedAt || item?.executedAt || item?.requestedAt || item?.incurredAt || item?.createdAt);
}
function shipmentQuantity(shipment, field = "quantity") {
  return (shipment?.items || []).reduce((sum, item) => sum + Number(item?.[field] || 0), 0);
}
function recordAttachmentLabel(value) {
  if (value && typeof value === "object") return String(value.name || value.fileName || value.filename || value.title || value.url || "附件");
  return String(value || "附件");
}
function openRecordAttachments(record, initialFile = "") {
  const files = Array.isArray(record?.attachments) ? record.attachments.filter(Boolean) : [];
  if (!files.length) return;
  recordAttachmentTarget.value = {
    files,
    initialFile: recordAttachmentLabel(initialFile || files[0]),
    title: `${record.stepLabel || record.stepId || "过程记录"} · 附件预览`,
    order: { orderNo: props.order.orderNo, customer: props.order.customer, title: record.action || "过程记录" },
  };
}
function productBatches(product) { return (product.executionBatches || []).slice().sort((left, right) => String(right.createdAt || "").localeCompare(String(left.createdAt || ""))); }
function activeProductBatches(product) { return productBatches(product).filter((batch) => normalizeFlowStepId(batch.stepId) === activeFlowStepId.value); }
function activeWorkshopTasks(product) { return (product.workshopTasks || []).filter((task) => normalizeFlowStepId(task.stepId) === activeFlowStepId.value); }
function productProgress(product) { return product.quantity ? Math.round((Number(product.deliveredQuantity || 0) / Number(product.quantity)) * 100) : 0; }
function splitRecords(item) {
  const records = [
    ...(item.workflowRecords || []).map((record) => ({ ...record, kind: "record", time: record.createdAt })),
    ...(item.executionBatches || []).map((batch) => ({ ...batch, kind: "batch", time: batch.actualAt || batch.createdAt, actionLabel: executionActionLabel(batch.action) })),
  ];
  return records
    .filter((record) => normalizeFlowStepId(record.stepId) === activeFlowStepId.value)
    .sort((left, right) => String(right.time || "").localeCompare(String(left.time || "")))
    .slice(0, 4);
}
function drawingItems(product) {
  const custom = product.customRequirements && typeof product.customRequirements === "object" ? product.customRequirements : {};
  const productDrawings = [
    ...(Array.isArray(custom.drawings) ? custom.drawings : typeof custom.drawings === "string" ? [custom.drawings] : []),
    ...(Array.isArray(product.drawings) ? product.drawings : typeof product.drawings === "string" ? [product.drawings] : []),
    custom.drawingPdf,
    custom.sourceFile,
    custom.cadFile,
    custom.pdf,
  ];
  return [...new Set([
    ...productDrawings,
    ...(product.splitItems || []).flatMap((item) => [
      ...(Array.isArray(item.drawings) ? item.drawings : typeof item.drawings === "string" ? [item.drawings] : []),
      item.drawingPdf,
      item.sourceFile,
      item.cadFile,
      item.pdf,
    ]),
  ].map((value) => String(value || "").trim()).filter(Boolean))];
}
function isExternalFile(value) { return /^(https?:\/\/|\/|data:)/i.test(String(value || "")); }
function drawingKind(value) {
  const extension = String(value || "").split("?")[0].split("#")[0].split(".").pop()?.toLowerCase() || "";
  if (extension === "pdf") return "PDF";
  if (["dwg", "dxf", "step", "stp", "iges", "igs"].includes(extension)) return "CAD";
  if (["png", "jpg", "jpeg", "gif", "webp", "bmp"].includes(extension)) return "图片";
  return "附件";
}
function drawingOpenLabel(value) { return drawingKind(value) === "CAD" ? "打开 / 下载" : "打开文件"; }
function openDrawings(product) { drawingTarget.value = { product, items: drawingItems(product) }; }
function goModule(module, params = {}) {
  if (!module || typeof window === "undefined") return;
  const sourceUrl = new URL(window.location.href);
  const query = typeof params === "string" ? new URLSearchParams(params) : new URLSearchParams(params || {});
  const orderNo = String(query.get("orderNo") || props.order.orderNo || "").trim();
  const customerId = String(query.get("crmCustomerId") || crmCustomerId(props.order) || "").trim();

  // Make browser Back restore the source order drawer when the handoff starts
  // from the order workspace. The destination itself does not retain this key.
  if (sourceUrl.hash.replace(/^#\/?/, "") === "orders" && orderNo) {
    sourceUrl.searchParams.set("orders-open", orderNo);
    if (activeFlowStepId.value) sourceUrl.searchParams.set("orders-detail-stage", activeFlowStepId.value);
    window.history.replaceState(null, "", `${sourceUrl.pathname}${sourceUrl.search}${sourceUrl.hash}`);
  }

  const url = new URL(sourceUrl.href);
  url.searchParams.delete("orders-open");
  url.searchParams.delete("orders-detail-stage");
  const clear = (keys) => keys.forEach((key) => url.searchParams.delete(key));
  if (module === "shipping") {
    url.searchParams.set("shipping-view", "pending");
    url.searchParams.set("shipping-order", orderNo);
    url.searchParams.set("shipping-order-no", orderNo);
    if (customerId) url.searchParams.set("shipping-crm-customer", customerId);
    else url.searchParams.delete("shipping-crm-customer");
    clear(["invoice-q", "invoice-order-no", "invoice-handoff", "payment-q", "payment-order-no", "payment-handoff", "expense-order", "tasks-q", "tasks-step"]);
  } else if (module === "invoice" || module === "payment") {
    url.searchParams.set(`${module}-q`, orderNo);
    url.searchParams.set(`${module}-order-no`, orderNo);
    url.searchParams.set(`${module}-handoff`, "1");
    url.searchParams.delete(`${module}-phase`);
    if (customerId) url.searchParams.set(`${module}-crm-customer`, customerId);
    else url.searchParams.delete(`${module}-crm-customer`);
    clear(["shipping-view", "shipping-order", "shipping-order-no", "expense-order", "tasks-q", "tasks-step", ...(module === "invoice" ? ["payment-q", "payment-order-no", "payment-handoff"] : ["invoice-q", "invoice-order-no", "invoice-handoff"])]);
  } else if (module === "expense") {
    url.searchParams.set("expense-order", orderNo);
    url.searchParams.set("expense-order-no", orderNo);
    if (customerId) url.searchParams.set("expense-crm-customer", customerId);
    else url.searchParams.delete("expense-crm-customer");
    clear(["shipping-view", "shipping-order", "shipping-order-no", "invoice-q", "invoice-order-no", "invoice-handoff", "payment-q", "payment-order-no", "payment-handoff", "tasks-q", "tasks-step"]);
  } else {
    query.forEach((value, key) => {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    });
  }
  clear(["orderNo", "crmCustomerId", "customerId"]);
  url.hash = `/${module}`;
  // Keep the flow in the SPA and make the destination a real browser history entry.
  window.history.pushState(null, "", `${url.pathname}${url.search}${url.hash}`);
  window.dispatchEvent(new Event("popstate"));
  emit("close");
}

function openFlowStep(item) {
  requestFlowStep(item?.id);
}

function openStage(product) { if (canAdvanceProducts.value && product.currentStep !== "delivered") executionTarget.value = product; }
function openPlan(product) { if (canPlanStages.value && currentStage(product)) planTarget.value = product; }
function openSplit(product) { if (canAdvanceProducts.value && product.currentStep !== "delivered") splitTarget.value = product; }
function openProductEdit(product) { if (canEditOrder.value) productEditTarget.value = product; }
function openArchive() { if (canArchiveOrder.value && props.order.stage !== "done") archiveOpen.value = true; }
function openAccept() {
  if (!canAcceptOrder.value) return;
  Object.assign(acceptForm, {
    urgency: ["正常", "急", "紧急"].includes(props.order.acceptUrgency || props.order.urgency) ? (props.order.acceptUrgency || props.order.urgency) : "正常",
    note: "",
    attachmentsText: "",
  });
  error.value = "";
  acceptError.value = "";
  acceptOpen.value = true;
}
async function acceptOrder() {
  if (!canAcceptOrder.value) return;
  const attachments = acceptForm.attachmentsText.split("\n").map((item) => item.trim()).filter(Boolean);
  acceptError.value = "";
  try {
    await run(() => productionOrderApi.acceptOrder(props.order.orderNo, {
      urgency: acceptForm.urgency,
      note: acceptForm.note.trim(),
      attachments,
    }));
    acceptOpen.value = false;
  } catch (reason) {
    acceptError.value = reason instanceof Error ? reason.message : "接单失败";
  }
}
function splitModeLabel(product) { return product.splitMode === "split" ? `已拆单 ${product.splitItems.length} 项` : product.splitMode === "no_split" ? "不拆单" : "尚未决定"; }
function executionActionLabel(action) { return ({ inventory_call: "库存调用", finished_purchase: "成品采购（旧）", part_purchase: "零部件采购（旧）", purchase_order: "采购下单", purchase_arrival: "采购到货", workshop_production: "车间生产", assembly_delivery: "装配交付", inspection: "检验", warehouse_entry: "入库" })[action] || action; }
function productCrmSource(product) { return product.customRequirements?.crmSolutionProduct || product.customRequirements?.crmProjectProduct || null; }
function customRequirementRows(product) {
  const custom = product?.customRequirements && typeof product.customRequirements === "object" ? product.customRequirements : {};
  const rows = [
    ["尺寸", custom.size || custom.dimension],
    ["颜色", custom.color],
    ["功能", custom.function || custom.functional || custom.feature],
    ["包装", custom.packaging],
    ["Logo", custom.logo],
    ["其他", custom.other || custom.grade || custom.acceptance],
    ["备注", custom.notes || custom.customContent],
  ];
  return rows.filter(([, value]) => String(value || "").trim()).map(([label, value]) => ({ label, value }));
}
function productAttachmentItems(product, kind = "custom") {
  const custom = product?.customRequirements && typeof product.customRequirements === "object" ? product.customRequirements : {};
  const values = kind === "confirm"
    ? custom.confirmFiles
    : [...(Array.isArray(custom.files) ? custom.files : []), ...(Array.isArray(product?.attachments) ? product.attachments : [])];
  const rows = Array.isArray(values) ? values : typeof values === "string" ? [values] : [];
  const seen = new Set();
  return rows.filter((value) => {
    const key = typeof value === "object" ? String(value.id || value.fileId || value.name || value.fileName || value.url || "") : String(value || "");
    if (!key.trim() || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}
function productAttachmentLabel(value) {
  if (value && typeof value === "object") return String(value.name || value.fileName || value.filename || value.title || value.url || "附件");
  return String(value || "附件");
}
function openProductAttachment(product, kind, initialFile = "") {
  const files = productAttachmentItems(product, kind);
  if (!files.length) return;
  productAttachmentTarget.value = {
    product,
    files,
    initialFile: productAttachmentLabel(initialFile),
    title: kind === "confirm" ? "客户确认附件预览" : "定制内容附件预览",
  };
}
function chooseEmployee(field) {
  editForm[field] = employees.value.find((item) => item.id === editForm[`${field}Id`])?.name || "";
}
async function loadEmployeeDirectory() {
  if (employeeDirectoryLoading.value) return;
  employeeDirectoryLoading.value = true;
  employeeDirectoryError.value = "";
  try {
    const response = await productionOrderApi.approvalDirectory();
    employees.value = response.items || [];
  } catch (reason) {
    employees.value = [];
    employeeDirectoryError.value = reason instanceof Error ? reason.message : "人员目录读取失败";
  } finally {
    employeeDirectoryLoading.value = false;
  }
}
async function addRecord() {
  if (props.busy) return;
  recordError.value = "";
  try {
    await run(() => productionOrderApi.addOrderRecord(props.order.orderNo, { ...recordForm, attachments: recordForm.attachmentsText.split("\n").map((item) => item.trim()).filter(Boolean) }));
    recordOpen.value = false;
    recordForm.note = "";
    recordForm.attachmentsText = "";
  } catch (reason) {
    recordError.value = reason instanceof Error ? reason.message : "过程记录保存失败";
  }
}
function openRecordForActiveStage() {
  recordForm.productNo = "";
  recordForm.stepId = activeFlowStepId.value;
  recordForm.visibility = canViewInternalRecords.value ? "internal" : "customer";
  recordForm.note = "";
  recordForm.attachmentsText = "";
  recordError.value = "";
  recordOpen.value = true;
}
function openEdit() {
  selectedCrmCustomer.value = crmCustomerFromRecord(props.order);
  Object.assign(editForm, {
    title: props.order.title,
    customer: props.order.customer,
    sales: props.order.sales,
    salesId: props.order.salesId,
    owner: props.order.owner,
    ownerId: props.order.ownerId,
    urgency: props.order.urgency,
    paymentTerms: props.order.paymentTerms,
    shipDate: props.order.shipDate,
    note: props.order.note,
    shippingRequirements: {
      logisticsUnit: "物流发货", unload: "无需卸货", upstairs: "无需上楼", installation: "无需安装", feeOwner: "客户承担", feeAmount: 0,
      feeUnknown: false, unloadFeeAmount: 0, unloadFeeUnknown: false, upstairsFeeAmount: 0, upstairsFeeUnknown: false, installationFeeAmount: 0, installationFeeUnknown: false,
      ...(props.order.shippingRequirements || {}),
    },
  });
  editOpen.value = true;
  editBaseline.value = editFormSnapshot();
}
function handleCrmCustomerSelect(value) {
  const next = normalizeCrmCustomer(value);
  const currentId = crmCustomerId(props.order);
  if (next && currentId && crmCustomerId(next) !== currentId) {
    error.value = "订单已绑定 CRM 客户，客户主数据不能切换";
    selectedCrmCustomer.value = crmCustomerFromRecord(props.order);
    editForm.customer = selectedCrmCustomer.value?.name || props.order.customer || "";
    focusDetailError("[data-ai-field='crm-customer-search']");
    return;
  }
  selectedCrmCustomer.value = next;
  editForm.customer = next?.name || "";
}
async function saveOrderInfo() {
  if (!props.order.acceptedAt && !String(editForm.title || "").trim()) {
    error.value = "请输入项目名称";
    focusDetailError("[data-ai-field='order-detail-project-name']");
    return;
  }
  const crmCustomerSnapshot = buildCrmCustomerSnapshot(selectedCrmCustomer.value || crmCustomerFromRecord(props.order));
  const crmId = crmCustomerId(crmCustomerSnapshot);
  if (!isInternalOrder.value && !crmId) {
    error.value = "订单必须绑定CRM客户";
    focusDetailError("[data-ai-field='crm-customer-search']");
    return;
  }
  const currentId = crmCustomerId(props.order);
  if (currentId && crmId && currentId !== crmId) {
    error.value = "订单已绑定CRM客户，客户主数据不能切换";
    focusDetailError("[data-ai-field='crm-customer-search']");
    return;
  }
  try {
    await run(() => productionOrderApi.updateOrder(props.order.orderNo, {
      ...editForm,
      ...(crmId ? { crmCustomerId: crmId, crmCustomerSnapshot } : {}),
      version: props.order.version,
      changeNote: "更新订单基础资料和发货要求",
    }));
    closeBasicEdit();
  } catch {
    // The main drawer alert already renders the normalized mutation error.
    focusDetailError();
  }
}
async function registerExpense() {
  if (props.busy) return;
  expenseError.value = "";
  try {
    await run(() => productionOrderApi.registerOrderExpense(props.order.orderNo, {
      ...expenseForm,
      attachments: expenseForm.attachmentsText.split("\n").map((item) => item.trim()).filter(Boolean),
    }));
    expenseOpen.value = false;
    Object.assign(expenseForm, { productNo: "", amount: 0, note: "", attachmentsText: "" });
    await loadOrderLedger("expense", { force: true });
  } catch (reason) {
    expenseError.value = reason instanceof Error ? reason.message : "费用保存失败";
  }
}
function shippingSummary() {
  const value = props.order.shippingRequirements || {};
  return `${value.logisticsUnit || "未指定物流"}；${value.unload || "卸货未登记"}；${value.upstairs || "上楼未登记"}；${value.installation || "安装未登记"}；${value.feeOwner || "运费承担未登记"}${value.feeUnknown ? "（金额暂不确定）" : `（¥${Number(value.feeAmount || 0).toLocaleString()}）`}`;
}
onMounted(async () => {
  // The order-number watcher does not run for the initial render. Apply a
  // handoff intent once the drawer has mounted so modal refs and tab buttons
  // are available for the nextTick callbacks above.
  applyInitialIntent();
  window.addEventListener("beforeunload", handleBeforeUnload);
  await Promise.allSettled([loadBusinessSettings(), loadEmployeeDirectory()]);
});

onBeforeUnmount(() => {
  window.removeEventListener("beforeunload", handleBeforeUnload);
  flowStepRefs.clear();
});
</script>

<template>
  <Teleport to="body">
    <div ref="detailDialogRef" class="order-detail-layer" tabindex="-1" role="dialog" aria-modal="true" :aria-labelledby="detailDialogTitleId" @keydown="handleDetailDialogKeydown">
      <button class="create-order-drawer-backdrop" type="button" tabindex="-1" aria-label="关闭订单详情" :disabled="busy" v-backdrop-dismiss="requestDetailClose" />
      <aside class="order-detail-drawer create-order-drawer" @click.stop>
        <header class="create-order-drawer-header">
          <div class="create-order-drawer-heading">
            <span class="create-order-drawer-icon"><ClipboardList /></span>
            <div class="min-w-0">
              <div class="create-order-drawer-kicker">生产订单</div>
              <h2 :id="detailDialogTitleId" class="truncate">{{ order.projectName || order.title || "订单详情" }}</h2>
              <p><button class="detail-order-scan-link" type="button" title="查看合同扫描件" @click.stop="emit('open-contract-scan', order)">{{ order.orderNo }}</button> · {{ order.stageLabel || "生产订单" }}<span v-if="order.urgency && order.urgency !== '正常'"> · {{ order.urgency }}</span></p>
              <p class="create-order-drawer-customer" :title="`${order.customerName || order.customer || '内部需求'}${crmCustomerId(order) ? ` · CRM ${crmCustomerId(order)}` : ''}`">
                客户：{{ order.customerName || order.customer || "内部需求" }}<span v-if="crmCustomerId(order)"> · CRM {{ crmCustomerId(order) }}</span>
              </p>
            </div>
          </div>
          <div class="detail-header-actions">
            <StatusBadge :status="isDeleted ? 'void' : order.stage" :label="isDeleted ? '回收站' : order.stageLabel" />
            <button class="icon-button" type="button" title="关闭详情" aria-label="关闭订单详情" data-dialog-initial :disabled="busy" @click="requestDetailClose"><X /></button>
          </div>
        </header>
        <section class="detail-progress" aria-label="订单总进度">
          <span>交付进度</span><div class="progress-track" role="progressbar" aria-label="订单产品交付进度" :aria-valuenow="deliveryProgress" aria-valuemin="0" aria-valuemax="100"><i :style="{ width: `${deliveryProgress}%` }" /></div><b>{{ deliveryProgress }}%</b>
          <small>{{ order.completedProductCount || 0 }}/{{ order.productCount || 0 }} 项已签收 · {{ displayedCurrentStepLabel }}</small>
        </section>
        <section class="order-flow-progress" aria-label="订单业务进度">
          <div class="order-flow-progress-head"><div><strong>订单业务进度</strong><span>当前节点：{{ displayedCurrentStepLabel }}</span></div><b>{{ overallFlowProgress }}%</b></div>
          <div class="order-flow-progress-track" role="tablist" aria-label="订单阶段">
            <button v-for="item in visibleFlowProgress" :key="item.id" :ref="(element) => setFlowStepRef(item.id, element)" :id="`order-flow-step-${item.id}`" type="button" class="order-flow-progress-step" :class="[item.state, { 'is-selected': activeFlowStepId === item.id }]" role="tab" :aria-label="item.label" :aria-describedby="`order-flow-step-status-${item.id}`" :aria-selected="activeFlowStepId === item.id" aria-controls="order-detail-content" :tabindex="activeFlowStepId === item.id ? 0 : -1" :data-ai-stage="item.id" @click="openFlowStep(item)" @keydown="handleFlowStepKeydown($event, item)"><span class="order-flow-progress-dot"><CheckCircle2 v-if="item.state === 'done'" /><i v-else>{{ item.percent }}%</i></span><strong>{{ item.label }}</strong><small :id="`order-flow-step-status-${item.id}`">{{ item.percent >= 100 ? '已完成' : item.percent > 0 ? `${item.percent}% 进行中` : '待办理' }}</small></button>
          </div>
        </section>
        <div id="order-detail-content" ref="detailScrollRef" class="detail-scroll create-order-drawer-body detail-order-body" role="tabpanel" :aria-labelledby="`order-flow-step-${activeFlowStepId}`" :data-ai-active-stage="activeFlowStepId" tabindex="0">
          <p v-if="error" ref="detailErrorRef" class="inline-alert is-error" role="alert" tabindex="-1">{{ error }}</p>
          <div v-if="refreshError" class="inline-alert is-error" role="alert" data-ai-status="orders.detail.refresh-error">
            <span>数据刷新失败：{{ refreshError }}</span>
            <button class="text-button" type="button" :disabled="busy" @click="emit('retry-refresh')">{{ busy ? '正在读取' : '重新读取订单详情' }}</button>
          </div>

          <section v-if="activeDetailPanel === 'acceptance'" class="detail-basic-content" data-ai-stage-panel="pending">
            <section class="detail-basic-section">
              <div class="section-title-row"><div><h3>基础信息</h3><p>订单主数据、CRM 客户来源和执行责任人。</p></div><button v-if="canEditOrder && !editOpen" class="secondary-button" type="button" @click="openEdit"><Pencil /> 编辑资料</button></div>
              <div v-if="editOpen" class="form-grid columns-3 order-meta-grid detail-edit-grid">
                <div v-if="employeeDirectoryError" class="inline-alert is-error span-3" role="alert"><span>{{ employeeDirectoryError }}</span><button class="text-button" type="button" :disabled="employeeDirectoryLoading" @click="loadEmployeeDirectory">重新读取人员目录</button></div>
                <label><span>项目名称</span><input v-model.trim="editForm.title" :disabled="!!order.acceptedAt" data-ai-field="order-detail-project-name" /></label>
                <CrmCustomerPicker v-if="!isInternalOrder" v-model="selectedCrmCustomer" label="客户名称" :required="canEditOrder" :disabled="!!order.acceptedAt || Boolean(order.crmCustomerId)" @select="handleCrmCustomerSelect" />
                <div v-else class="detail-edit-read-field"><span>客户名称</span><strong>{{ order.customer || "内部需求" }}</strong></div>
                <label><span>业务员</span><select v-model="editForm.salesId" :disabled="!!order.acceptedAt || employeeDirectoryLoading" @change="chooseEmployee('sales')"><option value="">{{ employeeDirectoryLoading ? '读取中…' : '未分配' }}</option><option v-for="employee in employees" :key="employee.id" :value="employee.id">{{ employee.name }}{{ employee.departments?.length ? ` · ${employee.departments.join(' / ')}` : '' }}</option></select></label>
                <label><span>经办人员</span><select v-model="editForm.ownerId" :disabled="employeeDirectoryLoading" @change="chooseEmployee('owner')"><option value="">{{ employeeDirectoryLoading ? '读取中…' : '未分配' }}</option><option v-for="employee in employees" :key="employee.id" :value="employee.id">{{ employee.name }}{{ employee.departments?.length ? ` · ${employee.departments.join(' / ')}` : '' }}</option></select></label>
                <label><span>紧急程度</span><select v-model="editForm.urgency"><option>正常</option><option>急</option><option>紧急</option></select></label>
                <label><span>计划交付日</span><input v-model="editForm.shipDate" type="date" /></label>
                <label class="span-2"><span>付款方式</span><select v-model="editForm.paymentTerms" :disabled="!!order.acceptedAt"><option v-for="value in values.payment_terms || []" :key="value">{{ value }}</option></select></label>
                <div class="detail-edit-read-field"><span>合同</span><strong>{{ order.contractReference || order.orderMeta?.contract || "未绑定合同" }}</strong></div>
                <div class="detail-edit-read-field"><span>日期</span><strong>{{ order.orderDate || "未设置" }}</strong></div>
                <label class="span-3"><span>订单备注</span><textarea v-model.trim="editForm.note" rows="3" /></label>
              </div>
              <div v-else class="form-grid columns-3 order-meta-grid detail-read-grid">
                <div class="detail-read-field"><span>客户名称</span><strong>{{ order.customerName || order.customer || "未设置" }}</strong><small v-if="order.crmCustomerId" class="crm-source-line">CRM 客户 {{ order.crmCustomerId }}</small></div>
                <div class="detail-read-field"><span>合同</span><strong>{{ order.contractReference || order.orderMeta?.contract || "未绑定合同" }}</strong></div>
                <div class="detail-read-field"><span>订单日期</span><strong>{{ order.orderDate || formatDateTime(order.createdAt) }}</strong></div>
                <div class="detail-read-field"><span>项目名称</span><strong>{{ order.projectName || order.title || "未设置" }}</strong></div>
                <div class="detail-read-field"><span>业务员</span><strong>{{ order.orderMeta?.sales || order.sales || "未设置" }}</strong></div>
                <div class="detail-read-field"><span>经办人员</span><strong>{{ order.owner || "未分配" }}</strong></div>
                <div class="detail-read-field"><span>订单类型</span><strong>{{ order.orderTypeLabel || order.orderType || "未设置" }}</strong></div>
                <div class="detail-read-field"><span>质保期</span><strong>{{ order.warrantyPeriod || order.orderMeta?.warrantyPeriod || "未设置" }}</strong></div>
                <div class="detail-read-field"><span>包装方式</span><strong>{{ order.packagingMethod || order.orderMeta?.packagingMethod || "未设置" }}</strong></div>
              </div>
            </section>
            <section v-if="order.acceptedAt" class="detail-basic-section acceptance-summary-section">
              <div class="section-title-row"><div><h3>接单确认</h3><p>接单时的依据、紧急程度和确认资料会作为不可变过程记录保留。</p></div><StatusBadge :status="order.acceptanceBasis === 'preorder' ? 'pending' : 'completed'" :label="acceptanceBasisLabel" /></div>
              <dl class="detail-read-grid form-grid columns-3"><div><span>接单人</span><strong>{{ order.acceptedBy || '未记录' }}</strong></div><div><span>接单紧急程度</span><strong>{{ order.acceptUrgency || order.urgency || '正常' }}</strong></div><div><span>接单时间</span><strong>{{ formatDateTime(order.acceptedAt) }}</strong></div><div class="span-3"><span>确认文字</span><strong>{{ order.acceptanceNote || '未填写' }}</strong></div></dl>
              <div v-if="order.acceptanceAttachments?.length" class="file-list"><span class="file-list-label">接单附件</span><span v-for="file in order.acceptanceAttachments" :key="file">{{ file }}</span></div>
            </section>
            <section class="detail-basic-section">
              <div class="section-title-row"><div><h3>金额与交付</h3><p>金额字段遵循当前角色的数据权限。</p></div><StatusBadge :status="order.bonusSettled ? 'completed' : 'pending'" :label="order.bonusSettled ? '提成已结算' : '提成未结算'" /></div>
              <dl class="detail-read-grid form-grid columns-3"><div><span>销售金额</span><strong>{{ totalAmountLabel }}</strong></div><div><span>成本金额</span><strong>{{ totalCostLabel }}</strong></div><div><span>计划交付日</span><strong>{{ order.shipDate || '未设置' }}</strong></div><div><span>物流状态</span><strong>{{ order.logisticsStatus || '未登记' }}</strong></div><div><span>开票状态</span><strong>{{ order.invoiceStatus || '未登记' }}</strong></div><div><span>收款状态</span><strong>{{ order.paymentStatus || '未登记' }}</strong></div></dl>
            </section>
            <section class="detail-basic-section">
              <div class="section-title-row"><div><h3>发货与安装要求</h3><p>{{ shippingSummary() }}</p></div></div>
              <div v-if="!editOpen" class="detail-read-copy">{{ order.note || "暂无订单备注。" }}</div>
              <div v-if="editOpen" class="form-grid columns-3">
                <label><span>物流方式</span><select v-model="editForm.shippingRequirements.logisticsUnit"><option v-for="value in values.logistics_modes || []" :key="value">{{ value }}</option></select></label>
                <label><span>卸货要求</span><select v-model="editForm.shippingRequirements.unload"><option v-for="value in values.unload_requirements || []" :key="value">{{ value }}</option></select></label>
                <label><span>卸货费用</span><input v-model.number="editForm.shippingRequirements.unloadFeeAmount" type="number" min="0" step="0.01" :disabled="editForm.shippingRequirements.unloadFeeUnknown || editForm.shippingRequirements.unload === '无需卸货'" /></label>
                <label><span>上楼要求</span><select v-model="editForm.shippingRequirements.upstairs"><option v-for="value in values.upstairs_requirements || []" :key="value">{{ value }}</option></select></label>
                <label><span>上楼费用</span><input v-model.number="editForm.shippingRequirements.upstairsFeeAmount" type="number" min="0" step="0.01" :disabled="editForm.shippingRequirements.upstairsFeeUnknown || editForm.shippingRequirements.upstairs === '无需上楼'" /></label>
                <label><span>安装要求</span><select v-model="editForm.shippingRequirements.installation"><option v-for="value in values.installation_requirements || []" :key="value">{{ value }}</option></select></label>
                <label><span>运费承担</span><select v-model="editForm.shippingRequirements.feeOwner"><option v-for="value in values.shipping_fee_owners || []" :key="value">{{ value }}</option></select></label>
                <label><span>预估运费</span><input v-model.number="editForm.shippingRequirements.feeAmount" type="number" min="0" step="0.01" :disabled="editForm.shippingRequirements.feeUnknown" /></label>
                <label class="toggle-line"><input v-model="editForm.shippingRequirements.feeUnknown" type="checkbox" />运费金额暂不确定</label>
              </div>
            </section>
            <section v-if="crmProject" class="detail-basic-section"><div class="section-title-row"><div><h3>CRM 项目</h3><p>订单客户与项目均来自 CRM，上游信息只读保存快照。</p></div><StatusBadge :status="order.crmOpportunityControl?.locked ? 'completed' : 'pending'" :label="order.crmOpportunityControl?.locked ? '项目已锁定' : '项目未锁定'" /></div><div class="form-grid columns-3 detail-read-grid"><div><span>项目编号</span><strong>{{ crmProject.opportunityId || crmProject.id || '未设置' }}</strong></div><div><span>项目名称</span><strong>{{ crmProject.name || crmProject.opportunityName || order.projectName }}</strong></div><div><span>客户来源</span><strong>CRM 项目</strong></div></div></section>
            <section v-if="order.currentStep === 'pending' && canAcceptOrder" class="detail-basic-section acceptance-action-section"><div class="section-title-row"><div><h3>接单办理</h3></div><button class="primary-button" type="button" :disabled="busy" @click="openAccept"><CheckCircle2 /> {{ busy ? '接单中' : acceptButtonLabel }}</button></div></section>
            <section v-if="order.attachments?.length" class="detail-basic-section"><div class="section-title-row"><h3>订单附件</h3><button class="text-button" type="button" title="查看合同扫描件" @click="emit('open-contract-scan', order)"><FileText />查看附件</button></div><div class="file-list"><span v-for="file in order.attachments" :key="file">{{ typeof file === 'object' ? (file.name || file.fileName || file.filename || file.url || '附件') : file }}</span></div></section>
          </section>

          <section v-else-if="activeDetailPanel === 'products'" class="product-list" :data-ai-stage-panel="activeFlowStepId">
            <div class="section-title-row"><div><h3>{{ activeFlowStep?.label }}节点</h3><p>按当前选择阶段查看每个产品的办理状态、执行批次和车间任务。</p></div><span class="detail-product-count">{{ order.products?.length || 0 }} 项产品</span></div>
            <article v-for="product in order.products || []" :key="product.productNo" class="product-panel">
              <header class="product-heading"><div><strong>{{ product.name || '未命名产品' }}</strong><span>{{ product.productNo }} · {{ product.productTypeLabel || product.productType || '产品' }} · {{ productProgress(product) }}% 已签收</span><small v-if="productCrmSource(product)" class="crm-source-line product-source">CRM 方案产品：{{ productCrmSource(product).name || productCrmSource(product).label || productCrmSource(product).itemId || '已关联' }}</small></div><div class="row-actions"><button v-if="canEditOrder" class="icon-button" type="button" :title="order.acceptedAt ? '订单已接单，查看锁定资料' : '编辑产品资料'" :aria-label="order.acceptedAt ? '查看锁定的产品资料' : `编辑 ${product.name || '产品'} 资料`" @click="openProductEdit(product)"><Pencil /></button><button v-if="canAdvanceProducts && activeFlowStepId === 'purchase' && productAtActiveStage(product)" class="icon-button" type="button" title="拆单" @click="openSplit(product)"><Split /></button><button v-if="canPlanStages && currentStage(product) && productAtActiveStage(product)" class="icon-button" type="button" title="设置节点计划" @click="openPlan(product)"><CalendarClock /> </button><button v-if="canAdvanceProducts && productAtActiveStage(product)" class="primary-button compact-button" type="button" @click="openStage(product)"><ClipboardCheck /> 办理{{ activeFlowStep?.label }}</button></div></header>
              <div class="product-stepper" role="list" :aria-label="`${product.name}节点进度`"><div v-for="(step, index) in productSteps" :key="step.id" :class="[stageState(product, step), { 'is-selected': step.id === activeFlowStepId }]" role="listitem" :aria-label="`${step.label}：${stageStateLabel(product, step)}`"><span>{{ stageState(product, step) === 'done' ? '✓' : index + 1 }}</span><small>{{ step.label }}</small><em>{{ stageStateLabel(product, step) }}</em><ChevronRight v-if="index < productSteps.length - 1" /></div></div>
              <dl class="product-facts"><div><dt>数量</dt><dd>{{ product.quantity }} {{ product.unit }}</dd></div><div><dt>已入库</dt><dd>{{ product.completedQuantity || 0 }} {{ product.unit }}</dd></div><div><dt>已发货 / 已签收</dt><dd>{{ product.shippedQuantity || 0 }} / {{ product.deliveredQuantity || 0 }}</dd></div><div><dt>纳期</dt><dd>{{ product.dueDate || '未设置' }}</dd></div></dl>
              <p v-if="product.requirement || product.remark" class="requirement-text">{{ product.requirement || product.remark }}</p>
              <div v-if="customRequirementRows(product).length" class="product-custom-summary"><span class="product-custom-summary-title">定制要求</span><dl><div v-for="row in customRequirementRows(product)" :key="row.label"><dt>{{ row.label }}</dt><dd>{{ row.value }}</dd></div></dl></div>
              <div v-if="productAttachmentItems(product, 'custom').length" class="file-list product-attachment-files"><span class="file-list-label">定制内容附件</span><button v-for="file in productAttachmentItems(product, 'custom')" :key="productAttachmentLabel(file)" type="button" class="attachment-file-button" :title="`预览${productAttachmentLabel(file)}`" @click.stop="openProductAttachment(product, 'custom', file)"><FileText />{{ productAttachmentLabel(file) }}</button></div>
              <div v-if="productAttachmentItems(product, 'confirm').length" class="file-list product-confirm-files"><span class="file-list-label">客户确认附件</span><button v-for="file in productAttachmentItems(product, 'confirm')" :key="productAttachmentLabel(file)" type="button" class="attachment-file-button" :title="`预览${productAttachmentLabel(file)}`" @click.stop="openProductAttachment(product, 'confirm', file)"><FileText />{{ productAttachmentLabel(file) }}</button></div>
              <div v-if="product.splitItems?.length" class="split-table"><div v-for="item in product.splitItems" :key="item.id"><span>{{ item.categoryLabel || item.category }} · 来源：{{ item.source || '未设置' }}</span><strong>{{ item.name || item.code }}</strong><small>{{ item.quantity }} {{ item.unit }} · 负责人：{{ item.owner || '未分配' }} · {{ item.currentStepLabel || item.currentStep }}</small><div class="row-actions split-item-actions"><button v-if="item.drawings?.length" class="text-button" type="button" @click.stop="drawingTarget = { product, item, items: item.drawings }"><FileImage />图纸/CAD（{{ item.drawings.length }}）</button><span v-if="splitRecords(item).length" class="split-record-count">{{ splitRecords(item).length }} 条执行记录</span></div><div v-if="splitRecords(item).length" class="split-item-records"><span v-for="record in splitRecords(item)" :key="`${record.kind}-${record.id}`">{{ record.kind === 'batch' ? record.actionLabel : (record.action || '记录') }} · {{ record.note || record.conclusion || record.statusLabel || '已登记' }} · {{ formatDateTime(record.time) }}</span></div></div></div>
              <div v-if="drawingItems(product).length" class="product-drawing-summary"><button class="text-button" type="button" @click.stop="openDrawings(product)"><FileImage />查看图纸 / CAD（{{ drawingItems(product).length }}）</button></div>
              <div v-if="activeProductBatches(product).length" class="data-subsection product-history"><h4>{{ activeFlowStep?.label }}执行批次</h4><div class="table-scroll"><table class="data-table compact"><thead><tr><th>节点 / 动作</th><th>本批 / 累计</th><th>责任人</th><th>结论</th><th>时间</th></tr></thead><tbody><tr v-for="batch in activeProductBatches(product)" :key="batch.id"><td>{{ batch.stepLabel }} · {{ executionActionLabel(batch.action) }}</td><td>{{ batch.quantity }} / {{ batch.cumulativeQuantity }} {{ batch.unit }}</td><td>{{ batch.owner || batch.createdBy || '系统' }}</td><td>{{ batch.conclusion || batch.note || '-' }}</td><td>{{ formatDateTime(batch.actualAt || batch.createdAt) }}</td></tr></tbody></table></div></div>
              <div v-if="activeWorkshopTasks(product).length" class="data-subsection"><h4>{{ activeFlowStep?.label }}车间任务</h4><div class="split-table"><div v-for="task in activeWorkshopTasks(product)" :key="task.taskNo"><span>{{ task.workshopLabel || task.workshop }}</span><strong>{{ task.processName || task.taskNo }}</strong><small>{{ task.completedQuantity || 0 }} / {{ task.quantity }} {{ task.unit }} · {{ task.statusLabel }}<template v-if="task.handoffAt"> · 交接 {{ formatDateTime(task.handoffAt) }}</template><template v-if="task.handoffBy"> · {{ task.handoffBy }}</template></small><div class="row-actions split-item-actions"><button v-if="canViewWorkshop" class="text-button" type="button" @click.stop="goModule('workshop', { workshop: task.workshop, 'workshop-order': order.orderNo, 'workshop-product': product.productNo, 'workshop-task': task.taskNo })"><ExternalLink /> 打开车间任务</button><span v-if="task.workflowRecords?.length" class="split-record-count">{{ task.workflowRecords.length }} 条历史</span></div><div v-if="task.workflowRecords?.length" class="split-item-records"><span v-for="record in task.workflowRecords.slice(0, 4)" :key="record.id">{{ executionActionLabel(record.action.replace(/^workshop_/, '')) }} · {{ record.note || '已登记' }} · {{ formatDateTime(record.createdAt) }}</span></div></div></div></div>
            </article>
            <p v-if="!order.products?.length" class="empty-copy">暂无产品明细</p>
          </section>

          <section v-else-if="activeDetailPanel === 'contract'" class="detail-basic-content" data-ai-stage-panel="contract">
            <section class="detail-basic-section contract-preview-summary" data-ai-component="contract-preview-summary">
              <div class="section-title-row">
                <div><h3>合同预览</h3><p>{{ hasContractData ? `${contractSummary.no || '未编号'} · ${contractSummary.status}` : '当前订单暂无合同资料' }}</p></div>
                <div class="row-actions">
                  <button v-if="hasContractData" class="secondary-button" type="button" data-ai-action="contract.preview" @click="contractPreviewOpen = true"><Eye />预览合同</button>
                  <button v-if="canEditOrder && hasContractData" class="secondary-button" type="button" data-ai-action="contract.form.toggle" @click="requestContractFormToggle"><Pencil />{{ contractEditorOpen ? '收起合同表单' : '查看合同表单' }}</button>
                </div>
              </div>
              <template v-if="hasContractData">
                <dl class="contract-summary-grid">
                  <div><dt>合同状态</dt><dd><StatusBadge :status="contractSource?.status || 'pending'" :label="contractSummary.status" /></dd></div>
                  <div><dt>合同编号</dt><dd>{{ contractSummary.no || '未编号' }}</dd></div>
                  <div><dt>合同类型</dt><dd>{{ contractSummary.type || '未登记' }}</dd></div>
                  <div><dt>签约主体</dt><dd>{{ contractSummary.signingUnit || '未登记' }}</dd></div>
                  <div><dt>客户名称</dt><dd>{{ contractSummary.customer || '未登记' }}</dd></div>
                  <div><dt>项目名称</dt><dd>{{ contractSummary.project || '未登记' }}</dd></div>
                  <div><dt>签订日期</dt><dd>{{ contractSummary.signDate || '未登记' }}</dd></div>
                  <div><dt>交货日期</dt><dd>{{ contractSummary.deliveryDate || '未登记' }}</dd></div>
                  <div><dt>合同金额</dt><dd class="contract-summary-money">{{ formatMoney(contractSummary.amount) }}</dd></div>
                </dl>
                <div class="table-scroll stage-table-scroll">
                  <table class="data-table stage-detail-table contract-line-preview" aria-label="合同产品明细">
                    <thead><tr><th>产品名称</th><th>产品编码</th><th>规格型号</th><th>数量</th><th>单价</th><th>金额</th></tr></thead>
                    <tbody><tr v-for="(line, index) in contractLines" :key="line.id || line.productNo || index"><td><strong>{{ line.productName || line.name || '未命名产品' }}</strong></td><td>{{ line.productCode || line.kingdeeCode || line.productNo || '-' }}</td><td>{{ line.specification || line.specModel || line.model || '-' }}</td><td>{{ line.quantity || 0 }} {{ line.unit || '件' }}</td><td>{{ formatMoney(line.unitPrice ?? line.salePrice) }}</td><td>{{ formatMoney(line.amount ?? Number(line.quantity || 0) * Number(line.unitPrice || line.salePrice || 0)) }}</td></tr><tr v-if="!contractLines.length"><td colspan="6" class="empty-table-cell">暂无产品明细</td></tr></tbody>
                  </table>
                </div>
              </template>
              <div v-else class="stage-empty-state"><FileText /><strong>暂无合同资料</strong><span>请在下方合同表单中补充合同信息。</span></div>
            </section>
            <ContractPanel v-if="contractEditorOpen || !hasContractData" ref="contractPanelComponentRef" :order="order" :role="role" :roles="roles" :busy="busy" :mutate="mutate" />
          </section>

          <section v-else-if="activeDetailPanel === 'expense'" class="detail-basic-content" data-ai-stage-panel="expense">
            <section class="detail-basic-section">
              <div class="section-title-row"><div><h3>费用流水</h3><p>{{ ledgerLoading.expense ? '正在读取订单关联费用…' : `${ledgerRows.expenses.length} 条订单关联费用` }}</p></div><button v-if="canSeeFinancials" class="secondary-button" type="button" data-ai-action="expense.workspace.open" @click="goModule('expense', { orderNo: order.orderNo, crmCustomerId: crmCustomerId(order) })"><ExternalLink />进入费用工作台</button></div>
              <template v-if="canSeeFinancials">
                <p v-if="ledgerLoading.expense" class="form-hint" role="status">正在读取费用流水…</p>
                <div v-else-if="ledgerLoadError.expense" class="inline-alert is-error" role="alert"><span>{{ ledgerLoadError.expense }}</span><button class="text-button" type="button" @click="loadOrderLedger('expense', { force: true })">重新读取</button></div>
                <div v-else class="table-scroll stage-table-scroll">
                  <table class="data-table stage-detail-table ledger-table" aria-label="费用流水列表">
                    <thead><tr><th>费用编号 / 名称</th><th>类别</th><th>我司主体</th><th>本订单分摊</th><th>发生日期</th><th>状态</th><th>登记人</th></tr></thead>
                    <tbody><tr v-for="item in ledgerRows.expenses" :key="item.expenseNo"><td><strong>{{ item.name || item.subject || '未命名费用' }}</strong><small>{{ item.expenseNo }}</small></td><td>{{ item.category || '-' }}</td><td>{{ item.companyName || '-' }}</td><td class="money-cell">{{ expenseOrderAllocations(item).length ? formatMoney(expenseOrderAmount(item)) : '未读取到分摊' }}</td><td>{{ financeRecordDate(item) }}</td><td><StatusBadge :status="item.status" :label="item.statusLabel || item.status || '未登记'" /></td><td>{{ item.createdByName || item.createdBy || '-' }}</td></tr><tr v-if="!ledgerRows.expenses.length"><td colspan="7" class="empty-table-cell">暂无费用流水</td></tr></tbody>
                  </table>
                </div>
                <div v-if="order.expensesConfirmedAt" class="signed-notice"><CheckCircle2 />费用已于 {{ formatDateTime(order.expensesConfirmedAt) }} 确认</div>
              </template>
              <p v-else class="inline-alert">当前身份无权查看订单费用。</p>
            </section>
          </section>

          <section v-else-if="activeDetailPanel === 'shipping'" class="detail-basic-content" data-ai-stage-panel="shipping">
            <template v-if="canViewShipping">
            <section class="detail-basic-section">
              <div class="section-title-row">
                <div><h3>出库与签收</h3><p>{{ shippingSummary() }}</p></div>
                <button v-if="canViewShipping" class="secondary-button" type="button" data-ai-action="shipping.workspace.open" @click="goModule('shipping', { orderNo: order.orderNo, crmCustomerId: crmCustomerId(order) })"><Truck />进入发货工作台</button>
              </div>
              <p v-if="shippingLoading" class="form-hint" role="status">正在读取本订单发货批次…</p>
              <div v-else-if="shippingLoadError" class="inline-alert is-error" role="alert"><span>{{ shippingLoadError }}</span><button class="text-button" type="button" @click="loadOrderShipments({ force: true })">重新读取</button></div>
              <dl class="stage-metric-grid" aria-label="订单出库汇总">
                <div><dt>订单数量</dt><dd>{{ shippingTotals.ordered }}</dd></div>
                <div><dt>已出库</dt><dd>{{ shippingTotals.shipped }}</dd></div>
                <div><dt>已签收</dt><dd>{{ shippingTotals.delivered }}</dd></div>
                <div><dt>发货批次</dt><dd>{{ shippingLoading ? '读取中' : `${shippingTotals.closedBatches} / ${shippingTotals.batches} 已关闭` }}</dd></div>
              </dl>
              <div v-if="order.products?.length" class="table-scroll stage-table-scroll">
                <table class="data-table stage-detail-table">
                  <thead><tr><th>产品</th><th>订单数量</th><th>已出库</th><th>已签收</th><th>待出库</th><th>物流状态</th></tr></thead>
                  <tbody><tr v-for="product in order.products" :key="product.productNo"><td><strong>{{ product.name || '未命名产品' }}</strong><small>{{ product.productNo }}</small></td><td>{{ product.quantity }} {{ product.unit }}</td><td>{{ product.shippedQuantity || 0 }} {{ product.unit }}</td><td>{{ product.deliveredQuantity || 0 }} {{ product.unit }}</td><td>{{ product.remainingQuantity ?? Math.max(0, Number(product.quantity || 0) - Number(product.shippedQuantity || 0)) }} {{ product.unit }}</td><td><StatusBadge :status="product.currentStep" :label="product.logisticsStatus || product.currentStepLabel || '待出库'" /></td></tr></tbody>
                </table>
              </div>
              <p v-else class="empty-copy">暂无可出库产品</p>
            </section>
            <section class="detail-basic-section">
              <div class="section-title-row"><div><h3>发货流水</h3></div><span class="detail-product-count">{{ shippingLoading ? '读取中' : `${orderShipments.length} 个批次` }}</span></div>
              <p v-if="shippingLoading" class="form-hint" role="status">正在读取发货流水…</p>
              <div v-else-if="orderShipments.length" class="table-scroll stage-table-scroll">
                <table class="data-table stage-detail-table" aria-label="发货流水列表">
                  <thead><tr><th>发货单号</th><th>状态</th><th>承运信息</th><th>发货 / 签收数量</th><th>发货时间</th><th>负责人</th></tr></thead>
                  <tbody><tr v-for="shipment in orderShipments" :key="shipment.shipmentNo"><td><strong>{{ shipment.shipmentNo }}</strong><small>{{ shipment.logisticsMode || '未设置物流方式' }}</small></td><td><StatusBadge :status="shipment.status" :label="shipment.statusLabel || shipment.status" /></td><td>{{ shipment.carrier || '未登记' }}<small>{{ shipment.trackingNo || '无运单号' }}</small></td><td>{{ shipmentQuantity(shipment) }} / {{ shipmentQuantity(shipment, 'deliveredQuantity') }}</td><td>{{ formatDateTime(shipment.shippedAt || shipment.createdAt) }}</td><td>{{ shipment.owner || shipment.createdBy || '未分配' }}</td></tr></tbody>
                </table>
              </div>
              <p v-else class="empty-copy">暂无发货批次</p>
            </section>
            </template>
            <p v-else class="inline-alert">当前身份无权查看订单发货数据。</p>
          </section>

          <section v-else-if="activeDetailPanel === 'invoice' || activeDetailPanel === 'payment'" class="detail-basic-content" :data-ai-stage-panel="activeFlowStepId">
            <section class="detail-basic-section">
              <div class="section-title-row">
                <div><h3>{{ activeFlowStep?.label }}概览</h3></div>
                <button v-if="canSeeFinancials" class="secondary-button" type="button" :data-ai-action="`${activeFlowStepId}.workspace.open`" @click="goModule(activeFlowStepId, { orderNo: order.orderNo, crmCustomerId: crmCustomerId(order) })"><ExternalLink />进入{{ activeFlowStep?.label }}工作台</button>
              </div>
              <template v-if="canSeeFinancials">
                <dl class="stage-metric-grid" :aria-label="`订单${activeFlowStep?.label}汇总`">
                  <div><dt>订单金额</dt><dd>{{ formatMoney(financeTotals.amount) }}</dd></div>
                  <div><dt>已{{ activeFlowStep?.label }}</dt><dd>{{ formatMoney(activeFinanceCompleted) }}</dd></div>
                  <div><dt>待{{ activeFlowStep?.label }}</dt><dd>{{ formatMoney(activeFinanceRemaining) }}</dd></div>
                  <div><dt>当前状态</dt><dd>{{ activeFlowStepId === 'invoice' ? (order.invoiceStatus || '未登记') : (order.paymentStatus || '未登记') }}</dd></div>
                </dl>
                <div v-if="order.products?.length" class="table-scroll stage-table-scroll">
                  <table class="data-table stage-detail-table finance-stage-table">
                    <thead><tr><th>产品</th><th>产品金额</th><th>已{{ activeFlowStep?.label }}</th><th>待{{ activeFlowStep?.label }}</th><th>完成进度</th></tr></thead>
                    <tbody><tr v-for="product in order.products" :key="product.productNo"><td><strong>{{ product.name || '未命名产品' }}</strong><small>{{ product.productNo }}</small></td><td>{{ formatMoney(product.amount) }}</td><td>{{ formatMoney(financeProductCompleted(product)) }}</td><td>{{ formatMoney(financeProductRemaining(product)) }}</td><td><div class="finance-row-progress"><div class="progress-track" role="progressbar" :aria-label="`${product.name || product.productNo}${activeFlowStep?.label}进度`" :aria-valuenow="financeProductPercent(product)" aria-valuemin="0" aria-valuemax="100"><i :style="{ width: `${financeProductPercent(product)}%` }" /></div><b>{{ financeProductPercent(product) }}%</b></div></td></tr></tbody>
                  </table>
                </div>
                <p v-else class="empty-copy">暂无产品金额明细</p>
              </template>
              <p v-else class="inline-alert">当前身份无权查看订单{{ activeFlowStep?.label }}金额。</p>
            </section>
            <section v-if="canSeeFinancials" class="detail-basic-section">
              <div class="section-title-row"><div><h3>{{ activeFlowStepId === 'invoice' ? '开票流水' : '收款办理记录' }}</h3><p>{{ ledgerLoading[activeFlowStepId] ? `正在读取${activeFlowStep?.label}办理记录…` : `${activeFlowStepId === 'invoice' ? ledgerRows.invoice.length : ledgerRows.paymentTasks.length} 条办理记录` }}</p></div></div>
              <p v-if="ledgerLoading[activeFlowStepId]" class="form-hint" role="status">正在读取{{ activeFlowStep?.label }}流水…</p>
              <div v-else-if="ledgerLoadError[activeFlowStepId]" class="inline-alert is-error" role="alert"><span>{{ ledgerLoadError[activeFlowStepId] }}</span><button class="text-button" type="button" @click="loadOrderLedger(activeFlowStepId, { force: true })">重新读取</button></div>
              <div v-else class="table-scroll stage-table-scroll">
                <table class="data-table stage-detail-table ledger-table" :aria-label="activeFlowStepId === 'invoice' ? '开票流水列表' : '收款办理记录列表'">
                  <thead><tr><th>办理编号</th><th>状态</th><th>我司主体</th><th>申请金额</th><th>已办理金额</th><th>{{ activeFlowStepId === 'invoice' ? '发票号' : '收款凭证' }}</th><th>申请 / 办理时间</th><th>经办人</th></tr></thead>
                  <tbody><tr v-for="item in activeFlowStepId === 'invoice' ? ledgerRows.invoice : ledgerRows.paymentTasks" :key="item.taskNo"><td><strong>{{ item.taskNo }}</strong><small>{{ item.phaseLabel || item.kindLabel || activeFlowStep?.label }}</small></td><td><StatusBadge :status="item.status" :label="item.statusLabel || item.status || '未登记'" /></td><td>{{ item.companyName || '-' }}</td><td class="money-cell">{{ formatMoney(taskOrderAmount(item)) }}</td><td class="money-cell">{{ formatMoney(taskOrderAmount(item, 'completedAmount')) }}</td><td>{{ financeReference(item) }}</td><td>{{ financeRecordDate(item) }}</td><td>{{ item.handledBy || item.requestedBy || '-' }}</td></tr><tr v-if="!(activeFlowStepId === 'invoice' ? ledgerRows.invoice.length : ledgerRows.paymentTasks.length)"><td colspan="8" class="empty-table-cell">暂无{{ activeFlowStepId === 'invoice' ? '开票流水' : '收款办理记录' }}</td></tr></tbody>
                </table>
              </div>
            </section>
            <section v-if="canSeeFinancials && activeFlowStepId === 'payment'" class="detail-basic-section">
              <div class="section-title-row"><div><h3>收款流水</h3><p>{{ ledgerLoading.payment ? '正在读取到账记录…' : `${ledgerRows.receipts.length} 条到账记录` }}</p></div></div>
              <div v-if="!ledgerLoading.payment && !ledgerLoadError.payment" class="table-scroll stage-table-scroll">
                <table class="data-table stage-detail-table ledger-table" aria-label="收款流水列表">
                  <thead><tr><th>收款编号</th><th>状态</th><th>我司主体</th><th>本订单到账</th><th>收款方式</th><th>银行流水号</th><th>到账时间</th><th>登记人</th></tr></thead>
                  <tbody><tr v-for="item in ledgerRows.receipts" :key="item.receiptNo"><td><strong>{{ item.receiptNo }}</strong></td><td><StatusBadge :status="item.status" :label="item.statusLabel || item.status || '未登记'" /></td><td>{{ item.companyName || '-' }}</td><td class="money-cell">{{ formatMoney(receiptOrderAmount(item)) }}</td><td>{{ item.paymentMethod || '-' }}</td><td>{{ item.bankReference || '-' }}</td><td>{{ financeRecordDate(item) }}</td><td>{{ item.createdByName || item.createdBy || item.registeredBy || '-' }}</td></tr><tr v-if="!ledgerRows.receipts.length"><td colspan="8" class="empty-table-cell">暂无收款流水</td></tr></tbody>
                </table>
              </div>
            </section>
          </section>

          <section v-else-if="activeDetailPanel === 'archive'" class="detail-basic-content" data-ai-stage-panel="archive">
            <div v-if="shippingLoading" class="inline-alert" role="status">正在读取发货归档状态…</div>
            <div v-else-if="shippingLoadError" class="inline-alert is-error" role="alert"><span>{{ shippingLoadError }}</span><button class="text-button" type="button" @click="loadOrderShipments({ force: true })">重新读取</button></div>
            <section class="detail-basic-section">
              <div class="section-title-row">
                <div><h3>归档校验</h3></div>
                <StatusBadge :status="order.stage === 'done' || archiveReady ? 'completed' : 'pending'" :label="order.stage === 'done' ? '已归档' : archiveReady ? '可以归档' : '存在待办'" />
              </div>
              <ul class="archive-check-list" aria-label="归档业务条件">
                <li v-for="item in archiveChecks" :key="item.label" :class="{ complete: item.complete }"><span class="archive-check-icon"><CheckCircle2 v-if="item.complete" /><X v-else /></span><strong>{{ item.label }}</strong><small>{{ item.detail }}</small></li>
              </ul>
            </section>
            <section class="detail-basic-section">
              <div class="section-title-row"><div><h3>归档凭证</h3></div><span class="detail-product-count">{{ archiveEvidenceChecks.filter((item) => item.complete).length }} / {{ archiveEvidenceChecks.length }} 已登记</span></div>
              <ul class="archive-evidence-list" aria-label="归档凭证清单"><li v-for="item in archiveEvidenceChecks" :key="item.key" :class="{ complete: item.complete }"><CheckCircle2 v-if="item.complete" /><FileText v-else /><span>{{ item.label }}</span><small>{{ item.complete ? '已登记' : '待登记' }}</small></li></ul>
              <div class="action-bar"><button v-if="order.stage !== 'done' && canArchiveOrder" class="primary-button" type="button" data-ai-action="archive.open" @click="openArchive"><Archive /> 填写凭证并提交归档</button></div>
            </section>
          </section>

          <section class="detail-basic-section stage-record-section" :data-ai-stage-records="activeFlowStepId">
            <div class="section-title-row"><div><h3>{{ activeFlowStepId === 'archive' ? '全部过程记录' : `${activeFlowStep?.label}过程记录` }}</h3></div><button v-if="!isDeleted" class="secondary-button" type="button" data-ai-action="stage-record.create" @click="openRecordForActiveStage"><Plus /> 新增记录</button></div>
            <div v-if="activeStageRecords.length" class="timeline"><article v-for="record in activeStageRecords" :key="record.id"><span /><div><strong>{{ record.stepLabel || record.stepId }} · {{ record.action || '记录' }}</strong><p>{{ record.note || '已上传附件' }}</p><div v-if="record.attachments?.length" class="record-attachment-actions"><button v-for="(file, fileIndex) in record.attachments" :key="`${record.id}-${fileIndex}-${recordAttachmentLabel(file)}`" class="attachment-file-button" type="button" :title="`预览${recordAttachmentLabel(file)}`" @click.stop="openRecordAttachments(record, file)"><Eye />{{ recordAttachmentLabel(file) }}</button></div><small>{{ record.actorName || '系统' }} · {{ formatDateTime(record.createdAt) }}<template v-if="record.visibility === 'customer'"> · 对外可见</template></small></div></article></div>
            <p v-else class="empty-copy">当前阶段暂无过程记录</p>
          </section>

          <p v-if="isDeleted" class="recycle-meta detail-recycle-meta">{{ order.deletedBy || "系统" }} 于 {{ order.deletedAt ? formatDateTime(order.deletedAt) : "" }} 删除</p>
        </div>
        <footer class="create-order-drawer-footer detail-footer">
          <div v-if="isDeleted" class="detail-footer-actions"><button v-if="canManageOrderLifecycle" class="primary-button" type="button" :disabled="busy" @click="$emit('restore', order)"><RotateCcw />{{ busy ? '恢复中' : '恢复订单' }}</button></div>
          <div v-else-if="editOpen && activeDetailPanel === 'acceptance'" class="detail-footer-actions"><button class="primary-button" type="button" :disabled="busy" @click="saveOrderInfo"><Save />{{ busy ? '保存中' : '保存资料' }}</button><button class="secondary-button" type="button" :disabled="busy" @click="requestCancelBasicEdit"><X />取消</button></div>
          <div v-else class="detail-footer-actions"><button v-if="canManageOrderLifecycle" class="danger-button" type="button" :disabled="busy" @click="$emit('delete', order)"><Trash2 />删除订单</button><button v-if="canEditOrder && activeDetailPanel === 'acceptance'" class="secondary-button" type="button" :disabled="busy" @click="openEdit"><Pencil />编辑资料</button></div>
        </footer>
      </aside>
    </div>
  </Teleport>
  <ProductSplitDialog v-if="splitTarget" :order-no="order.orderNo" :product="splitTarget" :busy="busy" :mutate="mutate" @close="splitTarget = null" />
  <ProductEditDialog v-if="productEditTarget" :order-no="order.orderNo" :order-version="order.version" :product="productEditTarget" :accepted="Boolean(order.acceptedAt)" :busy="busy" :mutate="mutate" @close="productEditTarget = null" />
  <StageExecutionDialog v-if="executionTarget" :order-no="order.orderNo" :product="executionTarget" :busy="busy" :mutate="mutate" @close="executionTarget = null" />
  <StagePlanDialog v-if="planTarget" :order-no="order.orderNo" :product="planTarget" :stage="currentStage(planTarget)" :busy="busy" :mutate="mutate" @close="planTarget = null" />
  <ArchiveDialog v-if="archiveOpen" :order="order" :busy="busy" :mutate="mutate" @close="archiveOpen = false" />
  <ContractPreviewDialog :open="contractPreviewOpen" :order="order" :contract="contractSource" :filename="`${contractSummary.no || order.orderNo}-合同`" @close="contractPreviewOpen = false" />
  <ModalDialog v-if="acceptOpen" :title="acceptButtonLabel" :busy="busy" @close="acceptOpen = false">
    <div class="form-stack">
      <p v-if="acceptError" class="inline-alert is-error" role="alert">{{ acceptError }}</p>
      <div class="summary-band"><span>{{ order.orderNo }}</span><strong>{{ order.customerName || order.customer || "内部需求" }} · {{ acceptanceBasisLabel }}</strong></div>
      <p class="form-hint">接单会把订单推进到备料节点，但不会代替采购、排产或生产登记。以下内容将写入接单过程记录。</p>
      <div class="form-grid columns-2">
        <label><span>订单紧急程度</span><select v-model="acceptForm.urgency"><option value="正常">正常</option><option value="急">急</option><option value="紧急">紧急</option></select><small class="form-hint">车间排单会同步显示该优先级。</small></label>
        <div class="detail-edit-read-field"><span>接单依据</span><strong>{{ acceptanceBasisLabel }}</strong></div>
        <label class="span-2"><span>节点确认文字</span><textarea v-model.trim="acceptForm.note" rows="4" placeholder="填写合同、付款方式、交期和产品资料核对结果" /></label>
        <label class="span-2"><span>接单附件（每行一个文件名或存储链接）</span><textarea v-model="acceptForm.attachmentsText" rows="3" placeholder="可登记合同扫描件、客户确认单或交期确认附件" /></label>
      </div>
    </div>
    <template #footer><button class="secondary-button" type="button" :disabled="busy" @click="acceptOpen = false">取消</button><button class="primary-button" type="button" :disabled="busy" @click="acceptOrder"><Send /> {{ busy ? '提交中' : acceptButtonLabel }}</button></template>
  </ModalDialog>
  <ModalDialog v-if="expenseOpen" title="登记订单节点费用" :busy="busy" @close="expenseOpen = false"><div class="form-stack"><p v-if="expenseError" class="inline-alert is-error" role="alert">{{ expenseError }}</p><p class="form-hint">保存后会在同一事务中登记费用、分摊到当前订单，并同步写入订单过程记录。</p><div class="form-grid columns-2"><label><span>费用类别</span><select v-model="expenseForm.category"><option v-for="value in values.expense_categories || []" :key="value">{{ value }}</option></select></label><label><span>费用科目</span><select v-model="expenseForm.subject"><option value="">未指定</option><option v-for="value in values.expense_subjects || []" :key="value">{{ value }}</option></select></label><label><span>关联产品（可选）</span><select v-model="expenseForm.productNo"><option value="">订单级费用</option><option v-for="product in order.products" :key="product.productNo" :value="product.productNo">{{ product.productNo }} · {{ product.name }}</option></select></label><label><span>费用金额</span><input v-model.number="expenseForm.amount" type="number" min="0.01" step="0.01" /></label><label><span>发生时间</span><input v-model="expenseForm.incurredAt" type="datetime-local" /></label><label class="span-2"><span>附件（每行一个文件名或存储链接）</span><textarea v-model="expenseForm.attachmentsText" rows="2" /></label><label class="span-2"><span>费用说明</span><textarea v-model.trim="expenseForm.note" rows="3" /></label></div></div><template #footer><button class="secondary-button" type="button" :disabled="busy" @click="expenseOpen = false">取消</button><button class="primary-button" type="button" :disabled="busy || expenseForm.amount <= 0" @click="registerExpense"><CircleDollarSign />{{ busy ? '保存中' : '保存并同步' }}</button></template></ModalDialog>
  <ModalDialog v-if="recordOpen" title="新增订单过程记录" :busy="busy" @close="recordOpen = false"><div class="form-stack"><p v-if="recordError" class="inline-alert is-error" role="alert">{{ recordError }}</p><div class="form-grid columns-2"><label><span>关联产品（可选）</span><select v-model="recordForm.productNo"><option value="">订单级记录</option><option v-for="product in order.products" :key="product.productNo" :value="product.productNo">{{ product.productNo }} · {{ product.name }}</option></select></label><label><span>业务节点</span><select v-model="recordForm.stepId" aria-label="业务节点"><option v-for="step in visibleFlowProgress" :key="step.id" :value="step.id">{{ step.label }}</option></select></label><label><span>可见范围</span><select v-model="recordForm.visibility"><option value="internal" :disabled="!canViewInternalRecords">仅内部生产/管理可见</option><option value="customer">业务、财务和内部均可见</option></select></label><label class="span-2"><span>记录内容</span><textarea v-model.trim="recordForm.note" rows="4" /></label><label class="span-2"><span>附件（每行一个文件名或存储链接）</span><textarea v-model="recordForm.attachmentsText" rows="3" /></label></div></div><template #footer><button class="secondary-button" type="button" :disabled="busy" @click="recordOpen = false">取消</button><button class="primary-button" type="button" :disabled="busy || (!recordForm.note && !recordForm.attachmentsText.trim())" @click="addRecord">{{ busy ? '保存中' : '保存记录' }}</button></template></ModalDialog>
  <ModalDialog v-if="drawingTarget" :title="`${drawingTarget.product?.name || '产品'} · 图纸 / CAD附件`" wide @close="drawingTarget = null"><div class="form-stack"><p class="form-hint">附件由产品或拆单项资料登记；PDF、图片和 CAD 链接可直接打开，只有文件名的记录需要在文件中心补充上传。</p><div class="file-list drawing-file-list"><div v-for="file in drawingTarget.items" :key="file" class="drawing-file-row"><FileImage /><span class="drawing-file-kind">{{ drawingKind(file) }}</span><span class="drawing-file-name">{{ file }}</span><a v-if="isExternalFile(file)" :href="file" target="_blank" rel="noopener" class="text-button">{{ drawingOpenLabel(file) }} <ExternalLink /></a><span v-else class="muted">仅登记文件名</span></div></div></div><template #footer><button class="secondary-button" type="button" @click="drawingTarget = null">关闭</button></template></ModalDialog>
  <ContractScanViewer v-if="productAttachmentTarget" :open="Boolean(productAttachmentTarget)" :order="{ orderNo: order.orderNo, title: productAttachmentTarget.product?.name || '产品附件' }" :files="productAttachmentTarget.files" :initial-file="productAttachmentTarget.initialFile" :title="productAttachmentTarget.title" empty-title="暂无产品附件" empty-description="该产品当前没有登记可查看的附件。" @close="productAttachmentTarget = null" />
  <ContractScanViewer v-if="recordAttachmentTarget" :open="Boolean(recordAttachmentTarget)" :order="recordAttachmentTarget.order" :files="recordAttachmentTarget.files" :initial-file="recordAttachmentTarget.initialFile" :title="recordAttachmentTarget.title" empty-title="暂无过程附件" empty-description="该过程记录当前没有登记可查看的附件。" @close="recordAttachmentTarget = null" />
  <UnsavedChangesDialog
    :open="discardConfirmOpen"
    message="当前订单资料尚未保存，离开后本次修改不会保留。"
    fallback-focus-selector="[data-ai-action='contract.form.toggle'], [data-dialog-initial]"
    @cancel="continueEditing"
    @confirm="confirmDiscardChanges"
  />
</template>

<style scoped>
.order-flow-progress {
  display: grid;
  gap: 12px;
  margin: 0 18px 12px;
  border: 1px solid #dbe5f1;
  border-radius: 7px;
  padding: 12px;
  background: #f8fafc;
}
.order-flow-progress-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.order-flow-progress-head > div { display: grid; gap: 3px; min-width: 0; }
.order-flow-progress-head strong { color: #1e293b; font-size: 13px; }
.order-flow-progress-head span { color: #64748b; font-size: 11px; }
.order-flow-progress-head > b { color: #0f766e; font-size: 18px; font-variant-numeric: tabular-nums; }
.order-flow-progress-track {
  display: grid;
  grid-template-columns: repeat(7, minmax(76px, 1fr));
  gap: 4px;
  min-width: 720px;
}
.order-flow-progress-step {
  position: relative;
  display: grid;
  justify-items: center;
  gap: 4px;
  min-width: 0;
  border: 0;
  border-radius: 6px;
  padding: 5px 3px;
  background: transparent;
  color: #64748b;
  text-align: center;
  cursor: pointer;
}
.order-flow-progress-step::before {
  content: "";
  position: absolute;
  top: 17px;
  left: calc(-50% - 2px);
  width: calc(100% + 4px);
  height: 2px;
  background: #dbe5ef;
  z-index: 0;
}
.order-flow-progress-step:first-child::before { display: none; }
.order-flow-progress-step.done::before,
.order-flow-progress-step.current::before { background: #93c5fd; }
.order-flow-progress-step:hover { background: #eff6ff; }
.order-flow-progress-step:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.order-flow-progress-step.is-selected { background: #dbeafe; box-shadow: inset 0 0 0 1px #93c5fd; }
.order-flow-progress-step strong { max-width: 100%; overflow: hidden; color: #475569; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.order-flow-progress-step small { color: #94a3b8; font-size: 10px; white-space: nowrap; }
.order-flow-progress-step.done strong { color: #047857; }
.order-flow-progress-step.current strong { color: #1d4ed8; }
.order-flow-progress-step.is-selected strong,
.order-flow-progress-step.is-selected small { color: #1d4ed8; }
.order-flow-progress-dot {
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border: 2px solid #cbd5e1;
  border-radius: 50%;
  background: #fff;
  color: #64748b;
  font-size: 10px;
  font-variant-numeric: tabular-nums;
}
.order-flow-progress-dot :deep(svg) { width: 16px; height: 16px; }
.order-flow-progress-step.done .order-flow-progress-dot { border-color: #34d399; background: #ecfdf5; color: #047857; }
.order-flow-progress-step.current .order-flow-progress-dot { border-color: #60a5fa; background: #eff6ff; color: #1d4ed8; }
.order-flow-progress-step.is-selected .order-flow-progress-dot { border-color: #2563eb; box-shadow: 0 0 0 3px rgb(37 99 235 / 12%); }
.order-flow-progress-dot i { font-style: normal; }
.product-stepper > div.is-selected { border-radius: 5px; background: #dbeafe; color: #1d4ed8; }
.product-heading > div:first-child { min-width: 0; }
.product-heading > div:first-child > strong,
.product-heading > div:first-child > span { overflow-wrap: anywhere; }
.contract-preview-summary { display: grid; gap: 14px; }
.contract-summary-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin: 0;
  overflow: hidden;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: #fff;
}
.contract-summary-grid > div { min-width: 0; border-right: 1px solid #e5edf6; border-bottom: 1px solid #e5edf6; padding: 10px 12px; }
.contract-summary-grid > div:nth-child(3n) { border-right: 0; }
.contract-summary-grid > div:nth-last-child(-n + 3) { border-bottom: 0; }
.contract-summary-grid dt { color: #64748b; font-size: 10px; font-weight: 700; }
.contract-summary-grid dd { margin: 5px 0 0; overflow-wrap: anywhere; color: #1e293b; font-size: 12px; font-weight: 700; }
.contract-summary-grid .contract-summary-money { color: #1d4ed8; font-size: 14px; font-variant-numeric: tabular-nums; }
.contract-line-preview { min-width: 760px; }
.stage-empty-state { display: grid; justify-items: center; gap: 6px; border: 1px dashed #cbd5e1; border-radius: 6px; background: #f8fafc; padding: 26px 18px; color: #64748b; text-align: center; }
.stage-empty-state svg { width: 24px; height: 24px; color: #94a3b8; }
.stage-empty-state strong { color: #334155; font-size: 13px; }
.stage-empty-state span { font-size: 11px; }
.empty-table-cell { color: #94a3b8; text-align: center !important; }
.stage-metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 0;
  overflow: hidden;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: #fff;
}
.stage-metric-grid > div { min-width: 0; border-right: 1px solid #e5edf6; padding: 11px 12px; }
.stage-metric-grid > div:last-child { border-right: 0; }
.stage-metric-grid dt { color: #64748b; font-size: 11px; font-weight: 700; }
.stage-metric-grid dd { margin: 6px 0 0; overflow-wrap: anywhere; color: #0f172a; font-size: 15px; font-weight: 800; }
.stage-table-scroll { margin-top: 12px; }
.stage-detail-table { min-width: 760px; }
.stage-detail-table td > strong,
.stage-detail-table td > small { display: block; }
.stage-detail-table td > small { margin-top: 3px; color: #64748b; font-size: 10px; }
.finance-stage-table { min-width: 720px; }
.ledger-table { min-width: 940px; }
.ledger-table .money-cell { color: #1d4ed8; font-weight: 750; font-variant-numeric: tabular-nums; white-space: nowrap; }
.finance-row-progress { display: grid; grid-template-columns: minmax(92px, 1fr) 36px; align-items: center; gap: 8px; }
.finance-row-progress b { color: #2563eb; font-size: 11px; font-variant-numeric: tabular-nums; text-align: right; }
.archive-check-list,
.archive-evidence-list { margin: 0; padding: 0; list-style: none; }
.archive-check-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); overflow: hidden; border: 1px solid #dbe3ee; border-radius: 6px; }
.archive-check-list li { display: grid; min-width: 0; grid-template-columns: 24px minmax(80px, .65fr) minmax(100px, 1fr); align-items: center; gap: 8px; border-right: 1px solid #e5edf6; border-bottom: 1px solid #e5edf6; padding: 10px 11px; background: #fff; }
.archive-check-list li:nth-child(even) { border-right: 0; }
.archive-check-list li:nth-last-child(-n + 2) { border-bottom: 0; }
.archive-check-list strong { color: #334155; font-size: 12px; }
.archive-check-list small { overflow-wrap: anywhere; color: #b45309; font-size: 11px; }
.archive-check-list li.complete small { color: #047857; }
.archive-check-icon { display: grid; width: 22px; height: 22px; place-items: center; border-radius: 50%; background: #fff7ed; color: #c2410c; }
.archive-check-list li.complete .archive-check-icon { background: #ecfdf5; color: #047857; }
.archive-check-icon :deep(svg) { width: 14px; height: 14px; }
.archive-evidence-list { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); overflow: hidden; border: 1px solid #dbe3ee; border-radius: 6px; }
.archive-evidence-list li { display: grid; min-width: 0; grid-template-columns: 18px minmax(0, 1fr); gap: 3px 7px; border-right: 1px solid #e5edf6; border-bottom: 1px solid #e5edf6; padding: 9px 10px; color: #b45309; }
.archive-evidence-list li:nth-child(3n) { border-right: 0; }
.archive-evidence-list li:nth-last-child(-n + 3) { border-bottom: 0; }
.archive-evidence-list li.complete { color: #047857; }
.archive-evidence-list svg { width: 15px; height: 15px; }
.archive-evidence-list span { min-width: 0; overflow: hidden; color: #334155; font-size: 11px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.archive-evidence-list small { grid-column: 2; color: currentColor; font-size: 10px; }
.stage-record-section { margin-top: 0; }
.drawing-file-row { display: flex; min-width: 0; align-items: center; gap: 8px; }
.drawing-file-row > svg { flex: 0 0 auto; color: #2563eb; }
.drawing-file-kind { flex: 0 0 auto; border: 1px solid #bfdbfe; border-radius: 4px; padding: 2px 5px; color: #1d4ed8; background: #eff6ff; font-size: 10px; font-weight: 700; }
.drawing-file-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.attachment-file-button { display: inline-flex; min-width: 0; max-width: 100%; align-items: center; gap: 4px; overflow: hidden; border: 1px solid #bfdbfe; border-radius: 4px; background: #eff6ff; padding: 4px 7px; color: #1d4ed8; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.attachment-file-button:hover { border-color: #60a5fa; background: #dbeafe; }
.attachment-file-button :deep(svg) { width: 13px; height: 13px; flex: 0 0 auto; }
.record-attachment-actions { display: flex; min-width: 0; flex-wrap: wrap; gap: 5px; margin: 5px 0; }
</style>
