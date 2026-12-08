<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import {
  CalendarDays,
  Download,
  LoaderCircle,
  Paperclip,
  Pencil,
  Plus,
  ReceiptText,
  RefreshCcw,
  Save,
  Trash2,
  Upload,
  X,
} from "@lucide/vue";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import OrderFormSelect from "@/components/ui/OrderFormSelect.vue";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import { useBusinessSettings } from "@/composables/useBusinessSettings";
import { useDialogFocus } from "@/composables/useDialogFocus";
import {
  shouldBypassPageUnload,
  useUnsavedChangesGuard,
} from "@/composables/useUnsavedChangesGuard";
import { useProductionOrderStore } from "@/stores/useProductionOrderStore";

const stageDefinitions = [
  { id: "all", label: "全部" },
  { id: "pending", label: "待分摊" },
  { id: "partial", label: "分摊中" },
  { id: "allocated", label: "已归集" },
];
const allocationLevels = [
  { value: "salesperson", label: "业务员" },
  { value: "customer", label: "客户" },
  { value: "order", label: "订单" },
];

const expenses = ref([]);
const orders = ref([]);
const employees = ref([]);
const customers = ref([]);
const companyEntities = ref([]);
const loading = ref(false);
const saving = ref(false);
const deleting = ref(false);
const loadError = ref("");
const drawerError = ref("");
const activeStage = ref("all");
const page = ref(1);
const query = ref("");
const orderContextNo = ref("");
const crmCustomerContextId = ref("");
const drawerOpen = ref(false);
const drawerMode = ref("view");
const selectedExpense = ref(null);
const discardConfirmOpen = ref(false);
const pendingDiscardAction = ref("close");
const deleteConfirmOpen = ref(false);
const originalForm = ref("");
const drawerRef = ref(null);
const listScrollRef = ref(null);
const deleteConfirmRef = ref(null);
const discardConfirmRef = ref(null);
const attachmentInput = ref(null);
const attachmentDragActive = ref(false);
const pendingFiles = ref([]);
const removedAttachmentIds = ref([]);
let allocationSequence = 0;
let listDragState = null;
let loadSequence = 0;
let attachmentDragDepth = 0;

const store = useProductionOrderStore();
const { values, loadBusinessSettings } = useBusinessSettings();
const canCreate = computed(() => {
  const roles = store.state.availableRoles || [];
  return roles.includes("sales") || roles.includes("handler") || roles.includes("finance") || roles.includes("manager");
});
const canEdit = canCreate;

const form = reactive({
  name: "",
  category: "",
  companyEntityId: "",
  amount: "",
  incurredAt: "",
  note: "",
  attachments: [],
  allocations: [],
});

const { handleKeydown: handleDrawerKeydown } = useDialogFocus(drawerRef, {
  open: drawerOpen,
  initialSelector: "[data-drawer-initial]",
  onEscape: () => requestClose(),
  lockScroll: true,
});
const { handleKeydown: handleDeleteConfirmKeydown } = useDialogFocus(deleteConfirmRef, {
  open: deleteConfirmOpen,
  initialSelector: "[data-confirm-initial]",
  onEscape: () => { if (!deleting.value) deleteConfirmOpen.value = false; },
});
const { handleKeydown: handleDiscardConfirmKeydown } = useDialogFocus(discardConfirmRef, {
  open: discardConfirmOpen,
  initialSelector: "[data-confirm-initial]",
  onEscape: () => { discardConfirmOpen.value = false; },
});

function localDate() {
  const now = new Date();
  const offset = now.getTimezoneOffset() * 60_000;
  return new Date(now.getTime() - offset).toISOString().slice(0, 10);
}

function numberValue(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function money(value) {
  return `¥${numberValue(value).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function text(value) {
  return String(value ?? "").trim() || "-";
}

function dateText(value) {
  return String(value || "").slice(0, 10) || "-";
}

function statusLabel(item) {
  if (item?.status === "allocated") return "已归集";
  if (item?.status === "partial") return "分摊中";
  return "待分摊";
}

function expenseName(item) {
  return String(item?.name || item?.subject || item?.category || item?.expenseNo || "").trim() || "-";
}

function companyEntityId(entity) {
  return String(entity?.id || entity?.entityId || "").trim();
}

function normalizeCompanyEntity(entity) {
  const id = companyEntityId(entity);
  const companyName = String(entity?.companyName || entity?.name || "").trim();
  return id && companyName ? { ...entity, id, companyName } : null;
}

function companyEntityFor(value) {
  const id = String(value || "").trim();
  return companyEntities.value.find((entity) => entity.id === id) || null;
}

function orderFor(orderNo) {
  return orders.value.find((item) => String(item.orderNo) === String(orderNo)) || null;
}

function employeeFor(employeeId) {
  return employees.value.find((item) => String(item.id || item.userId) === String(employeeId)) || null;
}

function customerFor(customerId) {
  return customers.value.find((item) => String(item.id || item.customerId) === String(customerId)) || null;
}

const categoryOptions = computed(() => (values.value.expense_categories || []).map((value) => ({
  value: String(value),
  label: String(value),
})));
const companyEntityOptions = computed(() => companyEntities.value.map((entity) => ({
  value: entity.id,
  label: entity.companyName,
})));
const employeeOptions = computed(() => employees.value.map((employee) => ({
  value: String(employee.id || employee.userId || ""),
  label: String(employee.name || employee.userName || employee.id || employee.userId || ""),
  searchText: [
    employee.name,
    employee.userName,
    employee.id,
    employee.userId,
    ...(employee.departments || []).map((department) => (
      typeof department === "string" ? department : department?.name
    )),
  ].filter(Boolean).join(" "),
})).filter((option) => option.value && option.label));
const customerOptions = computed(() => customers.value.map((customer) => ({
  value: String(customer.id || customer.customerId || ""),
  label: String(customer.shortName || customer.name || customer.customerName || customer.fullName || ""),
  searchText: [
    customer.fullName,
    customer.name,
    customer.customerName,
    customer.owner,
    customer.province,
    customer.city,
  ].filter(Boolean).join(" "),
})).filter((option) => option.value && option.label));
const orderOptions = computed(() => orders.value
    .filter((order) => !order.bonusSettled)
    .map((order) => ({
      value: String(order.orderNo),
      label: `${order.orderNo} · ${order.projectName || order.title || "未命名订单"} · ${order.customer || "未关联客户"}`,
      searchText: [
        order.orderNo,
        order.projectName,
        order.title,
        order.customer,
        order.customerName,
        order.sales,
      ].filter(Boolean).join(" "),
    })));

function targetOptions(row) {
  if (row.targetLevel === "customer") return customerOptions.value;
  if (row.targetLevel === "order") return orderOptions.value;
  return employeeOptions.value;
}

function allocationLevelLabel(level) {
  return allocationLevels.find((item) => item.value === level)?.label || "目标";
}

function allocationTargetSnapshot(row) {
  if (row.targetLevel === "customer") {
    const customer = customerFor(row.targetId);
    return customer ? {
      id: String(customer.id || customer.customerId || ""),
      customerId: String(customer.customerId || customer.id || ""),
      name: String(customer.name || customer.customerName || ""),
      shortName: String(customer.shortName || ""),
      fullName: String(customer.fullName || ""),
      owner: String(customer.owner || ""),
      ownerUserId: String(customer.ownerUserId || ""),
    } : (row.targetSnapshot || {});
  }
  if (row.targetLevel === "order") {
    const order = orderFor(row.targetId);
    return order ? {
      orderNo: String(order.orderNo || ""),
      projectName: String(order.projectName || order.title || ""),
      customer: String(order.customer || order.customerName || ""),
      crmCustomerId: String(order.crmCustomerId || ""),
      sales: String(order.sales || order.owner || ""),
    } : (row.targetSnapshot || {});
  }
  const employee = employeeFor(row.targetId);
  return employee ? {
    id: String(employee.id || employee.userId || ""),
    userId: String(employee.userId || employee.id || ""),
    name: String(employee.name || employee.userName || ""),
    departments: employee.departments || [],
  } : (row.targetSnapshot || {});
}

function targetLabel(row) {
  const option = targetOptions(row).find((item) => String(item.value) === String(row.targetId));
  if (option?.label) return option.label;
  const snapshot = row.targetSnapshot || {};
  if (row.targetLevel === "order") return snapshot.projectName
    ? `${snapshot.orderNo || row.targetId} · ${snapshot.projectName}`
    : String(snapshot.orderNo || row.targetId || "-");
  if (row.targetLevel === "customer") {
    return String(snapshot.shortName || snapshot.name || snapshot.fullName || snapshot.customerName || row.targetId || "-");
  }
  return String(snapshot.name || snapshot.userName || row.targetId || "-");
}

function allocationMeta(row) {
  const snapshot = allocationTargetSnapshot(row);
  if (row.targetLevel === "customer") return snapshot.owner ? `归属业务员：${snapshot.owner}` : "";
  if (row.targetLevel === "order") {
    const customer = snapshot.customer || snapshot.customerName || "未关联客户";
    const salesperson = snapshot.sales || snapshot.owner || "未配置业务员";
    return `${customer} · ${salesperson}`;
  }
  return "";
}

const filteredExpenses = computed(() => {
  const keyword = query.value.trim().toLocaleLowerCase("zh-CN");
  return expenses.value.filter((item) => {
    if (activeStage.value !== "all" && item.status !== activeStage.value) return false;
    if (crmCustomerContextId.value && String(item.crmCustomerId || "").trim() !== crmCustomerContextId.value) return false;
    if (orderContextNo.value && !(item.allocations || []).some((allocation) => (
      String(allocation?.orderNo || (allocation?.targetLevel === "order" ? allocation?.targetId : "")).trim() === orderContextNo.value
    ))) return false;
    if (!keyword) return true;
    return [
      item.expenseNo,
      item.name,
      item.category,
      item.companyName,
      item.customer,
      item.sales,
      item.createdBy,
      item.note,
      ...(item.allocations || []).flatMap((allocation) => [
        allocation.targetId,
        allocation.salespersonName,
        allocation.customerName,
        allocation.orderNo,
        allocation.projectName,
      ]),
    ].some((value) => String(value || "").toLocaleLowerCase("zh-CN").includes(keyword));
  });
});
const totalPages = computed(() => Math.max(1, Math.ceil(filteredExpenses.value.length / 20)));
const safePage = computed(() => Math.min(page.value, totalPages.value));
const pagedExpenses = computed(() => filteredExpenses.value.slice((safePage.value - 1) * 20, safePage.value * 20));
const stageTabs = computed(() => stageDefinitions.map((stage) => ({
  ...stage,
  count: stage.id === "all"
    ? expenses.value.length
    : expenses.value.filter((item) => item.status === stage.id).length,
  controls: "expense-stage-panel",
})));
const isEditing = computed(() => drawerMode.value !== "view");
const allocationDraftAmount = computed(() => form.allocations.reduce(
  (total, row) => total + (row.targetId && numberValue(row.amount) > 0 ? numberValue(row.amount) : 0),
  0,
));
const remainingAmount = computed(() => Math.max(0, numberValue(form.amount) - allocationDraftAmount.value));
const allocationOverAmount = computed(() => Math.max(0, allocationDraftAmount.value - numberValue(form.amount)));
const displayedAllocatedAmount = computed(() => allocationDraftAmount.value);
const drawerTitle = computed(() => (
  drawerMode.value === "create" ? "新增费用" : expenseName(selectedExpense.value)
));
const drawerSubtitle = computed(() => {
  if (drawerMode.value === "create") return "登记费用，可立即分摊或稍后处理";
  if (drawerMode.value === "edit") return `${statusLabel(selectedExpense.value)} · 正在编辑`;
  return `${statusLabel(selectedExpense.value)} · ${dateText(selectedExpense.value?.incurredAt)}`;
});

function comparableForm() {
  return JSON.stringify({
    name: form.name,
    category: form.category,
    companyEntityId: form.companyEntityId,
    amount: form.amount,
    incurredAt: form.incurredAt,
    note: form.note,
    removedAttachmentIds: removedAttachmentIds.value,
    pendingFiles: pendingFiles.value.map((file) => `${file.name}:${file.size}:${file.lastModified}`),
    allocations: form.allocations.map((row) => ({
      targetLevel: row.targetLevel,
      targetId: row.targetId,
      amount: row.amount,
    })),
  });
}

const formChanged = computed(() => isEditing.value && comparableForm() !== originalForm.value);
useUnsavedChangesGuard(
  () => (drawerOpen.value && formChanged.value) || saving.value || deleting.value,
  { message: "当前费用资料尚未保存，离开后本次修改不会保留。" },
);

function newAllocation(source = {}) {
  allocationSequence += 1;
  const targetLevel = allocationLevels.some((item) => item.value === source.targetLevel)
    ? source.targetLevel
    : (source.orderNo ? "order" : "salesperson");
  const targetId = source.targetId
    || (targetLevel === "salesperson" ? source.salespersonUserId : "")
    || (targetLevel === "customer" ? source.customerId : "")
    || (targetLevel === "order" ? source.orderNo : "")
    || "";
  return {
    key: `expense-allocation-${allocationSequence}`,
    targetLevel,
    targetId: String(targetId),
    targetSnapshot: source.targetSnapshot && typeof source.targetSnapshot === "object"
      ? source.targetSnapshot
      : {},
    amount: source.amount ?? "",
  };
}

function resetForm(item = null) {
  form.name = item?.name || item?.subject || "";
  form.category = item?.category || categoryOptions.value[0]?.value || "";
  form.companyEntityId = String(item?.companyEntityId || companyEntityOptions.value[0]?.value || "");
  form.amount = item?.amount ?? "";
  form.incurredAt = dateText(item?.incurredAt) === "-" ? localDate() : dateText(item?.incurredAt);
  form.note = item?.note || "";
  form.attachments = Array.isArray(item?.attachments) ? item.attachments : [];
  form.allocations = (item?.allocations || []).map((row) => newAllocation(row));
  pendingFiles.value = [];
  removedAttachmentIds.value = [];
  originalForm.value = comparableForm();
}

function syncListStateToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  const keyword = query.value.trim();
  if (keyword) url.searchParams.set("expense-q", keyword);
  else url.searchParams.delete("expense-q");
  if (page.value > 1) url.searchParams.set("expense-page", String(page.value));
  else url.searchParams.delete("expense-page");
  if (orderContextNo.value) url.searchParams.set("expense-order-no", orderContextNo.value);
  else url.searchParams.delete("expense-order-no");
  if (crmCustomerContextId.value) url.searchParams.set("expense-crm-customer", crmCustomerContextId.value);
  else url.searchParams.delete("expense-crm-customer");
  url.searchParams.delete("expense-order");
  url.searchParams.delete("orderNo");
  url.searchParams.delete("crmCustomerId");
  url.searchParams.delete("customerId");
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function restoreListStateFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  orderContextNo.value = String(params.get("expense-order") || params.get("orderNo") || params.get("expense-order-no") || "").trim();
  crmCustomerContextId.value = String(
    params.get("expense-crm-customer") || params.get("crmCustomerId") || params.get("customerId") || "",
  ).trim();
  query.value = params.get("expense-q") || "";
  const requestedPage = Number(params.get("expense-page") || 1);
  page.value = Number.isInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1;
}

function resetListScroll() {
  void nextTick(() => {
    if (listScrollRef.value) listScrollRef.value.scrollTop = 0;
  });
}

watch(activeStage, () => {
  page.value = 1;
  resetListScroll();
});
watch(query, () => {
  page.value = 1;
  syncListStateToUrl();
  resetListScroll();
});
watch(page, () => {
  syncListStateToUrl();
  resetListScroll();
});

function collectionRows(response, keys = ["items"]) {
  for (const key of keys) {
    if (Array.isArray(response?.[key])) return response[key];
  }
  return [];
}

function collectionPageCount(response, requestedPageSize) {
  const explicitPages = Number(response?.totalPages);
  if (Number.isInteger(explicitPages) && explicitPages > 0) return explicitPages;
  const total = Number(response?.total);
  const responsePageSize = Number(response?.pageSize);
  const pageSize = Number.isInteger(responsePageSize) && responsePageSize > 0
    ? responsePageSize
    : requestedPageSize;
  return Number.isFinite(total) && total > 0 ? Math.max(1, Math.ceil(total / pageSize)) : 1;
}

async function loadAllPages(loadPage, { pageSize, itemKeys = ["items"] }) {
  const first = await loadPage(1, pageSize);
  const rows = [...collectionRows(first, itemKeys)];
  const pages = collectionPageCount(first, pageSize);
  if (pages <= 1) return rows;
  for (let requestedPage = 2; requestedPage <= pages; requestedPage += 1) {
    const response = await loadPage(requestedPage, pageSize);
    rows.push(...collectionRows(response, itemKeys));
  }
  return rows;
}

function loadAllExpenses() {
  return loadAllPages(
    (requestedPage, pageSize) => productionOrderApi.expenses({
      page: requestedPage,
      pageSize,
      orderNo: orderContextNo.value,
      crmCustomerId: crmCustomerContextId.value,
    }),
    { pageSize: 300 },
  );
}

function loadAllOrders() {
  return loadAllPages(
    (requestedPage, pageSize) => productionOrderApi.orders({ page: requestedPage, pageSize }),
    { pageSize: 100 },
  );
}

function loadAllCustomers() {
  return loadAllPages(
    (requestedPage, pageSize) => productionOrderApi.crmCustomers({
      page: requestedPage,
      pageSize,
      includeMeta: 0,
    }),
    { pageSize: 200, itemKeys: ["items", "customers"] },
  );
}

async function loadAllEmployees() {
  const response = await productionOrderApi.approvalDirectory();
  return collectionRows(response, ["items", "employees"]);
}

async function loadRows() {
  const sequence = ++loadSequence;
  loading.value = true;
  loadError.value = "";
  try {
    const [expenseRows, orderRows, customerRows, employeeRows, companyResponse] = await Promise.all([
      loadAllExpenses(),
      loadAllOrders(),
      loadAllCustomers(),
      loadAllEmployees(),
      productionOrderApi.crmCompanyEntities(),
      loadBusinessSettings(),
    ]);
    if (sequence !== loadSequence) return;
    expenses.value = expenseRows;
    orders.value = orderRows;
    customers.value = customerRows;
    employees.value = employeeRows;
    companyEntities.value = (Array.isArray(companyResponse?.items) ? companyResponse.items : [])
      .map(normalizeCompanyEntity)
      .filter(Boolean);
    page.value = Math.min(page.value, Math.max(1, Math.ceil(filteredExpenses.value.length / 20)));
  } catch (reason) {
    if (sequence === loadSequence) loadError.value = reason instanceof Error ? reason.message : "费用记录加载失败";
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}

function openCreate() {
  if (!canCreate.value || saving.value || deleting.value) return;
  selectedExpense.value = null;
  drawerMode.value = "create";
  drawerError.value = "";
  deleteConfirmOpen.value = false;
  resetForm();
  form.companyEntityId = form.companyEntityId || companyEntityOptions.value[0]?.value || "";
  form.allocations = orderContextNo.value ? [newAllocation({ orderNo: orderContextNo.value })] : [];
  originalForm.value = comparableForm();
  drawerOpen.value = true;
}

function clearOrderContext() {
  orderContextNo.value = "";
  crmCustomerContextId.value = "";
  page.value = 1;
  syncListStateToUrl();
  loadRows();
}

function openDetail(item) {
  if (saving.value || deleting.value) return;
  selectedExpense.value = item;
  drawerMode.value = "view";
  drawerError.value = "";
  deleteConfirmOpen.value = false;
  resetForm(item);
  drawerOpen.value = true;
}

function startEdit() {
  if (!selectedExpense.value || !canEdit.value || saving.value || deleting.value) return;
  drawerMode.value = "edit";
  drawerError.value = "";
  resetForm(selectedExpense.value);
  originalForm.value = comparableForm();
}

function requestClose() {
  if (saving.value || deleting.value) return;
  if (deleteConfirmOpen.value) {
    deleteConfirmOpen.value = false;
    return;
  }
  if (formChanged.value) {
    pendingDiscardAction.value = "close";
    discardConfirmOpen.value = true;
    return;
  }
  drawerOpen.value = false;
}

function cancelEdit() {
  if (saving.value || deleting.value) return;
  if (!selectedExpense.value) {
    requestClose();
    return;
  }
  if (formChanged.value) {
    pendingDiscardAction.value = "cancel";
    discardConfirmOpen.value = true;
    return;
  }
  drawerMode.value = "view";
  resetForm(selectedExpense.value);
}

function discardAndClose() {
  discardConfirmOpen.value = false;
  if (pendingDiscardAction.value === "cancel" && selectedExpense.value) {
    drawerMode.value = "view";
    resetForm(selectedExpense.value);
    pendingDiscardAction.value = "close";
    return;
  }
  pendingDiscardAction.value = "close";
  drawerOpen.value = false;
}

function addAllocation() {
  form.allocations.push(newAllocation());
}

function removeAllocation(index) {
  form.allocations.splice(index, 1);
}

function changeAllocationLevel(row) {
  row.targetId = "";
  row.targetSnapshot = {};
}

function chooseAllocationTarget(row) {
  row.targetSnapshot = allocationTargetSnapshot(row);
}

function validateAllocationRows() {
  const activeRows = form.allocations.filter((row) => row.targetId || numberValue(row.amount) > 0);
  if (!activeRows.length) return "";
  const seenTargets = new Set();
  for (let index = 0; index < activeRows.length; index += 1) {
    const row = activeRows[index];
    if (!allocationLevels.some((item) => item.value === row.targetLevel)) return `请选择第 ${index + 1} 行分摊精度`;
    if (!row.targetId) return `请选择第 ${index + 1} 行分摊目标`;
    if (numberValue(row.amount) <= 0) return `第 ${index + 1} 行分摊金额必须大于 0`;
    if (!/^\d+(\.\d{1,2})?$/.test(String(row.amount))) return `第 ${index + 1} 行分摊金额最多保留两位小数`;
    const identity = `${row.targetLevel}:${row.targetId}`;
    if (seenTargets.has(identity)) return `第 ${index + 1} 行分摊目标重复`;
    seenTargets.add(identity);
  }
  if (allocationOverAmount.value > 0) return `分摊金额超过可用金额 ${money(allocationOverAmount.value)}`;
  return "";
}

function visibleAttachments() {
  const removed = new Set(removedAttachmentIds.value.map(String));
  return form.attachments.filter((attachment) => !removed.has(String(attachment?.id || attachment?.attachmentId || "")));
}

function formatSize(value) {
  const size = Number(value || 0);
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

function validateFiles(fileList) {
  const files = Array.from(fileList || []);
  const allowed = new Set(["bmp", "csv", "doc", "docx", "gif", "jpeg", "jpg", "pdf", "png", "ppt", "pptx", "rar", "txt", "webp", "xls", "xlsx", "zip"]);
  for (const file of files) {
    const suffix = String(file.name || "").split(".").pop().toLowerCase();
    if (!allowed.has(suffix)) throw new Error(`附件「${file.name}」的文件类型不支持`);
    if (Number(file.size || 0) <= 0) throw new Error(`附件「${file.name}」内容为空`);
    if (Number(file.size || 0) > 10 * 1024 * 1024) throw new Error(`附件「${file.name}」不能超过 10MB`);
  }
  if (visibleAttachments().length + pendingFiles.value.length + files.length > 30) throw new Error("单笔费用最多保留 30 个附件");
  return files;
}

function addPendingFiles(fileList) {
  drawerError.value = "";
  try {
    const existing = new Set(pendingFiles.value.map((file) => `${file.name}:${file.size}:${file.lastModified}`));
    for (const file of validateFiles(fileList)) {
      const key = `${file.name}:${file.size}:${file.lastModified}`;
      if (!existing.has(key)) pendingFiles.value.push(file);
    }
  } catch (reason) {
    drawerError.value = reason instanceof Error ? reason.message : "附件选择失败";
  }
  if (attachmentInput.value) attachmentInput.value.value = "";
}

function removeExistingAttachment(attachment) {
  const id = String(attachment?.id || attachment?.attachmentId || "");
  if (id && !removedAttachmentIds.value.includes(id)) removedAttachmentIds.value.push(id);
}

function removePendingFile(index) {
  pendingFiles.value.splice(index, 1);
}

function onAttachmentDragEnter() {
  attachmentDragDepth += 1;
  attachmentDragActive.value = true;
}

function onAttachmentDragLeave() {
  attachmentDragDepth = Math.max(0, attachmentDragDepth - 1);
  if (!attachmentDragDepth) attachmentDragActive.value = false;
}

function onAttachmentDrop(event) {
  attachmentDragDepth = 0;
  attachmentDragActive.value = false;
  addPendingFiles(event.dataTransfer?.files);
}

function downloadAttachment(attachment) {
  const id = attachment?.id || attachment?.attachmentId;
  const url = attachment?.downloadUrl || attachment?.url
    || (id ? productionOrderApi.financeAttachmentUrl?.(id) : "");
  if (url) window.open(url, "_blank", "noopener,noreferrer");
}

async function syncAttachments(expenseNo) {
  for (const attachmentId of removedAttachmentIds.value) {
    await productionOrderApi.deleteFinanceAttachment(attachmentId);
  }
  for (const file of pendingFiles.value) {
    await productionOrderApi.uploadFinanceAttachment({ ownerType: "expense", ownerId: expenseNo, file });
  }
}

function expensePayload() {
  const allocationRows = form.allocations
    .filter((row) => row.targetId && numberValue(row.amount) > 0)
    .map((row) => ({
      targetLevel: row.targetLevel,
      targetId: row.targetId,
      targetSnapshot: allocationTargetSnapshot(row),
      ...(row.targetLevel === "order" ? { orderNo: row.targetId } : {}),
      amount: numberValue(row.amount),
    }));
  const company = companyEntityFor(form.companyEntityId);
  return {
    name: String(form.name || "").trim(),
    category: form.category,
    companyEntityId: form.companyEntityId,
    companyEntitySnapshot: company || {},
    amount: numberValue(form.amount),
    incurredAt: form.incurredAt,
    note: String(form.note || "").trim(),
    allocations: allocationRows,
  };
}

function validateForm() {
  if (!String(form.name || "").trim()) return "请填写费用名称";
  if (!form.category) return "请选择费用类型";
  if (!form.incurredAt) return "请选择费用日期";
  if (!form.companyEntityId) return "请选择我司主体";
  if (numberValue(form.amount) <= 0) return "费用总金额必须大于 0";
  const validationError = validateAllocationRows();
  if (validationError) return validationError;
  return "";
}

async function save() {
  if (saving.value || deleting.value) return;
  drawerError.value = validateForm();
  if (drawerError.value) return;
  saving.value = true;
  try {
    const response = drawerMode.value === "create"
      ? await productionOrderApi.createExpense(expensePayload())
      : await productionOrderApi.updateExpense(selectedExpense.value.expenseNo, {
        ...expensePayload(),
        updatedAt: selectedExpense.value.updatedAt || "",
      });
    const expenseNo = response?.item?.expenseNo || selectedExpense.value?.expenseNo;
    if (!expenseNo) throw new Error("费用保存成功但未返回费用编号");
    await syncAttachments(expenseNo);
    drawerOpen.value = false;
    await loadRows();
  } catch (reason) {
    drawerError.value = reason instanceof Error ? reason.message : "费用保存失败";
  } finally {
    saving.value = false;
  }
}

async function removeExpense() {
  if (!selectedExpense.value || deleting.value || saving.value) return;
  deleting.value = true;
  drawerError.value = "";
  try {
    await productionOrderApi.deleteExpense(selectedExpense.value.expenseNo);
    deleteConfirmOpen.value = false;
    drawerOpen.value = false;
    await loadRows();
  } catch (reason) {
    drawerError.value = reason instanceof Error ? reason.message : "费用删除失败";
    deleteConfirmOpen.value = false;
  } finally {
    deleting.value = false;
  }
}

function statusTone(status) {
  if (status === "allocated") return "is-complete";
  if (status === "partial") return "is-progress";
  return "is-pending";
}

function listDragStart(event) {
  if (event.button !== 0 || event.target.closest("button,input,a,[role='combobox']")) return;
  const container = event.currentTarget;
  listDragState = { startX: event.clientX, scrollLeft: container.scrollLeft, dragged: false };
  container.dataset.dragged = "false";
}

function listDragMove(event) {
  if (!listDragState) return;
  const delta = event.clientX - listDragState.startX;
  if (Math.abs(delta) > 4) {
    listDragState.dragged = true;
    event.currentTarget.dataset.dragged = "true";
    event.preventDefault();
  }
  event.currentTarget.scrollLeft = listDragState.scrollLeft - delta;
}

function listDragEnd(event) {
  if (!listDragState) return;
  const dragged = listDragState.dragged;
  const container = event.currentTarget;
  listDragState = null;
  window.setTimeout(() => { container.dataset.dragged = "false"; }, 80);
  if (dragged) event.preventDefault();
}

function openRow(event, item) {
  if (event.currentTarget.closest(".expense-list-scroll")?.dataset.dragged === "true") return;
  openDetail(item);
}

function handleBeforeUnload(event) {
  if (shouldBypassPageUnload()) return;
  if (!saving.value && !deleting.value && !(drawerOpen.value && formChanged.value)) return;
  event.preventDefault();
  event.returnValue = "";
}

onMounted(() => {
  window.addEventListener("beforeunload", handleBeforeUnload);
  restoreListStateFromUrl();
  syncListStateToUrl();
  loadRows();
});

onBeforeUnmount(() => {
  window.removeEventListener("beforeunload", handleBeforeUnload);
});
</script>

<template>
  <div class="expense-crm-page">
    <WorkspaceTabs
      v-model="activeStage"
      :tabs="stageTabs"
      aria-label="费用归集状态"
      url-key="expense-stage"
      variant="secondary"
    />

    <main id="expense-stage-panel" class="expense-page-body" role="tabpanel" :aria-label="stageTabs.find((stage) => stage.id === activeStage)?.label">
      <section class="expense-list-panel" aria-labelledby="expense-list-title" :aria-busy="loading || undefined">
        <p v-if="loadError" class="expense-alert" role="alert"><span>{{ loadError }}</span><button type="button" :disabled="loading" @click="loadRows">{{ loading ? "重试中" : "重试" }}</button></p>
        <header class="expense-list-header">
          <div class="expense-list-title"><h1 id="expense-list-title">费用列表</h1><span v-if="orderContextNo" class="expense-order-context">订单 {{ orderContextNo }}<button type="button" :aria-label="`退出订单 ${orderContextNo} 上下文`" title="查看全部订单费用" @click="clearOrderContext"><X /></button></span></div>
          <div class="expense-list-actions">
            <label class="expense-search">
              <span class="sr-only">搜索费用</span>
              <input v-model.trim="query" type="search" placeholder="搜索费用、人员、客户或订单" data-ai-field="expense.records.search" />
              <button v-if="query" type="button" aria-label="清除费用搜索" @click="query = ''"><X /></button>
            </label>
            <button type="button" class="expense-button is-secondary" :disabled="loading" data-ai-action="expense.records.refresh" @click="loadRows">
              <RefreshCcw :class="{ spinning: loading }" />{{ loading ? "加载中" : "刷新" }}
            </button>
            <button v-if="canCreate" type="button" class="expense-button is-primary" data-ai-action="expense.record.create" @click="openCreate"><Plus />新增费用</button>
          </div>
        </header>

        <div ref="listScrollRef" class="expense-list-scroll" @mousedown="listDragStart" @mousemove="listDragMove" @mouseup="listDragEnd" @mouseleave="listDragEnd">
          <table class="expense-table">
            <caption class="sr-only">费用记录列表</caption>
            <colgroup>
              <col class="col-index" /><col class="col-name" /><col class="col-type" /><col class="col-date" />
              <col class="col-company" /><col class="col-money" /><col class="col-money" /><col class="col-money" />
              <col class="col-status" /><col class="col-owner" /><col class="col-updated" />
            </colgroup>
            <thead>
              <tr>
                <th scope="col" class="is-sticky-index">序号</th><th scope="col" class="is-sticky-name">费用名称</th><th scope="col">费用类型</th><th scope="col">费用日期</th><th scope="col">我司主体</th><th scope="col">总金额</th><th scope="col">已分摊</th><th scope="col">待分摊</th><th scope="col">状态</th><th scope="col">登记人</th><th scope="col">更新时间</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="loading"><td colspan="11" class="expense-empty"><span><LoaderCircle class="spinning" />正在加载费用管理...</span></td></tr>
              <tr v-else-if="!loadError && !pagedExpenses.length"><td colspan="11" class="expense-empty">暂无费用记录</td></tr>
              <tr v-for="(item, index) in pagedExpenses" v-else :key="item.expenseNo" tabindex="0" :aria-label="`查看费用 ${expenseName(item)}`" @click="openRow($event, item)" @keydown.enter.prevent="openDetail(item)" @keydown.space.prevent="openDetail(item)">
                <td class="is-sticky-index expense-index">{{ (safePage - 1) * 20 + index + 1 }}</td>
                <td class="is-sticky-name"><strong :title="expenseName(item)">{{ expenseName(item) }}</strong><small>{{ item.expenseNo }}</small></td>
                <td class="is-center">{{ text(item.category) }}</td><td class="is-center is-number">{{ dateText(item.incurredAt) }}</td>
                <td><span :title="item.companyName">{{ text(item.companyName) }}</span></td>
                <td class="is-money">{{ money(item.amount) }}</td><td class="is-money is-blue">{{ money(item.allocatedAmount) }}</td><td class="is-money is-amber">{{ money(item.remainingAmount) }}</td>
                <td class="is-center"><span class="expense-status" :class="statusTone(item.status)">{{ statusLabel(item) }}</span></td>
                <td class="is-center">{{ text(item.createdByName || item.createdBy) }}</td><td class="is-center is-number">{{ text(item.updatedAt ? item.updatedAt.replace('T', ' ').slice(0, 16) : '') }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <footer class="expense-list-footer">
          <span>共 {{ filteredExpenses.length }} 条</span>
          <div><button type="button" :disabled="safePage <= 1" aria-label="费用列表上一页" @click="page -= 1">上一页</button><span>{{ safePage }} / {{ totalPages }}</span><button type="button" :disabled="safePage >= totalPages" aria-label="费用列表下一页" @click="page += 1">下一页</button></div>
        </footer>
      </section>
    </main>

    <Teleport to="body">
      <div v-if="drawerOpen" class="expense-drawer-backdrop" v-backdrop-dismiss="requestClose">
        <aside ref="drawerRef" class="expense-drawer" role="dialog" aria-modal="true" aria-labelledby="expense-drawer-title" tabindex="-1" @keydown="handleDrawerKeydown">
          <header class="expense-drawer-header">
            <div class="expense-drawer-heading"><span><ReceiptText /></span><div><h2 id="expense-drawer-title">{{ drawerTitle }}</h2><p>{{ drawerSubtitle }}</p></div></div>
            <button type="button" :aria-label="saving || deleting ? '费用处理中，请稍候' : '关闭费用详情'" :title="saving || deleting ? '费用处理中，请稍候' : '关闭费用详情'" :disabled="saving || deleting" data-drawer-initial @click="requestClose"><X /></button>
          </header>

          <div class="expense-drawer-scroll">
            <section class="expense-form-section">
              <div class="expense-section-title"><i /><h3>费用信息</h3></div>
              <div class="expense-form-grid">
                <label class="is-wide"><span>费用名称</span><input v-model.trim="form.name" :readonly="!isEditing" maxlength="255" aria-label="费用名称" data-ai-field="expense.form.name" /></label>
                <label><span>费用类型</span><OrderFormSelect v-if="isEditing" v-model="form.category" :options="categoryOptions" :clearable="false" aria-label="费用类型" data-ai-field="expense.form.category" /><input v-else :value="form.category || '-'" readonly /></label>
                <label><span>费用日期</span><span class="expense-date-field"><CalendarDays /><input v-model="form.incurredAt" type="date" :readonly="!isEditing" aria-label="费用日期" /></span></label>
                <label><span>我司主体</span><OrderFormSelect v-if="isEditing" v-model="form.companyEntityId" :options="companyEntityOptions" :clearable="false" :loading="loading" aria-label="我司主体" data-ai-field="expense.form.company-entity" /><input v-else :value="selectedExpense?.companyName || companyEntityFor(form.companyEntityId)?.companyName || '-'" readonly /></label>
                <label><span>费用总金额（元）</span><input v-model="form.amount" type="number" min="0.01" step="0.01" :readonly="!isEditing" class="is-number-input" aria-label="费用总金额" placeholder="0.00" /></label>
                <label class="is-wide"><span>说明</span><textarea v-model.trim="form.note" rows="3" :readonly="!isEditing" placeholder="填写费用用途、票据说明等" /></label>
              </div>
            </section>

            <section class="expense-allocation-section">
              <header><div class="expense-section-title"><i /><div><h3>费用分摊</h3><p>可先分到业务员或客户，后续再调整为订单级分摊</p></div></div><button v-if="isEditing" type="button" class="expense-add-allocation" @click="addAllocation"><Plus />添加分摊</button></header>
              <div class="expense-allocation-summary"><div><span>费用总额</span><strong>{{ money(form.amount) }}</strong></div><div><span>已分摊</span><strong class="is-blue">{{ money(displayedAllocatedAmount) }}</strong></div><div><span>待分摊</span><strong :class="allocationOverAmount ? 'is-red' : 'is-amber'">{{ allocationOverAmount ? `超出 ${money(allocationOverAmount)}` : money(remainingAmount) }}</strong></div></div>
              <div v-if="!form.allocations.length" class="expense-no-allocation">暂无分摊明细，可直接保存为待分摊</div>
              <div v-else class="expense-allocation-list">
                <div v-for="(row, index) in form.allocations" :key="row.key" class="expense-allocation-row" :class="{ 'is-readonly': !isEditing }">
                  <template v-if="isEditing">
                    <label><span>分摊精度</span><OrderFormSelect v-model="row.targetLevel" :options="allocationLevels" :clearable="false" :aria-label="`第 ${index + 1} 行分摊精度`" :data-ai-field="`expense.allocation.${index + 1}.level`" @change="changeAllocationLevel(row)" /></label>
                    <label><span>分摊目标</span><OrderFormSelect v-model="row.targetId" :options="targetOptions(row)" :clearable="false" :menu-min-width="420" :placeholder="`请选择${allocationLevelLabel(row.targetLevel)}`" :aria-label="`第 ${index + 1} 行分摊目标`" :data-ai-field="`expense.allocation.${index + 1}.target`" @change="chooseAllocationTarget(row)" /><small v-if="allocationMeta(row)" :title="allocationMeta(row)">{{ allocationMeta(row) }}</small></label>
                    <label><span>分摊金额（元）</span><input v-model="row.amount" type="number" min="0.01" step="0.01" :aria-label="`第 ${index + 1} 行分摊金额`" placeholder="0.00" /></label>
                    <button type="button" :aria-label="`删除第 ${index + 1} 行分摊`" @click="removeAllocation(index)"><Trash2 /></button>
                  </template>
                  <template v-else><span class="expense-target-pill">{{ allocationLevelLabel(row.targetLevel) }}</span><div><strong :title="targetLabel(row)">{{ targetLabel(row) }}</strong><small v-if="allocationMeta(row)" :title="allocationMeta(row)">{{ allocationMeta(row) }}</small></div><strong class="expense-allocation-money">{{ money(row.amount) }}</strong></template>
                </div>
              </div>
            </section>

            <section class="expense-attachment-section">
              <header>
                <div class="expense-section-title"><i /><div><h3>费用附件</h3><p>支持图片、PDF 和常用办公文件，单个最大 10MB</p></div></div>
                <span>{{ visibleAttachments().length + pendingFiles.length }} / 30</span>
              </header>
              <input ref="attachmentInput" type="file" class="sr-only" multiple aria-label="费用附件文件" accept=".bmp,.csv,.doc,.docx,.gif,.jpeg,.jpg,.pdf,.png,.ppt,.pptx,.rar,.txt,.webp,.xls,.xlsx,.zip" @change="addPendingFiles($event.target.files)" />
              <div
                v-if="isEditing"
                class="expense-attachment-dropzone"
                :class="{ 'is-active': attachmentDragActive }"
                @dragenter.prevent="onAttachmentDragEnter"
                @dragover.prevent
                @dragleave.prevent="onAttachmentDragLeave"
                @drop.prevent="onAttachmentDrop"
              >
                <button type="button" data-ai-action="expense.attachment.select" @click="attachmentInput?.click()"><Upload /><strong>选择或拖入费用附件</strong><span>可一次选择多个文件</span></button>
              </div>
              <div v-if="visibleAttachments().length || pendingFiles.length" class="expense-attachment-list">
                <div v-for="attachment in visibleAttachments()" :key="attachment.id || attachment.name"><Paperclip /><strong :title="attachment.name">{{ attachment.name }}</strong><span>{{ formatSize(attachment.size) }}</span><button type="button" :aria-label="`下载${attachment.name}`" @click="downloadAttachment(attachment)"><Download /></button><button v-if="isEditing" type="button" class="is-remove" :aria-label="`移除${attachment.name}`" @click="removeExistingAttachment(attachment)"><Trash2 /></button></div>
                <div v-for="(file, index) in pendingFiles" :key="`${file.name}-${file.size}-${index}`" class="is-pending"><Paperclip /><strong :title="file.name">{{ file.name }}</strong><em>待上传</em><span>{{ formatSize(file.size) }}</span><button type="button" class="is-remove" :aria-label="`移除${file.name}`" @click="removePendingFile(index)"><Trash2 /></button></div>
              </div>
              <div v-else-if="!isEditing" class="expense-no-attachments">暂无费用附件</div>
            </section>
            <p v-if="drawerError" class="expense-drawer-error" role="alert">{{ drawerError }}</p>
          </div>

          <footer class="expense-drawer-footer">
            <button v-if="drawerMode === 'view' && canEdit" type="button" class="expense-button is-danger" data-ai-action="expense.record.delete" @click="deleteConfirmOpen = true"><Trash2 />删除</button>
            <button v-if="drawerMode === 'view' && canEdit" type="button" class="expense-button is-primary" data-ai-action="expense.record.edit" @click="startEdit"><Pencil />编辑</button>
            <button v-else-if="drawerMode === 'view'" type="button" class="expense-button is-secondary" @click="requestClose">关闭</button>
            <template v-if="isEditing"><button type="button" class="expense-button is-secondary" :disabled="saving || deleting" @click="cancelEdit">取消</button><button type="button" class="expense-button is-primary" :disabled="saving || deleting" data-ai-action="expense.record.save" @click="save"><LoaderCircle v-if="saving" class="spinning" /><Save v-else />{{ saving ? "保存中..." : "保存" }}</button></template>
          </footer>
          <section v-if="deleteConfirmOpen" ref="deleteConfirmRef" class="expense-delete-confirm" role="alertdialog" aria-modal="true" aria-labelledby="expense-delete-title" tabindex="-1" @keydown="handleDeleteConfirmKeydown">
            <h3 id="expense-delete-title">确认删除这条费用记录？</h3>
            <p>删除后，该费用及分摊结果不会再出现在费用列表中。</p>
            <div><button type="button" :disabled="deleting" data-confirm-initial @click="deleteConfirmOpen = false">取消</button><button type="button" class="is-danger" :disabled="deleting" @click="removeExpense">{{ deleting ? "删除中..." : "确认删除" }}</button></div>
          </section>
        </aside>
      </div>

      <div v-if="discardConfirmOpen" class="expense-confirm-backdrop" role="presentation">
        <section ref="discardConfirmRef" role="alertdialog" aria-modal="true" aria-labelledby="expense-discard-title" tabindex="-1" @keydown="handleDiscardConfirmKeydown"><h3 id="expense-discard-title">是否放弃修改</h3><p>当前费用记录还有未保存内容，离开后本次修改不会保留。</p><div><button type="button" data-confirm-initial @click="discardConfirmOpen = false">继续编辑</button><button type="button" class="is-danger" @click="discardAndClose">确认放弃</button></div></section>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.expense-crm-page { --expense-border: #e2e8f0; --expense-text: #334155; height: 100%; min-height: 0; background: #f8fafc; }
.expense-page-body { height: 100%; min-height: 0; padding: 16px; }
.expense-list-panel { display: flex; height: 100%; min-height: 0; flex-direction: column; overflow: hidden; border: 1px solid var(--expense-border); border-radius: 8px; background: #fff; box-shadow: 0 1px 3px rgb(15 23 42 / 6%); }
.expense-alert { display: flex; align-items: center; gap: 10px; margin: 8px 12px 0; border: 1px solid #fecaca; border-radius: 6px; background: #fef2f2; color: #dc2626; padding: 8px 12px; font-size: 12px; font-weight: 650; }.expense-alert > span { min-width: 0; flex: 1; }.expense-alert > button { border: 0; background: transparent; color: inherit; padding: 2px 4px; font-size: 12px; font-weight: 750; text-decoration: underline; }.expense-alert > button:disabled { opacity: .55; }
.expense-list-header { display: flex; min-height: 49px; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid var(--expense-border); padding: 8px 12px; }
.expense-list-header h1 { margin: 0; color: #1e293b; font-size: 14px; font-weight: 700; letter-spacing: 0; }
.expense-list-title { display: flex; min-width: 0; align-items: center; gap: 9px; }
.expense-order-context { display: inline-flex; min-width: 0; align-items: center; gap: 5px; border: 1px solid #bfdbfe; border-radius: 5px; background: #eff6ff; color: #1d4ed8; padding: 4px 5px 4px 8px; font-size: 11px; font-weight: 700; }
.expense-order-context button { display: inline-flex; width: 20px; height: 20px; align-items: center; justify-content: center; border: 0; border-radius: 4px; background: transparent; color: inherit; padding: 0; }
.expense-order-context button:hover { background: #dbeafe; }
.expense-order-context svg { width: 12px; height: 12px; }
.expense-list-actions { display: flex; align-items: center; gap: 8px; }
.expense-search { position: relative; display: block; width: 224px; }.expense-search input { width: 100%; height: 32px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; padding: 0 32px 0 11px; color: var(--expense-text); font-size: 13px; outline: none; }.expense-search input:focus { border-color: #60a5fa; box-shadow: 0 0 0 2px rgb(96 165 250 / 16%); }.expense-search > button { position: absolute; right: 5px; top: 50%; display: inline-flex; width: 22px; height: 22px; align-items: center; justify-content: center; border: 0; border-radius: 4px; background: transparent; color: #94a3b8; padding: 0; transform: translateY(-50%); }.expense-search > button:hover { background: #f1f5f9; color: #475569; }.expense-search svg { width: 14px; height: 14px; }
.expense-button { display: inline-flex; min-height: 32px; align-items: center; justify-content: center; gap: 6px; border-radius: 6px; padding: 0 13px; font-size: 13px; font-weight: 700; white-space: nowrap; }.expense-button svg { width: 15px; height: 15px; }.expense-button.is-secondary { border: 1px solid #cbd5e1; background: #fff; color: #475569; }.expense-button.is-secondary:hover { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }.expense-button.is-primary { border: 1px solid #2563eb; background: #2563eb; color: #fff; }.expense-button.is-primary:hover { background: #1d4ed8; }.expense-button.is-danger { border: 1px solid #fee2e2; background: #fff; color: #ef4444; }.expense-button.is-danger:hover { background: #fef2f2; }.expense-button:disabled { cursor: not-allowed; opacity: .55; }
.expense-list-scroll { min-height: 0; flex: 1; cursor: grab; overflow: auto; scrollbar-width: none; }.expense-list-scroll:active { cursor: grabbing; }.expense-list-scroll::-webkit-scrollbar { display: none; }
.expense-table { width: 100%; min-width: 1344px; table-layout: fixed; border-collapse: separate; border-spacing: 0; background: #fff; color: var(--expense-text); font-size: 12px; }.expense-table .col-index { width: 48px; }.expense-table .col-name { width: 220px; }.expense-table .col-type { width: 110px; }.expense-table .col-date { width: 120px; }.expense-table .col-company { width: 190px; }.expense-table .col-money { width: 135px; }.expense-table .col-status { width: 100px; }.expense-table .col-owner { width: 120px; }.expense-table .col-updated { width: 170px; }
.expense-table thead { position: sticky; top: 0; z-index: 30; }.expense-table th { height: 36px; border-right: 1px solid #f1f5f9; border-bottom: 1px solid #e5e7eb; background: #f8fafc; color: #64748b; padding: 0 12px; font-size: 11px; font-weight: 700; text-align: center; white-space: nowrap; }.expense-table td { height: 54px; border-bottom: 1px solid #f1f5f9; color: #475569; padding: 8px 12px; vertical-align: middle; }.expense-table tbody tr { cursor: pointer; }.expense-table tbody tr:hover td, .expense-table tbody tr:focus-visible td { background: #eff6ff; }.expense-table tbody tr:focus-visible { outline: 0; }
.expense-table td strong, .expense-table td span, .expense-table td small { display: block; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.expense-table td strong { color: #1d4ed8; font-size: 13px; line-height: 20px; }.expense-table td small { margin-top: 2px; color: #94a3b8; font-size: 10px; }
.expense-table .is-sticky-index, .expense-table .is-sticky-name { position: sticky; z-index: 20; background: #fff; box-shadow: 4px 0 12px -6px rgb(15 23 42 / 15%); }.expense-table thead .is-sticky-index, .expense-table thead .is-sticky-name { z-index: 40; background: #f8fafc; }.expense-table .is-sticky-index { left: 0; }.expense-table .is-sticky-name { left: 48px; }.expense-table tbody tr:hover .is-sticky-index, .expense-table tbody tr:hover .is-sticky-name, .expense-table tbody tr:focus-visible .is-sticky-index, .expense-table tbody tr:focus-visible .is-sticky-name { background: #eff6ff; }
.expense-index { color: #94a3b8 !important; font-size: 11px; font-weight: 700; text-align: center; }.expense-table .is-center { text-align: center; }.expense-table .is-number { font-variant-numeric: tabular-nums; }.expense-table .is-money { color: #334155; font-weight: 700; font-variant-numeric: tabular-nums; text-align: right; }.expense-table .is-blue { color: #1d4ed8; }.expense-table .is-amber { color: #b45309; }
.expense-status { display: inline-flex !important; min-height: 24px; align-items: center; justify-content: center; border: 1px solid; border-radius: 999px; padding: 2px 10px; font-size: 11px; font-weight: 700; }.expense-status.is-pending { border-color: #fde68a; background: #fffbeb; color: #b45309; }.expense-status.is-progress { border-color: #bfdbfe; background: #eff6ff; color: #1d4ed8; }.expense-status.is-complete { border-color: #bbf7d0; background: #f0fdf4; color: #047857; }
.expense-empty { height: 160px !important; color: #94a3b8 !important; text-align: center; }.expense-empty span { display: inline-flex !important; align-items: center; gap: 8px; justify-content: center; }.expense-empty svg { width: 16px; height: 16px; }
.expense-list-footer { display: flex; min-height: 44px; flex: 0 0 auto; align-items: center; justify-content: space-between; border-top: 1px solid var(--expense-border); background: #fff; color: #64748b; padding: 0 12px; font-size: 11px; }.expense-list-footer div { display: flex; align-items: center; gap: 8px; }.expense-list-footer button { height: 28px; border: 1px solid var(--expense-border); border-radius: 6px; background: #fff; color: #475569; padding: 0 9px; font-size: 11px; }.expense-list-footer button:disabled { opacity: .4; }
.expense-drawer-backdrop { position: fixed; inset: 0; z-index: var(--layer-drawer, 1100); background: rgb(15 23 42 / 35%); }.expense-drawer { position: absolute; inset-block: 0; right: 0; display: flex; width: min(960px, calc(100vw - 48px)); min-width: 760px; flex-direction: column; background: #f8fafc; box-shadow: -10px 0 28px rgb(15 23 42 / 18%); outline: 0; }
.expense-drawer-header { display: flex; min-height: 72px; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 16px; border-bottom: 1px solid var(--expense-border); background: #fff; padding: 0 24px; }.expense-drawer-heading { display: flex; min-width: 0; align-items: center; gap: 12px; }.expense-drawer-heading > span { display: inline-flex; width: 40px; height: 40px; flex: 0 0 40px; align-items: center; justify-content: center; border-radius: 6px; background: #eff6ff; color: #2563eb; }.expense-drawer-heading svg { width: 20px; height: 20px; }.expense-drawer-heading h2 { margin: 0; overflow: hidden; color: #0f172a; font-size: 16px; font-weight: 750; text-overflow: ellipsis; white-space: nowrap; }.expense-drawer-heading p { margin: 3px 0 0; color: #64748b; font-size: 11px; }.expense-drawer-header > button { display: inline-flex; width: 36px; height: 36px; align-items: center; justify-content: center; border: 0; border-radius: 6px; background: transparent; color: #94a3b8; padding: 0; }.expense-drawer-header > button:hover { background: #f1f5f9; color: #475569; }.expense-drawer-header > button svg { width: 20px; height: 20px; }
.expense-drawer-scroll { min-height: 0; flex: 1; overflow-y: auto; padding: 20px 24px; }.expense-form-section, .expense-allocation-section, .expense-attachment-section { border: 1px solid #dbe3ee; border-radius: 8px; background: #fff; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }.expense-form-section { padding: 20px; }.expense-section-title { display: flex; align-items: center; gap: 8px; }.expense-section-title > i { width: 4px; height: 14px; flex: 0 0 4px; border-radius: 2px; background: #2563eb; }.expense-section-title h3 { margin: 0; color: #111827; font-size: 13px; font-weight: 700; }.expense-section-title p { margin: 3px 0 0; color: #94a3b8; font-size: 10px; }
.expense-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 15px 16px; margin-top: 18px; }.expense-form-grid label { display: flex; min-width: 0; flex-direction: column; gap: 6px; color: #475569; font-size: 11px; font-weight: 700; }.expense-form-grid label > span:first-child { min-height: 16px; }.expense-form-grid label.is-wide { grid-column: 1 / -1; }.expense-form-grid input, .expense-form-grid textarea { width: 100%; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; color: #1e293b; font-size: 13px; font-weight: 400; outline: none; }.expense-form-grid input { height: 40px; padding: 0 11px; }.expense-form-grid textarea { min-height: 72px; padding: 8px 11px; line-height: 1.5; resize: vertical; }.expense-form-grid input:focus, .expense-form-grid textarea:focus { border-color: #60a5fa; box-shadow: 0 0 0 2px rgb(96 165 250 / 16%); }.expense-form-grid input[readonly], .expense-form-grid textarea[readonly] { border-color: #e2e8f0; background: #f1f5f9; color: #64748b; }.expense-form-grid .is-number-input { font-weight: 700; font-variant-numeric: tabular-nums; text-align: right; }.expense-date-field { position: relative; display: block; }.expense-date-field svg { position: absolute; left: 11px; top: 12px; z-index: 1; width: 16px; height: 16px; color: #94a3b8; pointer-events: none; }.expense-date-field input { padding-left: 34px; }
.expense-allocation-section { margin-top: 16px; overflow: hidden; }.expense-allocation-section > header { display: flex; min-height: 62px; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid var(--expense-border); padding: 12px 20px; }.expense-add-allocation { display: inline-flex; height: 32px; align-items: center; gap: 5px; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; color: #1d4ed8; padding: 0 11px; font-size: 11px; font-weight: 700; }.expense-add-allocation svg { width: 14px; height: 14px; }
.expense-allocation-summary { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); border-bottom: 1px solid var(--expense-border); background: #f8fafc; }.expense-allocation-summary > div { display: grid; min-height: 58px; place-content: center; gap: 4px; border-right: 1px solid var(--expense-border); text-align: center; }.expense-allocation-summary > div:last-child { border-right: 0; }.expense-allocation-summary span { color: #94a3b8; font-size: 10px; }.expense-allocation-summary strong { color: #1e293b; font-size: 13px; font-variant-numeric: tabular-nums; }.expense-allocation-summary .is-blue { color: #1d4ed8; }.expense-allocation-summary .is-amber { color: #b45309; }.expense-allocation-summary .is-red { color: #dc2626; }
.expense-no-allocation { display: grid; min-height: 112px; place-items: center; color: #94a3b8; font-size: 11px; }.expense-allocation-list { display: grid; }.expense-allocation-row { display: grid; grid-template-columns: 150px minmax(0, 1fr) 160px 36px; gap: 12px; align-items: end; border-bottom: 1px solid #f1f5f9; padding: 14px 20px; }.expense-allocation-row:last-child { border-bottom: 0; }.expense-allocation-row > label { display: grid; min-width: 0; gap: 6px; color: #475569; font-size: 11px; font-weight: 700; }.expense-allocation-row > label > input { width: 100%; height: 40px; border: 1px solid #cbd5e1; border-radius: 6px; padding: 0 10px; color: #1e293b; font-size: 13px; font-weight: 700; text-align: right; outline: 0; }.expense-allocation-row > label > input:focus { border-color: #60a5fa; box-shadow: 0 0 0 2px rgb(96 165 250 / 16%); }.expense-allocation-row > label > small { min-width: 0; overflow: hidden; color: #94a3b8; font-size: 10px; font-weight: 400; text-overflow: ellipsis; white-space: nowrap; }.expense-allocation-row > button { display: inline-flex; width: 36px; height: 40px; align-items: center; justify-content: center; border: 1px solid #fecaca; border-radius: 6px; background: #fff; color: #dc2626; padding: 0; }.expense-allocation-row > button:hover { background: #fef2f2; }.expense-allocation-row > button svg { width: 15px; height: 15px; }.expense-allocation-row.is-readonly { grid-template-columns: 90px minmax(0, 1fr) 150px; align-items: center; }.expense-target-pill { display: inline-flex; width: fit-content; min-height: 26px; align-items: center; border: 1px solid #bfdbfe; border-radius: 999px; background: #eff6ff; color: #1d4ed8; padding: 0 10px; font-size: 11px; font-weight: 700; }.expense-allocation-row > div { min-width: 0; }.expense-allocation-row > div strong, .expense-allocation-row > div small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.expense-allocation-row > div strong { color: #1e293b; font-size: 12px; }.expense-allocation-row > div small { margin-top: 3px; color: #94a3b8; font-size: 10px; }.expense-allocation-money { color: #1e293b; font-size: 13px; font-variant-numeric: tabular-nums; text-align: right; }
.expense-attachment-section { margin-top: 16px; padding: 20px; }.expense-attachment-section > header { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 14px; }.expense-attachment-section > header > span { color: #94a3b8; font-size: 11px; font-variant-numeric: tabular-nums; }.expense-attachment-dropzone { overflow: hidden; border: 2px dashed #cbd5e1; border-radius: 6px; background: #f8fafc; }.expense-attachment-dropzone.is-active { border-color: #60a5fa; background: #eff6ff; box-shadow: 0 0 0 2px rgb(96 165 250 / 14%); }.expense-attachment-dropzone > button { display: flex; width: 100%; min-height: 96px; flex-direction: column; align-items: center; justify-content: center; gap: 5px; border: 0; background: transparent; color: #64748b; }.expense-attachment-dropzone > button:hover { background: #eff6ff; color: #1d4ed8; }.expense-attachment-dropzone svg { width: 20px; height: 20px; }.expense-attachment-dropzone strong { font-size: 11px; }.expense-attachment-dropzone span { color: #94a3b8; font-size: 10px; }.expense-attachment-list { margin-top: 12px; overflow: hidden; border: 1px solid #e2e8f0; border-radius: 6px; }.expense-attachment-list > div { display: flex; min-height: 42px; align-items: center; gap: 8px; border-bottom: 1px solid #f1f5f9; padding: 7px 10px; }.expense-attachment-list > div:last-child { border-bottom: 0; }.expense-attachment-list > div.is-pending { background: #eff6ff66; }.expense-attachment-list svg { width: 14px; height: 14px; flex: 0 0 14px; color: #94a3b8; }.expense-attachment-list strong { min-width: 0; flex: 1; overflow: hidden; color: #334155; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }.expense-attachment-list span { color: #94a3b8; font-size: 10px; }.expense-attachment-list em { border-radius: 4px; background: #dbeafe; color: #1d4ed8; padding: 2px 5px; font-size: 9px; font-style: normal; font-weight: 700; }.expense-attachment-list button { display: inline-flex; width: 28px; height: 28px; flex: 0 0 28px; align-items: center; justify-content: center; border: 0; border-radius: 5px; background: transparent; padding: 0; }.expense-attachment-list button:hover { background: #eff6ff; }.expense-attachment-list button:hover svg { color: #2563eb; }.expense-attachment-list button.is-remove:hover { background: #fef2f2; }.expense-attachment-list button.is-remove:hover svg { color: #dc2626; }.expense-no-attachments { display: grid; min-height: 78px; place-items: center; border: 1px dashed #e2e8f0; border-radius: 6px; background: #f8fafc; color: #94a3b8; font-size: 11px; }
.expense-drawer-error { margin: 16px 0 0; border: 1px solid #fecaca; border-radius: 6px; background: #fef2f2; color: #dc2626; padding: 9px 11px; font-size: 12px; line-height: 1.5; }.expense-drawer-footer { display: flex; min-height: 68px; flex: 0 0 auto; align-items: center; justify-content: center; gap: 8px; border-top: 1px solid var(--expense-border); background: #fff; padding: 16px 24px; box-shadow: 0 -4px 20px -10px rgb(15 23 42 / 15%); }.expense-delete-confirm { position: absolute; right: 20px; bottom: 70px; left: 20px; z-index: 30; border: 1px solid #fecaca; border-radius: 6px; background: #fff; padding: 16px; box-shadow: 0 12px 30px rgb(15 23 42 / 18%); }.expense-delete-confirm h3 { margin: 0; color: #1e293b; font-size: 13px; }.expense-delete-confirm p { margin: 5px 0 0; color: #64748b; font-size: 11px; }.expense-delete-confirm div { display: flex; justify-content: flex-end; gap: 8px; margin-top: 12px; }.expense-delete-confirm button { height: 32px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; color: #475569; padding: 0 11px; font-size: 11px; font-weight: 700; }.expense-delete-confirm button.is-danger { border-color: #dc2626; background: #dc2626; color: #fff; }
.expense-confirm-backdrop { position: fixed; inset: 0; z-index: var(--layer-modal, 1400); display: grid; place-items: center; background: rgb(15 23 42 / 55%); }.expense-confirm-backdrop section { width: 420px; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; padding: 20px; box-shadow: 0 18px 50px rgb(15 23 42 / 22%); }.expense-confirm-backdrop h3 { margin: 0; color: #0f172a; font-size: 14px; }.expense-confirm-backdrop p { margin: 9px 0 0; color: #64748b; font-size: 12px; line-height: 1.6; }.expense-confirm-backdrop div { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; }.expense-confirm-backdrop button { height: 36px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; color: #475569; padding: 0 13px; font-size: 12px; font-weight: 700; }.expense-confirm-backdrop button.is-danger { border-color: #dc2626; background: #dc2626; color: #fff; }

/* Keep the copied CRM expense surface on the same desktop metrics. */
:global(#production-order-tabs-host .production-order-workspace-tabs[data-tab-scope="expense-stage"]) { min-height: 48px; }
:global(#production-order-tabs-host .production-order-workspace-tabs[data-tab-scope="expense-stage"] button) { min-width: 104px; height: 48px; min-height: 48px; }
.expense-drawer-footer .expense-button { height: 36px; min-height: 36px; }
</style>
