<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  CheckCircle2,
  ClipboardList,
  Download,
  LoaderCircle,
  PackageCheck,
  PackageOpen,
  Paperclip,
  Pencil,
  Plus,
  RefreshCcw,
  Save,
  Search,
  Trash2,
  Truck,
  Upload,
  X,
} from "@lucide/vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import OrderFormSelect from "@/components/ui/OrderFormSelect.vue";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import { useDialogFocus } from "@/composables/useDialogFocus";
import { useUnsavedChangesGuard } from "@/composables/useUnsavedChangesGuard";
import { loadLoginSession } from "@/session";
import { useProductionOrderStore } from "@/stores/useProductionOrderStore";
import { exportCsv } from "@/utils/csvExport";

const store = useProductionOrderStore();
const PAGE_SIZE = 20;
const API_PAGE_SIZE = 100;
const attachmentAccept = ".bmp,.csv,.doc,.docx,.gif,.jpeg,.jpg,.pdf,.png,.ppt,.pptx,.rar,.txt,.webp,.xls,.xlsx,.zip";
const validViews = new Set(["pending", "completed", "ledger"]);
const legacyViews = new Map([
  ["new", "pending"],
  ["orders", "pending"],
  ["order_done", "completed"],
  ["records", "ledger"],
  ["shipments", "ledger"],
]);

function initialUrlState() {
  if (typeof window === "undefined") return {
    view: "pending",
    query: "",
    orderNo: "",
    crmCustomerId: "",
    page: 1,
  };
  const params = new URLSearchParams(window.location.search);
  const requested = legacyViews.get(params.get("shipping-view")) || params.get("shipping-view") || "pending";
  const freshOrderNo = String(params.get("shipping-order") || params.get("orderNo") || "").trim();
  return {
    view: validViews.has(requested) ? requested : "pending",
    query: freshOrderNo ? "" : (params.get("shipping-q") || ""),
    orderNo: freshOrderNo || String(params.get("shipping-order-no") || "").trim(),
    crmCustomerId: String(
      params.get("shipping-crm-customer") || params.get("crmCustomerId") || params.get("customerId") || "",
    ).trim(),
    page: Math.max(1, Number(params.get("shipping-page") || 1) || 1),
  };
}

const initialState = initialUrlState();
const orders = ref([]);
const shipments = ref([]);
const loading = ref(false);
const saving = ref(false);
const voiding = ref(false);
const drawerLoading = ref(false);
const loadError = ref("");
const drawerError = ref("");
const activeView = ref(initialState.view);
const query = ref(initialState.query);
const handoffOrderNo = ref(initialState.orderNo);
const crmCustomerContextId = ref(initialState.crmCustomerId);
const page = ref(initialState.page);
const drawerOpen = ref(false);
const selectedShipment = ref(null);
const selectedOrder = ref(null);
const isEditing = ref(false);
const orderOverviewOnly = ref(false);
const originalForm = ref(null);
const discardConfirmOpen = ref(false);
const voidConfirmOpen = ref(false);
const pendingCloseAction = ref("");
const drawerRef = ref(null);
const tableScrollRef = ref(null);
const drawerCloseRef = ref(null);
const discardConfirmRef = ref(null);
const voidConfirmRef = ref(null);
const attachmentInput = ref(null);
const actualFreightInputRef = ref(null);
const pendingFiles = ref([]);
const removedAttachmentIds = ref([]);
const attachmentDragActive = ref(false);
let attachmentDragDepth = 0;
let lastFocusedElement = null;
let tableDragState = null;
let urlReady = false;
let restoringUrl = false;
let restoreSequence = 0;
let loadSequence = 0;
let drawerLoadSequence = 0;

const { handleKeydown: handleDrawerKeydown } = useDialogFocus(drawerRef, {
  open: drawerOpen,
  initialSelector: "[data-drawer-initial]",
  onEscape: () => requestClose("close"),
  lockScroll: true,
});
const { handleKeydown: handleDiscardConfirmKeydown } = useDialogFocus(discardConfirmRef, {
  open: discardConfirmOpen,
  initialSelector: "[data-confirm-initial]",
  onEscape: () => { discardConfirmOpen.value = false; },
});
const { handleKeydown: handleVoidConfirmKeydown } = useDialogFocus(voidConfirmRef, {
  open: voidConfirmOpen,
  initialSelector: "[data-confirm-initial]",
  onEscape: () => { if (!voiding.value) voidConfirmOpen.value = false; },
});

function today() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function clone(value) {
  if (!value || typeof value !== "object") return value;
  try { return structuredClone(value); } catch { return JSON.parse(JSON.stringify(value)); }
}

function number(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function quantity(value) {
  return number(value).toLocaleString("zh-CN", { maximumFractionDigits: 2 });
}

function money(value) {
  if (value == null || String(value).trim() === "") return "-";
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return "-";
  return `¥${parsed.toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function currentRegistrarName() {
  const session = loadLoginSession() || {};
  return String(
    session.actorName
    || session.name
    || session.nick
    || session.actorUserId
    || session.userId
    || "",
  ).trim();
}

function text(value) {
  return String(value ?? "").trim() || "-";
}

function formatTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  return Number.isFinite(date.getTime())
    ? date.toLocaleString("zh-CN", { hour12: false })
    : String(value).replace("T", " ");
}

function emptyForm() {
  return {
    orderNo: "",
    shipmentDate: today(),
    logisticsCompany: "",
    trackingNo: "",
    actualFreight: "",
    registrar: "",
    deliveryAddress: "",
    note: "",
    attachments: [],
    items: [],
  };
}

const form = reactive(emptyForm());
const canCreate = computed(() => {
  const roles = store.state.availableRoles || [];
  return roles.includes("handler") || roles.includes("manager");
});
const formChanged = computed(() => Boolean(
  drawerOpen.value
    && isEditing.value
    && originalForm.value
    && (
      JSON.stringify(form) !== JSON.stringify(originalForm.value)
      || pendingFiles.value.length
      || removedAttachmentIds.value.length
    ),
));
useUnsavedChangesGuard(
  () => formChanged.value || saving.value || voiding.value,
  { message: "当前发货资料尚未保存，离开后本次修改不会保留。" },
);
const pendingOrders = computed(() => orders.value.filter((item) => !item.fullyShipped));
const completedOrders = computed(() => orders.value.filter((item) => item.fullyShipped));
const viewCounts = computed(() => ({
  pending: pendingOrders.value.length,
  completed: completedOrders.value.length,
  ledger: shipments.value.length,
}));
const viewTabs = computed(() => [
  { id: "pending", label: "待发货订单", icon: PackageOpen, count: viewCounts.value.pending, controls: "shipment-view-panel" },
  { id: "completed", label: "已发货订单", icon: PackageCheck, count: viewCounts.value.completed, controls: "shipment-view-panel" },
  { id: "ledger", label: "发货流水", icon: ClipboardList, count: viewCounts.value.ledger, controls: "shipment-view-panel" },
]);
const handoffOrder = computed(() => orders.value.find((order) => (
  String(order.orderNo || "").trim() === handoffOrderNo.value.trim()
)) || null);
const orderOptions = computed(() => orders.value
  .filter((order) => order.canShip || String(order.orderNo) === String(selectedOrder.value?.orderNo || ""))
  .map((order) => ({
    value: String(order.orderNo || ""),
    label: `${order.projectName || order.name || "未命名项目"} · ${order.orderNo || "无订单编号"} · ${order.customerName || order.customer || "未绑定客户"}`,
  }))
  .filter((option) => option.value));

const filteredOrderRows = computed(() => {
  const source = activeView.value === "completed" ? completedOrders.value : pendingOrders.value;
  const keyword = query.value.trim().toLowerCase();
  const scopedOrderNo = handoffOrderNo.value.trim();
  return source.filter((item) => {
    if (scopedOrderNo && String(item.orderNo || "").trim() !== scopedOrderNo) return false;
    if (!keyword) return true;
    return [
      item.name,
      item.projectName,
      item.customerName,
      item.customer,
      item.orderNo,
      item.owner,
      item.sales,
      item.businessUserName,
      ...(item.shipmentProducts || []).flatMap((product) => [
        product.productName,
        product.specModel,
        product.kingdeeCode,
      ]),
    ].some((value) => String(value || "").toLowerCase().includes(keyword));
  });
});

const filteredShipmentRows = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  const scopedOrderNo = handoffOrderNo.value.trim();
  return shipments.value.filter((item) => {
    const itemOrderNo = String(item.orderNo || item.contractId || "").trim();
    if (scopedOrderNo && itemOrderNo !== scopedOrderNo) return false;
    if (!keyword) return true;
    return [
      item.shipmentNo,
      item.projectName,
      item.customerName,
      item.customer,
      item.orderNo,
      item.contractNo,
      item.logisticsCompany,
      item.carrier,
      item.trackingNo,
      item.registrar,
      item.createdByName,
      item.createdBy,
      ...(item.items || []).flatMap((product) => [
        product.productName,
        product.specModel,
        product.kingdeeCode,
      ]),
    ].some((value) => String(value || "").toLowerCase().includes(keyword));
  });
});

const visibleRows = computed(() => (
  activeView.value === "ledger" ? filteredShipmentRows.value : filteredOrderRows.value
));
const totalPages = computed(() => Math.max(1, Math.ceil(visibleRows.value.length / PAGE_SIZE)));
const safePage = computed(() => Math.min(page.value, totalPages.value));
const pagedRows = computed(() => visibleRows.value.slice(
  (safePage.value - 1) * PAGE_SIZE,
  safePage.value * PAGE_SIZE,
));
const selectedQuantity = computed(() => form.items.reduce(
  (sum, row) => sum + (row.selected ? number(row.quantity) : 0),
  0,
));
const selectedItemCount = computed(() => form.items.filter(
  (row) => row.selected && number(row.quantity) > 0,
).length);
const drawerTitle = computed(() => {
  if (selectedShipment.value) {
    return `${selectedShipment.value.projectName || "发货记录"} · ${selectedShipment.value.shipmentDate || ""}`;
  }
  return selectedOrder.value?.projectName || selectedOrder.value?.name || "登记发货";
});
const drawerSubtitle = computed(() => {
  if (selectedShipment.value) {
    return `${selectedShipment.value.shipmentNo || selectedShipment.value.id || "无发货单号"} · ${selectedShipment.value.orderNo || "无订单编号"} · ${recordStatusLabel(selectedShipment.value)}`;
  }
  if (selectedOrder.value) {
    return `${selectedOrder.value.orderNo || "无订单编号"} · ${selectedOrder.value.shipmentStatus || "待发货"}`;
  }
  return "选择生产订单后，从订单产品中登记本次发货数量";
});

async function loadAllPages(loader, params = {}) {
  const first = await loader({ ...params, page: 1, pageSize: API_PAGE_SIZE });
  const rows = [...(first.items || [])];
  const total = Math.max(rows.length, Number(first.total || 0));
  const pageSize = Math.max(1, Number(first.pageSize || API_PAGE_SIZE));
  const totalPageCount = Math.max(1, Number(first.totalPages || Math.ceil(total / pageSize)) || 1);
  for (let current = 2; current <= totalPageCount; current += 1) {
    const result = await loader({ ...params, page: current, pageSize: API_PAGE_SIZE });
    rows.push(...(result.items || []));
  }
  return rows;
}

async function loadRows() {
  const sequence = ++loadSequence;
  loading.value = true;
  loadError.value = "";
  try {
    const contextId = crmCustomerContextId.value.trim();
    const scopedOrderNo = handoffOrderNo.value.trim();
    const scopeParams = {
      ...(scopedOrderNo ? { orderNo: scopedOrderNo } : {}),
      ...(contextId ? { crmCustomerId: contextId } : {}),
    };
    const [orderRows, shipmentRows] = await Promise.all([
      loadAllPages(productionOrderApi.shipmentOrders, scopeParams),
      loadAllPages(productionOrderApi.shipments, {
        kind: "order",
        ...scopeParams,
      }),
    ]);
    if (sequence !== loadSequence) return;
    orders.value = orderRows.filter((item) => (
      (!contextId || String(item.crmCustomerId || "").trim() === contextId)
      && (!scopedOrderNo || String(item.orderNo || "").trim() === scopedOrderNo)
    ));
    shipments.value = shipmentRows.filter((item) => (
      String(item.kind || "order") !== "non_order"
      && Boolean(String(item.orderNo || item.contractId || "").trim())
      && (!contextId || String(item.crmCustomerId || "").trim() === contextId)
      && (!scopedOrderNo || String(item.orderNo || item.contractId || "").trim() === scopedOrderNo)
    ));
    page.value = Math.min(page.value, Math.max(1, Math.ceil(visibleRows.value.length / PAGE_SIZE)));
  } catch (reason) {
    if (sequence === loadSequence) {
      loadError.value = reason instanceof Error ? reason.message : "发货数据加载失败";
    }
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}

function deliveryDefaults(order) {
  const delivery = order?.contractDetails?.delivery || order?.details?.delivery || {};
  return { deliveryAddress: delivery.address || "" };
}

function shipmentItemForLine(shipment, lineId) {
  return (shipment?.items || []).find((row) => (
    String(row.productLineId || row.productNo || "") === String(lineId || "")
  ));
}

function shipmentQuantityForLine(shipment, lineId) {
  const item = shipmentItemForLine(shipment, lineId);
  return number(item?.shippedQuantity ?? item?.quantity);
}

function editableRemaining(product) {
  return number(product.remainingQuantity) + shipmentQuantityForLine(
    selectedShipment.value,
    product.productLineId || product.productNo,
  );
}

function buildProductForm(order, shipment = null) {
  const products = order?.shipmentProducts || [];
  if (!products.length && shipment) {
    return (shipment.items || []).map((item) => ({
      productLineId: item.productLineId || item.productNo,
      productName: item.productName || "",
      kingdeeCode: item.kingdeeCode || "",
      specModel: item.specModel || item.specification || "",
      brandModel: item.brandModel || "",
      unit: item.unit || "",
      contractQuantity: number(item.contractQuantity || item.quantity),
      shippedQuantity: number(item.shippedQuantity || item.quantity),
      remainingQuantity: 0,
      selected: true,
      quantity: number(item.shippedQuantity || item.quantity),
      note: item.note || "",
    }));
  }
  return products.map((product) => {
    const lineId = product.productLineId || product.productNo;
    const existingItem = shipmentItemForLine(shipment, lineId);
    const existingQuantity = number(existingItem?.shippedQuantity ?? existingItem?.quantity);
    return {
      productLineId: lineId,
      productName: product.productName || "",
      kingdeeCode: product.kingdeeCode || "",
      specModel: product.specModel || product.specification || "",
      brandModel: product.brandModel || "",
      unit: product.unit || "",
      contractQuantity: number(product.contractQuantity),
      shippedQuantity: number(product.shippedQuantity),
      remainingQuantity: number(product.remainingQuantity),
      selected: existingQuantity > 0,
      quantity: existingQuantity > 0 ? existingQuantity : "",
      note: existingItem?.note || "",
    };
  });
}

function applyForm(shipment = null, order = null) {
  const next = emptyForm();
  const activeOrder = order || orders.value.find((item) => (
    String(item.orderNo) === String(shipment?.orderNo || shipment?.contractId || "")
  )) || null;
  if (!shipment && isEditing.value) next.registrar = currentRegistrarName();
  if (shipment) {
    Object.assign(next, {
      orderNo: shipment.orderNo || shipment.contractId || "",
      shipmentDate: shipment.shipmentDate || String(shipment.shippedAt || "").slice(0, 10),
      logisticsCompany: shipment.logisticsCompany || shipment.carrier || "",
      trackingNo: shipment.trackingNo || "",
      actualFreight: shipment.actualFreight ?? "",
      registrar: shipment.registrar || shipment.createdByName || shipment.createdBy || "",
      deliveryAddress: shipment.deliveryAddress || shipment.shippingAddress || "",
      note: shipment.note || "",
      attachments: Array.isArray(shipment.attachments) ? shipment.attachments : [],
      items: buildProductForm(activeOrder, shipment),
    });
  } else if (activeOrder) {
    Object.assign(next, {
      orderNo: activeOrder.orderNo,
      ...deliveryDefaults(activeOrder),
      items: buildProductForm(activeOrder),
    });
  }
  Object.assign(form, next);
  pendingFiles.value = [];
  removedAttachmentIds.value = [];
  attachmentDragActive.value = false;
  attachmentDragDepth = 0;
  selectedOrder.value = activeOrder;
  originalForm.value = clone(form);
}

async function focusDrawer() {
  await nextTick();
  drawerCloseRef.value?.focus?.({ preventScroll: true });
}

function rememberFocus() {
  const active = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  // Switching an already-open order overview into edit mode must keep the
  // original list row as the return target, not a footer button that is about
  // to be replaced by the edit actions.
  if (!drawerOpen.value || !drawerRef.value?.contains(active)) lastFocusedElement = active;
}

async function openCreate(order = null) {
  if (!canCreate.value) return;
  drawerLoadSequence += 1;
  drawerLoading.value = false;
  rememberFocus();
  selectedShipment.value = null;
  selectedOrder.value = order;
  orderOverviewOnly.value = false;
  isEditing.value = true;
  drawerError.value = "";
  voidConfirmOpen.value = false;
  applyForm(null, order);
  drawerOpen.value = true;
  await focusDrawer();
}

async function openOrderOverview(event, order) {
  if (event?.currentTarget?.closest(".crm-shipment-table-scroll")?.dataset.dragged === "true") return;
  drawerLoadSequence += 1;
  drawerLoading.value = false;
  if (order.canShip) {
    await openCreate(order);
    return;
  }
  rememberFocus();
  selectedShipment.value = null;
  selectedOrder.value = order;
  orderOverviewOnly.value = true;
  isEditing.value = false;
  drawerError.value = "";
  applyForm(null, order);
  drawerOpen.value = true;
  await focusDrawer();
}

async function openShipmentDetail(event, shipment) {
  if (event?.currentTarget?.closest(".crm-shipment-table-scroll")?.dataset.dragged === "true") return;
  const sequence = ++drawerLoadSequence;
  rememberFocus();
  selectedShipment.value = shipment;
  selectedOrder.value = orders.value.find((item) => (
    String(item.orderNo) === String(shipment.orderNo || shipment.contractId || "")
  )) || null;
  orderOverviewOnly.value = false;
  isEditing.value = false;
  drawerError.value = "";
  voidConfirmOpen.value = false;
  applyForm(shipment, selectedOrder.value);
  drawerOpen.value = true;
  await focusDrawer();
  drawerLoading.value = true;
  try {
    const response = await productionOrderApi.shipmentDetail(shipment.shipmentNo || shipment.id);
    const fresh = response?.item || response;
    if (sequence === drawerLoadSequence && drawerOpen.value && String(selectedShipment.value?.shipmentNo || selectedShipment.value?.id) === String(shipment.shipmentNo || shipment.id)) {
      selectedShipment.value = fresh;
      applyForm(fresh, selectedOrder.value);
    }
  } catch (reason) {
    if (sequence === drawerLoadSequence && drawerOpen.value) {
      drawerError.value = reason instanceof Error ? reason.message : "发货详情读取失败";
    }
  } finally {
    if (sequence === drawerLoadSequence) drawerLoading.value = false;
  }
}

function startEdit() {
  if (!selectedShipment.value?.canEdit) return;
  isEditing.value = true;
  originalForm.value = clone(form);
}

function closeImmediately() {
  drawerLoadSequence += 1;
  drawerLoading.value = false;
  drawerOpen.value = false;
  isEditing.value = false;
  selectedShipment.value = null;
  selectedOrder.value = null;
  orderOverviewOnly.value = false;
  voidConfirmOpen.value = false;
  drawerError.value = "";
  nextTick(() => lastFocusedElement?.focus?.({ preventScroll: true }));
}

function requestClose(action = "close") {
  if (saving.value || voiding.value) return;
  if (formChanged.value) {
    pendingCloseAction.value = action;
    discardConfirmOpen.value = true;
    return;
  }
  if (action === "cancel" && selectedShipment.value) {
    applyForm(selectedShipment.value, selectedOrder.value);
    isEditing.value = false;
    return;
  }
  closeImmediately();
}

function discardChanges() {
  const action = pendingCloseAction.value;
  discardConfirmOpen.value = false;
  pendingCloseAction.value = "";
  if (action === "cancel" && selectedShipment.value) {
    applyForm(selectedShipment.value, selectedOrder.value);
    isEditing.value = false;
  } else {
    closeImmediately();
  }
}

function selectOrder(orderNo) {
  const order = orders.value.find((item) => String(item.orderNo) === String(orderNo)) || null;
  selectedOrder.value = order;
  const retained = {
    shipmentDate: form.shipmentDate,
    logisticsCompany: form.logisticsCompany,
    trackingNo: form.trackingNo,
    actualFreight: form.actualFreight,
    registrar: form.registrar,
    note: form.note,
  };
  applyForm(null, order);
  Object.assign(form, retained);
}

function toggleProduct(row) {
  if (!row.selected) {
    row.quantity = "";
    return;
  }
  row.quantity = editableRemaining(row);
}

function shipmentPayload() {
  return {
    kind: "order",
    orderNo: form.orderNo,
    contractId: form.orderNo,
    shipmentDate: form.shipmentDate,
    logisticsCompany: String(form.logisticsCompany || "").trim(),
    trackingNo: String(form.trackingNo || "").trim(),
    actualFreight: String(form.actualFreight ?? "").trim() === "" ? null : Number(form.actualFreight),
    registrar: String(form.registrar || "").trim(),
    deliveryAddress: String(form.deliveryAddress || "").trim(),
    note: String(form.note || "").trim(),
    attachments: visibleAttachments()
      .filter((attachment) => attachment?.legacy)
      .map((attachment) => String(
        attachment.downloadUrl || attachment.url || attachment.name || "",
      ).trim())
      .filter(Boolean),
    items: form.items
      .filter((row) => row.selected && number(row.quantity) > 0)
      .map((row) => ({
        productLineId: row.productLineId,
        quantity: number(row.quantity),
        note: String(row.note || "").trim(),
      })),
    updatedAt: selectedShipment.value?.updatedAt || "",
  };
}

function validateForm() {
  if (!form.orderNo || !selectedOrder.value) return "请选择生产订单";
  if (!form.shipmentDate) return "请选择发货日期";
  const actualFreight = String(form.actualFreight ?? "").trim();
  const actualFreightValidity = actualFreightInputRef.value?.validity;
  if (
    actualFreightValidity?.badInput
    || actualFreightValidity?.rangeUnderflow
    || actualFreightValidity?.stepMismatch
    || (
      actualFreight
      && (
        !/^\d+(\.\d{1,2})?$/.test(actualFreight)
        || !Number.isFinite(Number(actualFreight))
        || Number(actualFreight) < 0
      )
    )
  ) {
    return "实际运费必须为大于等于0的有效金额，且最多保留两位小数";
  }
  if (!String(form.deliveryAddress || "").trim()) return "请填写收货地址";
  const selected = form.items.filter((row) => row.selected);
  if (!selected.length) return "请至少选择一个发货产品";
  for (const row of selected) {
    if (number(row.quantity) <= 0) return `${row.productName || "产品"}的本次发货数量必须大于0`;
    if (!/^\d+(\.\d{1,3})?$/.test(String(row.quantity))) return `${row.productName || "产品"}的发货数量最多保留三位小数`;
    if (number(row.quantity) > editableRemaining(row)) return `${row.productName || "产品"}的本次发货数量超过待发数量`;
  }
  return "";
}

function formatSize(value) {
  const bytes = Number(value || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function attachmentId(attachment) {
  return String(attachment?.id || attachment?.attachmentId || "");
}

function canRemoveAttachment(attachment) {
  if (attachment?.legacy) return Boolean(attachmentId(attachment));
  return /^[0-9a-f]{8}-[0-9a-f-]{27}$/i.test(attachmentId(attachment));
}

function visibleAttachments() {
  const removed = new Set(removedAttachmentIds.value);
  return form.attachments.filter((item) => !removed.has(attachmentId(item)));
}

function validateFiles(fileList) {
  const files = Array.from(fileList || []);
  const allowed = new Set(["bmp", "csv", "doc", "docx", "gif", "jpeg", "jpg", "pdf", "png", "ppt", "pptx", "rar", "txt", "webp", "xls", "xlsx", "zip"]);
  for (const file of files) {
    const suffix = String(file.name || "").split(".").pop().toLowerCase();
    if (!allowed.has(suffix)) throw new Error(`附件「${file.name}」的文件类型不支持`);
    if (Number(file.size || 0) <= 0) throw new Error(`附件「${file.name}」内容为空`);
    if (Number(file.size || 0) > 10 * 1024 * 1024) throw new Error(`附件「${file.name}」不能超过10MB`);
  }
  if (files.length > 10) throw new Error("单次最多选择10个附件");
  if (visibleAttachments().length + pendingFiles.value.length + files.length > 30) {
    throw new Error("单笔发货最多保留30个附件");
  }
  const existingSize = visibleAttachments().reduce((sum, item) => sum + number(item.size), 0);
  const pendingSize = pendingFiles.value.reduce((sum, item) => sum + number(item.size), 0);
  const incomingSize = files.reduce((sum, item) => sum + number(item.size), 0);
  if (existingSize + pendingSize + incomingSize > 100 * 1024 * 1024) {
    throw new Error("单笔发货附件总容量不能超过100MB");
  }
  return files;
}

function addPendingFiles(fileList) {
  drawerError.value = "";
  try {
    const files = validateFiles(fileList);
    const keys = new Set(pendingFiles.value.map((file) => `${file.name}:${file.size}:${file.lastModified}`));
    files.forEach((file) => {
      const key = `${file.name}:${file.size}:${file.lastModified}`;
      if (!keys.has(key)) {
        pendingFiles.value.push(file);
        keys.add(key);
      }
    });
  } catch (reason) {
    drawerError.value = reason instanceof Error ? reason.message : "附件选择失败";
  }
  if (attachmentInput.value) attachmentInput.value.value = "";
}

function removeExistingAttachment(attachment) {
  const id = attachmentId(attachment);
  if (canRemoveAttachment(attachment) && !removedAttachmentIds.value.includes(id)) {
    removedAttachmentIds.value.push(id);
  }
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
  const url = String(attachment?.downloadUrl || attachment?.url || "").trim();
  if (url) window.open(url, "_blank", "noopener,noreferrer");
}

async function save() {
  drawerError.value = validateForm();
  if (drawerError.value || saving.value) return;
  saving.value = true;
  let recordWasCreated = false;
  try {
    const response = selectedShipment.value
      ? await productionOrderApi.updateShipment(selectedShipment.value.shipmentNo || selectedShipment.value.id, shipmentPayload())
      : await productionOrderApi.createShipment(shipmentPayload());
    let saved = response?.item || response;
    recordWasCreated = !selectedShipment.value;
    selectedShipment.value = saved;

    for (const id of [...removedAttachmentIds.value]) {
      const attachment = form.attachments.find((item) => attachmentId(item) === id);
      if (!attachment?.legacy) {
        await productionOrderApi.deleteShipmentAttachment(saved.shipmentNo || saved.id, id);
      }
      form.attachments = form.attachments.filter((item) => attachmentId(item) !== id);
      removedAttachmentIds.value = removedAttachmentIds.value.filter((value) => value !== id);
    }
    if (pendingFiles.value.length) {
      const upload = await productionOrderApi.uploadShipmentAttachments({
        shipmentNo: saved.shipmentNo || saved.id,
        files: pendingFiles.value,
      });
      if (Array.isArray(upload?.attachments)) form.attachments = upload.attachments;
      pendingFiles.value = [];
    }
    await loadRows();
    saved = shipments.value.find((item) => (
      String(item.shipmentNo || item.id) === String(saved.shipmentNo || saved.id)
    )) || saved;
    selectedShipment.value = saved;
    selectedOrder.value = orders.value.find((item) => String(item.orderNo) === String(saved.orderNo || saved.contractId)) || selectedOrder.value;
    isEditing.value = false;
    applyForm(saved, selectedOrder.value);
  } catch (reason) {
    const message = reason instanceof Error ? reason.message : "发货记录保存失败";
    drawerError.value = recordWasCreated ? `发货记录已创建，但后续处理失败：${message}` : message;
  } finally {
    saving.value = false;
  }
}

async function confirmVoid() {
  if (!selectedShipment.value || voiding.value) return;
  voiding.value = true;
  drawerError.value = "";
  try {
    const response = await productionOrderApi.voidShipment(
      selectedShipment.value.shipmentNo || selectedShipment.value.id,
    );
    const saved = response?.item || response;
    await loadRows();
    selectedShipment.value = shipments.value.find((item) => (
      String(item.shipmentNo || item.id) === String(saved.shipmentNo || saved.id)
    )) || saved;
    selectedOrder.value = orders.value.find((item) => (
      String(item.orderNo) === String(selectedShipment.value.orderNo || selectedShipment.value.contractId)
    )) || selectedOrder.value;
    applyForm(selectedShipment.value, selectedOrder.value);
    voidConfirmOpen.value = false;
    isEditing.value = false;
  } catch (reason) {
    drawerError.value = reason instanceof Error ? reason.message : "发货记录作废失败";
  } finally {
    voiding.value = false;
  }
}

function recordStatusLabel(row) {
  return row?.recordStatus || (row?.status === "void" ? "已作废" : "有效");
}

function statusClass(status) {
  if (["已发完", "有效"].includes(status)) return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (["已作废", "未配置产品"].includes(status)) return "border-slate-200 bg-slate-100 text-slate-500";
  return "border-amber-200 bg-amber-50 text-amber-700";
}

function productSummary(row) {
  const products = row.shipmentProducts || [];
  if (!products.length) return "未配置产品";
  const names = products.slice(0, 2).map((item) => item.productName || "未命名产品");
  return products.length > 2 ? `${names.join("、")}等${products.length}项` : names.join("、");
}

function shipmentProductSummary(row) {
  const products = row.items || [];
  if (!products.length) return "-";
  const names = products.slice(0, 2).map((item) => item.productName || "未命名产品");
  return products.length > 2 ? `${names.join("、")}等${products.length}项` : names.join("、");
}

function exportRows() {
  if (activeView.value === "ledger") {
    exportCsv("发货流水.csv", [
      { label: "发货日期", value: (row) => row.shipmentDate },
      { label: "项目名称", value: (row) => row.projectName },
      { label: "客户名称", value: (row) => row.customerName || row.customer },
      { label: "订单编号", value: (row) => row.orderNo },
      { label: "发货产品", value: shipmentProductSummary },
      { label: "发货数量", value: (row) => row.totalQuantity },
      { label: "物流公司", value: (row) => row.logisticsCompany || row.carrier },
      { label: "物流单号", value: (row) => row.trackingNo },
      { label: "实际运费", value: (row) => row.actualFreight },
      { label: "登记人", value: (row) => row.registrar || row.createdByName || row.createdBy },
      { label: "状态", value: recordStatusLabel },
    ], visibleRows.value);
    return;
  }
  exportCsv("订单发货进度.csv", [
    { label: "订单号", value: (row) => row.orderNo },
    { label: "项目名称", value: (row) => row.projectName || row.name },
    { label: "客户名称", value: (row) => row.customerName || row.customer },
    { label: "下单日期", value: (row) => row.signingDate },
    { label: "产品项", value: productSummary },
    { label: "订单数量", value: (row) => row.totalProductQuantity },
    { label: "已发数量", value: (row) => row.shippedProductQuantity },
    { label: "待发数量", value: (row) => row.remainingProductQuantity },
    { label: "发货状态", value: (row) => row.shipmentStatus },
    { label: "最近发货", value: (row) => row.lastShipmentDate },
  ], visibleRows.value);
}

function tableDragStart(event) {
  if (event.button !== 0 || event.target.closest("button,input,a,select,textarea,[data-filter-surface]")) return;
  const container = event.currentTarget;
  tableDragState = { startX: event.clientX, scrollLeft: container.scrollLeft, dragged: false };
  container.dataset.dragged = "false";
}

function tableDragMove(event) {
  if (!tableDragState) return;
  const delta = event.clientX - tableDragState.startX;
  if (Math.abs(delta) > 4) {
    tableDragState.dragged = true;
    event.currentTarget.dataset.dragged = "true";
  }
  event.currentTarget.scrollLeft = tableDragState.scrollLeft - delta;
  if (tableDragState.dragged) event.preventDefault();
}

function tableDragEnd(event) {
  if (!tableDragState) return;
  const container = event.currentTarget;
  const dragged = tableDragState.dragged;
  tableDragState = null;
  window.setTimeout(() => { container.dataset.dragged = "false"; }, 80);
  if (dragged) event.preventDefault();
}

function selectView(value) {
  if (validViews.has(value)) activeView.value = value;
}

function resetTableScroll() {
  void nextTick(() => {
    if (tableScrollRef.value) tableScrollRef.value.scrollTop = 0;
  });
}

async function clearOrderHandoff() {
  const scopedOrderNo = handoffOrderNo.value.trim();
  handoffOrderNo.value = "";
  crmCustomerContextId.value = "";
  if (query.value.trim() === scopedOrderNo) query.value = "";
  page.value = 1;
  syncUrl();
  await loadRows();
}

function syncUrl() {
  if (!urlReady || restoringUrl || typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (query.value.trim()) url.searchParams.set("shipping-q", query.value.trim());
  else url.searchParams.delete("shipping-q");
  if (handoffOrderNo.value.trim()) url.searchParams.set("shipping-order-no", handoffOrderNo.value.trim());
  else url.searchParams.delete("shipping-order-no");
  if (crmCustomerContextId.value.trim()) url.searchParams.set("shipping-crm-customer", crmCustomerContextId.value.trim());
  else url.searchParams.delete("shipping-crm-customer");
  if (page.value > 1) url.searchParams.set("shipping-page", String(page.value));
  else url.searchParams.delete("shipping-page");
  url.searchParams.delete("shipping-order");
  url.searchParams.delete("orderNo");
  url.searchParams.delete("crmCustomerId");
  url.searchParams.delete("customerId");
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function restoreUrlState() {
  if (typeof window === "undefined") return;
  const state = initialUrlState();
  const contextChanged = state.orderNo !== handoffOrderNo.value
    || state.crmCustomerId !== crmCustomerContextId.value;
  const sequence = ++restoreSequence;
  restoringUrl = true;
  activeView.value = state.view;
  query.value = state.query;
  handoffOrderNo.value = state.orderNo;
  crmCustomerContextId.value = state.crmCustomerId;
  page.value = state.page;
  nextTick(() => {
    if (sequence !== restoreSequence) return;
    restoringUrl = false;
    if (contextChanged) loadRows();
  });
}

watch([activeView, query, handoffOrderNo, crmCustomerContextId], () => {
  if (restoringUrl) return;
  page.value = 1;
  syncUrl();
  resetTableScroll();
});
watch(page, () => {
  syncUrl();
  resetTableScroll();
});
watch(totalPages, (count) => {
  if (page.value > count) page.value = count;
});

onMounted(() => {
  urlReady = true;
  window.addEventListener("popstate", restoreUrlState);
  window.addEventListener("hashchange", restoreUrlState);
  syncUrl();
  loadRows();
});

onBeforeUnmount(() => {
  window.removeEventListener("popstate", restoreUrlState);
  window.removeEventListener("hashchange", restoreUrlState);
});
</script>

<template>
  <div class="shipment-page flex h-full min-h-0 flex-col bg-slate-100">
    <WorkspaceTabs
      :model-value="activeView"
      :tabs="viewTabs"
      aria-label="发货数据视图"
      url-key="shipping-view"
      variant="secondary"
      @update:model-value="selectView"
    />

    <main id="shipment-view-panel" role="tabpanel" class="min-h-0 flex-1 p-3" :aria-label="viewTabs.find((item) => item.id === activeView)?.label">
      <section class="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm" :aria-labelledby="activeView === 'ledger' ? 'shipment-ledger-title' : 'shipment-order-title'" :aria-busy="loading || undefined">
        <div v-if="loadError" class="mx-3 mt-2 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600" role="alert">
          {{ loadError }}
          <button type="button" class="ml-2 font-bold underline" @click="loadRows">重试</button>
        </div>

        <header class="flex min-h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
          <div class="min-w-0">
            <div class="flex min-w-0 items-center gap-2">
              <h1 :id="activeView === 'ledger' ? 'shipment-ledger-title' : 'shipment-order-title'" class="text-base font-semibold text-slate-900">
                {{ activeView === "ledger" ? "发货流水" : activeView === "completed" ? "已发货订单" : "待发货订单" }}
              </h1>
              <span v-if="handoffOrderNo" class="inline-flex min-w-0 max-w-72 items-center gap-1 rounded-md border border-blue-200 bg-blue-50 py-1 pl-2 pr-1 text-[11px] font-bold text-blue-700">
                <span class="min-w-0 truncate" :title="`订单 ${handoffOrderNo}`">订单 {{ handoffOrderNo }}</span>
                <button type="button" class="inline-flex h-5 w-5 items-center justify-center rounded text-blue-700 hover:bg-blue-100" :aria-label="`退出订单 ${handoffOrderNo} 上下文`" title="查看全部订单发货" @click="clearOrderHandoff"><X class="h-3 w-3" /></button>
              </span>
            </div>
            <p class="mt-0.5 text-xs text-slate-500">
              {{ activeView === "ledger" ? "每次发货独立留痕，作废记录仍保留在流水中" : activeView === "completed" ? "订单内全部产品数量均已发完" : "包含未发货、部分发货及尚未配置产品的订单" }}
            </p>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <label class="relative" data-filter-surface>
              <span class="sr-only">搜索发货数据</span>
              <Search class="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-slate-400" />
              <input
                v-model.trim="query"
                type="search"
                aria-label="搜索发货数据"
                class="h-8 w-72 rounded-md border border-slate-200 pl-8 pr-8 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                :placeholder="activeView === 'ledger' ? '搜索项目、订单、物流单号或产品' : '搜索项目、客户、订单或产品'"
              />
              <button v-if="query" type="button" class="absolute right-1.5 top-1/2 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-slate-100" aria-label="清除发货搜索" @click="query = ''"><X class="h-3.5 w-3.5" /></button>
            </label>
            <button type="button" data-ai-action="shipping.export" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 px-3 text-sm font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-60" :disabled="!visibleRows.length" @click="exportRows"><Download class="h-4 w-4" />导出</button>
            <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:opacity-60" aria-label="刷新发货数据" title="刷新" :disabled="loading" @click="loadRows"><RefreshCcw class="h-4 w-4" :class="loading ? 'animate-spin' : ''" /></button>
            <button type="button" data-ai-action="shipment.record.create" class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60" :disabled="!canCreate" @click="openCreate(handoffOrder)"><Plus class="h-4 w-4" />登记发货</button>
          </div>
        </header>

        <div ref="tableScrollRef" class="crm-shipment-table-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
          <table v-if="activeView !== 'ledger'" class="w-full min-w-[1580px] select-none border-separate border-spacing-0 text-sm">
            <caption class="sr-only">{{ activeView === "completed" ? "已发货订单列表" : "待发货订单列表" }}</caption>
            <colgroup><col class="w-14" /><col class="w-64" /><col class="w-52" /><col class="w-44" /><col class="w-28" /><col class="w-24" /><col class="w-28" /><col class="w-28" /><col class="w-28" /><col class="w-28" /><col class="w-28" /><col class="w-28" /><col class="w-28" /></colgroup>
            <thead class="sticky top-0 z-20 bg-slate-50 text-xs text-slate-600"><tr>
              <th v-for="label in ['序号','项目名称','客户名称','订单编号','下单日期','产品项','订单数量','已发数量','待发数量','发货状态','最近发货','业务员','商务']" :key="label" scope="col" class="border-b border-r border-slate-200 px-3 py-3 text-center font-semibold">{{ label }}</th>
            </tr></thead>
            <tbody>
              <tr v-if="loading"><td colspan="13" class="px-4 py-16 text-center text-sm text-slate-400"><span class="inline-flex items-center gap-2"><LoaderCircle class="h-4 w-4 animate-spin" />正在加载发货订单...</span></td></tr>
              <tr v-else-if="!loadError && !pagedRows.length"><td colspan="13" class="px-4 py-16 text-center text-sm text-slate-400">{{ activeView === "completed" ? "暂无已发完订单" : "暂无待发货订单" }}</td></tr>
              <tr
                v-for="(row, index) in pagedRows"
                v-else
                :key="row.orderNo"
                class="shipment-table-row cursor-pointer odd:bg-white even:bg-slate-50/50 hover:bg-blue-50/60"
                tabindex="0"
                :aria-label="`${row.canShip ? '为' : '查看'}${row.orderNo}${row.canShip ? '登记发货' : '发货概览'}`"
                @click="openOrderOverview($event, row)"
                @keydown.enter.prevent="openOrderOverview($event, row)"
                @keydown.space.prevent="openOrderOverview($event, row)"
              >
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-500">{{ (safePage - 1) * PAGE_SIZE + index + 1 }}</td>
                <td class="max-w-64 border-b border-r border-slate-100 px-3 py-3 font-semibold text-blue-700" :title="row.projectName || row.name">{{ text(row.projectName || row.name) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-700" :title="row.customerName || row.customer">{{ text(row.customerName || row.customer) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 font-mono text-slate-700">{{ text(row.orderNo) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.signingDate) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-700" :title="productSummary(row)"><span class="line-clamp-2">{{ productSummary(row) }}</span></td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ quantity(row.totalProductQuantity) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ quantity(row.shippedProductQuantity) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-amber-700">{{ quantity(row.remainingProductQuantity) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center"><span class="inline-flex rounded border px-2 py-0.5 text-xs font-semibold" :class="statusClass(row.shipmentStatus)">{{ row.shipmentStatus }}</span></td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.lastShipmentDate) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.owner || row.sales) }}</td>
                <td class="border-b border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.businessUserName) }}</td>
              </tr>
            </tbody>
          </table>

          <table v-else class="w-full min-w-[1720px] select-none border-separate border-spacing-0 text-sm">
            <caption class="sr-only">发货流水列表</caption>
            <colgroup><col class="w-14" /><col class="w-28" /><col class="w-64" /><col class="w-48" /><col class="w-40" /><col class="w-64" /><col class="w-28" /><col class="w-40" /><col class="w-40" /><col class="w-32" /><col class="w-28" /><col class="w-28" /><col class="w-44" /></colgroup>
            <thead class="sticky top-0 z-20 bg-slate-50 text-xs text-slate-600"><tr>
              <th v-for="label in ['序号','发货日期','项目名称','客户名称','订单编号','发货产品','发货数量','物流公司','物流单号','实际运费','登记人','状态','更新时间']" :key="label" scope="col" class="border-b border-r border-slate-200 px-3 py-3 text-center font-semibold">{{ label }}</th>
            </tr></thead>
            <tbody>
              <tr v-if="loading"><td colspan="13" class="px-4 py-16 text-center text-sm text-slate-400"><span class="inline-flex items-center gap-2"><LoaderCircle class="h-4 w-4 animate-spin" />正在加载发货流水...</span></td></tr>
              <tr v-else-if="!loadError && !pagedRows.length"><td colspan="13" class="px-4 py-16 text-center text-sm text-slate-400">暂无发货流水</td></tr>
              <tr
                v-for="(row, index) in pagedRows"
                v-else
                :key="row.shipmentNo || row.id"
                class="shipment-table-row cursor-pointer odd:bg-white even:bg-slate-50/50 hover:bg-blue-50/60"
                tabindex="0"
                :aria-label="`查看发货记录 ${row.shipmentNo || row.id}`"
                @click="openShipmentDetail($event, row)"
                @keydown.enter.prevent="openShipmentDetail($event, row)"
                @keydown.space.prevent="openShipmentDetail($event, row)"
              >
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-500">{{ (safePage - 1) * PAGE_SIZE + index + 1 }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-700">{{ text(row.shipmentDate) }}</td>
                <td class="max-w-64 border-b border-r border-slate-100 px-3 py-3 font-semibold text-blue-700" :title="row.projectName">{{ text(row.projectName) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-700" :title="row.customerName || row.customer">{{ text(row.customerName || row.customer) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 font-mono text-slate-700">{{ text(row.orderNo) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-700" :title="shipmentProductSummary(row)"><span class="line-clamp-2">{{ shipmentProductSummary(row) }}</span></td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ quantity(row.totalQuantity) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-600">{{ text(row.logisticsCompany || row.carrier) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 font-mono text-slate-600">{{ text(row.trackingNo) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ money(row.actualFreight) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.registrar || row.createdByName || row.createdBy) }}</td>
                <td class="border-b border-r border-slate-100 px-3 py-3 text-center"><span class="inline-flex rounded border px-2 py-0.5 text-xs font-semibold" :class="statusClass(recordStatusLabel(row))">{{ recordStatusLabel(row) }}</span></td>
                <td class="border-b border-slate-100 px-3 py-3 text-center text-xs text-slate-500">{{ formatTime(row.updatedAt) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <footer class="flex h-11 shrink-0 items-center justify-between border-t border-slate-200 bg-white px-4 text-xs text-slate-500">
          <span>共 {{ visibleRows.length }} 条</span>
          <nav class="flex items-center gap-2" aria-label="发货列表分页">
            <button type="button" class="h-7 rounded-md border border-slate-200 px-2 disabled:opacity-40" :disabled="safePage <= 1" aria-label="上一页" @click="page = safePage - 1">上一页</button>
            <span class="tabular-nums">{{ safePage }} / {{ totalPages }}</span>
            <button type="button" class="h-7 rounded-md border border-slate-200 px-2 disabled:opacity-40" :disabled="safePage >= totalPages" aria-label="下一页" @click="page = safePage + 1">下一页</button>
          </nav>
        </footer>
      </section>
    </main>

    <Teleport to="body">
      <div v-if="drawerOpen" class="fixed inset-0 z-[2147483600] flex justify-end">
        <button type="button" class="absolute inset-0 cursor-default bg-slate-950/40" :disabled="saving || voiding" :aria-label="saving || voiding ? '发货处理中，请稍候' : '关闭发货详情'" v-backdrop-dismiss="() => requestClose('close')" />
        <aside ref="drawerRef" class="crm-drawer-slide-in relative flex h-full w-[min(1040px,calc(100vw-240px))] min-w-[840px] flex-col overflow-hidden border-l border-slate-200 bg-slate-50 shadow-2xl" role="dialog" aria-modal="true" aria-labelledby="shipment-drawer-title" :aria-busy="saving || voiding || undefined" tabindex="-1" @keydown.stop="handleDrawerKeydown">
          <header class="flex h-[72px] shrink-0 items-center justify-between gap-4 border-b border-slate-200 bg-white px-6">
            <div class="flex min-w-0 items-center gap-3">
              <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-700"><Truck class="h-5 w-5" /></div>
              <div class="min-w-0"><h2 id="shipment-drawer-title" class="truncate text-base font-bold text-slate-900">{{ drawerTitle }}</h2><p class="mt-0.5 truncate text-xs text-slate-500">{{ drawerSubtitle }}</p></div>
            </div>
            <button ref="drawerCloseRef" type="button" data-drawer-initial class="inline-flex h-9 w-9 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-50" :disabled="saving || voiding" :aria-label="saving || voiding ? '发货处理中，请稍候' : '关闭发货详情'" @click="requestClose('close')"><X class="h-5 w-5" /></button>
          </header>

          <div class="min-h-0 flex-1 overflow-y-auto px-6 py-5">
            <p v-if="drawerLoading" class="mb-3 inline-flex items-center gap-2 text-xs text-slate-500" role="status"><LoaderCircle class="h-4 w-4 animate-spin" />正在读取最新发货详情...</p>
            <form class="space-y-4" @submit.prevent="save">
              <section class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
                <div class="mb-5 flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-[#002FA7]" /><h3 class="text-[13px] font-semibold text-slate-900">发货信息</h3></div>
                <div class="grid grid-cols-3 gap-4">
                  <label class="col-span-3 flex flex-col gap-1.5 text-xs font-semibold text-slate-600">生产订单
                    <OrderFormSelect
                      v-model="form.orderNo"
                      :options="orderOptions"
                      :disabled="!isEditing || Boolean(selectedShipment)"
                      :clearable="false"
                      :searchable="true"
                      :required="true"
                      :menu-min-width="420"
                      input-id="shipment-order"
                      data-ai-field="shipment.order"
                      aria-label="发货生产订单"
                      placeholder="请选择生产订单"
                      search-placeholder="输入项目、客户或订单编号"
                      empty-text="没有可发货订单"
                      @change="selectOrder"
                    />
                  </label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">物流公司<input v-model.trim="form.logisticsCompany" :readonly="!isEditing" maxlength="128" class="h-10 rounded-md border px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="选填" /></label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">物流单号<input v-model.trim="form.trackingNo" :readonly="!isEditing" maxlength="128" class="h-10 rounded-md border px-3 font-mono text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="选填" /></label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">实际运费<input ref="actualFreightInputRef" v-model="form.actualFreight" :readonly="!isEditing" type="number" min="0" step="0.01" inputmode="decimal" data-ai-field="shipment.actual-freight" class="h-10 rounded-md border px-3 text-right text-sm font-normal tabular-nums text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="选填" /></label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">发货日期<input v-model="form.shipmentDate" :readonly="!isEditing" type="date" required class="h-10 rounded-md border px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" /></label>
                  <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">登记人<input v-model.trim="form.registrar" :readonly="!isEditing" type="text" maxlength="128" data-ai-field="shipment.registrar" class="h-10 rounded-md border px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="选填" /></label>
                  <label class="col-span-3 flex flex-col gap-1.5 text-xs font-semibold text-slate-600">收货地址<textarea v-model.trim="form.deliveryAddress" :readonly="!isEditing" rows="2" maxlength="500" required class="resize-y rounded-md border px-3 py-2 text-sm font-normal leading-6 text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="请输入收货地址" /></label>
                  <label class="col-span-3 flex flex-col gap-1.5 text-xs font-semibold text-slate-600">发货说明<textarea v-model.trim="form.note" :readonly="!isEditing" rows="3" maxlength="5000" class="resize-y rounded-md border px-3 py-2 text-sm font-normal leading-6 text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="isEditing ? 'border-slate-300 bg-white' : 'border-slate-200 bg-slate-100'" placeholder="选填" /></label>

                  <div class="col-span-3 border-t border-slate-100 pt-4">
                    <div class="mb-3 flex items-center justify-between gap-3"><div><p class="text-xs font-semibold text-slate-600">附件</p><p class="mt-1 text-[11px] font-normal text-slate-400">支持图片、PDF 和常用办公文件，单个最大10MB</p></div><span class="text-xs tabular-nums text-slate-400">{{ visibleAttachments().length + pendingFiles.length }} / 30</span></div>
                    <input ref="attachmentInput" type="file" class="sr-only" multiple :accept="attachmentAccept" @change="addPendingFiles($event.target.files)" />
                    <div v-if="isEditing" class="overflow-hidden rounded-md border-2 border-dashed transition-colors" :class="attachmentDragActive ? 'border-blue-400 bg-blue-50 ring-2 ring-blue-100' : 'border-slate-300 bg-slate-50/50'" @dragenter.prevent="onAttachmentDragEnter" @dragover.prevent @dragleave.prevent="onAttachmentDragLeave" @drop.prevent="onAttachmentDrop">
                      <button type="button" data-ai-action="shipment.attachment.select" class="flex min-h-20 w-full flex-col items-center justify-center gap-1.5 px-3 py-3 text-slate-500 hover:bg-blue-50 hover:text-blue-700" @click="attachmentInput?.click()"><Upload class="h-5 w-5" /><span class="text-xs font-semibold">选择或拖入发货附件</span><span class="text-[11px] text-slate-400">可一次选择多个文件</span></button>
                    </div>
                    <div v-if="visibleAttachments().length || pendingFiles.length" class="mt-3 divide-y divide-slate-100 rounded-md border border-slate-200">
                      <div v-for="attachment in visibleAttachments()" :key="attachmentId(attachment) || attachment.name" class="flex min-h-11 items-center gap-2 px-3 py-2">
                        <Paperclip class="h-4 w-4 shrink-0 text-slate-400" /><span class="min-w-0 flex-1 truncate text-xs font-semibold text-slate-700" :title="attachment.name">{{ attachment.name }}</span><span class="shrink-0 text-[11px] text-slate-400">{{ formatSize(attachment.size) }}</span>
                        <button type="button" class="inline-flex h-7 w-7 items-center justify-center rounded text-blue-600 hover:bg-blue-50 disabled:text-slate-300" :disabled="!attachment.downloadUrl && !attachment.url" :aria-label="`下载${attachment.name}`" @click="downloadAttachment(attachment)"><Download class="h-3.5 w-3.5" /></button>
                        <button v-if="isEditing && canRemoveAttachment(attachment)" type="button" class="inline-flex h-7 w-7 items-center justify-center rounded text-red-600 hover:bg-red-50" :aria-label="`移除${attachment.name}`" @click="removeExistingAttachment(attachment)"><Trash2 class="h-3.5 w-3.5" /></button>
                      </div>
                      <div v-for="(file, index) in pendingFiles" :key="`${file.name}-${file.size}-${index}`" class="flex min-h-11 items-center gap-2 bg-blue-50/40 px-3 py-2"><Paperclip class="h-4 w-4 shrink-0 text-blue-500" /><span class="min-w-0 flex-1 truncate text-xs font-semibold text-slate-700" :title="file.name">{{ file.name }}</span><span class="shrink-0 rounded bg-blue-100 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">待上传</span><span class="shrink-0 text-[11px] text-slate-400">{{ formatSize(file.size) }}</span><button type="button" class="inline-flex h-7 w-7 items-center justify-center rounded text-red-600 hover:bg-red-50" :aria-label="`移除${file.name}`" @click="removePendingFile(index)"><Trash2 class="h-3.5 w-3.5" /></button></div>
                    </div>
                    <div v-else-if="!isEditing" class="flex min-h-16 items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50 text-xs text-slate-400">暂无发货附件</div>
                  </div>
                </div>
              </section>

              <section class="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
                <div class="flex items-center justify-between gap-3 border-b border-slate-200 px-5 py-4"><div class="flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-[#002FA7]" /><div><h3 class="text-[13px] font-semibold text-slate-900">发货产品</h3><p class="mt-1 text-[11px] text-slate-400">勾选本次发货产品并填写数量，不能超过当前待发数量</p></div></div><div v-if="isEditing" class="text-right"><p class="text-[11px] text-slate-400">本次合计</p><p class="text-sm font-bold tabular-nums text-blue-700">{{ selectedItemCount }} 项 / {{ quantity(selectedQuantity) }}</p></div></div>
                <div class="overflow-x-auto">
                  <table class="w-full min-w-[860px] border-separate border-spacing-0 text-sm">
                    <caption class="sr-only">订单产品发货数量</caption>
                    <thead class="bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="w-14 border-b border-r border-slate-200 px-2 py-2.5 text-center">选择</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">产品名称</th><th scope="col" class="border-b border-r border-slate-200 px-3 py-2.5 text-left">规格型号</th><th scope="col" class="w-20 border-b border-r border-slate-200 px-3 py-2.5 text-center">单位</th><th scope="col" class="w-24 border-b border-r border-slate-200 px-3 py-2.5 text-right">订单数量</th><th scope="col" class="w-24 border-b border-r border-slate-200 px-3 py-2.5 text-right">已发数量</th><th scope="col" class="w-24 border-b border-r border-slate-200 px-3 py-2.5 text-right">待发数量</th><th scope="col" class="w-36 border-b border-slate-200 px-3 py-2.5 text-right">本次发货</th></tr></thead>
                    <tbody>
                      <tr v-if="!form.items.length"><td colspan="8" class="px-4 py-12 text-center text-sm text-slate-400">{{ selectedOrder ? "该订单尚未配置可发货产品" : "请先选择生产订单" }}</td></tr>
                      <tr v-for="row in form.items" v-else :key="row.productLineId" class="odd:bg-white even:bg-slate-50/40">
                        <td class="border-b border-r border-slate-100 px-2 py-3 text-center"><input v-if="isEditing" v-model="row.selected" type="checkbox" class="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500" :disabled="editableRemaining(row) <= 0" :aria-label="`选择${row.productName || '产品'}发货`" @change="toggleProduct(row)" /><CheckCircle2 v-else-if="row.selected" class="mx-auto h-4 w-4 text-emerald-600" /><span v-else class="text-slate-300">-</span></td>
                        <td class="border-b border-r border-slate-100 px-3 py-3"><p class="font-semibold text-slate-800">{{ text(row.productName) }}</p><p v-if="row.kingdeeCode" class="mt-0.5 font-mono text-[11px] text-slate-400">{{ row.kingdeeCode }}</p></td>
                        <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-600">{{ text(row.specModel || row.brandModel) }}</td>
                        <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.unit) }}</td>
                        <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ quantity(row.contractQuantity) }}</td>
                        <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ quantity(row.shippedQuantity) }}</td>
                        <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-amber-700">{{ quantity(editableRemaining(row)) }}</td>
                        <td class="border-b border-slate-100 px-3 py-2 text-right"><input v-if="isEditing" v-model="row.quantity" type="number" min="0.001" :max="editableRemaining(row)" step="0.001" class="h-9 w-full rounded-md border border-slate-300 bg-white px-3 text-right font-semibold tabular-nums text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100 disabled:text-slate-400" :disabled="!row.selected" :aria-label="`${row.productName || '产品'}本次发货数量`" placeholder="0" /><span v-else class="font-bold tabular-nums text-slate-800">{{ row.selected ? quantity(row.quantity) : "-" }}</span></td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </section>
              <div v-if="drawerError" class="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm leading-5 text-red-600" role="alert">{{ drawerError }}</div>
            </form>
          </div>

          <footer class="relative z-20 flex shrink-0 items-center justify-center border-t border-slate-200 bg-white px-6 py-4 shadow-[0_-4px_20px_-8px_rgba(0,0,0,0.05)]">
            <div class="flex flex-wrap items-center justify-center gap-2">
              <template v-if="isEditing"><button type="button" class="h-9 rounded-lg bg-slate-100 px-5 text-[13px] font-bold text-slate-600 hover:bg-slate-200 disabled:cursor-not-allowed disabled:opacity-50" :disabled="saving" @click="requestClose(selectedShipment ? 'cancel' : 'close')">取消</button><button type="button" data-ai-action="shipment.record.save" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 text-[13px] font-bold text-white shadow-sm hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="saving" @click="save"><LoaderCircle v-if="saving" class="h-3.5 w-3.5 animate-spin" /><Save v-else class="h-3.5 w-3.5" />{{ saving ? "保存中..." : "保存" }}</button></template>
              <template v-else-if="selectedShipment"><button v-if="selectedShipment.canEdit" type="button" data-ai-action="shipment.record.void" class="h-9 rounded-lg border border-red-100 bg-white px-5 text-[13px] font-bold text-red-500 hover:bg-red-50" @click="voidConfirmOpen = true">作废</button><button v-if="selectedShipment.canEdit" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 text-[13px] font-bold text-white shadow-sm hover:bg-blue-700" @click="startEdit"><Pencil class="h-3.5 w-3.5" />编辑</button></template>
              <button v-else-if="orderOverviewOnly && selectedOrder?.canShip" type="button" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 text-[13px] font-bold text-white" @click="openCreate(selectedOrder)"><Plus class="h-3.5 w-3.5" />登记发货</button>
            </div>
          </footer>
        </aside>
      </div>

      <div v-if="discardConfirmOpen" ref="discardConfirmRef" class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/60 p-4" role="alertdialog" aria-modal="true" aria-labelledby="shipment-discard-title" tabindex="-1" @keydown.stop="handleDiscardConfirmKeydown">
        <section class="w-[420px] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl"><h3 id="shipment-discard-title" class="text-sm font-bold text-slate-900">是否放弃修改</h3><p class="mt-2 text-xs leading-5 text-slate-500">当前发货记录还有未保存内容，离开后本次修改不会保留。</p><div class="mt-5 flex justify-end gap-2"><button type="button" data-confirm-initial class="h-9 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700" @click="discardConfirmOpen = false">继续编辑</button><button type="button" class="h-9 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700" @click="discardChanges">确认放弃</button></div></section>
      </div>
      <div v-if="voidConfirmOpen" ref="voidConfirmRef" class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/60 p-4" role="alertdialog" aria-modal="true" aria-labelledby="shipment-void-title" tabindex="-1" @keydown.stop="handleVoidConfirmKeydown">
        <section class="w-[420px] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl"><h3 id="shipment-void-title" class="text-sm font-bold text-slate-900">确认作废发货记录？</h3><p class="mt-2 text-xs leading-5 text-slate-500">作废后记录仍保留在流水中，本次发货数量将退回订单待发数量。</p><div class="mt-5 flex justify-end gap-2"><button type="button" data-confirm-initial class="h-9 rounded-md border border-slate-200 px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50" :disabled="voiding" @click="voidConfirmOpen = false">取消</button><button type="button" data-ai-action="shipment.record.void.confirm" class="h-9 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-60" :disabled="voiding" @click="confirmVoid">{{ voiding ? "作废中..." : "确认作废" }}</button></div></section>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.crm-drawer-slide-in { animation: shipment-drawer-enter 180ms ease-out both; }
.shipment-table-row:focus-visible { outline: 2px solid #2563eb; outline-offset: -2px; }
.shipment-table-row:focus-visible td { background: #eff6ff; }
@keyframes shipment-drawer-enter { from { transform: translateX(24px); opacity: 0; } to { transform: translateX(0); opacity: 1; } }
</style>
