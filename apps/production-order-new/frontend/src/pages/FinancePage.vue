<script setup>
import {
  Ban,
  Banknote,
  CalendarDays,
  CheckCircle2,
  Download,
  Eye,
  FileCheck2,
  FileText,
  Handshake,
  Check,
  Pencil,
  Play,
  PackageSearch,
  Plus,
  RefreshCcw,
  Save,
  RotateCcw,
  Search,
  Target,
  Trash2,
  X,
} from "@lucide/vue";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import ContractScanViewer from "@/components/contracts/ContractScanViewer.vue";
import AttachmentUploadField from "@/components/ui/AttachmentUploadField.vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import ConfiguredYearFilter from "@/components/ui/ConfiguredYearFilter.vue";
import OrderFormSelect from "@/components/ui/OrderFormSelect.vue";
import StatusBadge from "@/components/ui/StatusBadge.vue";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import { useBusinessSettings } from "@/composables/useBusinessSettings";
import {
  shouldBypassPageUnload,
  useUnsavedChangesGuard,
} from "@/composables/useUnsavedChangesGuard";
import CrmCustomerPicker from "@/components/orders/CrmCustomerPicker.vue";
import { useProductionOrderStore } from "@/stores/useProductionOrderStore";
import {
  buildCrmCustomerSnapshot,
  crmCustomerFromRecord,
  crmCustomerId,
  normalizeCrmCustomer,
} from "@/utils/crmCustomer";
import { exportCsv } from "@/utils/csvExport";

const props = defineProps({ kind: { type: String, required: true } });
const store = useProductionOrderStore();
const tasks = ref([]);
const statistics = ref({ byCustomer: [] });
const receipts = ref([]);
const receiptAccessMessage = ref("");
const orders = ref([]);
const employees = ref([]);
const companyEntities = ref([]);
const companyEntitiesLoading = ref(false);
const companyEntitiesError = ref("");
const selectedOrder = ref(null);
const selectedTaskCrmCustomer = ref(null);
const selectedReceiptCrmCustomer = ref(null);
// The receivable lookup is a separate CRM-scoped projection of open orders.
// Keep its selection independent from the page-level handoff context so an
// operator can inspect another customer's balance without changing the task
// pool or the URL used to enter this workspace.
const selectedReceivableCrmCustomer = ref(null);
const receivableCustomerId = ref("");
// A finance page can be opened from an order or CRM customer handoff. Keep the
// stable CRM identity separate from the human-readable search field so names
// are never used as the authoritative cross-module filter.
const crmCustomerContextId = ref("");
// An order-detail handoff carries a concrete order number in addition to the
// CRM customer context. Preserve it separately from the free-text search so a
// new invoice/payment task cannot accidentally be attached to another order
// belonging to the same customer.
const handoffOrderNo = ref("");
const loading = ref(false);
const busy = ref(false);
const error = ref("");
const loadError = ref("");
const { values, loadBusinessSettings } = useBusinessSettings();
const phase = ref("");
// The reference finance workspace separates order work from non-order work at
// the page level. Keep the mode in the URL so a CRM handoff can be shared and
// reopened without relying on a transient modal selection.
const businessMode = ref("order");
const search = ref("");
const submittedSearch = ref("");
const financeView = ref("pending");
const crmListPage = ref(1);
const crmListFilters = reactive({ customer: "", company: "", reference: "" });
const orderPickerOpen = ref(false);
const orderPickerQuery = ref("");
const orderPickerSelectedNos = ref([]);
const orderPickerBusy = ref(false);
const taskOrderItems = ref([]);
const financeDetailTarget = ref(null);
const financeDetailMode = ref("view");
const financeDetailError = ref("");
const financeVoidConfirmOpen = ref(false);
const financeDiscardConfirmOpen = ref(false);
const pendingFinanceDiscardAction = ref("");
const createDraftBaseline = ref("");
const receiptDraftBaseline = ref("");
const detailDraftBaseline = ref("");
const taskAttachmentField = ref(null);
const receiptAttachmentField = ref(null);
const detailAttachmentField = ref(null);
const issueAttachmentField = ref(null);
const crmListScrollRef = ref(null);
let crmListDragState = null;
let restoringCrmListState = false;
const financeCustomerBusinessFields = [
  { key: "fullName", label: "客户全称" },
  { key: "taxNumber", label: "税号" },
  { key: "bankName", label: "开户行" },
  { key: "bankAccount", label: "账号" },
  { key: "businessAddress", label: "地址" },
  { key: "businessPhone", label: "电话" },
];
const financeCustomerBusinessInfo = reactive(Object.fromEntries(financeCustomerBusinessFields.map((field) => [field.key, ""])));
const financeCustomerBusinessDraft = reactive(Object.fromEntries(financeCustomerBusinessFields.map((field) => [field.key, ""])));
const financeCustomerBusinessEditing = ref(false);
const financeCustomerBusinessLoading = ref(false);
const financeCustomerBusinessSaving = ref(false);
const financeCustomerBusinessError = ref("");
const stats = reactive({
  year: "",
  scope: "",
  customer: "",
  companyEntityId: "",
  nonOrderAmount: 0,
  owner: "",
  sales: "",
  attribute: "",
  dateFrom: "",
  dateTo: "",
});
const statisticalYears = computed(() => values.value.workflow_timing?.statisticalYears || []);
const createOpen = ref(false);
const receiptOpen = ref(false);
// Non-order finance follows the prototype's three-source content workflow:
// choose an item from the company catalog, add temporary external material,
// or enter a manual line.  Keep these drafts local to the create dialog until
// the operator saves the finance task.
const nonOrderCatalogOpen = ref(false);
const nonOrderCatalogQuery = ref("");
const nonOrderCatalogCategory = ref("");
const nonOrderCatalogItems = ref([]);
const nonOrderCatalogLoading = ref(false);
const nonOrderCatalogError = ref("");
const nonOrderEntryOpen = ref(false);
const nonOrderEntryMode = ref("external");
const nonOrderEntryForm = reactive({
  category: "",
  name: "",
  code: "",
  source: "临时外采",
  quantity: 1,
  unit: "件",
  unitPrice: 0,
  taxRate: 13,
  note: "",
});
let nonOrderCatalogRequest = 0;
// Financial evidence is stored as filenames or storage URLs by the API.  A
// shared viewer keeps invoice, receipt and handoff attachments consistent with
// the order/contract workspace and gives operators a direct inspection path.
const attachmentViewerTarget = ref(null);
let loadSequence = 0;
const taskForm = reactive({
  mode: "order",
  orderNo: "",
  productNo: "",
  customer: "",
  ownerId: "",
  owner: "",
  businessDate: new Date().toISOString().slice(0, 10),
  operationDate: new Date().toISOString().slice(0, 10),
  amount: 0,
  title: "",
  payer: "",
  invoiceNo: "",
  receiptNo: "",
  invoiceType: "电子发票",
  invoiceAttribute: "材料费",
  paymentAttribute: "材料费",
  paymentMethod: "银行转账",
  directIssue: false,
  signRecord: "",
  processFilesText: "",
  signFilesText: "",
  note: "",
  attachmentsText: "",
  nonOrderItems: [],
});
const receiptForm = reactive({
  customer: "",
  companyEntityId: "",
  nonOrderAmount: 0,
  amount: 0,
  paymentMethod: "银行转账",
  receiptNo: "",
  bankReference: "",
  receivedAt: new Date().toISOString().slice(0, 16),
  note: "",
  attachmentsText: "",
});
const executionForm = reactive({
  attachmentsText: "",
  note: "",
  invoiceNo: "",
  invoiceDate: "",
  invoiceType: "电子发票",
  invoiceAttribute: "材料费",
});
const financeDetailForm = reactive({
  invoiceType: "电子发票",
  invoiceAttribute: "材料费",
  paymentMethod: "银行转账",
  receivedAt: "",
  bankReference: "",
  note: "",
  attachmentsText: "",
});
const title = computed(() => (props.kind === "invoice" ? "开票" : "收款"));
const financeUsesReceiptForm = computed(() => (
  receiptOpen.value || (props.kind === "payment" && financeDetailTarget.value && financeDetailMode.value === "edit")
));
const canFinanceActions = computed(() => {
  const roles = store.state.availableRoles || [];
  return roles.includes("finance") || roles.includes("manager");
});
const canCreateFinanceTask = computed(() => {
  const roles = store.state.availableRoles || [];
  return roles.includes("sales") || roles.includes("handler") || roles.includes("finance") || roles.includes("manager");
});
// Finance APIs return numeric values, but old CRM/import records can omit a
// derived amount (and older clients called it `unallocatedAmount`). Keep the
// workspace render-safe while the server normalizes those records.
function numberValue(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}
function money(value) {
  return numberValue(value).toLocaleString("zh-CN");
}
function remainingReceiptAmount(item) {
  if (!item) return 0;
  if (item.remainingAmount !== undefined && item.remainingAmount !== null) return numberValue(item.remainingAmount);
  if (item.unallocatedAmount !== undefined && item.unallocatedAmount !== null) return numberValue(item.unallocatedAmount);
  return Math.max(0, numberValue(item.amount) - numberValue(item.allocatedAmount));
}
function attachmentLabel(file) {
  if (file && typeof file === "object") {
    return String(file.name || file.fileName || file.filename || file.title || file.url || "附件");
  }
  return String(file || "附件");
}
function attachmentList(value) {
  if (Array.isArray(value)) return value.filter(Boolean);
  return value ? [value] : [];
}
function uniqueAttachments(...sources) {
  const seen = new Set();
  return sources.flatMap((source) => attachmentList(source)).filter((file) => {
    const key = `${attachmentLabel(file)}\u0000${file && typeof file === "object" ? String(file.url || file.downloadUrl || file.fileUrl || file.path || file.href || "") : String(file)}`;
    if (!attachmentLabel(file).trim() || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}
function financeTaskAttachments(item) {
  const detail = item?.detail && typeof item.detail === "object" ? item.detail : {};
  const handoff = detail.handoff && typeof detail.handoff === "object" ? detail.handoff : {};
  return uniqueAttachments(
    item?.attachments,
    detail.attachments,
    detail.requestFiles,
    detail.invoiceFiles,
    detail.receiptFiles,
    detail.signFiles,
    detail.handoffFiles,
    handoff.attachments,
  );
}
function receiptAttachments(item) {
  return uniqueAttachments(item?.attachments);
}
function openFinanceAttachments(record, files, initialFile = "", label = "附件") {
  const normalized = uniqueAttachments(...files);
  attachmentViewerTarget.value = {
    files: normalized,
    initialFile: initialFile ? attachmentLabel(initialFile) : "",
    title: `${record?.taskNo || record?.receiptNo || "财务记录"} · ${label}`,
    order: {
      orderNo: record?.taskNo || record?.receiptNo || "",
      customer: record?.customer || "",
      title: record?.kindLabel || label,
    },
  };
}
const businessModeTasks = computed(() =>
  tasks.value.filter((item) => businessMode.value === "non_order"
    ? item.detail?.nonOrder === true
    : item.detail?.nonOrder !== true),
);
const filtered = computed(() =>
  businessModeTasks.value.filter(
    (item) => !phase.value || item.phase === phase.value,
  ),
);
const filteredReceipts = computed(() => {
  const term = submittedSearch.value.trim().toLowerCase();
  if (!term) return receipts.value;
  return receipts.value.filter((item) => {
    const allocations = (item.allocations || [])
      .map((row) => `${row.orderNo || ""}${row.productNo || ""}`)
      .join(" ");
    return `${item.receiptNo || ""}${item.customer || ""}${item.bankReference || ""}${allocations}`
      .toLowerCase()
      .includes(term);
  });
});
function orderProducts(order) {
  return Array.isArray(order?.products) ? order.products : [];
}
function productReceivableRemaining(product) {
  if (!product) return 0;
  if (product.paymentRemainingAmount !== undefined && product.paymentRemainingAmount !== null) {
    return numberValue(product.paymentRemainingAmount);
  }
  return Math.max(0, numberValue(product.amount) - numberValue(product.paymentCompletedAmount));
}
function orderReceivableRemaining(order) {
  const products = orderProducts(order);
  if (products.length) {
    return products.reduce((sum, product) => {
      return sum + productReceivableRemaining(product);
    }, 0);
  }
  // A legacy list response may not contain product detail. The order-level
  // amount is still useful as a conservative display fallback, while the
  // detailed response requested by this page remains authoritative.
  return Math.max(0, numberValue(order?.totalAmount));
}
function orderReceivedAmount(order) {
  const amount = orderProducts(order).reduce((sum, product) => sum + numberValue(product.amount), 0);
  const remaining = orderReceivableRemaining(order);
  // Product detail supplies the authoritative order base when available, but
  // received money is always the base less the currently open receivable.
  // Keep the subtraction outside the fallback expression so a detailed order
  // does not incorrectly report its full product amount as already received.
  const total = amount || numberValue(order?.totalAmount);
  return Math.max(0, total - remaining);
}
function receivableOrderCustomerId(order) {
  return recordCrmCustomerId(order);
}
const receivableOrders = computed(() => {
  const selectedId = String(receivableCustomerId.value || crmCustomerId(selectedReceivableCrmCustomer.value) || "").trim();
  // Keep the query CRM-scoped. A free-text customer name must never broaden
  // this view to unrelated orders or become an implicit customer identity.
  if (!selectedId) return [];
  return orders.value
    .filter((order) => !["done", "void"].includes(String(order?.stage || "")))
    .filter((order) => orderReceivableRemaining(order) > 0)
    .filter((order) => !selectedId || receivableOrderCustomerId(order) === selectedId)
    .sort((left, right) => String(left?.orderNo || "").localeCompare(String(right?.orderNo || "")));
});
const receivableTotalAmount = computed(() => receivableOrders.value.reduce((sum, order) => sum + numberValue(order.totalAmount), 0));
const receivableTotalReceived = computed(() => receivableOrders.value.reduce((sum, order) => sum + orderReceivedAmount(order), 0));
const receivableTotalRemaining = computed(() => receivableOrders.value.reduce((sum, order) => sum + orderReceivableRemaining(order), 0));
function receivableHistory(order) {
  const orderNo = String(order?.orderNo || "").trim();
  if (!orderNo) return [];
  return receipts.value.flatMap((receipt) => (receipt.allocations || [])
    .filter((allocation) => String(allocation?.orderNo || "").trim() === orderNo)
    .map((allocation) => ({
      receiptNo: receipt.receiptNo || "-",
      receivedAt: receipt.receivedAt || "",
      amount: Math.max(0, numberValue(allocation.amount) - numberValue(allocation.refundedAmount)),
    }))
    .filter((row) => row.amount > 0));
}
const phaseCounts = computed(() =>
  Object.fromEntries(
    ["application", "execution", "handoff"].map((value) => [
      value,
      businessModeTasks.value.filter(
        (item) => item.phase === value && item.status !== "completed",
      ).length,
    ]),
  ),
);
const phaseTabs = computed(() => [
  { id: "", label: "全部任务", count: businessModeTasks.value.length },
  { id: "application", label: "申请", count: phaseCounts.value.application || 0 },
  { id: "execution", label: "财务执行", count: phaseCounts.value.execution || 0 },
  { id: "handoff", label: "业务交接", count: phaseCounts.value.handoff || 0 },
]);
const businessModeTabs = computed(() => [
  {
    id: "order",
    label: `订单${title.value}`,
    count: tasks.value.filter((item) => item.detail?.nonOrder !== true).length,
  },
  {
    id: "non_order",
    label: `非订单${title.value}`,
    count: tasks.value.filter((item) => item.detail?.nonOrder === true).length,
  },
]);
const selectedProduct = computed(
  () =>
    selectedOrder.value?.products?.find(
      (item) => item.productNo === taskForm.productNo,
    ) || null,
);
const createOrderOptions = computed(() => {
  if (financeDetailTarget.value && financeDetailMode.value === "edit") return orders.value;
  const source = handoffOrderNo.value.trim();
  if (!source) return orders.value;
  const matching = orders.value.filter((order) => String(order?.orderNo || "").trim() === source);
  if (selectedOrder.value && String(selectedOrder.value.orderNo || "").trim() === source && !matching.length) {
    return [selectedOrder.value];
  }
  return matching;
});
const orderByNo = computed(() => new Map(
  orders.value.map((order) => [String(order?.orderNo || "").trim(), order]),
));
function financeTaskIssued(item) {
  if (props.kind === "payment") return true;
  return item?.phase === "handoff"
    || item?.status === "completed"
    || Boolean(item?.detail?.invoiceNo || item?.detail?.invoiceDate);
}

function financeTaskOrders(item) {
  const seen = new Set();
  const lines = props.kind === "payment"
    ? item?.allocations || []
    : (item?.orderSummaries?.length ? item.orderSummaries : item?.items || []);
  return lines.flatMap((line) => {
    const orderNo = String(line?.orderNo || "").trim();
    if (!orderNo || seen.has(orderNo)) return [];
    seen.add(orderNo);
    return [{ orderNo, order: orderByNo.value.get(orderNo) || null }];
  });
}

function crmFinanceNonOrderAmount(item) {
  if (props.kind === "payment") return numberValue(item?.remainingAmount);
  if (item?.nonOrderAmount !== undefined && item?.nonOrderAmount !== null) return numberValue(item.nonOrderAmount);
  const detailAmount = item?.detail?.nonOrderAmount;
  if (detailAmount !== undefined && detailAmount !== null) return numberValue(detailAmount);
  const mixedLineAmount = (item?.items || [])
    .filter((line) => line?.nonOrder === true || (!line?.orderNo && line?.note === "非订单金额"))
    .reduce((sum, line) => sum + numberValue(line?.amount), 0);
  if (mixedLineAmount) return mixedLineAmount;
  return item?.detail?.nonOrder === true ? numberValue(item?.amount) : 0;
}

function crmFinanceRowKey(item) {
  return String(props.kind === "payment" ? item?.receiptNo : item?.taskNo || "");
}

function crmFinanceStatusLabel(item) {
  if (props.kind === "payment") return item?.statusLabel || "已收款";
  return financeTaskIssued(item) ? "已开票" : "待开票";
}

function crmFinanceStatusClass(item) {
  if (props.kind === "invoice" && !financeTaskIssued(item)) return "is-pending";
  if (props.kind === "payment" && item?.status === "partial") return "is-processing";
  if (props.kind === "payment" && item?.status === "unclaimed") return "is-pending";
  return "is-complete";
}

function exportCrmFinanceList() {
  exportCsv(`${title.value}列表.csv`, [
    { label: "客户名称", value: (row) => row.customer },
    { label: "我司主体", value: financeTaskCompanyName },
    { label: "订单数", value: (row) => financeTaskOrders(row).length },
    { label: "非订单金额", value: crmFinanceNonOrderAmount },
    { label: `本次${title.value}金额`, value: (row) => row.amount },
    { label: props.kind === "payment" ? "凭证号" : "发票号", value: financeTaskReference },
    { label: props.kind === "payment" ? "登记时间" : "申请时间", value: financeTaskDate },
    { label: "状态", value: crmFinanceStatusLabel },
  ], crmVisibleTasks.value);
}

function orderCompanyName(order) {
  return String(
    order?.contract?.signingUnitProfile?.fullName
      || order?.contract?.signingUnit
      || order?.crmContract?.sellerName
      || order?.crmContract?.signingCompany
      || order?.orderMeta?.signingUnit
      || "",
  ).trim();
}

function companyEntityIdOf(entity) {
  return String(entity?.id || entity?.entityId || entity?.companyEntityId || "").trim();
}

const companyEntityOptions = computed(() => companyEntities.value.map((entity) => ({
  value: companyEntityIdOf(entity),
  label: String(entity?.companyName || entity?.fullName || "").trim(),
})).filter((option) => option.value && option.label));
const invoiceTypeOptions = computed(() => (values.value.invoice_types || []).map((value) => ({ value, label: value })));
const invoiceAttributeOptions = computed(() => (values.value.invoice_attributes || []).map((value) => ({ value, label: value })));
const paymentMethodOptions = computed(() => (values.value.payment_methods || []).map((value) => ({ value, label: value })));

function selectedCompanyEntity(id) {
  return companyEntities.value.find((entity) => companyEntityIdOf(entity) === String(id || "")) || null;
}

function companyEntitySnapshot(id) {
  const entity = selectedCompanyEntity(id);
  return entity ? { ...entity, companyName: entity.companyName || entity.fullName || "" } : {};
}

function companyBusinessValue(entity, key) {
  if (!entity) return "";
  const aliases = {
    fullName: ["companyName", "fullName"],
    taxNumber: ["taxNumber", "taxNo"],
    bankName: ["bankName", "bank"],
    bankAccount: ["bankAccount", "account"],
    businessAddress: ["address", "businessAddress"],
    businessPhone: ["phone", "businessPhone"],
  };
  return String((aliases[key] || [key]).map((field) => entity[field]).find(Boolean) || "").trim();
}

async function loadCompanyEntities() {
  if (companyEntitiesLoading.value || companyEntities.value.length) return;
  companyEntitiesLoading.value = true;
  companyEntitiesError.value = "";
  try {
    const response = await productionOrderApi.crmCompanyEntities();
    companyEntities.value = (Array.isArray(response?.items) ? response.items : [])
      .filter((entity) => companyEntityIdOf(entity) && String(entity?.companyName || entity?.fullName || "").trim());
  } catch (reason) {
    companyEntitiesError.value = reason instanceof Error ? reason.message : "CRM 我司主体读取失败";
  } finally {
    companyEntitiesLoading.value = false;
  }
}

function inferCompanyEntityId(detailedOrders) {
  const requested = detailedOrders.map((order) => String(
    order?.contract?.signingUnitProfile?.crmCompanyEntityId
      || order?.contract?.crmCompanyEntityId
      || "",
  ).trim()).filter(Boolean);
  if (requested.length && new Set(requested).size === 1) return requested[0];
  const names = detailedOrders.map(orderCompanyName).filter(Boolean);
  if (!names.length || new Set(names).size !== 1) return "";
  const name = names[0];
  return companyEntityIdOf(companyEntities.value.find((entity) => (
    String(entity?.companyName || entity?.fullName || "").trim() === name
  )));
}

function financeTaskCompanyName(item) {
  const explicit = String(
    item?.companyName
      || item?.detail?.companyName
      || item?.detail?.signingUnit
      || item?.detail?.companyEntity?.companyName
      || "",
  ).trim();
  if (explicit) return explicit;
  return [...new Set(financeTaskOrders(item).map(({ order }) => orderCompanyName(order)).filter(Boolean))].join("；");
}

function financeTaskReference(item) {
  if (props.kind === "payment") {
    return String(item?.receiptNo || item?.detail?.receiptNo || item?.detail?.paymentNo || "").trim();
  }
  return String(item?.invoiceNo || item?.detail?.invoiceNo || "").trim();
}

function financeTaskDate(item) {
  const value = String(
    props.kind === "payment"
      ? item?.receivedAt || item?.detail?.receivedAt || item?.executedAt || item?.requestedAt || ""
      : item?.invoiceDate || item?.detail?.invoiceDate || item?.executedAt || item?.requestedAt || "",
  ).trim();
  return value ? value.replace("T", " ").slice(0, 16) : "";
}

function financeTaskReferenceText(item) {
  return [financeTaskReference(item), financeTaskDate(item), item?.taskNo].filter(Boolean).join(" ");
}

const crmFinanceRows = computed(() => {
  const scopedOrderNo = handoffOrderNo.value.trim();
  return (props.kind === "payment" ? receipts.value : tasks.value).filter((item) => {
    if (["cancelled", "canceled", "void", "deleted", "已作废"].includes(String(item?.status || "").trim().toLocaleLowerCase())) return false;
    if (!scopedOrderNo) return true;
    const lines = props.kind === "payment"
      ? item?.allocations || []
      : (item?.orderSummaries?.length ? item.orderSummaries : item?.items || []);
    return lines.some((line) => String(line?.orderNo || "").trim() === scopedOrderNo);
  });
});

function financeRecordOrderAmount(item, orderNo) {
  const lines = props.kind === "payment"
    ? item?.allocations || []
    : (item?.orderSummaries?.length ? item.orderSummaries : item?.items || []);
  return lines
    .filter((line) => String(line?.orderNo || "").trim() === String(orderNo || "").trim())
    .reduce((sum, line) => {
      const amount = numberValue(line?.amount);
      return sum + (props.kind === "payment"
        ? Math.max(0, amount - numberValue(line?.refundedAmount))
        : amount);
    }, 0);
}

function orderFinanceTotal(order) {
  const productTotal = orderProducts(order).reduce((sum, product) => sum + numberValue(product?.amount), 0);
  return Math.max(0, productTotal || numberValue(order?.totalAmount));
}

function orderFinanceCompletionRemaining(order) {
  const products = orderProducts(order);
  if (!products.length) return orderFinanceTotal(order);
  const field = props.kind === "payment" ? "paymentRemainingAmount" : "invoiceRemainingAmount";
  const hasRemaining = products.some((product) => product?.[field] !== undefined && product?.[field] !== null);
  if (!hasRemaining) return orderFinanceTotal(order);
  return Math.max(0, products.reduce((sum, product) => sum + numberValue(product?.[field]), 0));
}

function financeRecordTime(item) {
  return String(
    props.kind === "payment"
      ? item?.receivedAt || item?.updatedAt || item?.createdAt || ""
      : item?.invoiceDate || item?.detail?.invoiceDate || item?.updatedAt || item?.requestedAt || item?.createdAt || "",
  ).trim();
}

function orderFinanceDate(order) {
  const value = String(
    order?.orderDate
      || order?.signedAt
      || order?.contract?.signingDate
      || order?.createdAt
      || "",
  ).trim();
  return value ? value.replace("T", " ").slice(0, 10) : "";
}

function orderFinanceCustomer(order) {
  return String(order?.customerName || order?.customer || order?.crmCustomerSnapshot?.name || "").trim();
}

function orderFinanceProject(order) {
  return String(order?.projectName || order?.title || order?.orderNo || "").trim();
}

const financeOrderRows = computed(() => orders.value
  .filter((order) => {
    if (order?.deleted || ["void", "cancelled", "canceled"].includes(String(order?.stage || "").trim().toLocaleLowerCase())) return false;
    const scopedOrderNo = handoffOrderNo.value.trim();
    return !scopedOrderNo || String(order?.orderNo || "").trim() === scopedOrderNo;
  })
  .map((order) => {
    const orderNo = String(order?.orderNo || "").trim();
    const total = orderFinanceTotal(order);
    let completedFromRecords = 0;
    let pending = 0;
    let latestRecord = null;
    let latestRecordAt = "";
    crmFinanceRows.value.forEach((record) => {
      const amount = financeRecordOrderAmount(record, orderNo);
      if (amount <= 0) return;
      if (props.kind === "invoice" && !financeTaskIssued(record)) pending += amount;
      else completedFromRecords += amount;
      const recordTime = financeRecordTime(record);
      if (!latestRecord || recordTime.localeCompare(latestRecordAt) > 0) {
        latestRecord = record;
        latestRecordAt = recordTime;
      }
    });
    const completedFromOrder = Math.max(0, total - orderFinanceCompletionRemaining(order));
    const completed = Math.min(total, Math.max(completedFromOrder, completedFromRecords));
    const outstanding = Math.max(0, total - completed);
    const pendingAmount = props.kind === "invoice" ? Math.min(outstanding, pending) : 0;
    const available = Math.max(0, outstanding - pendingAmount);
    const fullyCompleted = total > 0 && outstanding < 0.005;
    const status = fullyCompleted
      ? (props.kind === "payment" ? "已收完" : "已开完")
      : completed > 0
        ? (props.kind === "payment" ? "部分收款" : "部分开票")
        : pendingAmount > 0
          ? "申请中"
          : (props.kind === "payment" ? "待收款" : "待开票");
    return {
      order,
      orderNo,
      project: orderFinanceProject(order),
      customer: orderFinanceCustomer(order),
      company: orderCompanyName(order),
      orderDate: orderFinanceDate(order),
      total,
      pending: pendingAmount,
      completed,
      outstanding,
      ratio: total > 0 ? Math.min(100, Math.max(0, completed / total * 100)) : 0,
      status,
      fullyCompleted,
      available,
      latestRecord,
      latestRecordAt,
      canRegister: available >= 0.005 && (props.kind === "invoice" ? canCreateFinanceTask.value : canFinanceActions.value),
    };
  }));

const pendingFinanceOrders = computed(() => financeOrderRows.value.filter((row) => !row.fullyCompleted));
const completedFinanceOrders = computed(() => financeOrderRows.value.filter((row) => row.fullyCompleted));
const financeViewTabs = computed(() => [
  {
    id: "pending",
    label: props.kind === "payment" ? "待收款订单" : "待开票订单",
    count: pendingFinanceOrders.value.length,
    controls: `${props.kind}-finance-list-panel`,
  },
  {
    id: "completed",
    label: props.kind === "payment" ? "已收完订单" : "已开完订单",
    count: completedFinanceOrders.value.length,
    controls: `${props.kind}-finance-list-panel`,
  },
  {
    id: "ledger",
    label: `${title.value}流水`,
    count: crmFinanceRows.value.length,
    controls: `${props.kind}-finance-list-panel`,
  },
]);

const financeViewModel = computed({
  get: () => financeView.value,
  set: (value) => {
    financeView.value = ["pending", "completed", "ledger"].includes(String(value)) ? String(value) : "pending";
  },
});

function restoreFinanceViewFromUrl() {
  if (typeof window === "undefined") return;
  const value = new URLSearchParams(window.location.search).get(`${props.kind}-view`);
  financeView.value = ["pending", "completed", "ledger"].includes(String(value)) ? String(value) : "pending";
}

const activeFinanceViewTitle = computed(() => (
  financeViewTabs.value.find((view) => view.id === financeView.value)?.label || title.value
));

function financeOrderStatusClass(row) {
  if (row?.fullyCompleted) return "is-complete";
  if (numberValue(row?.completed) > 0) return "is-processing";
  return "is-pending";
}

const crmVisibleTasks = computed(() => {
  const customer = crmListFilters.customer.trim().toLocaleLowerCase();
  const company = crmListFilters.company.trim().toLocaleLowerCase();
  const reference = crmListFilters.reference.trim().toLocaleLowerCase();
  return crmFinanceRows.value.filter((item) => {
    if (customer && !String(item?.customer || "").toLocaleLowerCase().includes(customer)) return false;
    if (company && !financeTaskCompanyName(item).toLocaleLowerCase().includes(company)) return false;
    if (reference && !financeTaskReferenceText(item).toLocaleLowerCase().includes(reference)) return false;
    return true;
  });
});
const visibleFinanceOrders = computed(() => {
  const source = financeView.value === "completed" ? completedFinanceOrders.value : pendingFinanceOrders.value;
  const customer = crmListFilters.customer.trim().toLocaleLowerCase();
  const company = crmListFilters.company.trim().toLocaleLowerCase();
  const reference = crmListFilters.reference.trim().toLocaleLowerCase();
  return source.filter((item) => {
    if (customer && !item.customer.toLocaleLowerCase().includes(customer)) return false;
    if (company && !item.company.toLocaleLowerCase().includes(company)) return false;
    if (reference && ![item.project, item.orderNo, item.orderDate]
      .some((value) => String(value || "").toLocaleLowerCase().includes(reference))) return false;
    return true;
  });
});
const crmListRows = computed(() => financeView.value === "ledger" ? crmVisibleTasks.value : visibleFinanceOrders.value);
const crmListActiveFilterCount = computed(() => (
  Object.values(crmListFilters).filter((value) => String(value || "").trim()).length
));
const crmListTotalPages = computed(() => Math.max(1, Math.ceil(crmListRows.value.length / 20)));
const crmListSafePage = computed(() => Math.min(crmListPage.value, crmListTotalPages.value));
const crmListPagedTasks = computed(() => crmVisibleTasks.value.slice(
  (crmListSafePage.value - 1) * 20,
  crmListSafePage.value * 20,
));
const financeOrderPagedRows = computed(() => visibleFinanceOrders.value.slice(
  (crmListSafePage.value - 1) * 20,
  crmListSafePage.value * 20,
));

function crmListPageNumbers(total, current) {
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1);
  const pages = [1];
  if (current > 4) pages.push("...");
  const start = Math.max(2, current - 1);
  const end = Math.min(total - 1, current + 1);
  for (let page = start; page <= end; page += 1) pages.push(page);
  if (current < total - 3) pages.push("...");
  pages.push(total);
  return pages;
}

function resetCrmListFilters() {
  Object.assign(crmListFilters, { customer: "", company: "", reference: "" });
  crmListPage.value = 1;
}

function resetCrmListScroll() {
  void nextTick(() => {
    if (crmListScrollRef.value) crmListScrollRef.value.scrollTop = 0;
  });
}

function crmListDragStart(event) {
  if (event.button !== 0 || event.target.closest("input, button, a, select, textarea")) return;
  const container = event.currentTarget;
  crmListDragState = { container, startX: event.clientX, startY: event.clientY, scrollLeft: container.scrollLeft, scrollTop: container.scrollTop, dragged: false };
  container.dataset.dragged = "false";
}

function crmListDragMove(event) {
  if (!crmListDragState || crmListDragState.container !== event.currentTarget) return;
  const deltaX = event.clientX - crmListDragState.startX;
  const deltaY = event.clientY - crmListDragState.startY;
  if (Math.abs(deltaX) > 4 || Math.abs(deltaY) > 4) crmListDragState.dragged = true;
  if (!crmListDragState.dragged) return;
  event.preventDefault();
  crmListDragState.container.scrollLeft = crmListDragState.scrollLeft - deltaX;
  crmListDragState.container.scrollTop = crmListDragState.scrollTop - deltaY;
  crmListDragState.container.dataset.dragged = "true";
}

function crmListDragEnd(event) {
  if (!crmListDragState || crmListDragState.container !== event.currentTarget) return;
  const container = event.currentTarget;
  crmListDragState = null;
  window.setTimeout(() => { container.dataset.dragged = "false"; }, 80);
}

const financeDetailIsInvoice = computed(() => props.kind === "invoice");
const financeDetailIsPending = computed(() => (
  financeDetailIsInvoice.value
    ? Boolean(financeDetailTarget.value && !financeTaskIssued(financeDetailTarget.value))
    : false
));
const financeDetailCanEdit = computed(() => {
  if (!financeDetailTarget.value) return false;
  if (financeDetailIsInvoice.value) return financeDetailIsPending.value && canCreateFinanceTask.value;
  return canFinanceActions.value;
});
const financeDetailCanVoid = computed(() => {
  if (!financeDetailTarget.value) return false;
  if (financeDetailIsInvoice.value) return financeDetailIsPending.value && canCreateFinanceTask.value;
  return canFinanceActions.value;
});
const financeDetailAttachments = computed(() => (
  financeDetailTarget.value
    ? (financeDetailIsInvoice.value
      ? financeTaskAttachments(financeDetailTarget.value)
      : receiptAttachments(financeDetailTarget.value))
    : []
));
const financeDetailOrderLines = computed(() => {
  if (!financeDetailTarget.value) return [];
  const rows = financeDetailIsInvoice.value
    ? financeDetailTarget.value.items || []
    : financeDetailTarget.value.allocations || [];
  return rows.filter((row) => String(row?.orderNo || "").trim()).map((row) => ({
    ...row,
    order: orderByNo.value.get(String(row.orderNo || "").trim()) || null,
  }));
});
const financeDetailNonOrderAmount = computed(() => crmFinanceNonOrderAmount(financeDetailTarget.value));
const financeDetailTitle = computed(() => {
  const target = financeDetailTarget.value;
  if (!target) return `${title.value}详情`;
  return `${target.customer || title.value} · ${financeDetailMode.value === "issue" ? "开票登记" : `${title.value}详情`}`;
});
const financeDetailSubtitle = computed(() => {
  const target = financeDetailTarget.value;
  if (!target) return "";
  return `${target.taskNo || target.receiptNo || "-"} · ${crmFinanceStatusLabel(target)} · ¥${money(target.amount)}`;
});
const financeDetailCustomerSnapshot = computed(() => {
  const target = financeDetailTarget.value;
  const snapshot = target?.crmCustomerSnapshot && typeof target.crmCustomerSnapshot === "object"
    ? target.crmCustomerSnapshot
    : {};
  return { ...snapshot, name: snapshot.name || target?.customer || "" };
});
const financeDetailCompanySnapshot = computed(() => {
  const target = financeDetailTarget.value;
  const snapshot = target?.companyEntitySnapshot
    || target?.detail?.companyEntitySnapshot
    || target?.detail?.companyEntity
    || {};
  if (Object.keys(snapshot).length) return snapshot;
  const companyName = financeTaskCompanyName(target);
  return { companyName, fullName: companyName };
});
function isStoredFinanceEvidence(file) {
  if (!file || typeof file !== "object") return false;
  const id = String(file.id || file.attachmentId || "").trim();
  const url = String(file.url || file.downloadUrl || file.fileUrl || "").trim();
  return Boolean(id && /\/finance-attachments\//.test(url));
}

const financeDetailHasIssueEvidence = computed(() => {
  // Reading the reactive text makes the computed value refresh when the upload
  // component adds/removes a File; filenames alone are never accepted as proof.
  const hasPendingNames = Boolean(executionForm.attachmentsText.trim());
  const selectedFiles = hasPendingNames ? issueAttachmentField.value?.selectedFiles?.() || [] : [];
  const hasPendingFile = selectedFiles.some((file) => (
    typeof File !== "undefined" && file instanceof File
  ));
  return hasPendingFile || financeDetailAttachments.value.some(isStoredFinanceEvidence);
});

function formatFinanceTime(value) {
  const text = String(value || "").trim();
  if (!text) return "-";
  const date = new Date(text);
  return Number.isNaN(date.getTime()) ? text.replace("T", " ") : date.toLocaleString("zh-CN", { hour12: false });
}

function financeDateTimeInput(value) {
  const text = String(value || "").trim();
  if (!text) return "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return `${text}T00:00`;
  return text.slice(0, 16);
}

function financeDetailProductName(line) {
  if (!line?.productNo) return "按订单分配";
  const product = (line?.order?.products || []).find((item) => String(item.productNo) === String(line.productNo));
  return product?.name || product?.productName || line.productNo;
}

function resetFinanceDetailForm(item) {
  Object.assign(financeDetailForm, {
    invoiceType: item?.invoiceType || "电子发票",
    invoiceAttribute: item?.invoiceAttribute || "材料费",
    paymentMethod: item?.paymentMethod || "银行转账",
    receivedAt: financeDateTimeInput(item?.receivedAt),
    bankReference: item?.bankReference || "",
    note: item?.note || "",
    attachmentsText: "",
  });
}

function financeDraftLines() {
  return taskOrderItems.value.map((line) => ({
    orderNo: String(line.orderNo || ""),
    productNo: String(line.productNo || ""),
    amount: numberValue(line.amount),
  }));
}

function financeBusinessDraftChanges() {
  if (!financeCustomerBusinessEditing.value) return null;
  const current = Object.fromEntries(financeCustomerBusinessFields.map((field) => [field.key, financeCustomerBusinessDraft[field.key]]));
  const saved = Object.fromEntries(financeCustomerBusinessFields.map((field) => [field.key, financeCustomerBusinessInfo[field.key]]));
  return JSON.stringify(current) === JSON.stringify(saved) ? null : current;
}

function financeDraftSnapshot(scope) {
  if (scope === "create") {
    return JSON.stringify({
      customerId: crmCustomerId(selectedTaskCrmCustomer.value),
      companyEntityId: String(taskForm.companyEntityId || ""),
      orders: financeDraftLines(),
      nonOrderAmount: numberValue(taskForm.nonOrderAmount),
      invoiceType: taskForm.invoiceType,
      invoiceAttribute: taskForm.invoiceAttribute,
      directIssue: taskForm.directIssue,
      invoiceNo: taskForm.invoiceNo,
      operationDate: taskForm.operationDate,
      note: taskForm.note,
      attachments: taskForm.attachmentsText,
      customerBusinessDraft: financeBusinessDraftChanges(),
    });
  }
  if (scope === "receipt") {
    return JSON.stringify({
      customerId: crmCustomerId(selectedReceiptCrmCustomer.value),
      companyEntityId: String(receiptForm.companyEntityId || ""),
      orders: financeDraftLines(),
      nonOrderAmount: numberValue(receiptForm.nonOrderAmount),
      paymentMethod: receiptForm.paymentMethod,
      receivedAt: receiptForm.receivedAt,
      receiptNo: receiptForm.receiptNo,
      bankReference: receiptForm.bankReference,
      note: receiptForm.note,
      attachments: receiptForm.attachmentsText,
      customerBusinessDraft: financeBusinessDraftChanges(),
    });
  }
  if (scope === "issue") {
    return JSON.stringify({
      invoiceNo: executionForm.invoiceNo,
      invoiceDate: executionForm.invoiceDate,
      invoiceType: executionForm.invoiceType,
      invoiceAttribute: executionForm.invoiceAttribute,
      note: executionForm.note,
      attachments: executionForm.attachmentsText,
    });
  }
  const invoice = financeDetailIsInvoice.value;
  return JSON.stringify({
    customerId: crmCustomerId(invoice ? selectedTaskCrmCustomer.value : selectedReceiptCrmCustomer.value),
    companyEntityId: String((invoice ? taskForm.companyEntityId : receiptForm.companyEntityId) || ""),
    orders: financeDraftLines(),
    nonOrderAmount: numberValue(invoice ? taskForm.nonOrderAmount : receiptForm.nonOrderAmount),
    invoiceType: invoice ? financeDetailForm.invoiceType : "",
    invoiceAttribute: invoice ? financeDetailForm.invoiceAttribute : "",
    paymentMethod: invoice ? "" : financeDetailForm.paymentMethod,
    receivedAt: invoice ? "" : financeDetailForm.receivedAt,
    bankReference: invoice ? "" : financeDetailForm.bankReference,
    note: financeDetailForm.note,
    attachments: financeDetailForm.attachmentsText,
    customerBusinessDraft: financeBusinessDraftChanges(),
  });
}

function setFinanceDraftBaseline(scope) {
  const snapshot = financeDraftSnapshot(scope);
  if (scope === "create") createDraftBaseline.value = snapshot;
  else if (scope === "receipt") receiptDraftBaseline.value = snapshot;
  else detailDraftBaseline.value = snapshot;
}

function financeDraftChanged(scope) {
  const baseline = scope === "create"
    ? createDraftBaseline.value
    : scope === "receipt"
      ? receiptDraftBaseline.value
      : detailDraftBaseline.value;
  return Boolean(baseline && baseline !== financeDraftSnapshot(scope));
}

function financeHasPendingChanges() {
  const detailScope = financeDetailMode.value === "issue" ? "issue" : "detail";
  return Boolean(
    busy.value
    || (createOpen.value && financeDraftChanged("create"))
    || (receiptOpen.value && financeDraftChanged("receipt"))
    || (financeDetailTarget.value && financeDetailMode.value !== "view" && financeDraftChanged(detailScope))
  );
}

useUnsavedChangesGuard(financeHasPendingChanges, {
  message: `当前${title.value}操作尚未保存，离开后本次修改不会保留。`,
});

const financeDiscardMessage = computed(() => {
  if (pendingFinanceDiscardAction.value === "create") return "当前开票申请还有未保存内容，离开后本次修改不会保留。";
  if (pendingFinanceDiscardAction.value === "receipt") return "当前收款记录还有未保存内容，离开后本次修改不会保留。";
  if (financeDetailMode.value === "issue") return "当前开票登记还有未保存内容，离开后本次修改不会保留。";
  return `当前${title.value}记录还有未保存内容，离开后本次修改不会保留。`;
});

function askToDiscard(action) {
  pendingFinanceDiscardAction.value = action;
  financeDiscardConfirmOpen.value = true;
}

function cancelFinanceDiscard() {
  financeDiscardConfirmOpen.value = false;
  pendingFinanceDiscardAction.value = "";
}

function finalizeCreateClose() {
  taskAttachmentField.value?.clearSelectedFiles?.();
  createOpen.value = false;
  createDraftBaseline.value = "";
  resetTaskMode("order");
}

function requestCreateClose() {
  if (busy.value) return;
  if (financeDraftChanged("create")) askToDiscard("create");
  else finalizeCreateClose();
}

function finalizeReceiptClose() {
  receiptAttachmentField.value?.clearSelectedFiles?.();
  receiptOpen.value = false;
  receiptDraftBaseline.value = "";
  selectedReceiptCrmCustomer.value = null;
  resetTaskMode("order");
}

function requestReceiptClose() {
  if (busy.value) return;
  if (financeDraftChanged("receipt")) askToDiscard("receipt");
  else finalizeReceiptClose();
}

function resetFinanceDetailMode() {
  detailAttachmentField.value?.clearSelectedFiles?.();
  issueAttachmentField.value?.clearSelectedFiles?.();
  resetFinanceDetailForm(financeDetailTarget.value);
  financeDetailMode.value = "view";
  financeDetailError.value = "";
  executionForm.attachmentsText = "";
  detailDraftBaseline.value = "";
  financeCustomerBusinessEditing.value = false;
}

function finalizeFinanceDetailClose() {
  resetFinanceDetailMode();
  financeDetailTarget.value = null;
  financeVoidConfirmOpen.value = false;
}

function confirmFinanceDiscard() {
  const action = pendingFinanceDiscardAction.value;
  financeDiscardConfirmOpen.value = false;
  pendingFinanceDiscardAction.value = "";
  if (action === "create") finalizeCreateClose();
  else if (action === "receipt") finalizeReceiptClose();
  else if (action === "detail-mode") resetFinanceDetailMode();
  else if (action === "detail-close") finalizeFinanceDetailClose();
}

function openFinanceDetail(event, item) {
  const scroll = event?.currentTarget?.closest?.(".crm-finance-list-scroll");
  if (scroll?.dataset.dragged === "true") return;
  financeDetailTarget.value = item;
  financeDetailMode.value = "view";
  financeDetailError.value = "";
  financeVoidConfirmOpen.value = false;
  financeDiscardConfirmOpen.value = false;
  pendingFinanceDiscardAction.value = "";
  detailDraftBaseline.value = "";
  resetFinanceDetailForm(item);
  void loadCompanyEntities();
}

function closeFinanceDetail() {
  if (busy.value) return;
  const scope = financeDetailMode.value === "issue" ? "issue" : "detail";
  if (financeDetailMode.value !== "view" && financeDraftChanged(scope)) {
    askToDiscard("detail-close");
    return;
  }
  finalizeFinanceDetailClose();
}

async function beginFinanceDetailEdit() {
  if (!financeDetailCanEdit.value) return;
  const target = financeDetailTarget.value;
  resetFinanceDetailForm(target);
  financeDetailMode.value = "edit";
  financeDetailError.value = "";
  financeVoidConfirmOpen.value = false;
  const customer = normalizeCrmCustomer({
    ...(target.crmCustomerSnapshot || {}),
    id: target.crmCustomerId || target.crmCustomerSnapshot?.id || target.crmCustomerSnapshot?.customerId || "",
    customerId: target.crmCustomerId || target.crmCustomerSnapshot?.customerId || target.crmCustomerSnapshot?.id || "",
    name: target.customer || target.crmCustomerSnapshot?.name || "",
  });
  if (financeDetailIsInvoice.value) {
    selectedTaskCrmCustomer.value = customer;
    taskForm.customer = target.customer || customer?.name || "";
    taskForm.companyEntityId = String(target.companyEntityId || target.detail?.companyEntityId || "");
    taskForm.nonOrderAmount = financeDetailNonOrderAmount.value;
    taskForm.invoiceType = target.invoiceType || "电子发票";
    taskForm.invoiceAttribute = target.invoiceAttribute || "材料费";
    taskForm.note = target.note || "";
  } else {
    selectedReceiptCrmCustomer.value = customer;
    receiptForm.customer = target.customer || customer?.name || "";
    receiptForm.companyEntityId = String(target.companyEntityId || target.detail?.companyEntityId || "");
    receiptForm.nonOrderAmount = financeDetailNonOrderAmount.value;
    receiptForm.amount = numberValue(target.amount);
    receiptForm.paymentMethod = target.paymentMethod || "银行转账";
    receiptForm.receivedAt = financeDateTimeInput(target.receivedAt);
    receiptForm.bankReference = target.bankReference || "";
    receiptForm.note = target.note || "";
  }
  const rows = financeDetailIsInvoice.value ? target.items || [] : target.allocations || [];
  taskOrderItems.value = rows.filter((row) => String(row?.orderNo || "").trim()).map((row) => {
    const order = orderByNo.value.get(String(row.orderNo)) || { orderNo: row.orderNo, products: [] };
    return {
      orderNo: row.orderNo,
      customer: order.customer || target.customer || "",
      projectName: order.projectName || order.title || "",
      productNo: row.productNo || "",
      amount: numberValue(row.amount),
      order,
      products: Array.isArray(order.products) ? order.products : [],
    };
  });
  selectedOrder.value = taskOrderItems.value[0]?.order || null;
  syncFinanceCustomerBusinessInfo(customer);
  if (customer) void loadFinanceCustomerDetail(customer);
  syncTaskOrderTotal();
  let automaticBaseline = financeDraftSnapshot("detail");
  detailDraftBaseline.value = automaticBaseline;

  await loadCompanyEntities();
  const companyName = financeTaskCompanyName(target);
  const targetForm = financeDetailIsInvoice.value ? taskForm : receiptForm;
  if (!targetForm.companyEntityId && companyName) {
    const unchanged = financeDraftSnapshot("detail") === automaticBaseline;
    targetForm.companyEntityId = companyEntityIdOf(companyEntities.value.find((entity) => (
      String(entity?.companyName || entity?.fullName || "").trim() === companyName
    )));
    if (unchanged) {
      automaticBaseline = financeDraftSnapshot("detail");
      detailDraftBaseline.value = automaticBaseline;
    }
  }
  const hydrated = await Promise.all(rows.filter((row) => String(row?.orderNo || "").trim()).map(async (row) => {
    const summary = orderByNo.value.get(String(row.orderNo)) || { orderNo: row.orderNo };
    const order = await hydrateFinanceOrder(summary);
    return {
      orderNo: row.orderNo,
      customer: order.customer || target.customer || "",
      projectName: order.projectName || order.title || "",
      productNo: row.productNo || "",
      amount: numberValue(row.amount),
      order,
      products: Array.isArray(order.products) ? order.products : [],
    };
  }));
  const hydratedByOrderNo = new Map(hydrated.map((line) => [String(line.orderNo), line]));
  taskOrderItems.value = taskOrderItems.value.map((line) => {
    const hydratedLine = hydratedByOrderNo.get(String(line.orderNo));
    return hydratedLine
      ? { ...line, order: hydratedLine.order, products: hydratedLine.products, customer: hydratedLine.customer, projectName: hydratedLine.projectName }
      : line;
  });
  selectedOrder.value = taskOrderItems.value[0]?.order || null;
  syncTaskOrderTotal();
}

function cancelFinanceDetailMode() {
  const scope = financeDetailMode.value === "issue" ? "issue" : "detail";
  if (financeDraftChanged(scope)) {
    askToDiscard("detail-mode");
    return;
  }
  resetFinanceDetailMode();
}

function beginFinanceIssue() {
  const item = financeDetailTarget.value;
  if (!item || !financeDetailIsPending.value || !canFinanceActions.value) return;
  executionForm.invoiceNo = String(item?.detail?.invoiceNo || "");
  executionForm.invoiceDate = new Date().toISOString().slice(0, 10);
  executionForm.invoiceType = item.invoiceType || "电子发票";
  executionForm.invoiceAttribute = item.invoiceAttribute || "材料费";
  executionForm.attachmentsText = "";
  executionForm.note = item.note || "";
  financeDetailMode.value = "issue";
  financeDetailError.value = "";
  financeVoidConfirmOpen.value = false;
  setFinanceDraftBaseline("issue");
}

async function uploadSelectedFinanceFiles(ownerType, ownerId, field) {
  const files = field?.selectedFiles?.() || [];
  for (const file of files) {
    await productionOrderApi.uploadFinanceAttachment({ ownerType, ownerId, file });
  }
  return files.length;
}

async function saveFinanceDetail() {
  const target = financeDetailTarget.value;
  if (!target || financeDetailMode.value !== "edit" || busy.value) return;
  busy.value = true;
  financeDetailError.value = "";
  try {
    const selectedCustomer = financeDetailIsInvoice.value ? selectedTaskCrmCustomer.value : selectedReceiptCrmCustomer.value;
    const crmCustomerSnapshot = buildCrmCustomerSnapshot(selectedCustomer);
    const crmId = crmCustomerId(crmCustomerSnapshot);
    const targetForm = financeDetailIsInvoice.value ? taskForm : receiptForm;
    if (!crmId) throw new Error("请选择 CRM 客户");
    if (!String(crmCustomerSnapshot.fullName || "").trim()) throw new Error("请补全客户全称");
    if (!targetForm.companyEntityId) throw new Error("请选择我司主体");
    if (!taskOrderItems.value.length && numberValue(targetForm.nonOrderAmount) <= 0) {
      throw new Error("请至少选择一行订单或填写非订单金额");
    }
    const allocations = taskOrderItems.value.map((line) => ({
      orderNo: line.orderNo,
      productNo: line.productNo || "",
      amount: numberValue(line.amount),
    }));
    const response = financeDetailIsInvoice.value
      ? await productionOrderApi.updateFinanceTask(target.taskNo, {
          updatedAt: target.updatedAt || "",
          customer: selectedCustomer?.name || target.customer,
          crmCustomerId: crmId,
          crmCustomerSnapshot,
          companyEntityId: taskForm.companyEntityId,
          companyEntitySnapshot: companyEntitySnapshot(taskForm.companyEntityId),
          items: allocations,
          nonOrderAmount: numberValue(taskForm.nonOrderAmount),
          amount: numberValue(taskForm.amount),
          invoiceType: financeDetailForm.invoiceType,
          invoiceAttribute: financeDetailForm.invoiceAttribute,
          note: financeDetailForm.note,
        })
      : await productionOrderApi.updateReceipt(target.receiptNo, {
          updatedAt: target.updatedAt || "",
          customer: selectedCustomer?.name || target.customer,
          crmCustomerId: crmId,
          crmCustomerSnapshot,
          companyEntityId: receiptForm.companyEntityId,
          companyEntitySnapshot: companyEntitySnapshot(receiptForm.companyEntityId),
          amount: numberValue(receiptForm.amount),
          allocations,
          paymentMethod: financeDetailForm.paymentMethod,
          receivedAt: financeDetailForm.receivedAt,
          bankReference: financeDetailForm.bankReference,
          note: financeDetailForm.note,
        });
    const saved = response?.item || target;
    financeDetailTarget.value = saved;
    const ownerType = financeDetailIsInvoice.value ? "finance_task" : "payment_receipt";
    const ownerId = financeDetailIsInvoice.value ? saved.taskNo : saved.receiptNo;
    await uploadSelectedFinanceFiles(ownerType, ownerId, detailAttachmentField.value);
    detailAttachmentField.value?.clearSelectedFiles?.();
    financeDetailMode.value = "view";
    detailDraftBaseline.value = "";
    await load();
    financeDetailTarget.value = (financeDetailIsInvoice.value ? tasks.value : receipts.value)
      .find((item) => crmFinanceRowKey(item) === crmFinanceRowKey(saved)) || saved;
  } catch (reason) {
    financeDetailError.value = reason instanceof Error ? reason.message : `${title.value}记录保存失败`;
  } finally {
    busy.value = false;
  }
}

async function voidFinanceDetail() {
  const target = financeDetailTarget.value;
  if (!target || !financeDetailCanVoid.value || busy.value) return;
  busy.value = true;
  financeDetailError.value = "";
  try {
    if (financeDetailIsInvoice.value) {
      await productionOrderApi.voidFinanceTask(target.taskNo, { note: financeDetailForm.note || "作废" });
    } else {
      await productionOrderApi.deleteReceipt(target.receiptNo);
    }
    financeDetailTarget.value = null;
    financeDetailMode.value = "view";
    financeDetailError.value = "";
    await load();
  } catch (reason) {
    financeDetailError.value = reason instanceof Error ? reason.message : `${title.value}记录作废失败`;
  } finally {
    busy.value = false;
    financeVoidConfirmOpen.value = false;
  }
}

function financeReservationExcludedTaskNo() {
  return financeDetailIsInvoice.value && financeDetailMode.value === "edit"
    ? String(financeDetailTarget.value?.taskNo || "")
    : "";
}

function activeInvoiceReservation(orderNo, { productNo = "", allScopes = false } = {}) {
  if (props.kind !== "invoice" || !orderNo) return 0;
  const excludedTaskNo = financeReservationExcludedTaskNo();
  return tasks.value.reduce((total, task) => {
    if (String(task?.taskNo || "") === excludedTaskNo) return total;
    if (!["pending", "processing", "completed"].includes(String(task?.status || ""))) return total;
    return total + (task.items || []).reduce((taskTotal, item) => {
      if (String(item?.orderNo || "") !== String(orderNo)) return taskTotal;
      if (!allScopes && String(item?.productNo || "") !== String(productNo || "")) return taskTotal;
      return taskTotal + Math.max(0, numberValue(item?.amount) - numberValue(item?.completedAmount));
    }, 0);
  }, 0);
}

function productCompletedRemaining(product) {
  return numberValue(
    props.kind === "invoice"
      ? product?.invoiceRemainingAmount
      : product?.paymentRemainingAmount,
  );
}

function orderCompletedRemaining(order) {
  const products = Array.isArray(order?.products) ? order.products : [];
  if (products.length) return products.reduce((sum, product) => sum + productCompletedRemaining(product), 0);
  return numberValue(order?.totalAmount);
}

function orderFinanceRemaining(order) {
  const available = orderCompletedRemaining(order) - activeInvoiceReservation(order?.orderNo, { allScopes: true });
  return Math.max(0, available);
}

function productFinanceRemaining(product, order) {
  const productAvailable = productCompletedRemaining(product) - activeInvoiceReservation(order?.orderNo, {
    productNo: product?.productNo,
  });
  return Math.max(0, Math.min(productAvailable, orderFinanceRemaining(order)));
}

function taskOrderProductOptions(line) {
  return (line?.products || []).map((product) => ({
    value: String(product?.productNo || ""),
    label: `${product?.productNo || "未编号"} · ${product?.name || product?.productName || "未命名产品"} · 可申请 ¥${money(productFinanceRemaining(product, line?.order))}`,
  })).filter((option) => option.value);
}

function syncTaskOrderTotal() {
  const orderAmount = taskOrderItems.value.reduce((sum, line) => sum + numberValue(line.amount), 0);
  if (financeUsesReceiptForm.value) {
    receiptForm.amount = orderAmount + numberValue(receiptForm.nonOrderAmount);
    taskForm.amount = receiptForm.amount;
  } else {
    taskForm.amount = orderAmount + numberValue(taskForm.nonOrderAmount);
  }
  const first = taskOrderItems.value[0];
  taskForm.orderNo = first?.orderNo || "";
  taskForm.productNo = first?.productNo || "";
}

function syncNonOrderFinanceAmount() {
  if (financeUsesReceiptForm.value) taskForm.nonOrderAmount = numberValue(receiptForm.nonOrderAmount);
  syncTaskOrderTotal();
}

function updateTaskOrderProduct(line) {
  const product = (line?.products || []).find((item) => String(item?.productNo || "") === String(line?.productNo || ""));
  line.amount = product ? productFinanceRemaining(product, line?.order) : orderFinanceRemaining(line?.order);
  syncTaskOrderTotal();
}

function removeTaskOrderLine(orderNo) {
  taskOrderItems.value = taskOrderItems.value.filter((line) => line.orderNo !== orderNo);
  const firstOrder = taskOrderItems.value[0]?.order || null;
  selectedOrder.value = firstOrder;
  if (firstOrder) {
    selectedTaskCrmCustomer.value = firstOrder.orderType === "internal" ? null : crmCustomerFromRecord(firstOrder);
    selectedReceiptCrmCustomer.value = financeUsesReceiptForm.value ? selectedTaskCrmCustomer.value : selectedReceiptCrmCustomer.value;
    taskForm.customer = firstOrder.customer || "";
    if (financeUsesReceiptForm.value) receiptForm.customer = taskForm.customer;
  }
  syncTaskOrderTotal();
}

const orderPickerOptions = computed(() => {
  const query = orderPickerQuery.value.trim().toLocaleLowerCase();
  const currentCustomerId = crmCustomerId(
    financeUsesReceiptForm.value ? selectedReceiptCrmCustomer.value : selectedTaskCrmCustomer.value,
  );
  return createOrderOptions.value.filter((order) => {
    if (order?.deleted || order?.stage === "void") return false;
    if (currentCustomerId && recordCrmCustomerId(order) !== currentCustomerId) return false;
    if (!query) return true;
    return [order?.orderNo, order?.customer, order?.projectName, order?.title, orderCompanyName(order)]
      .some((value) => String(value || "").toLocaleLowerCase().includes(query));
  });
});

function openOrderPicker() {
  orderPickerQuery.value = "";
  orderPickerSelectedNos.value = taskOrderItems.value.map((line) => line.orderNo);
  orderPickerOpen.value = true;
}

function toggleOrderPickerSelection(orderNo) {
  const selected = new Set(orderPickerSelectedNos.value);
  if (selected.has(orderNo)) selected.delete(orderNo);
  else selected.add(orderNo);
  orderPickerSelectedNos.value = [...selected];
}

async function hydrateFinanceOrder(order) {
  if (Array.isArray(order?.products)) return order;
  const response = await productionOrderApi.order(order.orderNo);
  const detailed = response.item;
  const index = orders.value.findIndex((item) => item.orderNo === detailed.orderNo);
  if (index >= 0) orders.value.splice(index, 1, detailed);
  else orders.value.push(detailed);
  return detailed;
}

async function confirmOrderPicker() {
  if (!orderPickerSelectedNos.value.length) {
    error.value = "请至少选择一行订单";
    return;
  }
  orderPickerBusy.value = true;
  error.value = "";
  try {
    const detailedOrders = await Promise.all(orderPickerSelectedNos.value.map(async (orderNo) => {
      const order = orderByNo.value.get(orderNo);
      if (!order) throw new Error(`订单 ${orderNo} 已不在可选范围内`);
      return hydrateFinanceOrder(order);
    }));
    const internalFlags = new Set(detailedOrders.map((order) => order?.orderType === "internal"));
    const customerIds = new Set(detailedOrders.map(recordCrmCustomerId).filter(Boolean));
    if (internalFlags.size > 1) throw new Error("内部订单与客户订单不能合并到同一笔财务记录");
    if (!internalFlags.has(true) && customerIds.size !== 1) throw new Error("一笔财务记录只能选择同一个 CRM 客户的订单");
    const existing = new Map(taskOrderItems.value.map((line) => [line.orderNo, line]));
    taskOrderItems.value = detailedOrders.map((order) => {
      const current = existing.get(order.orderNo);
      return {
        orderNo: order.orderNo,
        customer: order.customer || "",
        projectName: order.projectName || order.title || "",
        productNo: current?.productNo || "",
        amount: current?.amount ?? orderFinanceRemaining(order),
        order,
        products: Array.isArray(order.products) ? order.products : [],
      };
    });
    selectedOrder.value = detailedOrders[0] || null;
    selectedTaskCrmCustomer.value = detailedOrders[0]?.orderType === "internal" ? null : crmCustomerFromRecord(detailedOrders[0]);
    taskForm.customer = selectedTaskCrmCustomer.value?.name || detailedOrders[0]?.customer || "";
    const inferredCompanyId = inferCompanyEntityId(detailedOrders);
    if (inferredCompanyId) taskForm.companyEntityId = inferredCompanyId;
    if (financeUsesReceiptForm.value) {
      selectedReceiptCrmCustomer.value = selectedTaskCrmCustomer.value;
      receiptForm.customer = taskForm.customer;
      if (inferredCompanyId) receiptForm.companyEntityId = inferredCompanyId;
    }
    void loadFinanceCustomerDetail(financeUsesReceiptForm.value ? selectedReceiptCrmCustomer.value : selectedTaskCrmCustomer.value);
    syncTaskOrderTotal();
    orderPickerOpen.value = false;
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "订单加载失败";
  } finally {
    orderPickerBusy.value = false;
  }
}
const orderSelectionLocked = computed(
  () => !financeDetailTarget.value && taskForm.mode === "order" && Boolean(handoffOrderNo.value.trim()),
);
function recordCrmCustomerId(record) {
  return String(
    record?.crmCustomerId
      || record?.crmCustomerSnapshot?.id
      || record?.crmCustomerSnapshot?.customerId
      || record?.crmCustomer?.id
      || record?.crmCustomer?.customerId
      || "",
  ).trim();
}
function chooseStatisticsYear(year) {
  stats.dateFrom = year ? `${year}-01-01` : "";
  stats.dateTo = year ? `${year}-12-31` : "";
  syncStatsToUrl();
  load();
}
function clearStatisticsYear() {
  stats.year = "";
  syncStatsToUrl();
  // Date fields are edited directly in the CRM-style statistics toolbar.
  // Refresh immediately so the result table never shows the previous year
  // while the URL already represents the new range.
  load();
}

function lines(value) {
  return value
    .split("\n")
    .map((item) => item.trim())
    .filter(Boolean);
}
function resetTaskMode(mode) {
  const now = new Date();
  taskForm.mode = mode;
  taskOrderItems.value = [];
  orderPickerOpen.value = false;
  orderPickerSelectedNos.value = [];
  orderPickerQuery.value = "";
  nonOrderCatalogOpen.value = false;
  nonOrderEntryOpen.value = false;
  nonOrderCatalogQuery.value = "";
  nonOrderCatalogCategory.value = "";
  nonOrderCatalogError.value = "";
  taskForm.orderNo = "";
  taskForm.productNo = "";
  taskForm.customer = "";
  taskForm.companyEntityId = "";
  taskForm.nonOrderAmount = 0;
  taskForm.ownerId = "";
  taskForm.owner = "";
  taskForm.amount = 0;
  taskForm.title = "";
  taskForm.payer = "";
  taskForm.invoiceNo = "";
  taskForm.receiptNo = "";
  taskForm.businessDate = now.toISOString().slice(0, 10);
  taskForm.operationDate = now.toISOString().slice(0, 10);
  taskForm.invoiceType = "电子发票";
  taskForm.invoiceAttribute = "材料费";
  taskForm.paymentAttribute = "材料费";
  taskForm.paymentMethod = "银行转账";
  taskForm.directIssue = false;
  taskForm.signRecord = "";
  taskForm.processFilesText = "";
  taskForm.signFilesText = "";
  taskForm.attachmentsText = "";
  taskForm.note = "";
  selectedOrder.value = null;
  selectedTaskCrmCustomer.value = null;
  syncFinanceCustomerBusinessInfo(null);
  taskForm.nonOrderItems =
    mode === "non_order"
      ? [
          {
            category: "",
            name: "",
            code: "",
            quantity: 1,
            unit: "件",
            unitPrice: 0,
            amount: 0,
            taxRate: 13,
            note: "",
            source: "手工输入",
          },
        ]
      : [];
}

function handleTaskCrmCustomerSelect(value) {
  selectedTaskCrmCustomer.value = normalizeCrmCustomer(value);
  const selectedId = crmCustomerId(selectedTaskCrmCustomer.value);
  if (taskOrderItems.value.some((line) => recordCrmCustomerId(line.order) !== selectedId)) {
    taskOrderItems.value = [];
    selectedOrder.value = null;
    syncTaskOrderTotal();
  }
  taskForm.customer = selectedTaskCrmCustomer.value?.name || "";
  if (selectedTaskCrmCustomer.value?.name && props.kind === "invoice" && !taskForm.title) {
    taskForm.title = selectedTaskCrmCustomer.value.name;
  }
  if (selectedTaskCrmCustomer.value?.name && props.kind === "payment" && !taskForm.payer) {
    taskForm.payer = selectedTaskCrmCustomer.value.name;
  }
  void loadFinanceCustomerDetail(selectedTaskCrmCustomer.value);
}

function handleReceiptCrmCustomerSelect(value) {
  selectedReceiptCrmCustomer.value = normalizeCrmCustomer(value);
  const selectedId = crmCustomerId(selectedReceiptCrmCustomer.value);
  if (taskOrderItems.value.some((line) => recordCrmCustomerId(line.order) !== selectedId)) {
    taskOrderItems.value = [];
    selectedOrder.value = null;
    syncTaskOrderTotal();
  }
  receiptForm.customer = selectedReceiptCrmCustomer.value?.name || "";
  void loadFinanceCustomerDetail(selectedReceiptCrmCustomer.value);
}

function customerBusinessInfoFrom(customer) {
  return {
    fullName: String(customer?.fullName || "").trim(),
    taxNumber: String(customer?.taxNumber || "").trim(),
    bankName: String(customer?.bankName || "").trim(),
    bankAccount: String(customer?.bankAccount || "").trim(),
    businessAddress: String(customer?.businessAddress || customer?.address || "").trim(),
    businessPhone: String(customer?.businessPhone || customer?.phone || "").trim(),
  };
}

function syncFinanceCustomerBusinessInfo(customer) {
  const info = customerBusinessInfoFrom(customer);
  Object.assign(financeCustomerBusinessInfo, info);
  Object.assign(financeCustomerBusinessDraft, info);
  financeCustomerBusinessEditing.value = false;
  financeCustomerBusinessError.value = "";
}

function activeFinanceCustomer() {
  return financeUsesReceiptForm.value ? selectedReceiptCrmCustomer.value : selectedTaskCrmCustomer.value;
}

async function loadFinanceCustomerDetail(customer) {
  const normalized = normalizeCrmCustomer(customer);
  const customerId = crmCustomerId(normalized);
  if (!customerId) {
    syncFinanceCustomerBusinessInfo(null);
    return;
  }
  financeCustomerBusinessLoading.value = true;
  financeCustomerBusinessError.value = "";
  try {
    const response = await productionOrderApi.crmCustomer(customerId);
    if (crmCustomerId(activeFinanceCustomer()) !== customerId) return;
    const detail = normalizeCrmCustomer(response?.item || response);
    if (!detail) throw new Error("CRM 客户详情格式不正确");
    if (financeUsesReceiptForm.value) {
      selectedReceiptCrmCustomer.value = normalizeCrmCustomer({ ...normalized, ...detail });
      receiptForm.customer = selectedReceiptCrmCustomer.value?.name || receiptForm.customer;
    } else {
      selectedTaskCrmCustomer.value = normalizeCrmCustomer({ ...normalized, ...detail });
      taskForm.customer = selectedTaskCrmCustomer.value?.name || taskForm.customer;
    }
    syncFinanceCustomerBusinessInfo(activeFinanceCustomer());
  } catch (reason) {
    financeCustomerBusinessError.value = reason instanceof Error ? reason.message : "客户工商信息读取失败";
  } finally {
    financeCustomerBusinessLoading.value = false;
  }
}

function beginFinanceCustomerBusinessEdit() {
  const customer = activeFinanceCustomer();
  if (!customer || customer.canEdit !== true || financeCustomerBusinessLoading.value) return;
  Object.assign(financeCustomerBusinessDraft, financeCustomerBusinessInfo);
  financeCustomerBusinessEditing.value = true;
  financeCustomerBusinessError.value = "";
}

function cancelFinanceCustomerBusinessEdit() {
  Object.assign(financeCustomerBusinessDraft, financeCustomerBusinessInfo);
  financeCustomerBusinessEditing.value = false;
  financeCustomerBusinessError.value = "";
}

async function saveFinanceCustomerBusinessInfo() {
  const customer = activeFinanceCustomer();
  const customerId = crmCustomerId(customer);
  if (!customerId || !financeCustomerBusinessEditing.value || financeCustomerBusinessSaving.value) return;
  financeCustomerBusinessSaving.value = true;
  financeCustomerBusinessError.value = "";
  try {
    const response = await productionOrderApi.updateCrmCustomer(customerId, {
      businessInfoOnly: true,
      updatedAt: String(customer?.updatedAt || ""),
      ...financeCustomerBusinessDraft,
    });
    const saved = normalizeCrmCustomer(response?.item || response);
    if (!saved) throw new Error("客户工商信息保存失败");
    const merged = normalizeCrmCustomer({ ...customer, ...saved });
    if (financeUsesReceiptForm.value) selectedReceiptCrmCustomer.value = merged;
    else selectedTaskCrmCustomer.value = merged;
    syncFinanceCustomerBusinessInfo(merged);
    await nextTick();
  } catch (reason) {
    financeCustomerBusinessError.value = reason instanceof Error ? reason.message : "客户工商信息保存失败";
  } finally {
    financeCustomerBusinessSaving.value = false;
  }
}

function handleReceivableCrmCustomerSelect(value) {
  selectedReceivableCrmCustomer.value = normalizeCrmCustomer(value);
  receivableCustomerId.value = crmCustomerId(selectedReceivableCrmCustomer.value);
  syncReceivableCustomerToUrl();
}

function clearReceivableCustomer() {
  selectedReceivableCrmCustomer.value = null;
  receivableCustomerId.value = "";
  syncReceivableCustomerToUrl();
}

async function openReceipt(sourceOrder = null) {
  resetTaskMode("order");
  financeDiscardConfirmOpen.value = false;
  pendingFinanceDiscardAction.value = "";
  selectedReceiptCrmCustomer.value = null;
  Object.assign(receiptForm, {
    customer: "",
    companyEntityId: "",
    nonOrderAmount: 0,
    amount: 0,
    paymentMethod: "银行转账",
    receiptNo: "",
    bankReference: "",
    receivedAt: new Date().toISOString().slice(0, 16),
    note: "",
    attachmentsText: "",
  });
  receiptOpen.value = true;
  void loadCompanyEntities();
  await nextTick();
  receiptAttachmentField.value?.clearSelectedFiles?.();
  const sourceOrderNo = String(sourceOrder?.orderNo || "").trim();
  if (sourceOrderNo) {
    orderPickerSelectedNos.value = [sourceOrderNo];
    await confirmOrderPicker();
  }
  setFinanceDraftBaseline("receipt");
}
function addNonOrderItem() {
  taskForm.nonOrderItems.push({
    category: "",
    name: "",
    code: "",
    quantity: 1,
    unit: "件",
    unitPrice: 0,
    amount: 0,
    taxRate: 13,
    note: "",
    source: "手工输入",
  });
}
function removeNonOrderItem(index) {
  if (taskForm.nonOrderItems.length > 1)
    taskForm.nonOrderItems.splice(index, 1);
}

function catalogCode(item) {
  return String(
    item?.kingdeeCode
      || item?.productCode
      || item?.code
      || item?.itemCode
      || item?.productNo
      || "",
  ).trim();
}
function catalogName(item) {
  return String(item?.label || item?.name || item?.productName || catalogCode(item) || "").trim();
}
function catalogCategory(item) {
  return String(
    item?.categoryName
      || item?.category_name
      || item?.category
      || item?.productCategory
      || item?.product_category
      || item?.categoryLabel
      || "",
  ).trim();
}
function catalogSpecification(item) {
  return String(item?.product_model || item?.spec_text || item?.model || item?.specification || "").trim();
}
function catalogUnit(item) {
  return String(item?.quantity_unit || item?.unit || item?.quantityUnit || "件").trim() || "件";
}
function catalogUnitPrice(item) {
  const raw = item?.unit_price
    ?? item?.unitPrice
    ?? item?.factoryPrice
    ?? item?.factory_price
    ?? item?.priceInfo?.a1Approved
    ?? item?.priceInfo?.a1Auto
    ?? 0;
  const value = Number(raw);
  return Number.isFinite(value) && value >= 0 ? value : 0;
}
const nonOrderCatalogCategories = computed(() => [
  ...new Set(nonOrderCatalogItems.value.map((item) => catalogCategory(item)).filter(Boolean)),
]);
const visibleNonOrderCatalogItems = computed(() => {
  const category = nonOrderCatalogCategory.value.trim().toLowerCase();
  const query = nonOrderCatalogQuery.value.trim().toLowerCase();
  return nonOrderCatalogItems.value.filter((item) => {
    const itemCategory = catalogCategory(item).toLowerCase();
    const text = [catalogCode(item), catalogName(item), catalogSpecification(item), itemCategory]
      .join(" ")
      .toLowerCase();
    return (!category || itemCategory === category) && (!query || text.includes(query));
  });
});
async function loadNonOrderCatalog() {
  const request = ++nonOrderCatalogRequest;
  nonOrderCatalogLoading.value = true;
  nonOrderCatalogError.value = "";
  try {
    const response = await productionOrderApi.productCatalog({
      q: nonOrderCatalogQuery.value.trim(),
      page: 1,
      pageSize: 50,
    });
    if (request !== nonOrderCatalogRequest) return;
    nonOrderCatalogItems.value = Array.isArray(response?.items) ? response.items : [];
  } catch (reason) {
    if (request !== nonOrderCatalogRequest) return;
    nonOrderCatalogItems.value = [];
    nonOrderCatalogError.value = reason instanceof Error ? reason.message : "产品库读取失败，可继续手工输入";
  } finally {
    if (request === nonOrderCatalogRequest) nonOrderCatalogLoading.value = false;
  }
}
function openNonOrderCatalog() {
  nonOrderCatalogOpen.value = true;
  nonOrderEntryOpen.value = false;
  nonOrderCatalogCategory.value = "";
  if (!nonOrderCatalogItems.value.length && !nonOrderCatalogLoading.value) loadNonOrderCatalog();
}
function closeNonOrderCatalog() {
  nonOrderCatalogOpen.value = false;
  nonOrderCatalogCategory.value = "";
}
function addNonOrderCatalogItem(item) {
  const code = catalogCode(item);
  const name = catalogName(item);
  if (!name) return;
  const existing = taskForm.nonOrderItems.find(
    (row) => row.source === "公司库存" && code && String(row.code || "").trim() === code,
  );
  if (existing) {
    existing.quantity = Number(existing.quantity || 0) + 1;
    syncNonOrderAmount(existing);
  } else {
    const row = {
      category: catalogCategory(item),
      name,
      code,
      quantity: 1,
      unit: catalogUnit(item),
      unitPrice: catalogUnitPrice(item),
      amount: 0,
      taxRate: Number(item?.taxRate ?? item?.tax_rate ?? 13) || 13,
      note: catalogSpecification(item),
      source: "公司库存",
    };
    taskForm.nonOrderItems.push(row);
    syncNonOrderAmount(row);
  }
  closeNonOrderCatalog();
}
function openNonOrderEntry(mode = "external") {
  nonOrderEntryMode.value = mode === "manual" ? "manual" : "external";
  Object.assign(nonOrderEntryForm, {
    category: "",
    name: "",
    code: "",
    source: mode === "manual" ? "手工输入" : "临时外采",
    quantity: 1,
    unit: "件",
    unitPrice: 0,
    taxRate: 13,
    note: "",
  });
  nonOrderCatalogOpen.value = false;
  nonOrderEntryOpen.value = true;
}
function addNonOrderEntry() {
  const name = String(nonOrderEntryForm.name || "").trim();
  const quantity = Number(nonOrderEntryForm.quantity || 0);
  const unit = String(nonOrderEntryForm.unit || "").trim();
  const unitPrice = Number(nonOrderEntryForm.unitPrice || 0);
  if (!name || !unit || !Number.isFinite(quantity) || quantity <= 0) {
    error.value = "请填写内容名称、正数数量和单位";
    return;
  }
  if (!Number.isFinite(unitPrice) || unitPrice < 0) {
    error.value = "请填写有效的单价";
    return;
  }
  const row = {
    category: String(nonOrderEntryForm.category || "").trim(),
    name,
    code: String(nonOrderEntryForm.code || "").trim(),
    source: String(nonOrderEntryForm.source || (nonOrderEntryMode.value === "manual" ? "手工输入" : "临时外采")).trim(),
    quantity,
    unit,
    unitPrice,
    amount: 0,
    taxRate: Number(nonOrderEntryForm.taxRate || 0),
    note: String(nonOrderEntryForm.note || "").trim(),
  };
  syncNonOrderAmount(row);
  taskForm.nonOrderItems.push(row);
  nonOrderEntryOpen.value = false;
  error.value = "";
}
function chooseOwner() {
  taskForm.owner =
    employees.value.find((item) => item.id === taskForm.ownerId)?.name || "";
}
async function openCreate(mode = "order", sourceOrder = null) {
  if (!canCreateFinanceTask.value) return;
  const sourceOrderNo = mode === "order"
    ? String(sourceOrder?.orderNo || handoffOrderNo.value || "").trim()
    : "";
  resetTaskMode(mode);
  financeDiscardConfirmOpen.value = false;
  pendingFinanceDiscardAction.value = "";
  createOpen.value = true;
  void loadCompanyEntities();
  await nextTick();
  taskAttachmentField.value?.clearSelectedFiles?.();
  if (sourceOrderNo) {
    orderPickerSelectedNos.value = [sourceOrderNo];
    await confirmOrderPicker();
  }
  setFinanceDraftBaseline("create");
}

async function openFinanceOrderRow(event, row) {
  const scroll = event?.currentTarget?.closest?.(".crm-finance-list-scroll");
  if (scroll?.dataset.dragged === "true" || !row) return;
  if (row.canRegister) {
    if (props.kind === "invoice") await openCreate("order", row.order);
    else await openReceipt(row.order);
    return;
  }
  if (row.latestRecord) openFinanceDetail(event, row.latestRecord);
}
function syncNonOrderAmount(item) {
  item.amount = Number(
    (Number(item.quantity || 0) * Number(item.unitPrice || 0)).toFixed(2),
  );
  taskForm.amount = taskForm.nonOrderItems.reduce(
    (sum, row) => sum + Number(row.amount || 0),
    0,
  );
}

async function loadAllPagedFinanceRows(fetchPage, identity, label) {
  const pageSize = 100;
  const rows = [];
  const seen = new Set();
  let firstResponse = null;
  let total = null;
  for (let page = 1; page <= 10000; page += 1) {
    const response = await fetchPage({ page, pageSize });
    if (!firstResponse) firstResponse = response || {};
    const pageRows = Array.isArray(response?.items) ? response.items : [];
    let added = 0;
    pageRows.forEach((item) => {
      const key = String(item?.[identity] || "").trim();
      if (!key || seen.has(key)) return;
      seen.add(key);
      rows.push(item);
      added += 1;
    });
    const responseTotal = Number(response?.total);
    if (Number.isFinite(responseTotal) && responseTotal >= 0) total = responseTotal;
    if (total !== null && rows.length >= total) break;
    if (total === null && pageRows.length < pageSize) break;
    if (!pageRows.length || !added) {
      throw new Error(`${label}分页未返回后续数据，请检查服务端分页参数`);
    }
  }
  if (total !== null && rows.length < total) {
    throw new Error(`${label}只读取到 ${rows.length}/${total} 条，请检查服务端分页`);
  }
  return { ...(firstResponse || {}), items: rows, total: total ?? rows.length };
}

function loadAllFinanceTasks(params) {
  return loadAllPagedFinanceRows(
    (paging) => productionOrderApi.financeTasks(props.kind, { ...params, ...paging }),
    "taskNo",
    `${title.value}记录`,
  );
}

function loadAllFinanceOrders(params) {
  return loadAllPagedFinanceRows(
    (paging) => productionOrderApi.orders({ ...params, ...paging }),
    "orderNo",
    "生产订单",
  );
}

function loadAllPaymentReceipts(params) {
  return loadAllPagedFinanceRows(
    (paging) => productionOrderApi.receipts({ ...params, ...paging }),
    "receiptNo",
    "收款记录",
  );
}

async function load() {
  const sequence = ++loadSequence;
  loading.value = true;
  error.value = "";
  loadError.value = "";
  receiptAccessMessage.value = "";
  try {
    const requests = [
      loadAllFinanceTasks({
        q: submittedSearch.value,
        orderNo: handoffOrderNo.value.trim(),
        crmCustomerId: crmCustomerContextId.value,
        // The page mode is the default statistics scope; an explicit toolbar
        // selection still wins when the operator needs a cross-mode report.
        statsScope: stats.scope || businessMode.value,
        statsCustomer: stats.customer,
        statsOwner: stats.owner,
        statsSales: stats.sales,
        statsAttribute: stats.attribute,
        statsDateFrom: stats.dateFrom,
        statsDateTo: stats.dateTo,
      }),
      loadAllFinanceOrders({
        includeDetail: 1,
        crmCustomerId: crmCustomerContextId.value,
      }),
      loadBusinessSettings(),
      productionOrderApi.approvalDirectory(),
    ];
    if (props.kind === "payment")
      requests.push(loadAllPaymentReceipts({ orderNo: handoffOrderNo.value.trim(), crmCustomerId: crmCustomerContextId.value }));
    const responses = await Promise.allSettled(requests);
    if (sequence !== loadSequence) return;
    const coreFailure = responses
      .slice(0, 4)
      .find((result) => result.status === "rejected");
    if (coreFailure) throw coreFailure.reason;
    const [tasksResponse, ordersResponse, , employeesResponse] = responses;
    tasks.value = tasksResponse.value.items || [];
    statistics.value = tasksResponse.value.statistics || { byCustomer: [] };
    const loadedOrders = ordersResponse.value.items || [];
    // Older deployments may not yet filter the order collection server-side;
    // retain the identity check here so a customer handoff never presents a
    // different customer's orders in allocation controls.
    orders.value = crmCustomerContextId.value
      ? loadedOrders.filter((item) => recordCrmCustomerId(item) === crmCustomerContextId.value)
      : loadedOrders;
    // Resolve a shared receivable-customer URL against CRM after the order
    // collection is available (the order snapshot is sufficient in most
    // cases, avoiding an extra CRM round trip).
    if (props.kind === "payment") void hydrateReceivableCustomer();
    employees.value = employeesResponse.value.items || [];
    if (props.kind === "payment") {
      const receiptResponse = responses[4];
      if (receiptResponse?.status === "fulfilled") {
        receipts.value = (receiptResponse.value.items || []).map((item) => ({
          ...item,
          amount: numberValue(item.amount),
          allocatedAmount: numberValue(item.allocatedAmount),
          remainingAmount: remainingReceiptAmount(item),
          allocations: (item.allocations || []).map((row) => ({
            ...row,
            amount: numberValue(row.amount),
            refundedAmount: numberValue(row.refundedAmount),
          })),
        }));
      } else {
        receipts.value = [];
        const reason = receiptResponse?.reason;
        const status = Number(reason?.status || 0);
        receiptAccessMessage.value =
          status === 401 || status === 403
            ? "当前账号无权查看到账凭证，收款任务仍可正常使用。"
            : "到账凭证暂时无法加载，请稍后重试。";
      }
    } else {
      receipts.value = [];
    }
    crmListPage.value = Math.min(crmListPage.value, crmListTotalPages.value);
  } catch (reason) {
    if (sequence === loadSequence) {
      loadError.value =
        reason instanceof Error ? reason.message : `${title.value}数据加载失败`;
    }
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}
async function chooseOrder() {
  selectedOrder.value = null;
  taskForm.productNo = "";
  selectedTaskCrmCustomer.value = null;
  if (!taskForm.orderNo) return;
  try {
    const response = await productionOrderApi.order(taskForm.orderNo);
    selectedOrder.value = response.item;
    selectedTaskCrmCustomer.value = crmCustomerFromRecord(response.item);
    taskForm.customer = selectedTaskCrmCustomer.value?.name || response.item.customer;
    error.value = "";
  } catch (reason) {
    taskForm.orderNo = "";
    taskForm.customer = "";
    error.value = reason instanceof Error ? reason.message : "订单信息加载失败";
  }
}
function submitSearch() {
  submittedSearch.value = search.value.trim();
  syncSearchToUrl();
  load();
}

function crmCustomerUrlKey() {
  return `${props.kind}-crm-customer`;
}

function orderHandoffUrlKey() {
  return `${props.kind}-order-no`;
}

function restoreOrderHandoffFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  const genericOrderNo = String(params.get("orderNo") || "").trim();
  const canonicalOrderNo = String(params.get(orderHandoffUrlKey()) || "").trim();
  const markedSearchOrderNo = params.get(`${props.kind}-handoff`) === "1"
    ? String(params.get(`${props.kind}-q`) || "").trim()
    : "";
  handoffOrderNo.value = String(
    // A fresh order-detail navigation includes the generic key and must
    // override a previously persisted page-specific handoff. Once consumed,
    // the namespaced key keeps the lock stable across refreshes.
    genericOrderNo
      || canonicalOrderNo
      || params.get("finance-order-no")
      || markedSearchOrderNo
      || "",
  ).trim();
}

function applyOrderHandoffToUrl(url) {
  if (!url) return;
  const key = orderHandoffUrlKey();
  const value = String(handoffOrderNo.value || "").trim();
  if (value) url.searchParams.set(key, value);
  else url.searchParams.delete(key);
  url.searchParams.delete("finance-order-no");
  url.searchParams.delete("orderNo");
  url.searchParams.delete(`${props.kind}-handoff`);
}

function syncOrderHandoffToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  applyOrderHandoffToUrl(url);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function restoreCrmCustomerContextFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  // Support links generated by both the finance workspace and shared CRM /
  // order actions. The namespaced value wins when both are present.
  crmCustomerContextId.value = params.get(crmCustomerUrlKey())
    || params.get("finance-crm-customer")
    || params.get("crmCustomerId")
    || params.get("customerId")
    || "";
}

function applyCrmCustomerContextToUrl(url) {
  if (!url) return;
  const key = crmCustomerUrlKey();
  const value = String(crmCustomerContextId.value || "").trim();
  if (value) url.searchParams.set(key, value);
  else url.searchParams.delete(key);
  // Consume generic handoff aliases once they have been mapped to this page.
  url.searchParams.delete("finance-crm-customer");
  url.searchParams.delete("crmCustomerId");
  url.searchParams.delete("customerId");
}

function syncCrmCustomerContextToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  applyCrmCustomerContextToUrl(url);
  applyOrderHandoffToUrl(url);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function businessModeUrlKey() {
  return `${props.kind}-mode`;
}

function restoreBusinessModeFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  const value = params.get(businessModeUrlKey()) || params.get("finance-mode") || "order";
  businessMode.value = value === "non_order" ? "non_order" : "order";
}

function syncBusinessModeToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  const key = businessModeUrlKey();
  if (businessMode.value === "order") url.searchParams.delete(key);
  else url.searchParams.set(key, businessMode.value);
  url.searchParams.delete("finance-mode");
  applyCrmCustomerContextToUrl(url);
  applyOrderHandoffToUrl(url);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function selectBusinessMode(value) {
  businessMode.value = value === "non_order" ? "non_order" : "order";
  phase.value = "";
  syncBusinessModeToUrl();
  load();
}

function clearCrmCustomerContext() {
  crmCustomerContextId.value = "";
  syncCrmCustomerContextToUrl();
  load();
}

function clearOrderHandoff() {
  const scopedOrderNo = handoffOrderNo.value.trim();
  handoffOrderNo.value = "";
  if (submittedSearch.value.trim() === scopedOrderNo) {
    search.value = "";
    submittedSearch.value = "";
  }
  syncSearchToUrl();
  load();
}

function statsUrlKey(field) {
  return `${props.kind}-stats-${field}`;
}

function restoreStatsFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  stats.scope = params.get(statsUrlKey("scope")) || "";
  stats.customer = params.get(statsUrlKey("customer")) || "";
  stats.owner = params.get(statsUrlKey("owner")) || "";
  stats.sales = params.get(statsUrlKey("sales")) || "";
  stats.attribute = params.get(statsUrlKey("attribute")) || "";
  stats.year = params.get(statsUrlKey("year")) || "";
  stats.dateFrom = params.get(statsUrlKey("from")) || (stats.year ? `${stats.year}-01-01` : "");
  stats.dateTo = params.get(statsUrlKey("to")) || (stats.year ? `${stats.year}-12-31` : "");
}

function syncStatsToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  const valuesToSync = {
    scope: stats.scope,
    customer: stats.customer,
    owner: stats.owner,
    sales: stats.sales,
    attribute: stats.attribute,
    year: stats.year,
    from: stats.dateFrom,
    to: stats.dateTo,
  };
  Object.entries(valuesToSync).forEach(([field, value]) => {
    const key = statsUrlKey(field);
    if (String(value || "").trim()) url.searchParams.set(key, String(value).trim());
    else url.searchParams.delete(key);
  });
  applyCrmCustomerContextToUrl(url);
  applyOrderHandoffToUrl(url);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function submitStats() {
  syncStatsToUrl();
  load();
}
function clearSearch() {
  search.value = "";
  submittedSearch.value = "";
  syncSearchToUrl();
  load();
}
function searchUrlKey() {
  return `${props.kind}-q`;
}
function restoreSearchFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  const value = params.get("orderNo") || params.get(searchUrlKey()) || "";
  search.value = value;
  submittedSearch.value = value;
}
function syncSearchToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  const key = searchUrlKey();
  if (submittedSearch.value) url.searchParams.set(key, submittedSearch.value);
  else url.searchParams.delete(key);
  // The generic handoff is consumed into the page-specific filter once.
  applyOrderHandoffToUrl(url);
  applyCrmCustomerContextToUrl(url);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function crmListUrlKey(field) {
  return `${props.kind}-list-${field}`;
}

function restoreCrmListStateFromUrl() {
  if (typeof window === "undefined") return;
  restoringCrmListState = true;
  const params = new URLSearchParams(window.location.search);
  crmListFilters.customer = params.get(crmListUrlKey("customer")) || "";
  crmListFilters.company = params.get(crmListUrlKey("company")) || "";
  crmListFilters.reference = params.get(crmListUrlKey("reference")) || "";
  crmListPage.value = Math.max(1, Number(params.get(crmListUrlKey("page"))) || 1);
  void nextTick(() => { restoringCrmListState = false; });
}

function syncCrmListStateToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  Object.entries(crmListFilters).forEach(([field, value]) => {
    const key = crmListUrlKey(field);
    if (String(value || "").trim()) url.searchParams.set(key, String(value).trim());
    else url.searchParams.delete(key);
  });
  const pageKey = crmListUrlKey("page");
  if (crmListSafePage.value > 1) url.searchParams.set(pageKey, String(crmListSafePage.value));
  else url.searchParams.delete(pageKey);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function receivableCustomerUrlKey() {
  return "payment-receivable-customer";
}

function restoreReceivableCustomerFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  receivableCustomerId.value = String(params.get(receivableCustomerUrlKey()) || "").trim();
  selectedReceivableCrmCustomer.value = null;
}

function syncReceivableCustomerToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  const key = receivableCustomerUrlKey();
  const value = String(receivableCustomerId.value || crmCustomerId(selectedReceivableCrmCustomer.value) || "").trim();
  if (value) url.searchParams.set(key, value);
  else url.searchParams.delete(key);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

async function hydrateReceivableCustomer() {
  const id = String(receivableCustomerId.value || "").trim();
  if (!id) {
    selectedReceivableCrmCustomer.value = null;
    return;
  }
  if (crmCustomerId(selectedReceivableCrmCustomer.value) === id) return;
  const matchingOrder = orders.value.find((order) => receivableOrderCustomerId(order) === id);
  const fromOrder = matchingOrder ? crmCustomerFromRecord(matchingOrder) : null;
  if (fromOrder) {
    selectedReceivableCrmCustomer.value = fromOrder;
    return;
  }
  try {
    const response = await productionOrderApi.crmCustomer(id);
    const record = response?.item || response?.customer || response;
    const normalized = normalizeCrmCustomer(record);
    if (normalized && String(receivableCustomerId.value || "").trim() === id) {
      selectedReceivableCrmCustomer.value = normalized;
    }
  } catch {
    // A stale shared URL should not prevent the receivable list from loading;
    // the picker remains available for a fresh CRM selection.
  }
}

function exportFinanceTasks() {
  exportCsv(`${props.kind === "invoice" ? "开票" : "收款"}任务.csv`, [
    { label: "任务编号", value: (row) => row.taskNo },
    { label: "客户", value: (row) => row.customer },
    { label: "订单或内容", value: (row) => row.items?.map((item) => row.detail?.nonOrder ? item.note : `${item.orderNo}/${item.productNo}`).join("；") },
    { label: "申请金额", value: (row) => row.amount },
    { label: "已完成金额", value: (row) => row.items?.reduce((sum, item) => sum + Number(item.completedAmount || 0), 0) },
    { label: "当前环节", value: (row) => row.phaseLabel },
    { label: "发起人", value: (row) => row.requestedBy },
    { label: "经办人", value: (row) => row.handledBy },
    { label: "状态", value: (row) => row.statusLabel },
  ], filtered.value);
}
function exportReceipts() {
  exportCsv("到账凭证.csv", [
    { label: "到账编号", value: (row) => row.receiptNo },
    { label: "付款单位", value: (row) => row.customer },
    { label: "到账金额", value: (row) => row.amount },
    { label: "未分配金额", value: (row) => row.remainingAmount },
    { label: "到账时间", value: (row) => row.receivedAt },
    { label: "收款方式", value: (row) => row.paymentMethod },
    { label: "状态", value: (row) => row.statusLabel },
  ], filteredReceipts.value);
}
function exportReceivables() {
  exportCsv("应收账款查询.csv", [
    { label: "订单号", value: (row) => row.orderNo },
    { label: "客户", value: (row) => row.customerName || row.customer },
    { label: "项目", value: (row) => row.projectName || row.title },
    { label: "订单金额", value: (row) => row.totalAmount },
    { label: "已收款", value: (row) => orderReceivedAmount(row) },
    { label: "应收余额", value: (row) => orderReceivableRemaining(row) },
    { label: "订单状态", value: (row) => row.stageLabel || row.stage },
  ], receivableOrders.value);
}
function exportFinanceStatistics() {
  exportCsv(`${props.kind === "invoice" ? "开票" : "收款"}统计.csv`, [
    { label: "客户", value: (row) => row.customer },
    { label: "任务数", value: (row) => row.taskCount },
    { label: "申请金额", value: (row) => row.requestedAmount },
    { label: "已完成金额", value: (row) => row.completedAmount },
    { label: "待完成金额", value: (row) => Number(row.requestedAmount || 0) - Number(row.completedAmount || 0) },
    { label: "关联订单数", value: (row) => row.orderCount },
  ], statistics.value.byCustomer || []);
}
function chooseProduct() {
  if (selectedProduct.value)
    taskForm.amount =
      props.kind === "invoice"
        ? selectedProduct.value.invoiceRemainingAmount
        : selectedProduct.value.paymentRemainingAmount;
}
async function createTask() {
  if (!canCreateFinanceTask.value || busy.value) return;
  busy.value = true;
  error.value = "";
  let createdTask = null;
  try {
    const nonOrder = taskOrderItems.value.length === 0 && numberValue(taskForm.nonOrderAmount) > 0;
    const crmCustomerSnapshot = buildCrmCustomerSnapshot(
      selectedTaskCrmCustomer.value || crmCustomerFromRecord(selectedOrder.value),
    );
    const crmId = crmCustomerId(crmCustomerSnapshot);
    const internalOrder = selectedOrder.value?.orderType === "internal";
    if (!crmId && (nonOrder || !internalOrder)) {
      error.value = "请选择CRM客户";
      return;
    }
    if (crmId && !String(crmCustomerSnapshot.fullName || "").trim()) {
      error.value = "请补全客户全称";
      return;
    }
    const directIssue = props.kind === "invoice" && taskForm.directIssue === true;
    const selectedFiles = taskAttachmentField.value?.selectedFiles?.() || [];
    if (directIssue && !selectedFiles.length) {
      error.value = "直接开票必须选择发票凭证";
      return;
    }
    const payload = {
      ...taskForm,
      attachmentsText: undefined,
      directIssue: false,
      nonOrder,
      companyEntityId: taskForm.companyEntityId,
      companyEntitySnapshot: companyEntitySnapshot(taskForm.companyEntityId),
      registerDate: taskForm.businessDate,
      invoiceDate: props.kind === "invoice" ? taskForm.operationDate : "",
      receivedAt: props.kind === "payment" ? taskForm.operationDate : "",
      invoiceFiles:
        nonOrder && props.kind === "invoice"
          ? lines(taskForm.processFilesText)
          : [],
      receiptFiles:
        nonOrder && props.kind === "payment"
          ? lines(taskForm.processFilesText)
          : [],
      signFiles: nonOrder ? lines(taskForm.signFilesText) : [],
      attachments: [],
      items: [
        ...taskOrderItems.value.map((line) => ({
          orderNo: line.orderNo,
          productNo: line.productNo || "",
          amount: numberValue(line.amount),
          note: "",
        })),
        ...(numberValue(taskForm.nonOrderAmount) > 0 ? [{
          nonOrder: true,
          amount: numberValue(taskForm.nonOrderAmount),
          note: "非订单金额",
        }] : []),
      ],
    };
    if (crmId) {
      payload.crmCustomerId = crmId;
      payload.crmCustomerSnapshot = crmCustomerSnapshot;
    }
    const response = await productionOrderApi.createFinanceTask(props.kind, payload);
    createdTask = response?.item || null;
    if (!createdTask?.taskNo) throw new Error("开票申请已提交，但服务端未返回记录编号");
    await uploadSelectedFinanceFiles("finance_task", createdTask.taskNo, taskAttachmentField.value);
    if (directIssue) {
      const issueResponse = await productionOrderApi.advanceFinanceTask(createdTask.taskNo, "issue", {
        updatedAt: createdTask.updatedAt || "",
        invoiceNo: taskForm.invoiceNo,
        invoiceDate: taskForm.operationDate,
        invoiceType: taskForm.invoiceType,
        invoiceAttribute: taskForm.invoiceAttribute,
        note: taskForm.note,
        directIssue: true,
      });
      createdTask = issueResponse?.item || createdTask;
    }
    createOpen.value = false;
    createDraftBaseline.value = "";
    if (directIssue) financeView.value = "ledger";
    taskAttachmentField.value?.clearSelectedFiles?.();
    resetTaskMode("order");
    await load();
  } catch (reason) {
    const message = reason instanceof Error ? reason.message : "申请创建失败";
    if (createdTask?.taskNo) {
      createOpen.value = false;
      createDraftBaseline.value = "";
      await load();
      const current = tasks.value.find((item) => item.taskNo === createdTask.taskNo) || createdTask;
      openFinanceDetail(null, current);
      financeDetailError.value = `开票申请已保留为待开票记录；${message}`;
      financeView.value = "ledger";
    } else {
      error.value = message;
    }
  } finally {
    busy.value = false;
  }
}
async function startTask(item) {
  if (!canFinanceActions.value || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await productionOrderApi.advanceFinanceTask(item.taskNo, "start", {
      note: `${title.value}任务开始处理`,
    });
    await load();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "任务开始失败";
  } finally {
    busy.value = false;
  }
}
function openExecution(item) {
  openFinanceDetail(null, item);
  beginFinanceIssue();
}
async function executeTask() {
  if (!canFinanceActions.value || !financeDetailTarget.value || financeDetailMode.value !== "issue" || busy.value) return;
  busy.value = true;
  financeDetailError.value = "";
  try {
    const target = financeDetailTarget.value;
    await uploadSelectedFinanceFiles("finance_task", target.taskNo, issueAttachmentField.value);
    const response = await productionOrderApi.advanceFinanceTask(target.taskNo, "issue", {
      updatedAt: target.updatedAt || "",
      note: executionForm.note,
      invoiceNo: executionForm.invoiceNo,
      invoiceDate: executionForm.invoiceDate,
      invoiceType: executionForm.invoiceType,
      invoiceAttribute: executionForm.invoiceAttribute,
    });
    financeDetailTarget.value = response?.item || target;
    issueAttachmentField.value?.clearSelectedFiles?.();
    financeDetailMode.value = "view";
    detailDraftBaseline.value = "";
    financeView.value = "ledger";
    await load();
    financeDetailTarget.value = tasks.value.find((item) => item.taskNo === target.taskNo) || financeDetailTarget.value;
  } catch (reason) {
    financeDetailError.value = reason instanceof Error ? reason.message : "开票失败，待开票记录已保留";
  } finally {
    busy.value = false;
  }
}
async function createReceipt() {
  if (!canFinanceActions.value || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const crmCustomerSnapshot = buildCrmCustomerSnapshot(selectedReceiptCrmCustomer.value);
    const crmId = crmCustomerId(crmCustomerSnapshot);
    if (!crmId) {
      error.value = "请选择CRM客户";
      return;
    }
    if (!String(crmCustomerSnapshot.fullName || "").trim()) {
      error.value = "请补全客户全称";
      return;
    }
    const created = await productionOrderApi.createReceipt({
      ...receiptForm,
      attachmentsText: undefined,
      companyEntityId: receiptForm.companyEntityId,
      companyEntitySnapshot: companyEntitySnapshot(receiptForm.companyEntityId),
      crmCustomerId: crmId,
      crmCustomerSnapshot,
      attachments: [],
      allocations: taskOrderItems.value.map((line) => ({
        orderNo: line.orderNo,
        productNo: line.productNo || "",
        amount: numberValue(line.amount),
      })),
    });
    if (!created?.item) throw new Error("到账保存成功，但服务端未返回记录");
    try {
      await uploadSelectedFinanceFiles("payment_receipt", created.item.receiptNo, receiptAttachmentField.value);
    } catch (uploadReason) {
      receiptOpen.value = false;
      receiptDraftBaseline.value = "";
      await load();
      const current = receipts.value.find((item) => item.receiptNo === created.item.receiptNo) || created.item;
      openFinanceDetail(null, current);
      financeDetailError.value = `收款记录已保存；${uploadReason instanceof Error ? uploadReason.message : "附件上传失败"}`;
      return;
    }
    receiptOpen.value = false;
    receiptDraftBaseline.value = "";
    receiptAttachmentField.value?.clearSelectedFiles?.();
    await load();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "到账登记失败";
  } finally {
    busy.value = false;
  }
}
watch(() => props.kind, () => {
  restoreFinanceViewFromUrl();
  restoreBusinessModeFromUrl();
  restoreCrmCustomerContextFromUrl();
  restoreOrderHandoffFromUrl();
  restoreReceivableCustomerFromUrl();
  restoreSearchFromUrl();
  restoreStatsFromUrl();
  restoreCrmListStateFromUrl();
  syncCrmCustomerContextToUrl();
  syncBusinessModeToUrl();
  load();
});
watch(financeView, () => {
  if (restoringCrmListState) return;
  crmListPage.value = 1;
  resetCrmListScroll();
});
watch(
  () => [crmListFilters.customer, crmListFilters.company, crmListFilters.reference],
  () => {
    if (restoringCrmListState) return;
    crmListPage.value = 1;
    syncCrmListStateToUrl();
    resetCrmListScroll();
  },
);
watch(crmListPage, () => {
  if (restoringCrmListState) return;
  syncCrmListStateToUrl();
  resetCrmListScroll();
});

function handleBeforeUnload(event) {
  if (shouldBypassPageUnload() || !financeHasPendingChanges()) return;
  event.preventDefault();
  event.returnValue = "";
}

onMounted(() => {
  window.addEventListener("beforeunload", handleBeforeUnload);
  restoreFinanceViewFromUrl();
  restoreBusinessModeFromUrl();
  restoreCrmCustomerContextFromUrl();
  restoreOrderHandoffFromUrl();
  restoreReceivableCustomerFromUrl();
  restoreSearchFromUrl();
  restoreStatsFromUrl();
  restoreCrmListStateFromUrl();
  if (typeof window !== "undefined" && new URLSearchParams(window.location.search).has("orderNo")) {
    syncSearchToUrl();
  }
  syncCrmCustomerContextToUrl();
  syncBusinessModeToUrl();
  syncStatsToUrl();
  syncReceivableCustomerToUrl();
  load();
});

onBeforeUnmount(() => {
  window.removeEventListener("beforeunload", handleBeforeUnload);
});
</script>

<template>
  <WorkspaceTabs
    v-model="financeViewModel"
    :tabs="financeViewTabs"
    :aria-label="`${title}管理视图`"
    :url-key="`${kind}-view`"
    variant="secondary"
  />
  <div class="crm-finance-page">
    <section
      :id="`${kind}-finance-list-panel`"
      class="crm-finance-list-panel"
      role="tabpanel"
      :aria-label="activeFinanceViewTitle"
      :aria-busy="loading || undefined"
    >
      <p v-if="loadError || receiptAccessMessage" class="crm-finance-alert" :class="{ error: loadError }" :role="loadError ? 'alert' : 'status'">
        <span>{{ loadError || receiptAccessMessage }}</span>
        <button v-if="loadError" type="button" class="crm-finance-alert-action" :disabled="loading" @click="load">{{ loading ? "重试中" : "重试" }}</button>
      </p>

      <header class="crm-finance-list-toolbar">
        <div class="crm-finance-toolbar-title">
          <h1>{{ activeFinanceViewTitle }}</h1>
          <span v-if="handoffOrderNo" class="crm-finance-order-context">订单 {{ handoffOrderNo }}<button type="button" :aria-label="`退出订单 ${handoffOrderNo} 上下文`" title="查看全部订单" @click="clearOrderHandoff"><X /></button></span>
        </div>
        <div class="crm-finance-toolbar-actions">
          <button
            v-if="crmListActiveFilterCount"
            class="crm-finance-reset-button"
            type="button"
            data-ai-action="finance.list.filters.reset"
            @click="resetCrmListFilters"
          >
            <X /> 重置
          </button>
          <button
            class="secondary-button"
            type="button"
            :disabled="loading"
            data-ai-action="finance.refresh"
            @click="load"
          >
            <RefreshCcw :class="{ spinning: loading }" />{{ loading ? "加载中" : "刷新" }}
          </button>
          <button
            v-if="kind === 'invoice' ? canCreateFinanceTask : canFinanceActions"
            class="primary-button"
            type="button"
            data-ai-action="finance.record.create"
            @click="kind === 'invoice' ? openCreate('order') : openReceipt()"
          >
            <Plus /> 新增{{ title }}
          </button>
        </div>
      </header>

      <div
        ref="crmListScrollRef"
        class="crm-finance-list-scroll"
        @mousedown="crmListDragStart"
        @mousemove="crmListDragMove"
        @mouseup="crmListDragEnd"
        @mouseleave="crmListDragEnd"
      >
        <table v-if="financeView !== 'ledger'" class="crm-finance-order-table">
          <caption class="sr-only">{{ activeFinanceViewTitle }}列表</caption>
          <colgroup>
            <col class="crm-finance-order-sequence-column" />
            <col class="crm-finance-order-project-column" />
            <col class="crm-finance-order-customer-column" />
            <col class="crm-finance-order-number-column" />
            <col class="crm-finance-order-date-column" />
            <col class="crm-finance-order-company-column" />
            <col class="crm-finance-order-money-column" />
            <col v-if="kind === 'invoice'" class="crm-finance-order-money-column" />
            <col class="crm-finance-order-money-column" />
            <col class="crm-finance-order-money-column" />
            <col class="crm-finance-order-ratio-column" />
            <col class="crm-finance-order-status-column" />
            <col class="crm-finance-order-latest-column" />
            <col class="crm-finance-order-person-column" />
            <col class="crm-finance-order-person-column" />
          </colgroup>
          <thead>
            <tr class="crm-finance-heading-row">
              <th scope="col">序号</th>
              <th scope="col">项目名称</th>
              <th scope="col">客户名称</th>
              <th scope="col">订单编号</th>
              <th scope="col">订单日期</th>
              <th scope="col">我司主体</th>
              <th scope="col">订单金额</th>
              <th v-if="kind === 'invoice'" scope="col">申请中金额</th>
              <th scope="col">已{{ title }}金额</th>
              <th scope="col">未{{ title }}金额</th>
              <th scope="col">已{{ title }}比例</th>
              <th scope="col">状态</th>
              <th scope="col">最近{{ title }}</th>
              <th scope="col">业务员</th>
              <th scope="col">商务</th>
            </tr>
            <tr class="crm-finance-filter-row">
              <th></th>
              <th></th>
              <th>
                <label class="crm-finance-column-filter">
                  <span class="sr-only">搜索客户名称</span>
                  <input
                    v-model.trim="crmListFilters.customer"
                    type="search"
                    aria-label="搜索客户名称"
                    data-ai-field="finance.list.customer-filter"
                  />
                  <button
                    v-if="crmListFilters.customer"
                    type="button"
                    aria-label="清除客户名称筛选"
                    @click="crmListFilters.customer = ''"
                  ><X /></button>
                </label>
              </th>
              <th>
                <label class="crm-finance-column-filter">
                  <span class="sr-only">搜索项目名称或订单编号</span>
                  <input
                    v-model.trim="crmListFilters.reference"
                    type="search"
                    aria-label="搜索项目名称或订单编号"
                    data-ai-field="finance.list.reference-filter"
                  />
                  <button
                    v-if="crmListFilters.reference"
                    type="button"
                    aria-label="清除项目名称或订单编号筛选"
                    @click="crmListFilters.reference = ''"
                  ><X /></button>
                </label>
              </th>
              <th></th>
              <th>
                <label class="crm-finance-column-filter">
                  <span class="sr-only">搜索我司主体</span>
                  <input
                    v-model.trim="crmListFilters.company"
                    type="search"
                    aria-label="搜索我司主体"
                    data-ai-field="finance.list.company-filter"
                  />
                  <button
                    v-if="crmListFilters.company"
                    type="button"
                    aria-label="清除我司主体筛选"
                    @click="crmListFilters.company = ''"
                  ><X /></button>
                </label>
              </th>
              <th :colspan="kind === 'invoice' ? 9 : 8"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading">
              <td :colspan="kind === 'invoice' ? 15 : 14" class="crm-finance-empty">正在加载{{ title }}订单...</td>
            </tr>
            <tr v-else-if="!loadError && !financeOrderPagedRows.length">
              <td :colspan="kind === 'invoice' ? 15 : 14" class="crm-finance-empty">暂无{{ activeFinanceViewTitle }}</td>
            </tr>
            <tr
              v-for="(item, index) in financeOrderPagedRows"
              v-else
              :key="item.orderNo"
              class="crm-finance-order-row"
              :class="{ 'is-actionable': item.canRegister || item.latestRecord }"
              :tabindex="item.canRegister || item.latestRecord ? 0 : undefined"
              :aria-label="item.canRegister ? `为${item.orderNo}登记${title}` : item.latestRecord ? `查看${item.orderNo}最近${title}记录` : undefined"
              @click="openFinanceOrderRow($event, item)"
              @keydown.enter.self.prevent="openFinanceOrderRow($event, item)"
              @keydown.space.self.prevent="openFinanceOrderRow($event, item)"
            >
              <td class="crm-finance-center-cell">{{ (crmListSafePage - 1) * 20 + index + 1 }}</td>
              <td class="crm-finance-order-project-cell" :title="item.project || '-'">{{ item.project || "-" }}</td>
              <td :title="item.customer || '-'">{{ item.customer || "-" }}</td>
              <td class="crm-finance-order-number-cell">{{ item.orderNo || "-" }}</td>
              <td class="crm-finance-center-cell">{{ item.orderDate || "-" }}</td>
              <td :title="item.company || '-'">{{ item.company || "-" }}</td>
              <td class="crm-finance-order-amount-cell">¥{{ money(item.total) }}</td>
              <td v-if="kind === 'invoice'" class="crm-finance-order-amount-cell is-pending">¥{{ money(item.pending) }}</td>
              <td class="crm-finance-order-amount-cell is-completed">¥{{ money(item.completed) }}</td>
              <td class="crm-finance-order-amount-cell is-outstanding">¥{{ money(item.outstanding) }}</td>
              <td class="crm-finance-order-amount-cell">{{ item.ratio.toFixed(2) }}%</td>
              <td class="crm-finance-status-cell">
                <span class="crm-finance-status-pill" :class="financeOrderStatusClass(item)">{{ item.status }}</span>
              </td>
              <td class="crm-finance-center-cell">{{ item.latestRecord ? (financeTaskDate(item.latestRecord) || "-") : "-" }}</td>
              <td class="crm-finance-center-cell">{{ item.order?.sales || "-" }}</td>
              <td class="crm-finance-center-cell">{{ item.order?.owner || "-" }}</td>
            </tr>
          </tbody>
        </table>

        <table v-else class="crm-finance-list-table">
          <caption class="sr-only">{{ title }}流水列表</caption>
          <colgroup>
            <col class="crm-finance-sequence-column" />
            <col class="crm-finance-customer-column" />
            <col class="crm-finance-company-column" />
            <col class="crm-finance-order-count-column" />
            <col class="crm-finance-money-column" />
            <col class="crm-finance-money-column" />
            <col class="crm-finance-reference-column" />
            <col class="crm-finance-status-column" />
          </colgroup>
          <thead>
            <tr class="crm-finance-heading-row">
              <th scope="col" class="crm-finance-sticky-sequence">序号</th>
              <th scope="col" class="crm-finance-sticky-customer">客户名称</th>
              <th scope="col">我司主体</th>
              <th scope="col">订单数</th>
              <th scope="col">非订单金额</th>
              <th scope="col">本次{{ title }}金额</th>
              <th scope="col">{{ kind === "payment" ? "凭证号 / 登记时间" : "发票号 / 申请时间" }}</th>
              <th scope="col">状态</th>
            </tr>
            <tr class="crm-finance-filter-row">
              <th class="crm-finance-sticky-sequence"></th>
              <th class="crm-finance-sticky-customer">
                <label class="crm-finance-column-filter">
                  <span class="sr-only">搜索客户名称</span>
                  <input
                    v-model.trim="crmListFilters.customer"
                    type="search"
                    aria-label="搜索客户名称"
                    data-ai-field="finance.list.customer-filter"
                  />
                  <button
                    v-if="crmListFilters.customer"
                    type="button"
                    aria-label="清除客户名称筛选"
                    @click="crmListFilters.customer = ''"
                  ><X /></button>
                </label>
              </th>
              <th>
                <label class="crm-finance-column-filter">
                  <span class="sr-only">搜索我司主体</span>
                  <input
                    v-model.trim="crmListFilters.company"
                    type="search"
                    aria-label="搜索我司主体"
                    data-ai-field="finance.list.company-filter"
                  />
                  <button
                    v-if="crmListFilters.company"
                    type="button"
                    aria-label="清除我司主体筛选"
                    @click="crmListFilters.company = ''"
                  ><X /></button>
                </label>
              </th>
              <th></th>
              <th></th>
              <th></th>
              <th>
                <label class="crm-finance-column-filter">
                  <span class="sr-only">{{ kind === "payment" ? "搜索凭证号或登记时间" : "搜索发票号或申请时间" }}</span>
                  <input
                    v-model.trim="crmListFilters.reference"
                    type="search"
                    :aria-label="kind === 'payment' ? '搜索凭证号或登记时间' : '搜索发票号或申请时间'"
                    data-ai-field="finance.list.reference-filter"
                  />
                  <button
                    v-if="crmListFilters.reference"
                    type="button"
                    :aria-label="kind === 'payment' ? '清除凭证号或登记时间筛选' : '清除发票号或申请时间筛选'"
                    @click="crmListFilters.reference = ''"
                  ><X /></button>
                </label>
              </th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading">
              <td colspan="8" class="crm-finance-empty">正在加载{{ title }}管理...</td>
            </tr>
            <tr v-else-if="!loadError && !crmListPagedTasks.length">
              <td colspan="8" class="crm-finance-empty">暂无{{ title }}流水记录</td>
            </tr>
            <tr
              v-for="(item, index) in crmListPagedTasks"
              v-else
              :key="crmFinanceRowKey(item)"
              class="crm-finance-data-row"
              tabindex="0"
              :aria-label="`查看${item.customer || ''}${title}详情`"
              @click="openFinanceDetail($event, item)"
              @keydown.enter.self.prevent="openFinanceDetail($event, item)"
              @keydown.space.self.prevent="openFinanceDetail($event, item)"
            >
              <td class="crm-finance-sticky-sequence">{{ (crmListSafePage - 1) * 20 + index + 1 }}</td>
              <td class="crm-finance-sticky-customer">
                <strong :title="item.customer || '-'">{{ item.customer || "-" }}</strong>
                <small>{{ financeTaskOrders(item).map(({ orderNo }) => orderNo).join("；") || "非订单记录" }}</small>
              </td>
              <td><span :title="financeTaskCompanyName(item) || '-'">{{ financeTaskCompanyName(item) || "-" }}</span></td>
              <td class="crm-finance-center-cell">{{ financeTaskOrders(item).length }}</td>
              <td class="crm-finance-money-cell">¥{{ money(crmFinanceNonOrderAmount(item)) }}</td>
              <td class="crm-finance-money-cell crm-finance-primary-money">¥{{ money(item.amount) }}</td>
              <td class="crm-finance-reference-cell">
                <strong>{{ financeTaskReference(item) || "-" }}</strong>
                <small>{{ financeTaskDate(item) || "-" }}</small>
                <button
                  v-if="(kind === 'payment' ? receiptAttachments(item) : financeTaskAttachments(item)).length"
                  class="crm-finance-attachment-button"
                  type="button"
                  @click.stop="openFinanceAttachments(item, kind === 'payment' ? receiptAttachments(item) : financeTaskAttachments(item), '', `${title}附件`)"
                >
                  <Eye /> 查看附件
                </button>
              </td>
              <td class="crm-finance-status-cell">
                <span class="crm-finance-status-pill" :class="crmFinanceStatusClass(item)">{{ crmFinanceStatusLabel(item) }}</span>
                <button
                  v-if="kind === 'invoice' && !financeTaskIssued(item) && canFinanceActions"
                  class="crm-finance-issue-button"
                  type="button"
                  :disabled="busy"
                  data-ai-action="invoice.record.issue"
                  @click.stop="openExecution(item)"
                >
                  去开票
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <footer class="crm-finance-pagination">
        <span>共 <strong>{{ crmListRows.length }}</strong> 条 · 每页 20 条</span>
        <nav aria-label="列表分页">
          <button type="button" :disabled="crmListSafePage <= 1" @click="crmListPage = Math.max(1, crmListSafePage - 1)">上一页</button>
          <template v-for="(page, index) in crmListPageNumbers(crmListTotalPages, crmListSafePage)" :key="`${page}-${index}`">
            <i v-if="page === '...'">...</i>
            <button
              v-else
              type="button"
              :aria-current="page === crmListSafePage ? 'page' : undefined"
              :class="{ active: page === crmListSafePage }"
              @click="crmListPage = page"
            >{{ page }}</button>
          </template>
          <button type="button" :disabled="crmListSafePage >= crmListTotalPages" @click="crmListPage = Math.min(crmListTotalPages, crmListSafePage + 1)">下一页</button>
        </nav>
      </footer>
    </section>
  </div>

    <ModalDialog
      v-if="createOpen"
      title="新增开票"
      wide
      drawer
      :busy="busy"
      @close="requestCreateClose"
    >
      <div class="crm-finance-drawer-content">
        <p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p>

        <section class="crm-finance-party-section">
          <div class="crm-finance-section-heading"><i></i><h3>开票主体</h3></div>
          <div class="crm-finance-party-grid">
            <section class="crm-finance-party-card">
              <header><h4>开票客户</h4><span>客户与工商信息</span></header>
              <CrmCustomerPicker
                v-model="selectedTaskCrmCustomer"
                label="选择客户"
                required
                placeholder="搜索 CRM 客户"
                @select="handleTaskCrmCustomerSelect"
              />
              <div class="crm-finance-business-panel">
                <header>
                  <strong>客户工商信息</strong>
                  <div v-if="selectedTaskCrmCustomer">
                    <button
                      v-if="!financeCustomerBusinessEditing"
                      class="text-button"
                      type="button"
                      :disabled="financeCustomerBusinessLoading || selectedTaskCrmCustomer?.canEdit !== true"
                      data-ai-action="crm-customer.business-info.edit"
                      @click="beginFinanceCustomerBusinessEdit"
                    >编辑</button>
                    <template v-else>
                      <button class="text-button" type="button" @click="cancelFinanceCustomerBusinessEdit">取消</button>
                      <button class="text-button" type="button" :disabled="financeCustomerBusinessSaving" @click="saveFinanceCustomerBusinessInfo">
                        {{ financeCustomerBusinessSaving ? "保存中" : "保存" }}
                      </button>
                    </template>
                  </div>
                </header>
                <div class="crm-finance-business-grid">
                  <label v-for="field in financeCustomerBusinessFields" :key="field.key">
                    <span>{{ field.label }}</span>
                    <input
                      v-if="financeCustomerBusinessEditing"
                      v-model.trim="financeCustomerBusinessDraft[field.key]"
                      :data-ai-field="`crm-customer-business-${field.key}`"
                    />
                    <strong v-else :title="financeCustomerBusinessInfo[field.key] || '-'">
                      {{ financeCustomerBusinessLoading ? "读取中..." : (financeCustomerBusinessInfo[field.key] || "-") }}
                    </strong>
                  </label>
                </div>
                <p v-if="financeCustomerBusinessError" class="crm-finance-field-error" role="alert">{{ financeCustomerBusinessError }}</p>
              </div>
            </section>

            <section class="crm-finance-party-card">
              <header><h4>我方主体</h4><span>从 CRM 主体中选择</span></header>
              <label class="crm-finance-field">
                <span>选择我司主体</span>
                <OrderFormSelect
                  v-model="taskForm.companyEntityId"
                  :options="companyEntityOptions"
                  :loading="companyEntitiesLoading"
                  :invalid="Boolean(companyEntitiesError)"
                  :clearable="false"
                  placeholder="请选择 CRM 我司主体"
                  aria-label="我司主体"
                  data-ai-field="finance.company-entity"
                />
              </label>
              <div class="crm-finance-business-panel">
                <header><strong>我方主体工商信息</strong></header>
                <div class="crm-finance-business-grid">
                  <label v-for="field in financeCustomerBusinessFields" :key="field.key">
                    <span>{{ field.label === "客户全称" ? "公司名称" : field.label }}</span>
                    <strong :title="companyBusinessValue(selectedCompanyEntity(taskForm.companyEntityId), field.key) || '-'">
                      {{ companyBusinessValue(selectedCompanyEntity(taskForm.companyEntityId), field.key) || "-" }}
                    </strong>
                  </label>
                </div>
                <p v-if="companyEntitiesError" class="crm-finance-field-error" role="alert">{{ companyEntitiesError }}</p>
              </div>
            </section>
          </div>
        </section>

        <section class="crm-finance-order-section">
          <header class="crm-finance-order-heading">
            <div class="crm-finance-section-heading"><i></i><h3>关联订单</h3></div>
            <button class="secondary-button" type="button" :disabled="orderSelectionLocked" data-ai-action="finance.orders.add" @click="openOrderPicker">
              <Plus /> 添加订单
            </button>
          </header>
          <div class="crm-finance-order-table-wrap">
            <table class="crm-finance-order-table">
              <thead><tr><th>订单 / 项目</th><th>订单金额</th><th>可申请金额</th><th>分配到产品（可选）</th><th>本次开票金额</th><th>操作</th></tr></thead>
              <tbody>
                <tr v-for="line in taskOrderItems" :key="line.orderNo">
                  <td><strong>{{ line.orderNo }}</strong><span>{{ line.projectName || line.customer || "-" }}</span></td>
                  <td>¥{{ money(line.order?.totalAmount) }}</td>
                  <td>¥{{ money(orderFinanceRemaining(line.order)) }}</td>
                  <td>
                    <OrderFormSelect
                      v-model="line.productNo"
                      :options="taskOrderProductOptions(line)"
                      placeholder="按订单自动分配"
                      aria-label="分配到产品"
                      @change="updateTaskOrderProduct(line)"
                    />
                  </td>
                  <td><input v-model.number="line.amount" type="number" min="0.01" step="0.01" :max="line.productNo ? productFinanceRemaining(line.products.find((product) => product.productNo === line.productNo), line.order) : orderFinanceRemaining(line.order)" :aria-label="`${line.orderNo}本次开票金额`" @input="syncTaskOrderTotal" /></td>
                  <td><button class="icon-button danger" type="button" title="移除订单" :aria-label="`移除订单${line.orderNo}`" @click="removeTaskOrderLine(line.orderNo)"><Trash2 /></button></td>
                </tr>
                <tr v-if="!taskOrderItems.length"><td colspan="6" class="empty-table">尚未添加订单</td></tr>
              </tbody>
            </table>
          </div>
          <div class="crm-finance-amount-row">
            <label><span>非订单金额</span><input v-model.number="taskForm.nonOrderAmount" type="number" min="0" step="0.01" data-ai-field="finance.non-order-amount" @input="syncNonOrderFinanceAmount" /></label>
            <strong>本次开票合计：¥{{ money(taskForm.amount) }}</strong>
          </div>
        </section>

        <section class="crm-finance-record-section">
          <div class="crm-finance-section-heading"><i></i><h3>开票信息</h3></div>
          <div class="crm-finance-record-grid">
            <label class="crm-finance-field">
              <span>发票类型</span>
              <OrderFormSelect v-model="taskForm.invoiceType" :options="invoiceTypeOptions" :clearable="false" :searchable="false" aria-label="发票类型" />
            </label>
            <label class="crm-finance-field">
              <span>开票属性</span>
              <OrderFormSelect v-model="taskForm.invoiceAttribute" :options="invoiceAttributeOptions" :clearable="false" :searchable="false" aria-label="开票属性" />
            </label>
            <fieldset class="crm-finance-direct-field">
              <legend>是否直接开票</legend>
              <div class="segmented-control">
                <button type="button" :class="{ active: !taskForm.directIssue }" @click="taskForm.directIssue = false">保存开票申请</button>
                <button type="button" :class="{ active: taskForm.directIssue }" @click="taskForm.directIssue = true">直接开票</button>
              </div>
            </fieldset>
            <label v-if="taskForm.directIssue" class="crm-finance-field"><span>发票号码</span><input v-model.trim="taskForm.invoiceNo" aria-label="发票号码" data-ai-field="invoice.number" /></label>
            <label v-if="taskForm.directIssue" class="crm-finance-field"><span>开票日期</span><input v-model="taskForm.operationDate" type="date" aria-label="开票日期" data-ai-field="invoice.date" /></label>
            <AttachmentUploadField
              id="invoice-create-attachments"
              ref="taskAttachmentField"
              v-model="taskForm.attachmentsText"
              class="crm-finance-wide-field"
              label="开票附件"
              accept=".pdf,.png,.jpg,.jpeg"
            />
            <label class="crm-finance-field crm-finance-wide-field"><span>说明</span><textarea v-model.trim="taskForm.note" rows="3" /></label>
          </div>
        </section>
      </div>
      <template #footer>
        <button class="secondary-button" type="button" @click="requestCreateClose">取消</button>
        <button
          class="primary-button"
          type="button"
          :disabled="busy || !taskForm.customer || !taskForm.companyEntityId || taskForm.amount <= 0 || (!taskOrderItems.length && taskForm.nonOrderAmount <= 0) || (selectedOrder?.orderType !== 'internal' && !selectedTaskCrmCustomer)"
          data-ai-action="invoice.record.save"
          @click="createTask"
        >
          {{ busy ? "保存中..." : (taskForm.directIssue ? "保存并开票" : "保存开票申请") }}
        </button>
      </template>
    </ModalDialog>

    <ModalDialog
      v-if="orderPickerOpen"
      title="选择关联订单"
      wide
      :elevated="Boolean(financeDetailTarget)"
      :busy="orderPickerBusy"
      @close="orderPickerOpen = false"
    >
      <div class="crm-finance-order-picker">
        <label class="search-box">
          <Search /><span class="sr-only">搜索订单</span>
          <input v-model.trim="orderPickerQuery" type="search" aria-label="搜索订单" placeholder="搜索订单号、客户、项目或我司主体" autofocus />
        </label>
        <p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p>
        <div class="table-scroll">
          <table class="data-table crm-finance-order-picker-table">
            <caption class="sr-only">可关联到本次财务记录的生产订单</caption>
            <thead><tr><th>选择</th><th>订单 / 项目</th><th>客户</th><th>我司主体</th><th>订单金额</th><th>可申请金额</th><th>状态</th></tr></thead>
            <tbody>
              <tr
                v-for="order in orderPickerOptions"
                :key="order.orderNo"
                :class="{ selected: orderPickerSelectedNos.includes(order.orderNo) }"
                tabindex="0"
                :aria-label="`${orderPickerSelectedNos.includes(order.orderNo) ? '取消选择' : '选择'}订单${order.orderNo}`"
                :aria-selected="orderPickerSelectedNos.includes(order.orderNo)"
                @click="toggleOrderPickerSelection(order.orderNo)"
                @keydown.enter.prevent="toggleOrderPickerSelection(order.orderNo)"
                @keydown.space.prevent="toggleOrderPickerSelection(order.orderNo)"
              >
                <td><input type="checkbox" :checked="orderPickerSelectedNos.includes(order.orderNo)" :aria-label="`选择订单${order.orderNo}`" @click.stop="toggleOrderPickerSelection(order.orderNo)" /></td>
                <td><strong>{{ order.orderNo }}</strong><span>{{ order.projectName || order.title || "-" }}</span></td>
                <td>{{ order.customer || "-" }}</td>
                <td>{{ orderCompanyName(order) || "-" }}</td>
                <td>¥{{ money(order.totalAmount) }}</td>
                <td>¥{{ money(orderFinanceRemaining(order)) }}</td>
                <td>{{ order.stageLabel || order.stage || "-" }}</td>
              </tr>
              <tr v-if="!orderPickerOptions.length"><td colspan="7" class="empty-table">暂无匹配订单</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <template #footer>
        <span class="toolbar-description">已选择 {{ orderPickerSelectedNos.length }} 行订单</span>
        <button class="secondary-button" type="button" @click="orderPickerOpen = false">取消</button>
        <button class="primary-button" type="button" :disabled="orderPickerBusy || !orderPickerSelectedNos.length" data-ai-action="finance.orders.confirm" @click="confirmOrderPicker">
          {{ orderPickerBusy ? "读取中..." : "确认选择" }}
        </button>
      </template>
    </ModalDialog>

    <ModalDialog
      v-if="receiptOpen"
      title="新增收款"
      wide
      drawer
      :busy="busy"
      @close="requestReceiptClose"
    >
      <div class="crm-finance-drawer-content">
        <p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p>

        <section class="crm-finance-party-section">
          <div class="crm-finance-section-heading"><i></i><h3>收款主体</h3></div>
          <div class="crm-finance-party-grid">
            <section class="crm-finance-party-card">
              <header><h4>付款客户</h4><span>客户与工商信息</span></header>
              <CrmCustomerPicker v-model="selectedReceiptCrmCustomer" label="选择客户" required placeholder="搜索 CRM 客户" @select="handleReceiptCrmCustomerSelect" />
              <div class="crm-finance-business-panel">
                <header>
                  <strong>客户工商信息</strong>
                  <div v-if="selectedReceiptCrmCustomer">
                    <button v-if="!financeCustomerBusinessEditing" class="text-button" type="button" :disabled="financeCustomerBusinessLoading || selectedReceiptCrmCustomer?.canEdit !== true" @click="beginFinanceCustomerBusinessEdit">编辑</button>
                    <template v-else>
                      <button class="text-button" type="button" @click="cancelFinanceCustomerBusinessEdit">取消</button>
                      <button class="text-button" type="button" :disabled="financeCustomerBusinessSaving" @click="saveFinanceCustomerBusinessInfo">{{ financeCustomerBusinessSaving ? "保存中" : "保存" }}</button>
                    </template>
                  </div>
                </header>
                <div class="crm-finance-business-grid">
                  <label v-for="field in financeCustomerBusinessFields" :key="field.key">
                    <span>{{ field.label }}</span>
                    <input v-if="financeCustomerBusinessEditing" v-model.trim="financeCustomerBusinessDraft[field.key]" />
                    <strong v-else :title="financeCustomerBusinessInfo[field.key] || '-'">{{ financeCustomerBusinessLoading ? "读取中..." : (financeCustomerBusinessInfo[field.key] || "-") }}</strong>
                  </label>
                </div>
                <p v-if="financeCustomerBusinessError" class="crm-finance-field-error" role="alert">{{ financeCustomerBusinessError }}</p>
              </div>
            </section>

            <section class="crm-finance-party-card">
              <header><h4>我方主体</h4><span>从 CRM 主体中选择</span></header>
              <label class="crm-finance-field">
                <span>选择我司主体</span>
                <OrderFormSelect v-model="receiptForm.companyEntityId" :options="companyEntityOptions" :loading="companyEntitiesLoading" :invalid="Boolean(companyEntitiesError)" :clearable="false" placeholder="请选择 CRM 我司主体" aria-label="我司主体" />
              </label>
              <div class="crm-finance-business-panel">
                <header><strong>我方主体工商信息</strong></header>
                <div class="crm-finance-business-grid">
                  <label v-for="field in financeCustomerBusinessFields" :key="field.key">
                    <span>{{ field.label === "客户全称" ? "公司名称" : field.label }}</span>
                    <strong :title="companyBusinessValue(selectedCompanyEntity(receiptForm.companyEntityId), field.key) || '-'">{{ companyBusinessValue(selectedCompanyEntity(receiptForm.companyEntityId), field.key) || "-" }}</strong>
                  </label>
                </div>
                <p v-if="companyEntitiesError" class="crm-finance-field-error" role="alert">{{ companyEntitiesError }}</p>
              </div>
            </section>
          </div>
        </section>

        <section class="crm-finance-order-section">
          <header class="crm-finance-order-heading">
            <div class="crm-finance-section-heading"><i></i><h3>关联订单</h3></div>
            <button class="secondary-button" type="button" :disabled="orderSelectionLocked" @click="openOrderPicker"><Plus /> 添加订单</button>
          </header>
          <div class="crm-finance-order-table-wrap">
            <table class="crm-finance-order-table">
              <thead><tr><th>订单 / 项目</th><th>订单金额</th><th>应收余额</th><th>分配到产品（可选）</th><th>本次收款金额</th><th>操作</th></tr></thead>
              <tbody>
                <tr v-for="line in taskOrderItems" :key="line.orderNo">
                  <td><strong>{{ line.orderNo }}</strong><span>{{ line.projectName || line.customer || "-" }}</span></td>
                  <td>¥{{ money(line.order?.totalAmount) }}</td>
                  <td>¥{{ money(orderFinanceRemaining(line.order)) }}</td>
                  <td><OrderFormSelect v-model="line.productNo" :options="taskOrderProductOptions(line)" placeholder="按订单自动分配" aria-label="分配到产品" @change="updateTaskOrderProduct(line)" /></td>
                  <td><input v-model.number="line.amount" type="number" min="0.01" step="0.01" :max="line.productNo ? productFinanceRemaining(line.products.find((product) => product.productNo === line.productNo), line.order) : orderFinanceRemaining(line.order)" :aria-label="`${line.orderNo}本次收款金额`" @input="syncTaskOrderTotal" /></td>
                  <td><button class="icon-button danger" type="button" title="移除订单" :aria-label="`移除订单${line.orderNo}`" @click="removeTaskOrderLine(line.orderNo)"><Trash2 /></button></td>
                </tr>
                <tr v-if="!taskOrderItems.length"><td colspan="6" class="empty-table">尚未添加订单</td></tr>
              </tbody>
            </table>
          </div>
          <div class="crm-finance-amount-row">
            <label><span>非订单金额</span><input v-model.number="receiptForm.nonOrderAmount" type="number" min="0" step="0.01" data-ai-field="payment.non-order-amount" @input="syncNonOrderFinanceAmount" /></label>
            <strong>本次收款合计：¥{{ money(receiptForm.amount) }}</strong>
          </div>
        </section>

        <section class="crm-finance-record-section">
          <div class="crm-finance-section-heading"><i></i><h3>收款信息</h3></div>
          <div class="crm-finance-record-grid">
            <label class="crm-finance-field"><span>收款方式</span><OrderFormSelect v-model="receiptForm.paymentMethod" :options="paymentMethodOptions" :clearable="false" :searchable="false" aria-label="收款方式" /></label>
            <label class="crm-finance-field"><span>到账时间</span><input v-model="receiptForm.receivedAt" type="datetime-local" aria-label="到账时间" /></label>
            <label class="crm-finance-field"><span>收款凭证号</span><input v-model.trim="receiptForm.receiptNo" placeholder="留空时自动生成" /></label>
            <label class="crm-finance-field"><span>银行流水号（可选）</span><input v-model.trim="receiptForm.bankReference" /></label>
            <AttachmentUploadField
              id="payment-create-attachments"
              ref="receiptAttachmentField"
              v-model="receiptForm.attachmentsText"
              class="crm-finance-wide-field"
              label="收款附件"
              accept=".pdf,.png,.jpg,.jpeg"
            />
            <label class="crm-finance-field crm-finance-wide-field"><span>说明</span><textarea v-model.trim="receiptForm.note" rows="3" /></label>
          </div>
        </section>
      </div>
      <template #footer>
        <button class="secondary-button" type="button" @click="requestReceiptClose">取消</button>
        <button class="primary-button" type="button" :disabled="busy || !selectedReceiptCrmCustomer || !receiptForm.customer || !receiptForm.companyEntityId || receiptForm.amount <= 0 || (!taskOrderItems.length && receiptForm.nonOrderAmount <= 0)" data-ai-action="payment.record.save" @click="createReceipt">
          {{ busy ? "保存中..." : "保存收款" }}
        </button>
      </template>
    </ModalDialog>

    <ModalDialog
      v-if="financeDetailTarget"
      :title="financeDetailTitle"
      wide
      drawer
      :busy="busy"
      @close="closeFinanceDetail"
    >
      <div class="crm-finance-drawer-content crm-finance-detail-drawer">
        <header class="crm-finance-detail-summary">
          <div class="crm-finance-detail-symbol"><Target /></div>
          <div class="crm-finance-detail-heading">
            <strong>{{ financeDetailTarget.customer || "-" }}</strong>
            <span>{{ financeDetailSubtitle }}</span>
          </div>
          <span class="crm-finance-status-pill" :class="crmFinanceStatusClass(financeDetailTarget)">
            {{ crmFinanceStatusLabel(financeDetailTarget) }}
          </span>
        </header>

        <p v-if="financeDetailError" class="crm-finance-detail-error" role="alert">
          {{ financeDetailError }}
        </p>

        <section class="crm-finance-party-section">
          <div class="crm-finance-section-heading"><i></i><h3>{{ title }}主体</h3></div>
          <div class="crm-finance-party-grid">
            <section class="crm-finance-party-card">
              <header><h4>{{ kind === "invoice" ? "开票客户" : "付款客户" }}</h4></header>
              <CrmCustomerPicker
                v-if="financeDetailMode === 'edit' && kind === 'invoice'"
                v-model="selectedTaskCrmCustomer"
                label="选择客户"
                required
                placeholder="搜索 CRM 客户"
                @select="handleTaskCrmCustomerSelect"
              />
              <CrmCustomerPicker
                v-else-if="financeDetailMode === 'edit'"
                v-model="selectedReceiptCrmCustomer"
                label="选择客户"
                required
                placeholder="搜索 CRM 客户"
                @select="handleReceiptCrmCustomerSelect"
              />
              <div class="crm-finance-business-panel" :class="{ 'is-readonly': financeDetailMode !== 'edit' }">
                <header v-if="financeDetailMode === 'edit'">
                  <strong>客户工商信息</strong>
                  <div>
                    <button v-if="!financeCustomerBusinessEditing" class="text-button" type="button" :disabled="financeCustomerBusinessLoading || activeFinanceCustomer()?.canEdit !== true" @click="beginFinanceCustomerBusinessEdit"><Pencil /> 编辑</button>
                    <template v-else>
                      <button class="text-button" type="button" @click="cancelFinanceCustomerBusinessEdit">取消</button>
                      <button class="text-button" type="button" :disabled="financeCustomerBusinessSaving" @click="saveFinanceCustomerBusinessInfo">{{ financeCustomerBusinessSaving ? "保存中" : "保存" }}</button>
                    </template>
                  </div>
                </header>
                <div class="crm-finance-business-grid">
                  <label v-for="field in financeCustomerBusinessFields" :key="field.key">
                    <span>{{ field.label }}</span>
                    <input v-if="financeDetailMode === 'edit' && financeCustomerBusinessEditing" v-model.trim="financeCustomerBusinessDraft[field.key]" />
                    <strong v-else :title="(financeDetailMode === 'edit' ? financeCustomerBusinessInfo[field.key] : financeDetailCustomerSnapshot[field.key]) || '-'">
                      {{ financeCustomerBusinessLoading && financeDetailMode === "edit" ? "读取中..." : ((financeDetailMode === "edit" ? financeCustomerBusinessInfo[field.key] : financeDetailCustomerSnapshot[field.key]) || "-") }}
                    </strong>
                  </label>
                </div>
                <p v-if="financeCustomerBusinessError && financeDetailMode === 'edit'" class="crm-finance-field-error" role="alert">{{ financeCustomerBusinessError }}</p>
              </div>
            </section>
            <section class="crm-finance-party-card">
              <header><h4>我方主体</h4></header>
              <label v-if="financeDetailMode === 'edit' && kind === 'invoice'" class="crm-finance-field">
                <span>选择我司主体</span>
                <OrderFormSelect v-model="taskForm.companyEntityId" :options="companyEntityOptions" :loading="companyEntitiesLoading" :clearable="false" placeholder="请选择 CRM 我司主体" aria-label="编辑我司主体" />
              </label>
              <label v-else-if="financeDetailMode === 'edit'" class="crm-finance-field">
                <span>选择我司主体</span>
                <OrderFormSelect v-model="receiptForm.companyEntityId" :options="companyEntityOptions" :loading="companyEntitiesLoading" :clearable="false" placeholder="请选择 CRM 我司主体" aria-label="编辑我司主体" />
              </label>
              <div class="crm-finance-business-panel is-readonly">
                <div class="crm-finance-business-grid">
                  <label v-for="field in financeCustomerBusinessFields" :key="field.key">
                    <span>{{ field.label === "客户全称" ? "公司名称" : field.label }}</span>
                    <strong :title="companyBusinessValue(financeDetailMode === 'edit' ? selectedCompanyEntity(kind === 'invoice' ? taskForm.companyEntityId : receiptForm.companyEntityId) : financeDetailCompanySnapshot, field.key) || '-'">
                      {{ companyBusinessValue(financeDetailMode === "edit" ? selectedCompanyEntity(kind === "invoice" ? taskForm.companyEntityId : receiptForm.companyEntityId) : financeDetailCompanySnapshot, field.key) || "-" }}
                    </strong>
                  </label>
                </div>
              </div>
            </section>
          </div>
        </section>

        <section class="crm-finance-order-section">
          <header class="crm-finance-order-heading">
            <div class="crm-finance-section-heading"><i></i><h3>关联订单</h3></div>
            <button v-if="financeDetailMode === 'edit'" class="secondary-button" type="button" data-ai-action="finance.orders.open" @click="openOrderPicker"><Plus /> 添加订单</button>
          </header>
          <div class="crm-finance-order-table-wrap">
            <table v-if="financeDetailMode === 'edit'" class="crm-finance-order-table">
              <caption class="sr-only">编辑本条{{ title }}记录关联的生产订单</caption>
              <thead><tr><th>订单 / 项目</th><th>订单金额</th><th>可申请余额</th><th>产品分配（可选）</th><th>本次{{ title }}金额</th><th>操作</th></tr></thead>
              <tbody>
                <tr v-for="line in taskOrderItems" :key="line.orderNo">
                  <td><strong>{{ line.orderNo }}</strong><span>{{ line.projectName || line.customer || "-" }}</span></td>
                  <td>¥{{ money(line.order?.totalAmount) }}</td>
                  <td>¥{{ money(orderFinanceRemaining(line.order)) }}</td>
                  <td><OrderFormSelect v-model="line.productNo" :options="taskOrderProductOptions(line)" placeholder="按订单分配" :aria-label="`${line.orderNo}产品分配`" @change="updateTaskOrderProduct(line)" /></td>
                  <td><input v-model.number="line.amount" type="number" min="0.01" step="0.01" :aria-label="`${line.orderNo}本次${title}金额`" @input="syncTaskOrderTotal" /></td>
                  <td><button class="icon-button danger" type="button" :aria-label="`移除订单${line.orderNo}`" @click="removeTaskOrderLine(line.orderNo)"><Trash2 /></button></td>
                </tr>
                <tr v-if="!taskOrderItems.length"><td colspan="6" class="crm-finance-empty">尚未添加订单</td></tr>
              </tbody>
            </table>
            <table v-else class="crm-finance-order-table crm-finance-detail-order-table">
              <caption class="sr-only">本条{{ title }}记录关联的生产订单</caption>
              <thead>
                <tr><th>订单 / 项目</th><th>产品分配</th><th>本次{{ title }}金额</th><th v-if="kind === 'payment'">退款金额</th></tr>
              </thead>
              <tbody>
                <tr v-for="line in financeDetailOrderLines" :key="`${line.orderNo}-${line.productNo || line.id || ''}`">
                  <td><strong>{{ line.orderNo }}</strong><span>{{ line.order?.projectName || line.order?.title || "-" }}</span></td>
                  <td><strong>{{ financeDetailProductName(line) }}</strong><span>{{ line.productNo || "订单级分配" }}</span></td>
                  <td class="crm-finance-money-cell">¥{{ money(line.amount) }}</td>
                  <td v-if="kind === 'payment'" class="crm-finance-money-cell">¥{{ money(line.refundedAmount) }}</td>
                </tr>
                <tr v-if="!financeDetailOrderLines.length">
                  <td :colspan="kind === 'payment' ? 4 : 3" class="crm-finance-empty">本记录未关联生产订单</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="financeDetailMode === 'edit'" class="crm-finance-amount-row">
            <label v-if="kind === 'invoice'"><span>非订单金额</span><input v-model.number="taskForm.nonOrderAmount" type="number" min="0" step="0.01" aria-label="编辑非订单开票金额" @input="syncTaskOrderTotal" /></label>
            <label v-else><span>非订单金额</span><input v-model.number="receiptForm.nonOrderAmount" type="number" min="0" step="0.01" aria-label="编辑非订单收款金额" @input="syncNonOrderFinanceAmount" /></label>
            <strong>本次{{ title }}合计：¥{{ money(kind === "invoice" ? taskForm.amount : receiptForm.amount) }}</strong>
          </div>
          <div v-else class="crm-finance-detail-totals">
            <span>非订单金额 <strong>¥{{ money(financeDetailNonOrderAmount) }}</strong></span>
            <span>本次{{ title }}合计 <strong>¥{{ money(financeDetailTarget.amount) }}</strong></span>
          </div>
        </section>

        <section class="crm-finance-record-section">
          <div class="crm-finance-section-heading"><i></i><h3>{{ financeDetailMode === "issue" ? "开票登记" : `${title}信息` }}</h3></div>

          <div v-if="financeDetailMode === 'view'" class="crm-finance-detail-values">
            <template v-if="kind === 'invoice'">
              <label><span>申请编号</span><strong>{{ financeDetailTarget.taskNo || "-" }}</strong></label>
              <label><span>申请时间</span><strong>{{ formatFinanceTime(financeDetailTarget.requestedAt) }}</strong></label>
              <label><span>发票类型</span><strong>{{ financeDetailTarget.invoiceType || "-" }}</strong></label>
              <label><span>开票属性</span><strong>{{ financeDetailTarget.invoiceAttribute || "-" }}</strong></label>
              <label><span>发票号码</span><strong>{{ financeTaskReference(financeDetailTarget) || "-" }}</strong></label>
              <label><span>开票日期</span><strong>{{ financeDetailTarget.detail?.invoiceDate || "-" }}</strong></label>
              <label><span>申请人</span><strong>{{ financeDetailTarget.requestedBy || "-" }}</strong></label>
              <label><span>办理人</span><strong>{{ financeDetailTarget.handledBy || "-" }}</strong></label>
            </template>
            <template v-else>
              <label><span>收款凭证号</span><strong>{{ financeDetailTarget.receiptNo || "-" }}</strong></label>
              <label><span>到账时间</span><strong>{{ formatFinanceTime(financeDetailTarget.receivedAt) }}</strong></label>
              <label><span>收款方式</span><strong>{{ financeDetailTarget.paymentMethod || "-" }}</strong></label>
              <label><span>银行流水号</span><strong>{{ financeDetailTarget.bankReference || "-" }}</strong></label>
              <label><span>已核销金额</span><strong>¥{{ money(financeDetailTarget.allocatedAmount) }}</strong></label>
              <label><span>未核销金额</span><strong>¥{{ money(financeDetailTarget.remainingAmount) }}</strong></label>
              <label><span>登记人</span><strong>{{ financeDetailTarget.createdBy || "-" }}</strong></label>
              <label><span>登记时间</span><strong>{{ formatFinanceTime(financeDetailTarget.createdAt || financeDetailTarget.receivedAt) }}</strong></label>
            </template>
            <label class="crm-finance-detail-wide-value"><span>说明</span><strong>{{ financeDetailTarget.note || "-" }}</strong></label>
          </div>

          <div v-else-if="financeDetailMode === 'edit'" class="crm-finance-record-grid">
            <template v-if="kind === 'invoice'">
              <label class="crm-finance-field"><span>发票类型</span><OrderFormSelect v-model="financeDetailForm.invoiceType" :options="invoiceTypeOptions" :clearable="false" :searchable="false" aria-label="编辑发票类型" /></label>
              <label class="crm-finance-field"><span>开票属性</span><OrderFormSelect v-model="financeDetailForm.invoiceAttribute" :options="invoiceAttributeOptions" :clearable="false" :searchable="false" aria-label="编辑开票属性" /></label>
            </template>
            <template v-else>
              <label class="crm-finance-field"><span>收款方式</span><OrderFormSelect v-model="financeDetailForm.paymentMethod" :options="paymentMethodOptions" :clearable="false" :searchable="false" aria-label="编辑收款方式" /></label>
              <label class="crm-finance-field"><span>到账时间</span><input v-model="financeDetailForm.receivedAt" type="datetime-local" aria-label="到账时间" /></label>
              <label class="crm-finance-field"><span>银行流水号</span><input v-model.trim="financeDetailForm.bankReference" /></label>
            </template>
            <label class="crm-finance-field crm-finance-wide-field"><span>说明</span><textarea v-model.trim="financeDetailForm.note" rows="3" /></label>
            <AttachmentUploadField
              id="finance-detail-attachments"
              ref="detailAttachmentField"
              v-model="financeDetailForm.attachmentsText"
              class="crm-finance-wide-field"
              :label="`补充${title}附件`"
              accept=".pdf,.png,.jpg,.jpeg"
            />
          </div>

          <div v-else class="crm-finance-record-grid crm-finance-issue-form">
            <label class="crm-finance-field"><span>发票号码</span><input v-model.trim="executionForm.invoiceNo" aria-label="发票号码" data-ai-field="invoice.issue.number" /></label>
            <label class="crm-finance-field"><span>开票日期</span><input v-model="executionForm.invoiceDate" type="date" aria-label="开票日期" data-ai-field="invoice.issue.date" /></label>
            <label class="crm-finance-field"><span>发票类型</span><OrderFormSelect v-model="executionForm.invoiceType" :options="invoiceTypeOptions" :clearable="false" :searchable="false" aria-label="开票发票类型" /></label>
            <label class="crm-finance-field"><span>开票属性</span><OrderFormSelect v-model="executionForm.invoiceAttribute" :options="invoiceAttributeOptions" :clearable="false" :searchable="false" aria-label="开票属性" /></label>
            <AttachmentUploadField
              id="invoice-issue-attachments"
              ref="issueAttachmentField"
              v-model="executionForm.attachmentsText"
              class="crm-finance-wide-field"
              label="发票凭证"
              accept=".pdf,.png,.jpg,.jpeg"
            />
            <label class="crm-finance-field crm-finance-wide-field"><span>开票说明</span><textarea v-model.trim="executionForm.note" rows="3" /></label>
          </div>
        </section>

        <section v-if="financeDetailAttachments.length" class="crm-finance-attachment-section">
          <div class="crm-finance-section-heading"><i></i><h3>{{ title }}附件</h3></div>
          <ul class="crm-finance-detail-attachments">
            <li v-for="file in financeDetailAttachments" :key="attachmentLabel(file)">
              <FileText />
              <span :title="attachmentLabel(file)">{{ attachmentLabel(file) }}</span>
              <button type="button" :aria-label="`查看附件${attachmentLabel(file)}`" @click="openFinanceAttachments(financeDetailTarget, financeDetailAttachments, attachmentLabel(file), `${title}附件`)">
                <Eye /> 查看
              </button>
            </li>
          </ul>
        </section>

        <section v-if="financeVoidConfirmOpen" class="crm-finance-void-confirm" role="alertdialog" aria-labelledby="finance-void-title">
          <div><strong id="finance-void-title">确认作废这条{{ title }}记录？</strong><span>作废后会同步回退这条记录对应的订单金额。</span></div>
          <button type="button" class="secondary-button" @click="financeVoidConfirmOpen = false">取消</button>
          <button type="button" class="danger-button" :disabled="busy" data-ai-action="finance.record.void.confirm" @click="voidFinanceDetail">{{ busy ? "处理中..." : "确认" }}</button>
        </section>
      </div>

      <template #footer>
        <template v-if="financeDetailMode === 'view'">
          <button class="secondary-button" type="button" @click="closeFinanceDetail">取消</button>
          <button v-if="financeDetailCanEdit" class="secondary-button" type="button" data-ai-action="finance.record.edit" @click="beginFinanceDetailEdit"><Pencil /> 编辑</button>
          <button v-if="financeDetailCanVoid" class="danger-button" type="button" data-ai-action="finance.record.void" @click="financeVoidConfirmOpen = true"><Ban /> 作废</button>
          <button v-if="financeDetailIsPending && canFinanceActions" class="primary-button" type="button" data-ai-action="invoice.record.issue" @click="beginFinanceIssue"><FileCheck2 /> 去开票</button>
        </template>
        <template v-else-if="financeDetailMode === 'edit'">
          <button class="secondary-button" type="button" @click="cancelFinanceDetailMode">取消</button>
          <button class="primary-button" type="button" :disabled="busy" data-ai-action="finance.record.save" @click="saveFinanceDetail"><Save />{{ busy ? "保存中..." : "保存" }}</button>
        </template>
        <template v-else>
          <button class="secondary-button" type="button" @click="cancelFinanceDetailMode">取消</button>
          <button class="primary-button" type="button" :disabled="busy || !financeDetailHasIssueEvidence" data-ai-action="invoice.issue.confirm" @click="executeTask"><FileCheck2 />{{ busy ? "开票中..." : "确认开票" }}</button>
        </template>
      </template>
    </ModalDialog>

    <UnsavedChangesDialog
      :open="financeDiscardConfirmOpen"
      :message="financeDiscardMessage"
      fallback-focus-selector="[data-ai-action='finance.record.save'], [data-ai-action='invoice.record.save'], [data-ai-action='payment.record.save']"
      @cancel="cancelFinanceDiscard"
      @confirm="confirmFinanceDiscard"
    />

    <ContractScanViewer
      v-if="attachmentViewerTarget"
      :open="Boolean(attachmentViewerTarget)"
      :order="attachmentViewerTarget.order"
      :files="attachmentViewerTarget.files"
      :initial-file="attachmentViewerTarget.initialFile"
      :title="attachmentViewerTarget.title"
      empty-title="暂无可预览附件"
      empty-description="该财务记录没有登记可查看的附件。"
      @close="attachmentViewerTarget = null"
    />
</template>

<style scoped>
.crm-finance-page {
  display: flex;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  padding: 12px;
  background: #f1f5f9;
}

.crm-finance-list-panel {
  display: flex;
  width: 100%;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #dbe3ee;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 1px 3px rgb(15 23 42 / 5%);
}

.crm-finance-alert,
.crm-finance-detail-error {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0;
  border-bottom: 1px solid #fde68a;
  background: #fffbeb;
  color: #92400e;
  padding: 9px 14px;
  font-size: 12px;
  font-weight: 650;
  line-height: 1.5;
}
.crm-finance-alert > span { min-width: 0; flex: 1; }
.crm-finance-alert-action { border: 0; background: transparent; color: inherit; padding: 2px 4px; font-size: 12px; font-weight: 750; text-decoration: underline; }
.crm-finance-alert-action:disabled { opacity: .55; }

.crm-finance-alert.error,
.crm-finance-detail-error {
  border-color: #fecaca;
  background: #fef2f2;
  color: #b91c1c;
}

.crm-finance-list-toolbar {
  display: flex;
  min-height: 54px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid #e5e7eb;
  padding: 9px 14px;
}

.crm-finance-list-toolbar h1 { margin: 0; color: #111827; font-size: 15px; font-weight: 750; }
.crm-finance-toolbar-title { display: flex; min-width: 0; align-items: center; gap: 9px; }
.crm-finance-order-context { display: inline-flex; min-width: 0; align-items: center; gap: 5px; border: 1px solid #bfdbfe; border-radius: 5px; background: #eff6ff; color: #1d4ed8; padding: 4px 5px 4px 8px; font-size: 11px; font-weight: 700; }
.crm-finance-order-context button { display: inline-flex; width: 20px; height: 20px; align-items: center; justify-content: center; border: 0; border-radius: 4px; background: transparent; color: inherit; padding: 0; }
.crm-finance-order-context button:hover { background: #dbeafe; }
.crm-finance-order-context svg { width: 12px; height: 12px; }
.crm-finance-toolbar-actions { display: flex; align-items: center; gap: 8px; }
.crm-finance-toolbar-actions svg,
.crm-finance-reset-button svg { width: 14px; height: 14px; }
.crm-finance-reset-button {
  display: inline-flex;
  height: 34px;
  align-items: center;
  gap: 6px;
  border: 1px solid #f59e0b;
  border-radius: 6px;
  background: #f59e0b;
  color: #fff;
  padding: 0 11px;
  font-size: 12px;
  font-weight: 700;
}

.crm-finance-list-scroll {
  min-width: 0;
  min-height: 0;
  flex: 1;
  overflow: auto;
  cursor: grab;
  scrollbar-width: thin;
}
.crm-finance-list-scroll:active { cursor: grabbing; }

.crm-finance-list-table {
  width: 100%;
  min-width: 1168px;
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
  color: #475569;
  font-size: 12px;
}
.crm-finance-order-table {
  width: 100%;
  min-width: 1780px;
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
  color: #475569;
  font-size: 12px;
}
.crm-finance-order-sequence-column { width: 56px; }
.crm-finance-order-project-column { width: 250px; }
.crm-finance-order-customer-column { width: 200px; }
.crm-finance-order-number-column { width: 170px; }
.crm-finance-order-date-column { width: 110px; }
.crm-finance-order-company-column { width: 200px; }
.crm-finance-order-money-column { width: 140px; }
.crm-finance-order-ratio-column { width: 110px; }
.crm-finance-order-status-column { width: 110px; }
.crm-finance-order-latest-column { width: 170px; }
.crm-finance-order-person-column { width: 110px; }
.crm-finance-order-table thead { position: sticky; top: 0; z-index: 15; }
.crm-finance-order-table th,
.crm-finance-order-table td {
  overflow: hidden;
  border-right: 1px solid #edf1f5;
  border-bottom: 1px solid #edf1f5;
  padding: 8px 10px;
  text-overflow: ellipsis;
  vertical-align: middle;
  white-space: nowrap;
}
.crm-finance-order-table th:last-child,
.crm-finance-order-table td:last-child { border-right: 0; }
.crm-finance-sequence-column { width: 48px; }
.crm-finance-customer-column { width: 230px; }
.crm-finance-company-column { width: 220px; }
.crm-finance-order-count-column { width: 90px; }
.crm-finance-money-column { width: 150px; }
.crm-finance-reference-column { width: 180px; }
.crm-finance-status-column { width: 130px; }
.crm-finance-list-table thead { position: sticky; top: 0; z-index: 15; }
.crm-finance-list-table th,
.crm-finance-list-table td { border-bottom: 1px solid #edf1f5; padding: 8px 10px; vertical-align: middle; }
.crm-finance-heading-row th {
  height: 38px;
  background: #f8fafc;
  color: #475569;
  font-size: 11px;
  font-weight: 750;
  text-align: center;
  white-space: nowrap;
}
.crm-finance-filter-row th { height: 38px; background: #fff; padding: 5px 7px; }
.crm-finance-filter-row th:empty { background: #fff; }
.crm-finance-sticky-sequence { position: sticky; left: 0; z-index: 17; text-align: center; }
.crm-finance-sticky-customer { position: sticky; left: 48px; z-index: 16; border-right: 1px solid #edf1f5; background: #fff; box-shadow: 5px 0 10px -8px rgb(15 23 42 / 30%); }
.crm-finance-heading-row .crm-finance-sticky-sequence,
.crm-finance-heading-row .crm-finance-sticky-customer { background: #f8fafc; }
.crm-finance-filter-row .crm-finance-sticky-sequence,
.crm-finance-filter-row .crm-finance-sticky-customer { background: #fff; }
.crm-finance-column-filter { position: relative; display: block; }
.crm-finance-column-filter input {
  width: 100%;
  height: 26px;
  border: 1px solid #e2e8f0;
  border-radius: 5px;
  background: #fff;
  color: #334155;
  padding: 0 25px 0 8px;
  font-size: 11px;
  outline: 0;
}
.crm-finance-column-filter input:focus { border-color: #93c5fd; box-shadow: 0 0 0 2px #dbeafe; }
.crm-finance-column-filter button {
  position: absolute;
  top: 50%;
  right: 4px;
  display: grid;
  width: 18px;
  height: 18px;
  transform: translateY(-50%);
  place-items: center;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #94a3b8;
  padding: 0;
}
.crm-finance-column-filter button:hover { background: #f1f5f9; color: #475569; }
.crm-finance-column-filter svg { width: 11px; height: 11px; }
.crm-finance-stage-filter { display: inline-flex; min-height: 24px; align-items: center; border-radius: 5px; background: #eff6ff; color: #1d4ed8; padding: 0 8px; font-size: 10px; font-weight: 700; }
.crm-finance-order-row { outline: 0; }
.crm-finance-order-row.is-actionable { cursor: pointer; }
.crm-finance-order-row td { height: 49px; background: #fff; transition: background-color 120ms ease; }
.crm-finance-order-row:nth-child(even) td { background: #fbfdff; }
.crm-finance-order-row.is-actionable:hover td,
.crm-finance-order-row.is-actionable:focus-visible td { background: #eff6ff; }
.crm-finance-order-row.is-actionable:focus-visible td {
  box-shadow: inset 0 2px #2563eb, inset 0 -2px #2563eb;
}
.crm-finance-order-project-cell { color: #1d4ed8; font-weight: 700; }
.crm-finance-order-number-cell {
  color: #334155;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
}
.crm-finance-order-amount-cell {
  color: #334155;
  font-weight: 700;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.crm-finance-order-amount-cell.is-pending,
.crm-finance-order-amount-cell.is-outstanding { color: #a16207; }
.crm-finance-order-amount-cell.is-completed { color: #1d4ed8; }
.crm-finance-data-row { cursor: pointer; outline: 0; }
.crm-finance-data-row td { height: 58px; background: #fff; transition: background-color 120ms ease; }
.crm-finance-data-row:nth-child(even) td { background: #fbfdff; }
.crm-finance-data-row:hover td,
.crm-finance-data-row:focus-visible td { background: #eff6ff; }
.crm-finance-data-row:focus-visible td { box-shadow: inset 0 2px #2563eb, inset 0 -2px #2563eb; }
.crm-finance-data-row:hover .crm-finance-sticky-customer,
.crm-finance-data-row:focus-visible .crm-finance-sticky-customer { background: #eff6ff; }
.crm-finance-data-row td > strong,
.crm-finance-data-row td > span,
.crm-finance-data-row td > small { display: block; overflow: hidden; text-overflow: ellipsis; }
.crm-finance-data-row td > strong { color: #1f2937; font-weight: 700; white-space: nowrap; }
.crm-finance-data-row td > small { margin-top: 4px; color: #94a3b8; font-size: 10px; white-space: nowrap; }
.crm-finance-center-cell,
.crm-finance-money-cell,
.crm-finance-status-cell { text-align: center; font-variant-numeric: tabular-nums; }
.crm-finance-primary-money { color: #1d4ed8; font-weight: 750; }
.crm-finance-reference-cell { text-align: center; }
.crm-finance-attachment-button,
.crm-finance-issue-button {
  display: inline-flex;
  min-height: 24px;
  align-items: center;
  gap: 4px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #2563eb;
  padding: 2px 5px;
  font-size: 10px;
  font-weight: 700;
}
.crm-finance-attachment-button { margin-top: 3px; }
.crm-finance-attachment-button:hover,
.crm-finance-issue-button:hover { background: #dbeafe; }
.crm-finance-attachment-button svg { width: 12px; height: 12px; }
.crm-finance-status-pill {
  display: inline-flex;
  min-width: 72px;
  min-height: 26px;
  align-items: center;
  justify-content: center;
  border: 1px solid #bbf7d0;
  border-radius: 5px;
  background: #f0fdf4;
  color: #15803d;
  padding: 3px 8px;
  font-size: 11px;
  font-weight: 750;
  white-space: nowrap;
}
.crm-finance-status-pill.is-pending { border-color: #fde68a; background: #fffbeb; color: #a16207; }
.crm-finance-status-pill.is-processing { border-color: #bfdbfe; background: #eff6ff; color: #1d4ed8; }
.crm-finance-issue-button { margin-top: 4px; }
.crm-finance-empty { height: 150px !important; color: #94a3b8; text-align: center; }

.crm-finance-pagination {
  display: flex;
  min-height: 48px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border-top: 1px solid #e5e7eb;
  background: #f8fafc;
  padding: 8px 14px;
  color: #64748b;
  font-size: 11px;
}
.crm-finance-pagination nav { display: flex; align-items: center; gap: 4px; }
.crm-finance-pagination button {
  min-width: 28px;
  height: 28px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #475569;
  padding: 0 8px;
  font-size: 11px;
}
.crm-finance-pagination button:hover:not(:disabled),
.crm-finance-pagination button.active { background: #fff; color: #2563eb; box-shadow: 0 0 0 1px #e2e8f0; }
.crm-finance-pagination i { padding: 0 3px; color: #94a3b8; font-style: normal; }

.crm-finance-drawer-content { display: grid; min-width: 0; align-content: start; gap: 16px; }
.crm-finance-party-section,
.crm-finance-order-section,
.crm-finance-record-section,
.crm-finance-attachment-section {
  min-width: 0;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #fff;
  padding: 16px;
  box-shadow: 0 1px 2px rgb(15 23 42 / 3%);
}
.crm-finance-section-heading { display: flex; align-items: center; gap: 8px; margin-bottom: 13px; }
.crm-finance-section-heading i { width: 4px; height: 15px; border-radius: 2px; background: #2563eb; }
.crm-finance-section-heading h3 { margin: 0; color: #1f2937; font-size: 13px; font-weight: 750; }
.crm-finance-party-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 22px; }
.crm-finance-party-card { min-width: 0; border-top: 1px solid #f1f5f9; padding-top: 11px; }
.crm-finance-party-card > header { display: flex; min-height: 28px; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 8px; }
.crm-finance-party-card > header h4 { margin: 0; color: #475569; font-size: 12px; font-weight: 750; }
.crm-finance-party-card > header span { color: #94a3b8; font-size: 10px; }
.crm-finance-business-panel { margin-top: 10px; border: 1px solid #f1f5f9; border-radius: 6px; background: #f8fafc; padding: 10px; }
.crm-finance-business-panel > header { display: flex; min-height: 25px; align-items: center; justify-content: space-between; margin-bottom: 7px; }
.crm-finance-business-panel > header strong { color: #64748b; font-size: 11px; }
.crm-finance-business-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.crm-finance-business-grid label { display: grid; min-width: 0; gap: 4px; }
.crm-finance-business-grid label > span { color: #94a3b8; font-size: 10px; }
.crm-finance-business-grid label > strong,
.crm-finance-business-grid input {
  display: block;
  width: 100%;
  min-width: 0;
  height: 34px;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 5px;
  background: #fff;
  color: #334155;
  padding: 8px;
  font-size: 11px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.crm-finance-business-panel.is-readonly label > strong { background: #f8fafc; }
.crm-finance-field-error { margin: 8px 0 0; color: #b91c1c; font-size: 11px; }

.crm-finance-order-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.crm-finance-order-heading .crm-finance-section-heading { margin-bottom: 0; }
.crm-finance-order-table-wrap { overflow: auto; border: 1px solid #e2e8f0; border-radius: 6px; }
.crm-finance-order-table { width: 100%; min-width: 920px; table-layout: fixed; border-collapse: collapse; font-size: 11px; }
.crm-finance-order-table th { height: 36px; border-bottom: 1px solid #e2e8f0; background: #f8fafc; color: #64748b; padding: 0 9px; font-weight: 750; text-align: left; }
.crm-finance-order-table td { height: 52px; border-bottom: 1px solid #f1f5f9; color: #475569; padding: 7px 9px; }
.crm-finance-order-table tr:last-child td { border-bottom: 0; }
.crm-finance-order-table td > strong,
.crm-finance-order-table td > span { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.crm-finance-order-table td > strong { color: #1f2937; font-weight: 700; }
.crm-finance-order-table td > span { margin-top: 3px; color: #94a3b8; font-size: 10px; }
.crm-finance-order-table input { width: 100%; height: 34px; border: 1px solid #cbd5e1; border-radius: 5px; padding: 0 8px; text-align: right; }
.crm-finance-amount-row,
.crm-finance-detail-totals { display: flex; min-height: 48px; align-items: center; justify-content: flex-end; gap: 22px; border-top: 1px solid #f1f5f9; margin-top: 10px; padding-top: 10px; }
.crm-finance-amount-row label { display: flex; align-items: center; gap: 8px; color: #64748b; font-size: 11px; font-weight: 700; }
.crm-finance-amount-row input { width: 150px; height: 34px; border: 1px solid #cbd5e1; border-radius: 5px; padding: 0 8px; text-align: right; }
.crm-finance-amount-row > strong,
.crm-finance-detail-totals strong { color: #1d4ed8; font-size: 14px; font-variant-numeric: tabular-nums; }
.crm-finance-detail-totals span { color: #64748b; font-size: 11px; }

.crm-finance-record-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 11px 14px; }
.crm-finance-field { display: grid; min-width: 0; align-content: start; gap: 5px; color: #475569; font-size: 11px; font-weight: 700; }
.crm-finance-field > input,
.crm-finance-field > textarea {
  width: 100%;
  min-width: 0;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  background: #fff;
  color: #1f2937;
  padding: 0 10px;
  font-size: 12px;
  font-weight: 500;
  outline: 0;
}
.crm-finance-field > input { height: 36px; }
.crm-finance-field > textarea { min-height: 72px; padding-block: 8px; resize: vertical; }
.crm-finance-field > input:focus,
.crm-finance-field > textarea:focus { border-color: #60a5fa; box-shadow: 0 0 0 2px #dbeafe; }
.crm-finance-wide-field { grid-column: 1 / -1; }
.crm-finance-direct-field { display: flex; min-width: 0; align-items: center; gap: 10px; border: 0; margin: 0; padding: 0; }
.crm-finance-direct-field legend { color: #475569; font-size: 11px; font-weight: 700; }
.crm-finance-direct-field label { display: inline-flex; align-items: center; gap: 5px; color: #475569; font-size: 11px; }
.crm-finance-direct-field input { width: 16px; height: 16px; }

.crm-finance-order-picker { display: grid; min-height: 430px; align-content: start; gap: 12px; }
.crm-finance-order-picker .search-box { max-width: 520px; }
.crm-finance-order-picker-table td:first-child { width: 58px; text-align: center; }
.crm-finance-order-picker-table tbody tr { cursor: pointer; }

.crm-finance-detail-summary { display: flex; min-height: 62px; align-items: center; gap: 12px; border: 1px solid #dbeafe; border-radius: 7px; background: #fff; padding: 10px 13px; }
.crm-finance-detail-symbol { display: grid; width: 38px; height: 38px; flex: 0 0 38px; place-items: center; border: 1px solid #bfdbfe; border-radius: 7px; background: #eff6ff; color: #2563eb; }
.crm-finance-detail-symbol svg { width: 18px; height: 18px; }
.crm-finance-detail-heading { display: grid; min-width: 0; flex: 1; gap: 4px; }
.crm-finance-detail-heading strong { overflow: hidden; color: #111827; font-size: 14px; font-weight: 750; text-overflow: ellipsis; white-space: nowrap; }
.crm-finance-detail-heading span { color: #64748b; font-size: 11px; font-variant-numeric: tabular-nums; }
.crm-finance-detail-values { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); border-top: 1px solid #e5e7eb; border-left: 1px solid #e5e7eb; }
.crm-finance-detail-values label { display: grid; min-width: 0; min-height: 62px; align-content: center; gap: 6px; border-right: 1px solid #e5e7eb; border-bottom: 1px solid #e5e7eb; padding: 9px 11px; }
.crm-finance-detail-values label > span { color: #94a3b8; font-size: 10px; }
.crm-finance-detail-values label > strong { overflow: hidden; color: #334155; font-size: 12px; font-weight: 700; line-height: 1.5; text-overflow: ellipsis; white-space: nowrap; }
.crm-finance-detail-values .crm-finance-detail-wide-value { grid-column: 1 / -1; }
.crm-finance-detail-values .crm-finance-detail-wide-value strong { white-space: pre-wrap; }
.crm-finance-detail-order-table { min-width: 760px; }
.crm-finance-detail-attachments { margin: 0; border: 1px solid #e2e8f0; border-radius: 6px; padding: 0; list-style: none; }
.crm-finance-detail-attachments li { display: flex; min-height: 42px; align-items: center; gap: 8px; border-top: 1px solid #f1f5f9; padding: 6px 10px; }
.crm-finance-detail-attachments li:first-child { border-top: 0; }
.crm-finance-detail-attachments li > svg { width: 14px; height: 14px; color: #94a3b8; }
.crm-finance-detail-attachments li > span { min-width: 0; flex: 1; overflow: hidden; color: #475569; font-size: 11px; font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
.crm-finance-detail-attachments button { display: inline-flex; height: 28px; align-items: center; gap: 4px; border: 0; border-radius: 4px; background: transparent; color: #2563eb; padding: 0 7px; font-size: 10px; font-weight: 700; }
.crm-finance-detail-attachments button:hover { background: #eff6ff; }
.crm-finance-detail-attachments button svg { width: 12px; height: 12px; }
.crm-finance-void-confirm { display: flex; min-height: 64px; align-items: center; gap: 8px; border: 1px solid #fecaca; border-radius: 7px; background: #fff; padding: 10px 12px; box-shadow: 0 4px 16px rgb(127 29 29 / 10%); }
.crm-finance-void-confirm > div { display: grid; min-width: 0; flex: 1; gap: 4px; }
.crm-finance-void-confirm strong { color: #991b1b; font-size: 12px; }
.crm-finance-void-confirm span { color: #64748b; font-size: 10px; }
</style>
