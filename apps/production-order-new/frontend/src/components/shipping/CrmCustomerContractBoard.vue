<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileText,
  Loader2,
  RefreshCw,
  RotateCcw,
  Search,
  Trash2,
  UserRound,
  Users,
  X,
} from "@lucide/vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import CrmCustomerDetailDrawer from "@/components/shipping/CrmCustomerDetailDrawer.vue";
import CrmContractDetailDrawer from "@/components/crm-contracts/CrmContractDetailDrawer.vue";
import TableFilterMenu from "@/components/examples/TableFilterMenu.vue";
import { useDialogFocus } from "@/composables/useDialogFocus";
import { useUnsavedChangesGuard } from "@/composables/useUnsavedChangesGuard";

const PAGE_SIZE = 20;
const props = defineProps({
  view: { type: String, default: "contracts" },
  showTabs: { type: Boolean, default: true },
  crmPage: { type: Boolean, default: false },
});
const emit = defineEmits(["count-change"]);

const activeTab = ref("contracts");
const loading = ref(false);
const error = ref("");
const loaded = ref({ customers: false, contracts: false });

const customers = ref([]);
const customerTotal = ref(0);
const customerPage = ref(1);
const customerPages = ref(1);
const customerSearch = ref("");
const customerDepartment = ref("");
const customerOwner = ref("");
const customerLevel = ref("");
const customerProvince = ref("");
const customerCity = ref("");
const customerSortDirection = ref("");
const customerCategoryLevel1 = ref("");
const customerCategoryLevel2 = ref("");
const customerRecycleMode = ref(false);
const customerMeta = ref({ departments: [], owners: [], provinces: [], citiesByProvince: {} });

const contracts = ref([]);
const contractTotal = ref(0);
const contractPage = ref(1);
const contractPages = ref(1);
const contractProjectSearch = ref("");
const contractNoSearch = ref("");
const contractOwnerSearch = ref("");
const contractStatus = ref("");

const customerDrawerOpen = ref(false);
const customerDrawerLoading = ref(false);
const customerDrawerError = ref("");
const customerDetail = ref(null);
const contractDrawerOpen = ref(false);
const contractDrawerLoading = ref(false);
const contractDrawerError = ref("");
const contractDetail = ref(null);
const reviewOpen = ref(false);
const reviewTarget = ref(null);
const reviewSaving = ref(false);
const reviewError = ref("");
const reviewContractAmount = ref("");
const reviewProjectTotalAmount = ref("");
const reviewBaseline = ref("");
const reviewDiscardOpen = ref(false);
const reviewDialogRef = ref(null);
const dragging = ref(null);
let requestSeq = 0;
let suppressRowClickUntil = 0;

const customerCities = computed(() => {
  const rows = customerMeta.value.citiesByProvince?.[customerProvince.value];
  return Array.isArray(rows) ? rows : [];
});
const customerDepartmentOptions = computed(() => normalizeSelectOptions(customerMeta.value.departments));
const customerOwnerOptions = computed(() => normalizeSelectOptions(customerMeta.value.owners));
const customerProvinceOptions = computed(() => normalizeSelectOptions(customerMeta.value.provinces));
const customerCityOptions = computed(() => normalizeSelectOptions(customerCities.value));
const customerCategoryLevel1Options = computed(() => normalizeSelectOptions(
  [...new Set(customers.value.map((item) => item.categoryLevel1).filter(Boolean))],
));
const customerCategoryLevel2Options = computed(() => normalizeSelectOptions(
  [...new Set(customers.value
    .filter((item) => !customerCategoryLevel1.value || item.categoryLevel1 === customerCategoryLevel1.value)
    .map((item) => item.categoryLevel2)
    .filter(Boolean))],
));
const customerLevelOptions = ["A类客户", "B类客户", "C类客户", "未定级"].map((value) => ({ value, label: value }));
const contractStatusOptions = ["待审核", "已签订", "已作废"].map((value) => ({ value, label: value }));
const customerFiltersActive = computed(() => Boolean(
  customerSearch.value
  || customerDepartment.value
  || customerOwner.value
  || customerLevel.value
  || customerProvince.value
  || customerCity.value
  || customerCategoryLevel1.value
  || customerCategoryLevel2.value
));
function reviewSnapshot() {
  return JSON.stringify({
    contractAmount: reviewContractAmount.value,
    projectTotalAmount: reviewProjectTotalAmount.value,
  });
}
const reviewDirty = computed(() => Boolean(
  reviewOpen.value && reviewBaseline.value && reviewBaseline.value !== reviewSnapshot()
));
const { handleKeydown: handleReviewKeydown } = useDialogFocus(reviewDialogRef, {
  open: reviewOpen,
  initialSelector: "[data-dialog-initial]",
  onEscape: () => closeReview(),
  lockScroll: true,
});
useUnsavedChangesGuard(
  () => reviewDirty.value || reviewSaving.value,
  { message: "当前合同审核金额尚未保存，离开后本次修改不会保留。" },
);

function normalizeSelectOptions(rows) {
  return (Array.isArray(rows) ? rows : []).map((item) => {
    if (item && typeof item === "object") {
      const value = String(item.value ?? item.id ?? item.name ?? item.label ?? "").trim();
      return { value, label: String(item.label ?? item.name ?? value).trim() || value };
    }
    const value = String(item ?? "").trim();
    return { value, label: value };
  }).filter((item) => item.value);
}

function text(value) { return String(value ?? "").trim() || "-"; }
function money(value) {
  const amount = Number(String(value ?? "").replace(/,/g, ""));
  return Number.isFinite(amount) ? `¥${amount.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : "-";
}
function totalPages(total) { return Math.max(1, Math.ceil(Math.max(0, Number(total || 0)) / PAGE_SIZE)); }
function statusClass(status) {
  if (status === "已签订" || status === "合同归档") return "crm-board-status is-success";
  if (status === "已作废") return "crm-board-status is-muted";
  if (status === "商务审核" || status === "待审核") return "crm-board-status is-warning";
  return "crm-board-status is-info";
}

async function loadCustomers() {
  const seq = ++requestSeq;
  loading.value = true;
  error.value = "";
  try {
    const response = await productionOrderApi.crmCustomers({
      q: customerSearch.value.trim(),
      department: customerDepartment.value,
      owner: customerOwner.value,
      level: customerLevel.value,
      categoryLevel1: customerCategoryLevel1.value,
      categoryLevel2: customerCategoryLevel2.value,
      province: customerProvince.value,
      city: customerCity.value,
      page: customerPage.value,
      pageSize: PAGE_SIZE,
      includeMeta: 1,
      includeDeleted: customerRecycleMode.value ? 1 : "",
      onlyDeleted: customerRecycleMode.value ? 1 : "",
      sortKey: customerSortDirection.value ? "lastActivity" : "",
      sortDirection: customerSortDirection.value,
    });
    if (seq !== requestSeq) return;
    customers.value = Array.isArray(response?.items) ? response.items : [];
    customerTotal.value = Number(response?.total || 0);
    customerPage.value = Number(response?.page || customerPage.value);
    customerPages.value = totalPages(customerTotal.value);
    const options = response?.filterOptions || {};
    customerMeta.value = {
      departments: Array.isArray(options.departments) ? options.departments : (Array.isArray(response?.crmDepartments) ? response.crmDepartments : []),
      owners: Array.isArray(options.owners) && options.owners.length
        ? options.owners
        : (Array.isArray(response?.crmEditableOwnerNames)
          ? response.crmEditableOwnerNames.map((name) => ({ value: name, label: name }))
          : []),
      provinces: Array.isArray(options.provinces) ? options.provinces : [],
      citiesByProvince: options.citiesByProvince && typeof options.citiesByProvince === "object" ? options.citiesByProvince : {},
    };
    loaded.value.customers = true;
    emit("count-change", customerTotal.value);
  } catch (reason) {
    if (seq === requestSeq) {
      customers.value = [];
      customerTotal.value = 0;
      error.value = reason instanceof Error ? reason.message : "CRM客户清单加载失败";
    }
  } finally {
    if (seq === requestSeq) loading.value = false;
  }
}

async function loadContracts() {
  const seq = ++requestSeq;
  loading.value = true;
  error.value = "";
  try {
    const response = await productionOrderApi.crmContracts({
      q: contractProjectSearch.value.trim(),
      contractNo: contractNoSearch.value.trim(),
      owner: contractOwnerSearch.value.trim(),
      status: contractStatus.value,
      page: contractPage.value,
      pageSize: PAGE_SIZE,
    });
    if (seq !== requestSeq) return;
    contracts.value = Array.isArray(response?.items) ? response.items : [];
    contractTotal.value = Number(response?.total || 0);
    contractPage.value = Number(response?.page || contractPage.value);
    contractPages.value = Number(response?.totalPages || totalPages(contractTotal.value));
    loaded.value.contracts = true;
    emit("count-change", contractTotal.value);
  } catch (reason) {
    if (seq === requestSeq) {
      contracts.value = [];
      contractTotal.value = 0;
      error.value = reason instanceof Error ? reason.message : "CRM合同清单加载失败";
    }
  } finally {
    if (seq === requestSeq) loading.value = false;
  }
}

function switchTab(tab) {
  activeTab.value = tab;
  if (tab === "customers" && !loaded.value.customers) loadCustomers();
  if (tab === "contracts" && !loaded.value.contracts) loadContracts();
}
function resetCustomers() {
  customerSearch.value = "";
  customerDepartment.value = "";
  customerOwner.value = "";
  customerLevel.value = "";
  customerProvince.value = "";
  customerCity.value = "";
  customerCategoryLevel1.value = "";
  customerCategoryLevel2.value = "";
  customerPage.value = 1;
  loadCustomers();
}
function toggleCustomerRecycle() {
  customerRecycleMode.value = !customerRecycleMode.value;
  customerPage.value = 1;
  loadCustomers();
}
function resetContracts() {
  contractProjectSearch.value = "";
  contractNoSearch.value = "";
  contractOwnerSearch.value = "";
  contractStatus.value = "";
  contractPage.value = 1;
  loadContracts();
}
function submitCustomerFilter() { customerPage.value = 1; loadCustomers(); }
function submitContractFilter() { contractPage.value = 1; loadContracts(); }
function setCustomerSort(direction) {
  customerSortDirection.value = customerSortDirection.value === direction ? "" : direction;
  submitCustomerFilter();
}

function pageNumbers(total, current) {
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1);
  const values = [1];
  if (current > 4) values.push("...");
  const start = Math.max(2, current - 1);
  const end = Math.min(total - 1, current + 1);
  for (let value = start; value <= end; value += 1) values.push(value);
  if (current < total - 3) values.push("...");
  values.push(total);
  return values;
}

function setCustomerPage(value) {
  if (!Number.isInteger(value) || value < 1 || value > customerPages.value || value === customerPage.value) return;
  customerPage.value = value;
  loadCustomers();
}

function setContractPage(value) {
  if (!Number.isInteger(value) || value < 1 || value > contractPages.value || value === contractPage.value) return;
  contractPage.value = value;
  loadContracts();
}

async function openCustomer(row) {
  if (!row?.id || Date.now() < suppressRowClickUntil) return;
  customerDrawerOpen.value = true;
  customerDrawerLoading.value = true;
  customerDrawerError.value = "";
  customerDetail.value = { item: row };
  try {
    const response = await productionOrderApi.crmCustomer(row.id);
    customerDetail.value = response;
  } catch (reason) {
    customerDrawerError.value = reason instanceof Error ? reason.message : "客户详情加载失败";
  } finally {
    customerDrawerLoading.value = false;
  }
}
async function openContract(row) {
  if (!row?.id || Date.now() < suppressRowClickUntil) return;
  contractDrawerOpen.value = true;
  contractDrawerLoading.value = true;
  contractDrawerError.value = "";
  contractDetail.value = { item: row };
  try {
    const response = await productionOrderApi.crmContract(row.id);
    contractDetail.value = response;
  } catch (reason) {
    contractDrawerError.value = reason instanceof Error ? reason.message : "合同详情加载失败";
  } finally {
    contractDrawerLoading.value = false;
  }
}
function closeCustomer() {
  customerDrawerOpen.value = false;
  customerDetail.value = null;
}
function closeContract() { contractDrawerOpen.value = false; contractDetail.value = null; }

function amountInput(value) {
  const amount = Number(String(value ?? "").replace(/,/g, ""));
  return Number.isFinite(amount) ? String(amount) : "";
}

function normalizeAmount(value) {
  let normalized = String(value ?? "").replace(/[^\d.]/g, "");
  const dot = normalized.indexOf(".");
  if (dot >= 0) normalized = `${normalized.slice(0, dot + 1)}${normalized.slice(dot + 1).replace(/\./g, "").slice(0, 2)}`;
  return normalized.replace(/^0+(?=\d)/, "");
}

function openReview(row) {
  if (reviewOpen.value || reviewSaving.value || !row?.id || !row?.canContractReview || row?.status !== "待审核") return;
  reviewTarget.value = row;
  reviewContractAmount.value = amountInput(row.contractAmount);
  reviewProjectTotalAmount.value = amountInput(row.projectTotalAmount);
  reviewBaseline.value = reviewSnapshot();
  reviewError.value = "";
  reviewOpen.value = true;
}

function closeReviewImmediately(force = false) {
  if (reviewSaving.value && force !== true) return;
  reviewOpen.value = false;
  reviewTarget.value = null;
  reviewContractAmount.value = "";
  reviewProjectTotalAmount.value = "";
  reviewBaseline.value = "";
  reviewDiscardOpen.value = false;
  reviewError.value = "";
}
function closeReview(force = false) {
  if (reviewSaving.value && force !== true) return;
  if (force === true) {
    closeReviewImmediately(true);
    return;
  }
  if (reviewDirty.value) {
    reviewDiscardOpen.value = true;
    return;
  }
  closeReviewImmediately();
}

async function confirmReview() {
  if (!reviewTarget.value?.id || reviewSaving.value) return;
  const contractAmountText = String(reviewContractAmount.value || "").trim();
  const projectTotalAmountText = String(reviewProjectTotalAmount.value || "").trim();
  const contractAmount = Number(contractAmountText);
  const projectTotalAmount = Number(projectTotalAmountText);
  if (!contractAmountText || !projectTotalAmountText || !Number.isFinite(contractAmount) || !Number.isFinite(projectTotalAmount)) {
    reviewError.value = "合同金额、项目总金额不能为空";
    const invalidInput = !contractAmountText || !Number.isFinite(contractAmount)
      ? reviewDialogRef.value?.querySelector("[data-dialog-initial]")
      : reviewDialogRef.value?.querySelector("[data-ai-field='crm-contract.review.project-total']");
    invalidInput?.focus?.({ preventScroll: true });
    return;
  }
  reviewSaving.value = true;
  reviewError.value = "";
  try {
    const response = await productionOrderApi.reviewCrmContract(reviewTarget.value.id, { contractAmount, projectTotalAmount });
    const saved = response?.item;
    if (!saved?.id) throw new Error("合同审核失败");
    contracts.value = contracts.value.map((row) => String(row.id) === String(saved.id) ? saved : row);
    if (contractDetail.value?.item?.id === saved.id) contractDetail.value = { ...contractDetail.value, item: saved };
    closeReview(true);
    await loadContracts();
  } catch (reason) {
    reviewError.value = reason instanceof Error ? reason.message : "合同审核失败";
  } finally {
    reviewSaving.value = false;
  }
}

function startDrag(event) {
  if (event.button !== 0 || event.target?.closest?.("button,input,select,textarea,a")) return;
  const element = event.currentTarget;
  element.dataset.isDown = "true";
  element.dataset.dragged = "false";
  element.dataset.startX = String(event.clientX ?? event.pageX ?? 0);
  element.dataset.scrollLeft = String(element.scrollLeft);
  dragging.value = { element, x: event.clientX ?? event.pageX, scroll: element.scrollLeft, moved: false };
  element.classList.add("is-dragging");
}
function moveDrag(event) {
  if (!dragging.value) return;
  const state = dragging.value;
  const delta = (event.clientX ?? event.pageX) - state.x;
  if (Math.abs(delta) > 4 && !state.moved) {
    state.moved = true;
    state.element.dataset.dragged = "true";
    state.element.setPointerCapture?.(event.pointerId);
  }
  if (state.moved) { event.preventDefault(); state.element.scrollLeft = state.scroll - delta * 1.15; }
}
function endDrag(event) {
  if (!dragging.value) return;
  const { element, moved } = dragging.value;
  element.dataset.isDown = "false";
  if (moved) {
    element.dataset.dragged = "true";
    suppressRowClickUntil = Date.now() + 300;
    window.setTimeout(() => {
      if (element.dataset) element.dataset.dragged = "false";
    }, 300);
  }
  element.classList.remove("is-dragging");
  if (element.hasPointerCapture?.(event.pointerId)) element.releasePointerCapture(event.pointerId);
  dragging.value = null;
}

function rowClick(event, row, open) {
  const scroll = event.currentTarget.closest(".crm-board-table-scroll");
  if (scroll?.dataset.dragged === "true" || Date.now() < suppressRowClickUntil) return;
  open(row);
}

function rowKeydown(event, row, open) {
  if (!["Enter", " "].includes(event.key)) return;
  event.preventDefault();
  rowClick(event, row, open);
}

function openOpportunityOrders(opportunity) {
  const id = String(opportunity?.opportunityId || opportunity?.id || "").trim();
  if (!id || typeof window === "undefined") return;
  const url = new URL(window.location.href);
  url.searchParams.set("orders-crm", id);
  url.searchParams.delete("crmOpportunityId");
  url.searchParams.delete("orderNo");
  url.hash = "/orders";
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) {
    window.history.pushState(null, "", next);
    window.dispatchEvent(new Event("popstate"));
  }
  closeCustomer();
}

function exportContracts() {
  if (!contracts.value.length) return;
  const rows = [
    ["序号", "项目名称", "客户名称", "经销商用户", "合同编号", "合同种类", "乙方（卖方）", "签订日期", "合同金额", "项目总金额", "产品数量", "业务员", "商务", "合同阶段", "合同状态"],
    ...contracts.value.map((row, index) => [(contractPage.value - 1) * PAGE_SIZE + index + 1, row.name, row.customerName, row.dealerCustomerName, row.contractNo, row.contractType, row.sellerName || row.signingCompany, row.signingDate, row.contractAmount, row.projectTotalAmount, row.productCount, row.owner, row.businessUserName, row.contractStage, row.status]),
  ];
  const csv = rows.map((line) => line.map((value) => `"${String(value ?? "").replace(/"/g, '""')}"`).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([`\ufeff${csv}`], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a"); link.href = url; link.download = `CRM合同清单_${new Date().toISOString().slice(0, 10)}.csv`; link.click(); URL.revokeObjectURL(url);
}

// ShippingPage exposes one toolbar for all of its views. Keep this method
// public so that toolbar export delegates to the exact CRM-filtered rows
// rendered by this board instead of rebuilding a second, potentially stale
// data set in the parent.
defineExpose({ exportContracts });

watch(() => props.view, (value) => { if (["customers", "contracts"].includes(value)) switchTab(value); });
onMounted(() => { switchTab(props.view === "customers" ? "customers" : "contracts"); });
onBeforeUnmount(() => { requestSeq += 1; });
</script>

<template>
  <section class="crm-board flex min-h-0 flex-1 flex-col overflow-hidden bg-white" :class="{ 'is-crm-page': crmPage }">
    <div v-if="showTabs" class="crm-board-tabs shrink-0" role="tablist" aria-label="CRM资料视图">
      <button type="button" role="tab" :aria-selected="activeTab === 'customers'" :class="{ active: activeTab === 'customers' }" @click="switchTab('customers')"><Users class="h-4 w-4" />客户管理<span>{{ customerTotal }}</span></button>
      <button type="button" role="tab" :aria-selected="activeTab === 'contracts'" :class="{ active: activeTab === 'contracts' }" @click="switchTab('contracts')"><FileText class="h-4 w-4" />合同管理<span>{{ contractTotal }}</span></button>
    </div>

    <div v-if="activeTab === 'customers'" class="flex min-h-0 flex-1 flex-col">
      <div class="crm-board-toolbar crm-customer-toolbar shrink-0" :class="{ 'is-crm-page-toolbar': crmPage }">
        <div v-if="!crmPage" class="crm-board-title"><strong>客户列表</strong><span>共 {{ customerTotal }} 条客户记录</span></div>
        <div class="crm-board-actions">
          <template v-if="!crmPage">
          <div class="crm-board-search"><Search class="h-4 w-4" /><input v-model.trim="customerSearch" placeholder="搜索客户名称" @keyup.enter="submitCustomerFilter" /><button v-if="customerSearch" type="button" title="清空搜索" @click="customerSearch = ''; submitCustomerFilter()"><X class="h-3.5 w-3.5" /></button></div>
          <button type="button" class="crm-board-button" @click="resetCustomers"><RotateCcw class="h-4 w-4" />重置筛选</button>
          </template>
          <button v-else-if="customerFiltersActive" type="button" class="crm-board-reset-button" @click="resetCustomers"><X class="h-4 w-4" />重置</button>
          <button v-if="crmPage" type="button" class="crm-board-recycle-button" :class="{ 'is-active': customerRecycleMode }" @click="toggleCustomerRecycle"><Trash2 class="h-4 w-4" />{{ customerRecycleMode ? '回收站已选中' : '回收站' }}</button>
          <button type="button" class="crm-board-icon-button" title="刷新" :disabled="loading" @click="loadCustomers"><RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" /></button>
        </div>
      </div>
      <div v-if="!crmPage" class="crm-board-filter-row shrink-0">
        <label><span>部门</span><TableFilterMenu v-model="customerDepartment" :options="customerDepartmentOptions" searchable portal :portal-min-width="180" placeholder="全部" search-placeholder="搜索部门" aria-label="部门筛选" commit-on-select @change="submitCustomerFilter" /></label>
        <label><span>业务员</span><TableFilterMenu v-model="customerOwner" :options="customerOwnerOptions" searchable portal :portal-min-width="180" placeholder="全部" search-placeholder="搜索业务员" aria-label="业务员筛选" commit-on-select @change="submitCustomerFilter" /></label>
        <label><span>客户等级</span><TableFilterMenu v-model="customerLevel" :options="customerLevelOptions" searchable portal :portal-min-width="160" placeholder="全部" search-placeholder="搜索客户等级" aria-label="客户等级筛选" commit-on-select @change="submitCustomerFilter" /></label>
        <label><span>省份</span><TableFilterMenu v-model="customerProvince" :options="customerProvinceOptions" searchable portal :portal-min-width="160" placeholder="全部" search-placeholder="搜索省份" aria-label="省份筛选" commit-on-select @change="customerCity = ''; submitCustomerFilter()" /></label>
        <label><span>城市</span><TableFilterMenu v-model="customerCity" :options="customerCityOptions" searchable portal :portal-min-width="160" :disabled="!customerProvince" placeholder="全部" search-placeholder="搜索城市" aria-label="城市筛选" commit-on-select @change="submitCustomerFilter" /></label>
      </div>
      <p v-if="error" class="crm-board-error">{{ error }} <button type="button" @click="loadCustomers">重试</button></p>
      <div class="crm-board-table-scroll min-h-0 flex-1" @pointerdown="startDrag" @pointermove="moveDrag" @pointerup="endDrag" @pointercancel="endDrag" @pointerleave="endDrag">
        <table class="crm-board-table customer-table">
          <colgroup><col class="w-index" /><col class="w-customer" /><col class="w-location" /><col class="w-category" /><col class="w-category" /><col class="w-level" /><col class="w-department" /><col class="w-owner" /><col class="w-date" /></colgroup>
          <thead><tr><th>序号</th><th>客户简称</th><th>地理位置</th><th>一级分类</th><th>二级分类</th><th>等级</th><th>部门</th><th>业务员</th><th><span class="crm-board-sort-title">最近拜访时间<span><button type="button" :class="{ active: customerSortDirection === 'asc' }" title="按最近拜访时间升序" @click.stop="setCustomerSort('asc')">▲</button><button type="button" :class="{ active: customerSortDirection === 'desc' }" title="按最近拜访时间降序" @click.stop="setCustomerSort('desc')">▼</button></span></span></th></tr><tr class="filter-head"><th></th><th><div class="crm-board-head-search"><Search class="h-3.5 w-3.5" /><input v-model.trim="customerSearch" placeholder="搜索客户" @keyup.enter="submitCustomerFilter" /></div></th><th><div class="crm-board-location-filters"><TableFilterMenu v-model="customerProvince" :options="customerProvinceOptions" searchable portal :portal-min-width="150" placeholder="省" search-placeholder="搜索省份" aria-label="表格省份筛选" commit-on-select @change="customerCity = ''; submitCustomerFilter()" /><TableFilterMenu v-model="customerCity" :options="customerCityOptions" searchable portal :portal-min-width="150" :disabled="!customerProvince" placeholder="市" search-placeholder="搜索城市" aria-label="表格城市筛选" commit-on-select @change="submitCustomerFilter" /></div></th><th><TableFilterMenu v-model="customerCategoryLevel1" :options="customerCategoryLevel1Options" searchable portal :portal-min-width="150" placeholder="" search-placeholder="搜索一级分类" aria-label="表格一级分类筛选" commit-on-select @change="customerCategoryLevel2 = ''; submitCustomerFilter()" /></th><th><TableFilterMenu v-model="customerCategoryLevel2" :options="customerCategoryLevel2Options" searchable portal :portal-min-width="150" :disabled="!customerCategoryLevel1" placeholder="" search-placeholder="搜索二级分类" aria-label="表格二级分类筛选" commit-on-select @change="submitCustomerFilter" /></th><th><TableFilterMenu v-model="customerLevel" :options="customerLevelOptions" searchable portal :portal-min-width="150" placeholder="" search-placeholder="搜索等级" aria-label="表格客户等级筛选" commit-on-select @change="submitCustomerFilter" /></th><th><TableFilterMenu v-model="customerDepartment" :options="customerDepartmentOptions" searchable portal :portal-min-width="170" placeholder="" search-placeholder="搜索部门" aria-label="表格部门筛选" commit-on-select @change="submitCustomerFilter" /></th><th><TableFilterMenu v-model="customerOwner" :options="customerOwnerOptions" searchable portal :portal-min-width="170" placeholder="" search-placeholder="搜索业务员" aria-label="表格业务员筛选" commit-on-select @change="submitCustomerFilter" /></th><th></th></tr></thead>
          <tbody><tr v-if="loading && !customers.length"><td colspan="9" class="crm-board-empty"><Loader2 class="h-5 w-5 animate-spin" />正在加载客户列表...</td></tr><tr v-else-if="!customers.length"><td colspan="9" class="crm-board-empty">{{ customerRecycleMode ? '回收站暂无客户' : '当前条件下暂无客户' }}</td></tr><tr v-for="(row, index) in customers" v-else :key="row.id" class="crm-board-row" tabindex="0" :aria-label="`打开客户 ${text(row.shortName || row.name)} 详情`" @click="rowClick($event, row, openCustomer)" @keydown="rowKeydown($event, row, openCustomer)"><td class="sticky-index">{{ (customerPage - 1) * PAGE_SIZE + index + 1 }}</td><td class="sticky-customer"><strong>{{ text(row.shortName || row.name) }}</strong><small v-if="!crmPage">{{ row.name && row.name !== row.shortName ? row.name : row.taxNumber || '-' }}</small></td><td>{{ [row.province, row.city].filter(Boolean).join(crmPage ? ' ' : ' / ') || text(row.address) }}</td><td>{{ text(row.categoryLevel1) }}</td><td>{{ text(row.categoryLevel2) }}</td><td><span v-if="crmPage">{{ text(row.level) }}</span><span v-else :class="statusClass(row.level)">{{ text(row.level) }}</span></td><td>{{ text(row.department) }}</td><td><span v-if="crmPage">{{ text(row.owner) }}</span><span v-else class="crm-board-person"><UserRound class="h-3.5 w-3.5" />{{ text(row.owner) }}</span></td><td>{{ text(row.lastVisitDate || row.lastFollowTime) }}</td></tr></tbody>
        </table>
      </div>
      <div class="crm-board-pagination is-numbered"><span>共 <b>{{ customerTotal }}</b> 条 · 每页 {{ PAGE_SIZE }} 条</span><div><button type="button" class="page-word" :disabled="customerPage <= 1 || loading" @click="setCustomerPage(customerPage - 1)">上一页</button><template v-for="(value, index) in pageNumbers(customerPages, customerPage)" :key="`${value}-${index}`"><i v-if="value === '...'">...</i><button v-else type="button" class="page-number" :class="{ active: value === customerPage }" :disabled="loading" @click="setCustomerPage(value)">{{ value }}</button></template><button type="button" class="page-word" :disabled="customerPage >= customerPages || loading" @click="setCustomerPage(customerPage + 1)">下一页</button></div></div>
    </div>

    <div v-else class="flex min-h-0 flex-1 flex-col">
      <div class="crm-board-toolbar shrink-0"><div class="crm-board-title"><strong>{{ crmPage ? '合同清单' : '合同列表' }}</strong><span>{{ crmPage ? `共 ${contractTotal} 份合同，项目可对应多份合同` : `共 ${contractTotal} 份合同` }}</span></div><div class="crm-board-actions"><div class="crm-board-search"><Search class="h-4 w-4" /><input v-model.trim="contractProjectSearch" :placeholder="crmPage ? '搜索项目、客户、合同编号' : '搜索项目或客户'" @keyup.enter="submitContractFilter" /><button v-if="contractProjectSearch" type="button" title="清空搜索" @click="contractProjectSearch = ''; submitContractFilter()"><X class="h-3.5 w-3.5" /></button></div><TableFilterMenu v-model="contractStatus" class="crm-board-toolbar-filter" :options="contractStatusOptions" searchable portal :portal-min-width="160" placeholder="全部状态" search-placeholder="搜索合同状态" aria-label="合同状态筛选" commit-on-select @change="submitContractFilter" /><button v-if="!crmPage" type="button" class="crm-board-button" @click="resetContracts"><RotateCcw class="h-4 w-4" />重置</button><button type="button" class="crm-board-icon-button" title="刷新" :disabled="loading" @click="loadContracts"><RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" /></button><button type="button" class="crm-board-button" :disabled="!contracts.length" @click="exportContracts"><Download class="h-4 w-4" />导出</button></div></div>
      <div class="crm-board-table-scroll min-h-0 flex-1" @pointerdown="startDrag" @pointermove="moveDrag" @pointerup="endDrag" @pointercancel="endDrag" @pointerleave="endDrag"><table class="crm-board-table contract-table" :class="{ 'is-crm-page-table': crmPage }"><colgroup><col class="w-index" /><col class="w-project" /><col class="w-customer" /><col class="w-dealer" /><col class="w-contract-no" /><col class="w-type" /><col class="w-seller" /><col class="w-date" /><col class="w-money" /><col class="w-money" /><col class="w-count" /><col class="w-owner" /><col class="w-owner" /><col class="w-stage" /><col class="w-status" /></colgroup><thead><tr><th>序号</th><th>项目名称</th><th>客户名称</th><th>经销商用户</th><th>合同编号</th><th>合同种类</th><th>乙方（卖方）</th><th>签订日期</th><th>合同金额</th><th>项目总金额</th><th>产品数量</th><th>业务员</th><th>商务</th><th>合同阶段</th><th>合同状态</th></tr><tr v-if="!crmPage" class="filter-head"><th></th><th><input v-model.trim="contractProjectSearch" placeholder="项目 / 客户" @keyup.enter="submitContractFilter" /></th><th></th><th></th><th><input v-model.trim="contractNoSearch" placeholder="合同编号" @keyup.enter="submitContractFilter" /></th><th></th><th></th><th></th><th></th><th></th><th></th><th><input v-model.trim="contractOwnerSearch" placeholder="业务员" @keyup.enter="submitContractFilter" /></th><th></th><th></th><th><TableFilterMenu v-model="contractStatus" :options="contractStatusOptions" searchable portal :portal-min-width="160" placeholder="" search-placeholder="搜索合同状态" aria-label="表格合同状态筛选" commit-on-select @change="submitContractFilter" /></th></tr></thead><tbody><tr v-if="loading && !contracts.length"><td colspan="15" class="crm-board-empty"><Loader2 class="h-5 w-5 animate-spin" />正在加载合同列表...</td></tr><tr v-else-if="!contracts.length"><td colspan="15" class="crm-board-empty">当前条件下暂无合同</td></tr><tr v-for="(row, index) in contracts" v-else :key="row.id" class="crm-board-row" tabindex="0" :aria-label="`打开合同 ${text(row.contractNo || row.name)} 详情`" @click="rowClick($event, row, openContract)" @keydown="rowKeydown($event, row, openContract)"><td class="sticky-index">{{ (contractPage - 1) * PAGE_SIZE + index + 1 }}</td><td class="sticky-project"><strong>{{ text(row.name) }}</strong><small v-if="!crmPage">{{ text(row.opportunityId) }}</small></td><td>{{ text(row.customerName) }}</td><td>{{ text(row.dealerCustomerName) }}</td><td class="font-mono">{{ text(row.contractNo) }}</td><td>{{ text(row.contractType) }}</td><td>{{ text(row.sellerName || row.signingCompany) }}</td><td>{{ text(row.signingDate) }}</td><td class="text-right">{{ money(row.contractAmount) }}</td><td class="text-right">{{ money(row.projectTotalAmount) }}</td><td class="text-center">{{ row.productCount || 0 }}</td><td>{{ text(row.owner) }}</td><td>{{ text(row.businessUserName) }}</td><td><span :class="statusClass(row.contractStage)">{{ text(row.contractStage) }}</span></td><td><span :class="statusClass(row.status)">{{ text(row.status) }}</span></td></tr></tbody></table></div>
      <div v-if="crmPage" class="crm-board-pagination"><span>第 {{ contractPage }} / {{ contractPages }} 页</span><div><button type="button" class="page-word" :disabled="contractPage <= 1 || loading" @click="setContractPage(contractPage - 1)">上一页</button><button type="button" class="page-word" :disabled="contractPage >= contractPages || loading" @click="setContractPage(contractPage + 1)">下一页</button></div></div>
      <div v-else class="crm-board-pagination is-numbered"><span>共 <b>{{ contractTotal }}</b> 份 · 每页 {{ PAGE_SIZE }} 份</span><div><button type="button" class="page-word" :disabled="contractPage <= 1 || loading" @click="setContractPage(contractPage - 1)">上一页</button><template v-for="(value, index) in pageNumbers(contractPages, contractPage)" :key="`${value}-${index}`"><i v-if="value === '...'">...</i><button v-else type="button" class="page-number" :class="{ active: value === contractPage }" :disabled="loading" @click="setContractPage(value)">{{ value }}</button></template><button type="button" class="page-word" :disabled="contractPage >= contractPages || loading" @click="setContractPage(contractPage + 1)">下一页</button></div></div>
    </div>

    <CrmContractDetailDrawer :open="contractDrawerOpen" :loading="contractDrawerLoading" :error="contractDrawerError" :detail="contractDetail" @close="closeContract" @review="openReview" />
    <CrmCustomerDetailDrawer :open="customerDrawerOpen" :loading="customerDrawerLoading" :error="customerDrawerError" :detail="customerDetail" @close="closeCustomer" @open-opportunity="openOpportunityOrders" />
    <Teleport to="body">
      <div v-if="reviewOpen && reviewTarget" class="crm-board-review-layer">
        <button type="button" class="crm-board-review-backdrop" :disabled="reviewSaving" :aria-label="reviewSaving ? '合同审核中，请稍候' : '关闭合同审核'" v-backdrop-dismiss="closeReview" />
        <section ref="reviewDialogRef" class="crm-board-review-dialog" role="dialog" aria-modal="true" aria-labelledby="crm-board-review-title" :aria-busy="reviewSaving || undefined" tabindex="-1" @click.stop @keydown="handleReviewKeydown">
          <header><div><h2 id="crm-board-review-title">合同审核</h2><p>{{ reviewTarget.contractNo || reviewTarget.name || '未命名合同' }}</p></div><button type="button" class="crm-board-close" title="关闭" :aria-label="reviewSaving ? '合同审核中，请稍候' : '关闭合同审核'" :disabled="reviewSaving" @click="closeReview"><X class="h-5 w-5" /></button></header>
          <div class="crm-board-review-body">
            <label><span>合同金额</span><div><b>¥</b><input data-dialog-initial data-ai-field="crm-contract.review.amount" :value="reviewContractAmount" inputmode="decimal" @input="reviewContractAmount = normalizeAmount($event.target.value); reviewError = ''" /></div></label>
            <label><span>项目总金额</span><div><b>¥</b><input data-ai-field="crm-contract.review.project-total" :value="reviewProjectTotalAmount" inputmode="decimal" @input="reviewProjectTotalAmount = normalizeAmount($event.target.value); reviewError = ''" /></div></label>
            <p v-if="reviewError" class="crm-board-review-error" role="alert"><AlertCircle class="h-4 w-4" />{{ reviewError }}</p>
          </div>
          <footer><button type="button" class="crm-board-button" :disabled="reviewSaving" @click="closeReview">取消</button><button type="button" class="crm-board-primary-button" data-ai-action="crm-contract.review.submit" :disabled="reviewSaving" @click="confirmReview"><Loader2 v-if="reviewSaving" class="h-4 w-4 animate-spin" /><CheckCircle2 v-else class="h-4 w-4" />{{ reviewSaving ? '审核中...' : '确认通过' }}</button></footer>
        </section>
      </div>
    </Teleport>
    <UnsavedChangesDialog
      :open="reviewDiscardOpen"
      message="当前合同审核金额尚未保存，关闭后本次修改不会保留。"
      @cancel="reviewDiscardOpen = false"
      @confirm="closeReviewImmediately"
    />
  </section>
</template>

<style scoped>
.crm-board { color: #0f172a; }
.crm-board-tabs { display: flex; gap: 2px; min-height: 48px; border-bottom: 1px solid #d8e2ee; background: #fff; padding: 0 16px; }
.crm-board-tabs button { display: inline-flex; min-width: 140px; align-items: center; justify-content: center; gap: 7px; border: 0; border-bottom: 3px solid transparent; background: transparent; color: #64748b; font-size: 14px; font-weight: 700; }
.crm-board-tabs button span { min-width: 20px; color: #94a3b8; font-size: 12px; }
.crm-board-tabs button.active { border-bottom-color: #2563eb; color: #1d4ed8; background: #f8fbff; }
.crm-board-toolbar { display: flex; min-height: 62px; align-items: center; justify-content: space-between; gap: 16px; border-bottom: 1px solid #e2e8f0; padding: 10px 16px; }
.crm-board-title { display: flex; min-width: 180px; flex-direction: column; gap: 3px; }.crm-board-title strong { font-size: 16px; }.crm-board-title span { color: #94a3b8; font-size: 12px; }
.crm-board-actions { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; }.crm-board-search { display: flex; height: 34px; width: min(320px, 34vw); align-items: center; gap: 7px; border: 1px solid #dbe3ee; border-radius: 7px; padding: 0 9px; color: #94a3b8; }.crm-board-search:focus-within { border-color: #60a5fa; box-shadow: 0 0 0 2px rgb(59 130 246 / 13%); }.crm-board-search input { min-width: 0; flex: 1; border: 0; outline: 0; font-size: 13px; color: #334155; }.crm-board-search button { display: inline-flex; border: 0; background: transparent; color: #94a3b8; }.crm-board-button,.crm-board-select,.crm-board-icon-button { display: inline-flex; height: 34px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #dbe3ee; border-radius: 7px; background: #fff; padding: 0 11px; color: #475569; font-size: 13px; font-weight: 600; }.crm-board-button:hover,.crm-board-select:hover,.crm-board-icon-button:hover { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }.crm-board-icon-button { width: 34px; padding: 0; }.crm-board-button:disabled,.crm-board-icon-button:disabled { opacity: .5; }
.crm-board-filter-row { display: grid; grid-template-columns: repeat(5, minmax(130px, 1fr)); gap: 12px; border-bottom: 1px solid #e2e8f0; background: #f8fafc; padding: 9px 16px; }.crm-board-filter-row label { display: grid; min-width: 0; grid-template-columns: auto minmax(0, 1fr); align-items: center; gap: 7px; color: #64748b; font-size: 12px; font-weight: 600; }.crm-board-toolbar-filter { width: 150px; }.crm-board-toolbar-filter :deep(.example-filter-trigger) { height: 34px; }
.crm-board-error { margin: 10px 16px; border: 1px solid #fecaca; border-radius: 6px; background: #fef2f2; padding: 8px 10px; color: #b91c1c; font-size: 13px; }.crm-board-error button { margin-left: 8px; border: 0; background: transparent; color: #1d4ed8; font-weight: 700; }
.crm-board-table-scroll { overflow: auto; cursor: grab; scrollbar-width: thin; scrollbar-color: #94a3b8 #e2e8f0; background: #f8fafc; }.crm-board-table-scroll::-webkit-scrollbar { width: 10px; height: 10px; }.crm-board-table-scroll::-webkit-scrollbar-track { background: #e2e8f0; }.crm-board-table-scroll::-webkit-scrollbar-thumb { border: 2px solid #e2e8f0; border-radius: 5px; background: #94a3b8; }.crm-board-table-scroll.is-dragging { cursor: grabbing; user-select: none; }.crm-board-table { min-width: 1320px; width: max-content; table-layout: fixed; border-collapse: separate; border-spacing: 0; font-size: 13px; }.crm-board-table th,.crm-board-table td { height: 54px; border-right: 1px solid #e5edf6; border-bottom: 1px solid #e5edf6; padding: 8px 11px; text-align: left; vertical-align: middle; white-space: nowrap; }.crm-board-table thead { position: sticky; top: 0; z-index: 10; }.crm-board-table thead th { height: 42px; background: #f8fafc; color: #334155; font-size: 13px; font-weight: 800; }.crm-board-table thead .filter-head th { height: 38px; background: #fff; padding: 4px 7px; }.crm-board-table thead .filter-head input,.crm-board-table thead .filter-head select { width: 100%; height: 30px; border: 1px solid #d8e2ee; border-radius: 6px; background: #fff; padding: 0 7px; color: #475569; font-size: 12px; outline: 0; }.crm-board-table thead .filter-head input:focus,.crm-board-table thead .filter-head select:focus { border-color: #60a5fa; box-shadow: 0 0 0 2px rgb(59 130 246 / 13%); }.customer-table thead th:nth-child(1),.contract-table thead th:nth-child(1) { position: sticky; left: 0; z-index: 40; width: 64px; min-width: 64px; max-width: 64px; text-align: center; background: #f8fafc; box-shadow: 4px 0 12px -8px rgb(15 23 42 / 30%); }.customer-table thead th:nth-child(2),.contract-table thead th:nth-child(2) { position: sticky; left: 64px; z-index: 40; background: #f8fafc; box-shadow: 5px 0 12px -8px rgb(15 23 42 / 30%); }.crm-board-table thead .filter-head th:nth-child(1),.crm-board-table thead .filter-head th:nth-child(2) { background: #fff; }.crm-board-table tbody tr:nth-child(even) td { background: #fbfdff; }.crm-board-row { cursor: pointer; }.crm-board-row:hover td { background: #eff6ff !important; }.crm-board-row td strong { display: block; color: #0f172a; font-size: 14px; }.crm-board-row td small { display: block; margin-top: 3px; color: #94a3b8; font-size: 11px; }.sticky-index,.sticky-project,.sticky-customer { position: sticky; z-index: 20; background: #fff !important; }.sticky-index { left: 0; width: 64px; text-align: center !important; }.sticky-customer { left: 64px; box-shadow: 5px 0 12px -8px rgb(15 23 42 / 30%); }.sticky-project { left: 64px; box-shadow: 5px 0 12px -8px rgb(15 23 42 / 30%); }.crm-board-row:hover .sticky-index,.crm-board-row:hover .sticky-project,.crm-board-row:hover .sticky-customer { background: #eaf3ff !important; }.w-index { width: 64px; }.w-customer { width: 220px; }.w-project { width: 240px; }.w-location { width: 180px; }.w-category { width: 150px; }.w-level,.w-count { width: 100px; }.w-department,.w-owner { width: 140px; }.w-date { width: 160px; }.w-dealer { width: 170px; }.w-contract-no { width: 170px; }.w-type { width: 130px; }.w-seller { width: 160px; }.w-money { width: 150px; }.w-stage { width: 130px; }.w-status { width: 110px; }.crm-board-person { display: inline-flex; align-items: center; gap: 4px; color: #475569; }.crm-board-sort-title { display: inline-flex; align-items: center; gap: 5px; }.crm-board-sort-title > span { display: inline-flex; flex-direction: column; line-height: .65; }.crm-board-sort-title button { height: 11px; border: 0; background: transparent; padding: 0; color: #cbd5e1; font-size: 9px; line-height: 9px; }.crm-board-sort-title button:hover { color: #64748b; }.crm-board-sort-title button.active { color: #2563eb; }
.crm-board-table.is-crm-page-table { min-width: 1880px; }
.crm-board-row:focus-visible td { background: #eaf3ff !important; box-shadow: inset 0 0 0 2px #2563eb; outline: none; }
.crm-board.is-crm-page .crm-board-toolbar { min-height:56px;gap:12px;padding:12px 16px; }
.crm-board.is-crm-page .crm-board-search { height:32px;width:224px;border-color:#e2e8f0;border-radius:6px; }
.crm-board.is-crm-page .crm-board-search input { font-size:14px; }
.crm-board.is-crm-page .crm-board-button,.crm-board.is-crm-page .crm-board-icon-button { height:32px;border-color:#e2e8f0;border-radius:6px;font-size:14px;font-weight:400; }
.crm-board.is-crm-page .crm-board-icon-button { width:32px; }
.crm-board.is-crm-page .crm-board-toolbar-filter { width:150px; }
.crm-board.is-crm-page .crm-board-toolbar-filter :deep(.example-filter-trigger) { height:32px;border-radius:6px; }
.crm-board.is-crm-page .crm-board-table-scroll { background:#fff;scrollbar-width:none; }
.crm-board.is-crm-page .crm-board-table-scroll::-webkit-scrollbar { display:none; }
.crm-board.is-crm-page .crm-board-table { width:100%;font-size:14px; }
.crm-board.is-crm-page .crm-board-table th,.crm-board.is-crm-page .crm-board-table td { height:auto;border-color:#e2e8f0;padding:12px; }
.crm-board.is-crm-page .crm-board-table thead th { height:auto;text-align:center;font-size:14px;font-weight:600; }
.crm-board.is-crm-page .crm-board-table tbody tr:nth-child(even) td { background:rgb(248 250 252 / .5); }
.crm-board.is-crm-page .crm-board-status { border-radius:999px;font-weight:500; }
.crm-board.is-crm-page .crm-board-pagination { min-height:44px;padding:8px 16px; }
.crm-board.is-crm-page .crm-board-pagination button { height:28px;border-radius:4px;font-weight:400; }
.crm-board.is-crm-page .crm-customer-toolbar { min-height:49px;justify-content:flex-end;padding:8px 12px; }
.crm-board-reset-button { display:inline-flex;height:32px;align-items:center;justify-content:center;gap:6px;border:1px solid #f59e0b;border-radius:6px;background:#f59e0b;padding:0 12px;color:#fff;font-size:14px;font-weight:600;box-shadow:0 1px 2px rgb(15 23 42 / 8%); }
.crm-board-reset-button:hover { border-color:#d97706;background:#d97706; }
.crm-board-recycle-button { display:inline-flex;height:32px;flex:0 0 auto;align-items:center;justify-content:center;gap:6px;white-space:nowrap;border:1px solid #cbd5e1;border-radius:6px;background:#fff;padding:0 12px;color:#475569;font-size:14px;font-weight:600;box-shadow:0 1px 2px rgb(15 23 42 / 4%); }
.crm-board-recycle-button:hover { border-color:#93c5fd;background:#eff6ff;color:#1d4ed8; }
.crm-board-recycle-button.is-active { border-color:#f59e0b;background:#fff7ed;color:#b45309; }
.crm-board.is-crm-page .customer-table { min-width:1208px; }
.crm-board.is-crm-page .customer-table th,.crm-board.is-crm-page .customer-table td { height:auto;padding:8px 10px; }
.crm-board.is-crm-page .customer-table thead th { height:31px;padding-block:6px;color:#6b7280;font-size:12px;font-weight:600; }
.crm-board.is-crm-page .customer-table thead .filter-head th { height:34px;padding:4px 10px;background:#fff; }
.crm-board.is-crm-page .customer-table thead th:nth-child(1) { left:0;width:48px;min-width:48px;max-width:48px; }
.crm-board.is-crm-page .customer-table thead th:nth-child(2) { left:48px; }
.crm-board.is-crm-page .customer-table .sticky-index { left:0;width:48px;min-width:48px;max-width:48px;color:#94a3b8;font-size:11px;font-weight:600; }
.crm-board.is-crm-page .customer-table .sticky-customer { left:48px; }
.crm-board.is-crm-page .customer-table .sticky-customer strong { color:#1d4ed8;font-size:13px;line-height:20px; }
.crm-board.is-crm-page .customer-table .w-index { width:48px; }
.crm-board.is-crm-page .customer-table .w-customer { width:220px; }
.crm-board.is-crm-page .customer-table .w-location { width:190px; }
.crm-board.is-crm-page .customer-table .w-category { width:130px; }
.crm-board.is-crm-page .customer-table .w-level { width:100px; }
.crm-board.is-crm-page .customer-table .w-department { width:130px; }
.crm-board.is-crm-page .customer-table .w-owner { width:110px; }
.crm-board.is-crm-page .customer-table .w-date { width:150px; }
.crm-board.is-crm-page .customer-table .filter-head :deep(.example-filter-trigger) { height:24px;min-height:24px;border-color:#e5e7eb;border-radius:4px;padding-inline:7px;font-size:12px; }
.crm-board-head-search { display:flex;height:24px;align-items:center;gap:5px;border:1px solid #e5e7eb;border-radius:4px;padding:0 7px;color:#d1d5db; }
.crm-board-head-search input { min-width:0;width:100%;height:22px!important;border:0!important;padding:0!important;font-size:12px!important;box-shadow:none!important; }
.crm-board-location-filters { display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px; }
.crm-board.is-crm-page .crm-board-pagination.is-numbered { position:relative;justify-content:center;border-color:#f1f5f9;background:#fff; }
.crm-board.is-crm-page .crm-board-pagination.is-numbered>span { position:absolute;left:16px; }
.crm-board.is-crm-page .crm-board-pagination.is-numbered>div { gap:2px;border:1px solid #f1f5f9;border-radius:6px;background:#f8fafc;padding:2px; }
.crm-board.is-crm-page .crm-board-pagination.is-numbered button { height:26px;border:0;background:transparent;padding:0 10px; }
.crm-board.is-crm-page .crm-board-pagination.is-numbered button.page-number { width:28px;min-width:28px;padding:0; }
.crm-board.is-crm-page .crm-board-pagination.is-numbered button.page-number.active { background:#fff;color:#2563eb;box-shadow:0 1px 2px rgb(15 23 42 / 8%),0 0 0 1px rgb(226 232 240 / 70%); }
.crm-board-status { display: inline-flex; align-items: center; border-radius: 5px; padding: 3px 7px; font-size: 12px; font-weight: 700; }.crm-board-status.is-success { background: #f0fdf4; color: #047857; }.crm-board-status.is-warning { background: #fff7ed; color: #b45309; }.crm-board-status.is-muted { background: #f1f5f9; color: #64748b; }.crm-board-status.is-info { background: #eff6ff; color: #1d4ed8; }.crm-board-empty { height: 260px !important; text-align: center !important; color: #94a3b8; }.crm-board-empty svg { display: inline-block; vertical-align: middle; margin-right: 7px; }
.crm-board-pagination { display: flex; min-height: 46px; align-items: center; justify-content: space-between; border-top: 1px solid #e2e8f0; padding: 0 16px; color: #64748b; font-size: 12px; }.crm-board-pagination div { display: flex; align-items: center; gap: 6px; }.crm-board-pagination b { color: #334155; font-variant-numeric: tabular-nums; }.crm-board-pagination button { display: inline-flex; height: 30px; min-width: 30px; align-items: center; justify-content: center; border: 1px solid #dbe3ee; border-radius: 6px; background: #fff; padding: 0 8px; color: #475569; font-size: 12px; font-weight: 600; }.crm-board-pagination button:hover:not(:disabled) { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }.crm-board-pagination button.page-word { min-width: 58px; }.crm-board-pagination button.page-number { width: 30px; padding: 0; font-variant-numeric: tabular-nums; }.crm-board-pagination button.page-number.active { border-color: #2563eb; background: #2563eb; color: #fff; }.crm-board-pagination i { min-width: 22px; color: #94a3b8; text-align: center; font-style: normal; }.crm-board-pagination button:disabled { cursor: not-allowed; opacity: .4; }
.crm-board-close { display: inline-flex; height: 34px; width: 34px; align-items: center; justify-content: center; border: 0; border-radius: 7px; background: transparent; color: #64748b; }.crm-board-close:hover { background: #f1f5f9; color: #0f172a; }
.crm-board-review-layer { position: fixed; inset: 0; z-index: 2147483646; display: flex; align-items: center; justify-content: center; padding: 16px; }.crm-board-review-backdrop { position: absolute; inset: 0; border: 0; background: rgb(15 23 42 / 45%); }.crm-board-review-dialog { position: relative; width: min(440px, 100%); overflow: hidden; border: 1px solid #e2e8f0; border-radius: 10px; background: #fff; box-shadow: 0 22px 52px rgb(15 23 42 / 22%); }.crm-board-review-dialog > header { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; border-bottom: 1px solid #e2e8f0; padding: 16px 20px; }.crm-board-review-dialog h2 { margin: 0; color: #0f172a; font-size: 16px; }.crm-board-review-dialog header p { margin: 5px 0 0; color: #64748b; font-size: 12px; }.crm-board-review-body { display: grid; gap: 16px; padding: 20px; }.crm-board-review-body label > span { display: block; margin-bottom: 7px; color: #334155; font-size: 13px; font-weight: 700; }.crm-board-review-body label > div { display: flex; height: 40px; align-items: center; gap: 8px; border: 1px solid #cbd5e1; border-radius: 7px; padding: 0 11px; }.crm-board-review-body label > div:focus-within { border-color: #60a5fa; box-shadow: 0 0 0 2px rgb(59 130 246 / 13%); }.crm-board-review-body b { color: #94a3b8; font-weight: 500; }.crm-board-review-body input { min-width: 0; flex: 1; border: 0; background: transparent; color: #0f172a; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 14px; outline: 0; }.crm-board-review-error { display: flex; align-items: flex-start; gap: 7px; margin: 0; border: 1px solid #fecaca; border-radius: 6px; background: #fef2f2; padding: 8px 10px; color: #b91c1c; font-size: 12px; }.crm-board-review-dialog > footer { display: flex; justify-content: flex-end; gap: 8px; border-top: 1px solid #e2e8f0; background: #f8fafc; padding: 12px 20px; }.crm-board-primary-button { display: inline-flex; height: 34px; align-items: center; justify-content: center; gap: 6px; border: 0; border-radius: 7px; background: #2563eb; padding: 0 14px; color: #fff; font-size: 13px; font-weight: 700; }.crm-board-primary-button:hover { background: #1d4ed8; }.crm-board-primary-button:disabled { opacity: .55; }
@media (max-width: 1120px) { .crm-board-filter-row { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (max-width: 800px) { .crm-board-toolbar { align-items: stretch; flex-direction: column; }.crm-board-actions { justify-content: stretch; }.crm-board-search { width: 100%; }.crm-board-filter-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }.crm-board-toolbar-filter { width: min(180px, 100%); } }
</style>
