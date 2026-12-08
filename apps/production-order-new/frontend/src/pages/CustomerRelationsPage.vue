<script setup>
import {
  Banknote,
  Download,
  FileSignature,
  FileText,
  ReceiptText,
  RefreshCcw,
  Search,
  ShoppingBag,
  Truck,
} from "@lucide/vue";
import { computed, onMounted, reactive, ref } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import CrmCustomerPicker from "@/components/orders/CrmCustomerPicker.vue";
import OrderDetailDrawer from "@/components/orders/OrderDetailDrawer.vue";
import ConfiguredYearFilter from "@/components/ui/ConfiguredYearFilter.vue";
import StatusBadge from "@/components/ui/StatusBadge.vue";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import { useBusinessSettings } from "@/composables/useBusinessSettings";
import { useProductionOrderStore } from "@/stores/useProductionOrderStore";
import {
  crmCustomerFromRecord,
  crmCustomerId,
  normalizeCrmCustomer,
} from "@/utils/crmCustomer";
import { exportCsv } from "@/utils/csvExport";

const store = useProductionOrderStore();
const { values, loadBusinessSettings } = useBusinessSettings();
const statisticalYears = computed(() => values.value.workflow_timing?.statisticalYears || []);
const data = ref({
  filters: { customers: [], sales: [] },
  summary: {},
  orders: [],
  subjects: {
    contracts: [],
    shipments: [],
    invoices: [],
    payments: [],
    expenses: [],
    urges: [],
  },
});
const filters = reactive({
  year: "",
  customer: "",
  // Keep the CRM identity alongside the display-name filter.  Names are not
  // unique and can change; every cross-module handoff should prefer this ID.
  crmCustomerId: "",
  sales: "",
  q: "",
  dateFrom: "",
  dateTo: "",
});
// Customer relations are CRM-scoped. Keep the selected object for a readable
// picker label while the API request and URL use only the stable CRM id.
const selectedCrmCustomer = ref(null);
let crmCustomerHydrationSequence = 0;
const subject = ref("orders");
const error = ref("");
const loading = ref(false);
function numberValue(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}
function money(value) {
  return numberValue(value).toLocaleString("zh-CN");
}
function normalizeRelationsPayload(response) {
  const source = response && typeof response === "object" ? response : {};
  const rawSubjects = source.subjects && typeof source.subjects === "object" ? source.subjects : {};
  return {
    filters: source.filters && typeof source.filters === "object" ? source.filters : { customers: [], sales: [] },
    summary: source.summary && typeof source.summary === "object" ? source.summary : {},
    orders: Array.isArray(source.orders) ? source.orders : [],
    subjects: {
      contracts: Array.isArray(rawSubjects.contracts) ? rawSubjects.contracts : [],
      shipments: Array.isArray(rawSubjects.shipments) ? rawSubjects.shipments : [],
      invoices: Array.isArray(rawSubjects.invoices) ? rawSubjects.invoices : [],
      payments: Array.isArray(rawSubjects.payments) ? rawSubjects.payments : [],
      expenses: Array.isArray(rawSubjects.expenses) ? rawSubjects.expenses : [],
      urges: Array.isArray(rawSubjects.urges) ? rawSubjects.urges : [],
    },
  };
}
const activeFilterCount = computed(() =>
  [
    filters.q,
    filters.customer,
    filters.crmCustomerId,
    filters.sales,
    filters.year || filters.dateFrom || filters.dateTo ? "date" : "",
  ].filter(Boolean).length,
);
let loadSequence = 0;
const tabs = computed(() => [
  { id: "orders", label: "订单", count: data.value.orders.length },
  {
    id: "contracts",
    label: "合同",
    count: data.value.subjects.contracts?.length || 0,
  },
  {
    id: "shipments",
    label: "物流",
    count: data.value.subjects.shipments?.length || 0,
  },
  {
    id: "invoices",
    label: "开票",
    count: data.value.subjects.invoices?.length || 0,
  },
  {
    id: "payments",
    label: "收款",
    count: data.value.subjects.payments?.length || 0,
  },
  {
    id: "expenses",
    label: "费用",
    count: data.value.subjects.expenses?.length || 0,
  },
  { id: "urges", label: "催办", count: data.value.subjects.urges?.length || 0 },
]);

async function load() {
  const sequence = ++loadSequence;
  error.value = "";
  loading.value = true;
  try {
    const response = await productionOrderApi.customerRelations(filters);
    if (sequence !== loadSequence) return;
    data.value = normalizeRelationsPayload(response);
    void hydrateCrmCustomer();
  } catch (reason) {
    if (sequence === loadSequence) error.value = reason instanceof Error ? reason.message : "客户往来加载失败";
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}
function restoreFiltersFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  filters.q = params.get("relations-q") || "";
  // Accept both the namespaced key used by this workspace and the generic
  // handoff key emitted by order/CRM detail actions.
  filters.crmCustomerId = params.get("relations-crm-customer")
    || params.get("crmCustomerId")
    || params.get("customerId")
    || "";
  // Once a CRM id is present, an old display-name query is stale by
  // definition. The id is authoritative and the picker will hydrate the
  // current CRM name below.
  filters.customer = filters.crmCustomerId ? "" : params.get("relations-customer") || "";
  filters.sales = params.get("relations-sales") || "";
  filters.year = params.get("relations-year") || "";
  filters.dateFrom = params.get("relations-from") || (filters.year ? `${filters.year}-01-01` : "");
  filters.dateTo = params.get("relations-to") || (filters.year ? `${filters.year}-12-31` : "");
}
function syncFiltersToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  const values = {
    "relations-q": filters.q,
    // Do not persist a potentially stale/non-unique name alongside a CRM id.
    "relations-customer": filters.crmCustomerId ? "" : filters.customer,
    "relations-crm-customer": filters.crmCustomerId,
    "relations-sales": filters.sales,
    "relations-year": filters.year,
    "relations-from": filters.dateFrom,
    "relations-to": filters.dateTo,
  };
  Object.entries(values).forEach(([key, value]) => {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  });
  // A generic handoff is consumed once the canonical relations context has
  // been restored, so it cannot leak into a subsequently opened module.
  url.searchParams.delete("crmCustomerId");
  url.searchParams.delete("customerId");
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}
function handleCrmCustomerSelect(value) {
  selectedCrmCustomer.value = normalizeCrmCustomer(value);
  filters.crmCustomerId = crmCustomerId(selectedCrmCustomer.value);
  // The free-text customer field is retained only for legacy URL links. A
  // picker selection always clears it so the backend cannot combine two
  // conflicting identities.
  filters.customer = "";
  submitFilters();
}

function clearCrmCustomerFilter() {
  selectedCrmCustomer.value = null;
  filters.crmCustomerId = "";
  filters.customer = "";
  submitFilters();
}

async function hydrateCrmCustomer() {
  const id = String(filters.crmCustomerId || "").trim();
  const sequence = ++crmCustomerHydrationSequence;
  if (!id) {
    selectedCrmCustomer.value = null;
    return;
  }
  if (crmCustomerId(selectedCrmCustomer.value) === id) return;

  // Prefer a snapshot already returned in the relation payload. This keeps a
  // refresh cheap and still presents a readable name when CRM is unavailable.
  const records = [
    ...(data.value.orders || []),
    ...Object.values(data.value.subjects || {}).flat(),
  ];
  const fromRecord = records
    .map((record) => crmCustomerFromRecord(record))
    .find((record) => crmCustomerId(record) === id);
  if (fromRecord) {
    selectedCrmCustomer.value = fromRecord;
    return;
  }

  try {
    const response = await productionOrderApi.crmCustomer(id);
    if (sequence !== crmCustomerHydrationSequence) return;
    const record = response?.item || response?.customer || response;
    const normalized = normalizeCrmCustomer(record);
    if (normalized && String(filters.crmCustomerId || "").trim() === id) {
      selectedCrmCustomer.value = normalized;
    }
  } catch {
    // Keep the id in the URL/request even when the CRM detail endpoint is
    // temporarily unavailable. Show the id as a bounded fallback so the
    // active scope remains visible and the picker remains available for
    // recovery.
    if (String(filters.crmCustomerId || "").trim() === id) {
      selectedCrmCustomer.value = normalizeCrmCustomer({ id, customerId: id, name: id });
    }
  }
}
function submitFilters() {
  syncFiltersToUrl();
  load();
}
function clearFilters() {
  selectedCrmCustomer.value = null;
  Object.assign(filters, {
    year: "",
    customer: "",
    crmCustomerId: "",
    sales: "",
    q: "",
    dateFrom: "",
    dateTo: "",
  });
  submitFilters();
}
async function openOrder(orderNo) {
  const normalizedOrderNo = String(orderNo || "").trim();
  if (!normalizedOrderNo) {
    error.value = "该记录尚未关联生产订单";
    return;
  }
  try {
    error.value = "";
    await store.selectOrder(normalizedOrderNo);
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "订单详情加载失败";
  }
}
function relatedRows(item) {
  return [item?.items, item?.allocations, item?.orderAllocations]
    .filter(Array.isArray)
    .flat();
}
function relatedOrderNo(item) {
  const direct = String(item?.orderNo || "").trim();
  if (direct) return direct;
  const rows = relatedRows(item);
  const orderNos = [...new Set(rows.map((row) => String(row?.orderNo || "").trim()).filter(Boolean))];
  return orderNos.length === 1 ? orderNos[0] : "";
}
function isSalesShipment(item) {
  return String(item?.recordSource || "").trim() === "sales";
}
function salesShipmentHasContract(item) {
  return Boolean(
    item?.hasContract === true
    || item?.isContractShipment === true
    || String(item?.salesContractId || item?.contractId || "").trim(),
  );
}
function shipmentContractDisplay(item) {
  if (!isSalesShipment(item)) return relatedOrderNo(item) || "非订单";
  if (!salesShipmentHasContract(item)) return "无合同";
  return String(item?.contractNo || item?.projectName || "已绑定合同").trim();
}
function shipmentItemDisplay(item, row) {
  const productName = String(row?.productName || "未命名产品").trim();
  const unit = String(row?.unit || "").trim();
  if (isSalesShipment(item)) {
    const shippedQuantity = row?.shippedQuantity ?? row?.quantity ?? 0;
    return `${productName} ${shippedQuantity}${unit}`;
  }
  return `${productName} ${row?.deliveredQuantity ?? 0}/${row?.quantity ?? 0}${unit}`;
}
function shipmentRowLabel(item) {
  const shipmentNo = String(item?.shipmentNo || item?.id || "").trim();
  if (isSalesShipment(item)) {
    return `打开新版发货流水 ${shipmentNo}，${shipmentContractDisplay(item)}`;
  }
  const orderNo = relatedOrderNo(item);
  return orderNo ? `打开物流记录 ${shipmentNo} 的订单 ${orderNo}` : "";
}
function shipmentRowAction(item) {
  if (isSalesShipment(item)) return "customer-relations.sales-shipment.open";
  return relatedOrderNo(item) ? "customer-relations.shipment.open" : undefined;
}
function openSalesShipment(item) {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  [
    "shipping-order",
    "shipping-order-no",
    "shipping-crm-customer",
    "shipping-q",
    "shipping-page",
    "orderNo",
    "crmCustomerId",
    "customerId",
  ].forEach((key) => url.searchParams.delete(key));
  url.searchParams.set("shipping-view", "ledger");

  const contractNo = String(item?.contractNo || "").trim();
  const customerId = String(item?.crmCustomerId || item?.customerId || "").trim();
  if (salesShipmentHasContract(item) && contractNo) {
    url.searchParams.set("shipping-order-no", contractNo);
  } else {
    if (customerId) url.searchParams.set("shipping-crm-customer", customerId);
    const searchTerm = String(
      item?.trackingNo || item?.customerName || item?.customer || item?.projectName || "",
    ).trim();
    if (searchTerm) url.searchParams.set("shipping-q", searchTerm);
  }

  url.hash = "/shipping";
  window.history.pushState(null, "", `${url.pathname}${url.search}${url.hash}`);
  window.dispatchEvent(new Event("popstate"));
}
function openShipmentRelation(item) {
  if (isSalesShipment(item)) {
    openSalesShipment(item);
    return;
  }
  openRelatedOrder(item);
}
function handleShipmentRowKeydown(event, item) {
  if (!["Enter", " "].includes(event.key)) return;
  if (!isSalesShipment(item) && !relatedOrderNo(item)) return;
  event.preventDefault();
  openShipmentRelation(item);
}
function openRelatedOrder(item) {
  const orderNo = relatedOrderNo(item);
  if (orderNo) openOrder(orderNo);
}
function handleRelatedRowKeydown(event, item) {
  if (!["Enter", " "].includes(event.key) || !relatedOrderNo(item)) return;
  event.preventDefault();
  openRelatedOrder(item);
}
function chooseStatisticsYear(year) {
  filters.dateFrom = year ? `${year}-01-01` : "";
  filters.dateTo = year ? `${year}-12-31` : "";
  submitFilters();
}
function clearStatisticsYear() {
  filters.year = "";
  // Keep the URL, request and visible summary on the same date range as soon
  // as an operator switches from a configured year to custom dates.
  submitFilters();
}
function financeContent(item) {
  if (!item.nonOrder) {
    const direct = [item.orderNo, item.productNo].filter(Boolean).join(" / ");
    if (direct) return direct;
    const relatedContent = relatedRows(item)
      .map((row) => [row.orderNo, row.productNo].filter(Boolean).join(" / "))
      .filter(Boolean)
      .join("；");
    return relatedContent || "-";
  }
  const nonOrderContent = (item.contents || [])
    .map((row) => `${row.name} ${row.quantity || ""}${row.unit || ""}`.trim())
    .join("；");
  return nonOrderContent || "-";
}
function exportRelations() {
  const records = subject.value === "orders"
    ? data.value.orders
    : data.value.subjects?.[subject.value] || [];
  const columnsBySubject = {
    orders: [
      { label: "订单名称", value: (row) => row.title },
      { label: "订单号", value: (row) => row.orderNo },
      { label: "客户", value: (row) => row.customer },
      { label: "销售员", value: (row) => row.sales },
      { label: "负责人", value: (row) => row.owner },
      { label: "订单金额", value: (row) => row.totalAmount },
      { label: "交付日期", value: (row) => row.shipDate },
      { label: "物流状态", value: (row) => row.logisticsStatus },
      { label: "开票状态", value: (row) => row.invoiceStatus },
      { label: "收款状态", value: (row) => row.paymentStatus },
    ],
    contracts: [
      { label: "合同编号", value: (row) => row.contractNo || row.id },
      { label: "订单号", value: (row) => row.orderNo },
      { label: "客户", value: (row) => row.customerName },
      { label: "合同类型", value: (row) => row.contractTypeLabel },
      { label: "金额", value: (row) => row.totalAmount },
      { label: "状态", value: (row) => row.statusLabel },
    ],
    shipments: [
      { label: "物流批次", value: (row) => row.shipmentNo },
      { label: "订单号", value: (row) => row.orderNo },
      { label: "客户", value: (row) => row.customer },
      { label: "货物明细", value: (row) => (row.items || []).map((item) => `${item.productName} ${item.deliveredQuantity}/${item.quantity}${item.unit || ""}`).join("；") },
      { label: "承运单位", value: (row) => row.carrier },
      { label: "运单号", value: (row) => row.trackingNo },
      { label: "状态", value: (row) => row.statusLabel },
    ],
    invoices: [
      { label: "记录编号", value: (row) => row.taskNo },
      { label: "客户", value: (row) => row.customer },
      { label: "订单或内容", value: (row) => financeContent(row) },
      { label: "金额", value: (row) => row.amount },
      { label: "已完成金额", value: (row) => row.completedAmount },
      { label: "状态", value: (row) => row.statusLabel },
    ],
    payments: [
      { label: "记录编号", value: (row) => row.taskNo },
      { label: "客户", value: (row) => row.customer },
      { label: "订单或内容", value: (row) => financeContent(row) },
      { label: "金额", value: (row) => row.amount },
      { label: "已完成金额", value: (row) => row.completedAmount },
      { label: "状态", value: (row) => row.statusLabel },
    ],
    expenses: [
      { label: "日期", value: (row) => row.incurredAt },
      { label: "费用编号", value: (row) => row.expenseNo },
      { label: "费用类别", value: (row) => row.category },
      { label: "费用科目", value: (row) => row.subject },
      { label: "订单号", value: (row) => row.orderNo },
      { label: "产品号", value: (row) => row.productNo },
      { label: "分摊金额", value: (row) => row.amount },
      { label: "说明", value: (row) => row.note },
    ],
    urges: [
      { label: "任务编号", value: (row) => row.ticketNo },
      { label: "订单号", value: (row) => row.orderNo },
      { label: "节点", value: (row) => row.stepLabel },
      { label: "发起人", value: (row) => row.sender },
      { label: "接收人", value: (row) => row.recipient },
      { label: "要求日期", value: (row) => row.dueDate },
      { label: "状态", value: (row) => row.statusLabel },
    ],
  };
  const labels = { orders: "订单", contracts: "合同", shipments: "物流", invoices: "开票", payments: "收款", expenses: "费用", urges: "催办" };
  exportCsv(`客户往来-${labels[subject.value] || "记录"}.csv`, columnsBySubject[subject.value] || [], records);
}
onMounted(() => {
  restoreFiltersFromUrl();
  // Canonicalize one-shot CRM/order handoffs before the first request so the
  // address bar, subsequent tab changes, and browser refresh all agree.
  syncFiltersToUrl();
  return Promise.all([loadBusinessSettings(), load()]);
});
</script>

<template>
  <div class="operations-page relation-page">
    <div class="relation-main">
      <div class="list-toolbar">
        <label class="search-box"
          ><Search /><span class="sr-only">搜索客户往来</span><input
            v-model.trim="filters.q"
            aria-label="搜索客户或业务员"
            placeholder="搜索客户或业务员"
            @keyup.enter="submitFilters" /></label
        ><CrmCustomerPicker
          v-model="selectedCrmCustomer"
          class="relation-customer-picker"
          label="客户筛选"
          placeholder="选择 CRM 客户"
          @select="handleCrmCustomerSelect"
        />
        <button
          v-if="filters.crmCustomerId"
          class="secondary-button relation-customer-clear"
          type="button"
          aria-label="清除CRM客户筛选"
          @click="clearCrmCustomerFilter"
        >清除客户</button
        ><select v-model="filters.sales" aria-label="业务员筛选" @change="submitFilters">
          <option value="">全部业务员</option>
          <option v-for="name in data.filters.sales" :key="name">
            {{ name }}
          </option></select
        ><ConfiguredYearFilter v-model="filters.year" :years="statisticalYears" aria-label="统计年份筛选" @change="chooseStatisticsYear" /><label class="date-filter"
          ><span>开始</span
          ><input
            v-model="filters.dateFrom"
            type="date"
            @change="clearStatisticsYear" /></label
        ><label class="date-filter"
          ><span>结束</span
          ><input v-model="filters.dateTo" type="date" @change="clearStatisticsYear" /></label
        ><button v-if="activeFilterCount" class="secondary-button" type="button" @click="clearFilters">清空筛选（{{ activeFilterCount }}）</button
        ><button class="icon-button" type="button" :disabled="loading" :aria-label="loading ? '正在刷新客户往来' : '刷新客户往来'" title="刷新" @click="submitFilters">
          <RefreshCcw :class="{ spinning: loading }" />
        </button>
        <button class="secondary-button" type="button" :disabled="subject === 'orders' ? !data.orders.length : !data.subjects?.[subject]?.length" data-ai-action="customer-relations.export" @click="exportRelations"><Download /> 导出</button>
      </div>
      <p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p>
      <p v-if="loading" class="loading-copy" role="status">正在加载客户往来…</p>
      <p v-if="store.state.detailLoading" class="loading-copy" role="status">正在读取订单详情…</p>
      <div class="relation-summary" :aria-busy="loading || undefined">
        <div>
          <ShoppingBag /><span>订单</span
          ><b>{{ data.summary.orderCount || 0 }}</b
          ><small
            >总额 ¥{{ (data.summary.orderAmount || 0).toLocaleString() }}</small
          >
        </div>
        <div>
          <FileSignature /><span>合同</span
          ><b>{{ data.subjects.contracts?.length || 0 }}</b
          ><small>拟定、审批及签订记录</small>
        </div>
        <div>
          <Truck /><span>发货整体</span
          ><b>应发 ¥{{ (data.summary.shipmentDue || 0).toLocaleString() }}</b
          ><small
            >已发 ¥{{ (data.summary.shipmentDone || 0).toLocaleString() }} ·
            未发 ¥{{
              (data.summary.shipmentPending || 0).toLocaleString()
            }}</small
          >
        </div>
        <div>
          <FileText /><span>开票整体</span
          ><b>应开 ¥{{ (data.summary.invoiceDue || 0).toLocaleString() }}</b
          ><small
            >已开 ¥{{ (data.summary.invoiceDone || 0).toLocaleString() }} · 未开
            ¥{{ (data.summary.invoicePending || 0).toLocaleString() }}</small
          >
        </div>
        <div>
          <Banknote /><span>收款整体</span
          ><b>应收 ¥{{ (data.summary.paymentDue || 0).toLocaleString() }}</b
          ><small
            >已收 ¥{{ (data.summary.paymentDone || 0).toLocaleString() }} · 未收
            ¥{{ (data.summary.paymentPending || 0).toLocaleString() }}</small
          >
        </div>
        <div>
          <ReceiptText /><span>订单费用</span
          ><b>¥{{ (data.summary.expenseAmount || 0).toLocaleString() }}</b
          ><small>已分摊费用</small>
        </div>
      </div>
      <WorkspaceTabs v-model="subject" :tabs="tabs" aria-label="客户往来工作区" url-key="relations-subject" />
      <div v-if="subject === 'orders'" class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>订单</th>
              <th>销售 / 经办</th>
              <th>金额</th>
              <th>交付日期</th>
              <th>物流</th>
              <th>开票</th>
              <th>收款</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in data.orders"
              :key="item.orderNo"
              class="relation-linked-row"
              tabindex="0"
              :aria-label="`打开订单 ${item.orderNo}`"
              data-ai-action="customer-relations.order.open"
              @click="openOrder(item.orderNo)"
              @keydown.enter.prevent="openOrder(item.orderNo)"
              @keydown.space.prevent="openOrder(item.orderNo)"
            >
              <td>
                <strong>{{ item.title }}</strong
                ><span>{{ item.orderNo }} · {{ item.customer }}</span>
              </td>
              <td>
                <span>{{ item.sales }}</span
                ><small>{{ item.owner }}</small>
              </td>
              <td class="money-cell">
                ¥{{ money(item.totalAmount) }}
              </td>
              <td>{{ item.shipDate }}</td>
              <td>{{ item.logisticsStatus }}</td>
              <td>{{ item.invoiceStatus }}</td>
              <td>{{ item.paymentStatus }}</td>
              <td>
                <StatusBadge :status="item.stage" :label="item.stageLabel" />
              </td>
            </tr>
            <tr v-if="!loading && !data.orders.length"><td colspan="8" class="empty-table">{{ activeFilterCount ? '当前筛选条件下暂无订单' : '暂无订单往来记录' }}</td></tr>
          </tbody>
        </table>
      </div>
      <div v-else-if="subject === 'contracts'" class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>合同</th>
              <th>订单 / 客户</th>
              <th>类型</th>
              <th>产品明细</th>
              <th>金额</th>
              <th>提交 / 签订</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in data.subjects.contracts"
              :key="item.id"
              :class="{ 'relation-linked-row': relatedOrderNo(item) }"
              :tabindex="relatedOrderNo(item) ? 0 : undefined"
              :aria-label="relatedOrderNo(item) ? `打开合同 ${item.contractNo || item.id} 的订单 ${relatedOrderNo(item)}` : undefined"
              :data-ai-action="relatedOrderNo(item) ? 'customer-relations.contract.open' : undefined"
              @click="openRelatedOrder(item)"
              @keydown="handleRelatedRowKeydown($event, item)"
            >
              <td>
                <strong>{{ item.contractNo || "待生成合同编号" }}</strong
                ><span>{{ item.signingUnit }}</span>
              </td>
              <td>
                <span>{{ item.orderNo }}</span
                ><small>{{ item.customerName }}</small>
              </td>
              <td>{{ item.contractTypeLabel }}</td>
              <td>
                {{
                  (item.lines || [])
                    .map(
                      (row) => `${row.productName} ${row.quantity}${row.unit}`,
                    )
                    .join("；")
                }}
              </td>
              <td class="money-cell">
                ¥{{ money(item.totalAmount) }}
              </td>
              <td>
                <span>{{ item.submittedAt?.slice(0, 10) || "-" }}</span
                ><small>{{ item.signDate || "尚未签订" }}</small>
              </td>
              <td>
                <StatusBadge :status="item.status" :label="item.statusLabel" />
              </td>
            </tr>
            <tr v-if="!loading && !data.subjects.contracts?.length"><td colspan="7" class="empty-table">{{ activeFilterCount ? '当前筛选条件下暂无合同记录' : '暂无合同往来记录' }}</td></tr>
          </tbody>
        </table>
      </div>
      <div v-else-if="subject === 'shipments'" class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>物流批次</th>
              <th>订单 / 客户</th>
              <th>发货明细</th>
              <th>承运 / 运单</th>
              <th>发货 / 签收</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in data.subjects.shipments"
              :key="`${item.recordSource || 'legacy'}:${item.shipmentNo || item.id}`"
              :class="{ 'relation-linked-row': isSalesShipment(item) || relatedOrderNo(item) }"
              :tabindex="isSalesShipment(item) || relatedOrderNo(item) ? 0 : undefined"
              :aria-label="shipmentRowLabel(item) || undefined"
              :data-ai-action="shipmentRowAction(item)"
              @click="openShipmentRelation(item)"
              @keydown="handleShipmentRowKeydown($event, item)"
            >
              <td>
                <strong>{{ item.shipmentNo || item.id }}</strong
                ><span>{{ item.kindLabel }}</span>
              </td>
              <td>
                <span>{{ shipmentContractDisplay(item) }}</span
                ><small>{{ item.customer }}</small>
              </td>
              <td>
                {{
                  (item.items || [])
                    .map((row) => shipmentItemDisplay(item, row))
                    .join("；")
                }}
              </td>
              <td>
                <span>{{ item.carrier || item.logisticsMode }}</span
                ><small>{{ item.trackingNo }}</small>
              </td>
              <td>
                <span>{{ item.shippedAt?.slice(0, 16) || "-" }}</span
                ><small>{{ item.receivedAt?.slice(0, 16) || "-" }}</small>
              </td>
              <td>
                <StatusBadge :status="item.status" :label="item.statusLabel" />
              </td>
            </tr>
            <tr v-if="!loading && !data.subjects.shipments?.length"><td colspan="6" class="empty-table">{{ activeFilterCount ? '当前筛选条件下暂无物流记录' : '暂无物流往来记录' }}</td></tr>
          </tbody>
        </table>
      </div>
      <div
        v-else-if="['invoices', 'payments'].includes(subject)"
        class="table-scroll"
      >
        <table class="data-table">
          <thead>
            <tr>
              <th>记录</th>
              <th>客户 / 往来对象</th>
              <th>订单 / 内容</th>
              <th>金额</th>
              <th>属性 / 号码</th>
              <th>完成金额</th>
              <th>环节</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in data.subjects[subject]"
              :key="`${item.taskNo}-${item.productNo}`"
              :class="{ 'relation-linked-row': relatedOrderNo(item) }"
              :tabindex="relatedOrderNo(item) ? 0 : undefined"
              :aria-label="relatedOrderNo(item) ? `打开${item.kindLabel || '财务'}记录 ${item.taskNo} 的订单 ${relatedOrderNo(item)}` : undefined"
              @click="openRelatedOrder(item)"
              @keydown="handleRelatedRowKeydown($event, item)"
            >
              <td>
                <strong>{{ item.taskNo }}</strong
                ><span>{{ item.nonOrder ? `非订单${item.kindLabel}` : item.kindLabel }}</span>
              </td>
              <td><span>{{ item.customer }}</span><small>{{ item.counterparty }}</small></td>
              <td><span>{{ financeContent(item) }}</span><small>{{ item.owner }}</small></td>
              <td class="money-cell">¥{{ money(item.amount) }}</td>
              <td><span>{{ item.attribute || "-" }}</span><small>{{ item.number || "未填写号码" }}</small></td>
              <td>¥{{ money(item.completedAmount) }}</td>
              <td>{{ item.nonOrder ? "已登记" : item.phaseLabel }}</td>
              <td>
                <StatusBadge :status="item.status" :label="item.statusLabel" />
              </td>
            </tr>
            <tr v-if="!loading && !data.subjects[subject]?.length"><td colspan="8" class="empty-table">{{ activeFilterCount ? '当前筛选条件下暂无记录' : '暂无开票或收款记录' }}</td></tr>
          </tbody>
        </table>
      </div>
      <div v-else-if="subject === 'expenses'" class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>日期</th>
              <th>费用编号</th>
              <th>费用类别 / 科目</th>
              <th>订单 / 产品</th>
              <th>业务员</th>
              <th>分摊金额</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in data.subjects.expenses"
              :key="`${item.expenseNo}-${item.orderNo}-${item.productNo}`"
              :class="{ 'relation-linked-row': relatedOrderNo(item) }"
              :tabindex="relatedOrderNo(item) ? 0 : undefined"
              :aria-label="relatedOrderNo(item) ? `打开费用记录 ${item.expenseNo} 的订单 ${relatedOrderNo(item)}` : undefined"
              @click="openRelatedOrder(item)"
              @keydown="handleRelatedRowKeydown($event, item)"
            >
              <td>{{ item.incurredAt?.slice(0, 10) || "-" }}</td>
              <td>{{ item.expenseNo }}</td>
              <td><span>{{ item.category }}</span><small>{{ item.subject || "未分类科目" }}</small></td>
              <td><span>{{ item.orderNo }}</span><small>{{ item.productNo || "订单级" }}</small></td>
              <td>{{ item.sales || "-" }}</td>
              <td class="money-cell">¥{{ money(item.amount) }}</td>
              <td>{{ item.note || "-" }}</td>
            </tr>
            <tr v-if="!loading && !data.subjects.expenses?.length"><td colspan="7" class="empty-table">{{ activeFilterCount ? '当前筛选条件下暂无费用记录' : '暂无费用往来记录' }}</td></tr>
          </tbody>
        </table>
      </div>
      <div v-else class="task-list">
          <article
          v-for="item in data.subjects.urges"
          :key="item.ticketNo"
          class="task-row"
          :class="{ 'relation-linked-row': relatedOrderNo(item) }"
          :role="relatedOrderNo(item) ? 'button' : undefined"
          :tabindex="relatedOrderNo(item) ? 0 : undefined"
          :aria-label="relatedOrderNo(item) ? `打开催办 ${item.ticketNo} 的订单 ${relatedOrderNo(item)}` : undefined"
          @click="openRelatedOrder(item)"
          @keydown="handleRelatedRowKeydown($event, item)"
        >
          <div class="task-content">
            <div>
              <strong>{{ item.orderTitle }}</strong
              ><StatusBadge :status="item.status" :label="item.statusLabel" />
            </div>
            <p>{{ item.content }}</p>
            <span
              >{{ item.orderNo }} · {{ item.stepLabel }} · {{ item.sender }} →
              {{ item.recipient }}</span
            >
          </div>
          <div class="task-due">
            <span>要求完成</span><strong>{{ item.dueDate }}</strong>
          </div>
          </article>
          <p v-if="!loading && !data.subjects.urges?.length" class="empty-copy">{{ activeFilterCount ? '当前筛选条件下暂无催办记录' : '暂无催办往来记录' }}</p>
      </div>
    </div>
    <OrderDetailDrawer
      v-if="store.state.selectedOrder"
      :order="store.state.selectedOrder"
      :role="store.state.role"
      :roles="store.state.availableRoles"
      :busy="store.state.mutating"
      :mutate="store.mutate"
      @close="store.closeOrder"
    />
  </div>
</template>
