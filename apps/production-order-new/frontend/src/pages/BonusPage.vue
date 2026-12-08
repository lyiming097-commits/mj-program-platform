<script setup>
import {
  Banknote,
  Calculator,
  CheckSquare,
  ChevronDown,
  ChevronUp,
  Download,
  ExternalLink,
  RefreshCcw,
  Square,
} from "@lucide/vue";
import { computed, nextTick, onMounted, reactive, ref } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import StatusBadge from "@/components/ui/StatusBadge.vue";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import { useUnsavedChangesGuard } from "@/composables/useUnsavedChangesGuard";
import { useProductionOrderStore } from "@/stores/useProductionOrderStore";
import { exportCsv } from "@/utils/csvExport";
import { consumeModuleReturnContext, openOrderFromModule } from "@/utils/moduleReturnContext";

const store = useProductionOrderStore();
const data = ref({ summary: {}, history: [] });
const dashboard = ref({ filters: { sales: [] } });
const sales = ref("");
const defaultPeriodStart = `${new Date().getFullYear()}-01-01`;
const defaultPeriodEnd = new Date().toISOString().slice(0, 10);
const periodStart = ref(defaultPeriodStart);
const periodEnd = ref(defaultPeriodEnd);
const selected = ref([]);
// A bonus workspace can be opened from a CRM customer handoff. Keep that
// stable identity independent from salesperson/date filters.
const crmCustomerContextId = ref("");
const error = ref("");
const loadError = ref("");
const loading = ref(false);
const busy = ref(false);
const settleOpen = ref(false);
const simulationOpen = ref(false);
const simulation = ref(null);
const payTarget = ref(null);
const settleError = ref("");
const payError = ref("");
const settleDraftBaseline = ref("");
const payDraftBaseline = ref("");
const discardConfirmOpen = ref(false);
const pendingDiscardAction = ref("");
const expandedHistory = ref("");
// Keep the prototype's five views in the same order. `settle` is the only
// projection that can be selected for a formal settlement.
// The actionable default is the settlement queue.  The reference workspace
// exposes the broader "全部" projection beside it, while a fresh visit should
// land on records that can actually be processed.
const bonusView = ref("settle");
const settleForm = reactive({ reviewer: "", note: "" });
const payForm = reactive({ paymentReference: "", note: "" });
function settleDraftSnapshot() {
  return JSON.stringify({
    reviewer: settleForm.reviewer,
    note: settleForm.note,
    orderNos: [...selected.value].sort(),
  });
}
function payDraftSnapshot() {
  return JSON.stringify({
    settlementNo: payTarget.value?.settlementNo || "",
    paymentReference: payForm.paymentReference,
    note: payForm.note,
  });
}
const settleDraftChanged = computed(() => Boolean(
  settleOpen.value
  && settleDraftBaseline.value
  && settleDraftBaseline.value !== settleDraftSnapshot()
));
const payDraftChanged = computed(() => Boolean(
  payTarget.value
  && payDraftBaseline.value
  && payDraftBaseline.value !== payDraftSnapshot()
));
const hasBonusDraftChanges = computed(() => settleDraftChanged.value || payDraftChanged.value);
const discardMessage = computed(() => pendingDiscardAction.value === "pay"
  ? "当前提成发放信息尚未提交，放弃后本次填写不会保留。"
  : "当前提成结算信息尚未提交，放弃后本次填写不会保留。"
);
useUnsavedChangesGuard(hasBonusDraftChanges, {
  message: "当前提成表单还有未保存内容，离开后本次修改不会保留。",
});
function numberValue(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}
function money(value) {
  return numberValue(value).toLocaleString("zh-CN");
}

// The source order/settlement amounts are stored tax-inclusive.  The
// prototype bonus board presents its profitability columns tax-excluded, so
// keep the conversion in one place and accept older API payloads as a
// fallback while deployments roll forward.
const TAX_INCLUDED_DIVISOR = 1.13;
function bonusSalesAmount(item) {
  return item?.taxExcludedSalesAmount !== undefined && item?.taxExcludedSalesAmount !== null
    ? numberValue(item.taxExcludedSalesAmount)
    : numberValue(item?.salesAmount ?? item?.amount) / TAX_INCLUDED_DIVISOR;
}
function bonusCostAmount(item) {
  return item?.taxExcludedCostAmount !== undefined && item?.taxExcludedCostAmount !== null
    ? numberValue(item.taxExcludedCostAmount)
    : numberValue(item?.costAmount) / TAX_INCLUDED_DIVISOR;
}
function bonusGrossProfit(item) {
  return item?.grossProfitAmount !== undefined && item?.grossProfitAmount !== null
    ? numberValue(item.grossProfitAmount)
    : bonusSalesAmount(item) - bonusCostAmount(item);
}
function bonusNetProfit(item) {
  return item?.netProfitBeforeFloorAmount !== undefined && item?.netProfitBeforeFloorAmount !== null
    ? numberValue(item.netProfitBeforeFloorAmount)
    : bonusGrossProfit(item) - numberValue(item?.expenseAmount);
}
function bonusOwnFactoryAmount(item) {
  return numberValue(item?.ownFactoryAmount);
}
function bonusStatusLabel(item) {
  return item?.statusLabel || (item?.stage === "done" ? "已归档，可结算" : "未达成");
}

function bonusRowsMetrics(rows = []) {
  return rows.reduce((summary, item) => {
    summary.sales += bonusSalesAmount(item);
    summary.cost += bonusCostAmount(item);
    summary.grossProfit += bonusGrossProfit(item);
    summary.ownFactory += bonusOwnFactoryAmount(item);
    summary.expense += numberValue(item?.expenseAmount);
    summary.netProfit += bonusNetProfit(item);
    summary.salesBonus += numberValue(item?.salesBonus);
    summary.ownProductBonus += numberValue(item?.ownProductBonus);
    summary.netProfitBonus += numberValue(item?.netProfitBonus);
    summary.totalBonus += numberValue(item?.totalBonus);
    return summary;
  }, {
    sales: 0,
    cost: 0,
    grossProfit: 0,
    ownFactory: 0,
    expense: 0,
    netProfit: 0,
    salesBonus: 0,
    ownProductBonus: 0,
    netProfitBonus: 0,
    totalBonus: 0,
  });
}

function settlementMetrics(settlement) {
  const rows = Array.isArray(settlement?.items) ? settlement.items : [];
  const metrics = bonusRowsMetrics(rows);
  if (rows.length && settlement?.totalBonus !== undefined && settlement?.totalBonus !== null) {
    metrics.totalBonus = numberValue(settlement.totalBonus);
  }
  if (!rows.length) {
    metrics.sales = numberValue(settlement?.taxExcludedSalesAmount ?? settlement?.salesAmount) / (
      settlement?.taxExcludedSalesAmount !== undefined ? 1 : TAX_INCLUDED_DIVISOR
    );
    metrics.cost = numberValue(settlement?.taxExcludedCostAmount ?? settlement?.costAmount) / (
      settlement?.taxExcludedCostAmount !== undefined ? 1 : TAX_INCLUDED_DIVISOR
    );
    metrics.grossProfit = numberValue(settlement?.grossProfitAmount ?? (metrics.sales - metrics.cost));
    metrics.expense = numberValue(settlement?.expenseAmount);
    metrics.netProfit = numberValue(settlement?.netProfitBeforeFloorAmount ?? (metrics.grossProfit - metrics.expense));
    metrics.ownFactory = numberValue(settlement?.ownFactoryAmount);
    metrics.totalBonus = numberValue(settlement?.totalBonus);
  }
  return metrics;
}
const eligible = computed(() => data.value.summary?.eligibleOrders || []);
const allBonusOrders = computed(() => data.value.summary?.allOrders || eligible.value);
const unreachedBonusOrders = computed(() => data.value.summary?.unreachedOrders || allBonusOrders.value.filter((item) => item.stage !== "done"));
const expenseEntries = computed(() => data.value.summary?.expenseEntries || []);
const visibleBonusOrders = computed(() => {
  if (bonusView.value === "unreached") return unreachedBonusOrders.value;
  if (bonusView.value === "settle") return eligible.value;
  return allBonusOrders.value;
});
const displayMetrics = computed(() => {
  if (bonusView.value === "history") {
    return (data.value.history || []).reduce((summary, item) => {
      const metrics = settlementMetrics(item);
      Object.keys(summary).forEach((key) => {
        summary[key] += numberValue(metrics[key]);
      });
      return summary;
    }, bonusRowsMetrics([]));
  }
  if (bonusView.value === "expenses") {
    const metrics = bonusRowsMetrics([]);
    metrics.expense = expenseEntries.value.reduce((total, item) => total + numberValue(item.amount), 0);
    return metrics;
  }
  return bonusRowsMetrics(visibleBonusOrders.value);
});
const displayCount = computed(() => {
  if (bonusView.value === "history") return data.value.history?.length || 0;
  if (bonusView.value === "expenses") return expenseEntries.value.length;
  return visibleBonusOrders.value.length;
});
const simulationMetrics = computed(() =>
  bonusRowsMetrics(simulation.value?.eligibleOrders || []),
);
const activeFilterCount = computed(() =>
  [
    sales.value,
    periodStart.value !== defaultPeriodStart ? periodStart.value : "",
    periodEnd.value !== defaultPeriodEnd ? periodEnd.value : "",
  ].filter(Boolean).length,
);
const bonusViewTabs = computed(() => [
  { id: "all", label: "全部", count: allBonusOrders.value.length },
  { id: "unreached", label: "未达成", count: unreachedBonusOrders.value.length },
  // Keep the business-facing wording used by the reference workspace. The
  // underlying `settle` id still distinguishes the eligible projection from
  // the broader "全部" and "未达成" views.
  { id: "settle", label: "待结算", count: eligible.value.length },
  { id: "expenses", label: "费用列表", count: expenseEntries.value.length },
  { id: "history", label: "历史结算", count: data.value.history?.length || 0 },
]);
const allSelected = computed(
  () =>
    eligible.value.length > 0 &&
    eligible.value.every((item) => selected.value.includes(item.orderNo)),
);
const selectedEligible = computed(() =>
  eligible.value.filter((item) => selected.value.includes(item.orderNo)),
);
const selectedBonusTotal = computed(() =>
  selectedEligible.value.reduce((total, item) => total + Number(item.totalBonus || 0), 0),
);
const canPayBonus = computed(() => {
  const roles = new Set(store.state.availableRoles || []);
  return roles.has("finance") || roles.has("manager");
});

let loadSequence = 0;
function restoreFiltersFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  sales.value = params.get("bonus-sales") || "";
  periodStart.value = params.get("bonus-from") || defaultPeriodStart;
  periodEnd.value = params.get("bonus-to") || defaultPeriodEnd;
  const view = params.get("bonus-view");
  // `pending` was the pre-prototype name for the settleable projection.
  if (view === "pending") bonusView.value = "settle";
  else if (["all", "unreached", "settle", "expenses", "history"].includes(view)) bonusView.value = view;
  crmCustomerContextId.value = params.get("bonus-crm-customer")
    || params.get("crmCustomerId")
    || params.get("customerId")
    || "";
}
function syncFiltersToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  const values = {
    "bonus-sales": sales.value,
    "bonus-from": periodStart.value === defaultPeriodStart ? "" : periodStart.value,
    "bonus-to": periodEnd.value === defaultPeriodEnd ? "" : periodEnd.value,
    "bonus-crm-customer": crmCustomerContextId.value,
  };
  Object.entries(values).forEach(([key, value]) => {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  });
  // Generic aliases are one-shot handoff parameters; keep only the
  // namespaced bonus value in shareable URLs.
  url.searchParams.delete("crmCustomerId");
  url.searchParams.delete("customerId");
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function clearCrmCustomerContext() {
  crmCustomerContextId.value = "";
  syncFiltersToUrl();
  load();
}
function submitFilters() {
  syncFiltersToUrl();
  load();
}
function clearFilters() {
  sales.value = "";
  periodStart.value = defaultPeriodStart;
  periodEnd.value = defaultPeriodEnd;
  submitFilters();
}
function exportBonusRows() {
  if (bonusView.value === "history") {
    exportCsv("提成历史结算.csv", [
      { label: "结算编号", value: (row) => row.settlementNo },
      { label: "业务员", value: (row) => row.sales },
      { label: "结算开始", value: (row) => row.periodStart },
      { label: "结算结束", value: (row) => row.periodEnd },
      { label: "订单数", value: (row) => row.items?.length || 0 },
      { label: "销售额（不含税）", value: (row) => settlementMetrics(row).sales },
      { label: "成本（不含税）", value: (row) => settlementMetrics(row).cost },
      { label: "毛利", value: (row) => settlementMetrics(row).grossProfit },
      { label: "费用", value: (row) => settlementMetrics(row).expense },
      { label: "净利润", value: (row) => settlementMetrics(row).netProfit },
      { label: "销售额提成", value: (row) => settlementMetrics(row).salesBonus },
      { label: "自有产品金额（不含税）", value: (row) => settlementMetrics(row).ownFactory },
      { label: "自有产品奖励", value: (row) => settlementMetrics(row).ownProductBonus },
      { label: "净利润提成", value: (row) => settlementMetrics(row).netProfitBonus },
      { label: "提成合计", value: (row) => row.totalBonus },
      { label: "审核人", value: (row) => row.reviewer },
      { label: "状态", value: (row) => row.statusLabel },
      { label: "发放凭证", value: (row) => row.paymentReference },
    ], data.value.history || []);
    return;
  }
  if (bonusView.value === "expenses") {
    exportCsv("提成费用列表.csv", [
      { label: "费用编号", value: (row) => row.expenseNo },
      { label: "日期", value: (row) => row.date },
      { label: "费用类别", value: (row) => row.category },
      { label: "费用科目", value: (row) => row.subject },
      { label: "客户", value: (row) => row.customer },
      { label: "业务员", value: (row) => row.sales },
      { label: "金额", value: (row) => row.amount },
      { label: "已分摊", value: (row) => row.allocatedAmount },
      { label: "剩余", value: (row) => row.remainingAmount },
      { label: "来源", value: (row) => row.source },
      { label: "状态", value: (row) => row.statusLabel },
      { label: "备注", value: (row) => row.note },
    ], expenseEntries.value);
    return;
  }
  exportCsv("待结算提成.csv", [
    { label: "当前状态", value: (row) => bonusStatusLabel(row) },
    { label: "订单编号", value: (row) => row.orderNo },
    { label: "客户名称", value: (row) => row.customer },
    { label: "订单名称（摘要）", value: (row) => row.title },
    { label: "业务员", value: (row) => row.sales },
    { label: "归档时间", value: (row) => row.completedAt },
    { label: "订单金额（不含税）", value: (row) => bonusSalesAmount(row) },
    { label: "订单成本（不含税）", value: (row) => bonusCostAmount(row) },
    { label: "订单毛利", value: (row) => bonusGrossProfit(row) },
    { label: "销售额提成", value: (row) => row.salesBonus },
    { label: "自有产品金额（不含税出厂价）", value: (row) => bonusOwnFactoryAmount(row) },
    { label: "自有产品奖励金额", value: (row) => row.ownProductBonus },
    { label: "费用", value: (row) => row.expenseAmount },
    { label: "净利润", value: (row) => bonusNetProfit(row) },
    { label: "净利润提成", value: (row) => row.netProfitBonus },
    { label: "提成合计", value: (row) => row.totalBonus },
  ], visibleBonusOrders.value);
}
function openSettle() {
  if (busy.value) return;
  settleForm.reviewer = "";
  settleForm.note = "";
  settleError.value = "";
  settleOpen.value = true;
  settleDraftBaseline.value = settleDraftSnapshot();
}
function finalizeSettleClose() {
  settleOpen.value = false;
  settleError.value = "";
  settleDraftBaseline.value = "";
}
function finalizePayClose() {
  payTarget.value = null;
  payError.value = "";
  payDraftBaseline.value = "";
}
function requestSettleClose() {
  if (busy.value) return;
  if (settleDraftChanged.value) {
    pendingDiscardAction.value = "settle";
    discardConfirmOpen.value = true;
    return;
  }
  finalizeSettleClose();
}
function requestPayClose() {
  if (busy.value) return;
  if (payDraftChanged.value) {
    pendingDiscardAction.value = "pay";
    discardConfirmOpen.value = true;
    return;
  }
  finalizePayClose();
}
function cancelDiscard() {
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = "";
}
function confirmDiscard() {
  const action = pendingDiscardAction.value;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = "";
  if (action === "pay") finalizePayClose();
  else finalizeSettleClose();
}
async function simulate() {
  if (busy.value) return;
  if (!sales.value) {
    error.value = "请先选择业务员";
    return;
  }
  if (!eligible.value.length) {
    error.value = "当前周期没有可模拟结算的订单";
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    simulation.value = await productionOrderApi.simulateBonus({
      sales: sales.value,
      periodStart: periodStart.value,
      periodEnd: periodEnd.value,
      crmCustomerId: crmCustomerContextId.value,
      orderNos: selected.value.length
        ? selected.value
        : eligible.value.map((item) => item.orderNo),
    });
    simulationOpen.value = true;
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "模拟结算失败";
  } finally {
    busy.value = false;
  }
}
async function load() {
  const sequence = ++loadSequence;
  error.value = "";
  loadError.value = "";
  loading.value = true;
  try {
    const [bonus, board] = await Promise.all([
      productionOrderApi.bonuses({
        sales: sales.value,
        periodStart: periodStart.value,
        periodEnd: periodEnd.value,
        crmCustomerId: crmCustomerContextId.value,
      }),
      productionOrderApi.dashboard(),
    ]);
    if (sequence !== loadSequence) return;
    data.value = {
      summary: bonus?.summary && typeof bonus.summary === "object" ? bonus.summary : {},
      history: Array.isArray(bonus?.history) ? bonus.history : [],
    };
    dashboard.value = board;
    selected.value = selected.value.filter((orderNo) =>
      (bonus.summary?.eligibleOrders || []).some((item) => item.orderNo === orderNo),
    );
  } catch (reason) {
    if (sequence === loadSequence) loadError.value = reason instanceof Error ? reason.message : "提成数据加载失败";
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}
function toggleAll() {
  selected.value = allSelected.value
    ? []
    : eligible.value.map((item) => item.orderNo);
}
function toggle(orderNo) {
  selected.value = selected.value.includes(orderNo)
    ? selected.value.filter((item) => item !== orderNo)
    : [...selected.value, orderNo];
}
function activateBonusOrder(item) {
  if (bonusView.value === "settle") {
    toggle(item.orderNo);
    return;
  }
  const moduleContent = document.querySelector(".module-content");
  openOrderFromModule({
    sourceModule: "bonus",
    focusKey: item.orderNo,
    orderNo: item.orderNo,
    scrollTop: moduleContent?.scrollTop || 0,
  });
}

async function restoreBonusReturnContext(context) {
  if (!context) return;
  await nextTick();
  const moduleContent = document.querySelector(".module-content");
  if (moduleContent) moduleContent.scrollTop = context.scrollTop;
  const row = Array.from(document.querySelectorAll("[data-bonus-order-no]"))
    .find((element) => element.dataset.bonusOrderNo === context.focusKey);
  row?.focus?.({ preventScroll: true });
}
async function settle() {
  if (busy.value || !settleForm.reviewer || !selected.value.length) return;
  busy.value = true;
  settleError.value = "";
  try {
    await productionOrderApi.createBonusSettlement({
      sales: sales.value,
      periodStart: periodStart.value,
      periodEnd: periodEnd.value,
      crmCustomerId: crmCustomerContextId.value,
      orderNos: selected.value,
      reviewer: settleForm.reviewer,
      note: settleForm.note,
    });
    finalizeSettleClose();
    selected.value = [];
    await load();
  } catch (reason) {
    settleError.value = reason instanceof Error ? reason.message : "提成结算失败";
  } finally {
    busy.value = false;
  }
}
function openPay(item) {
  if (busy.value || !canPayBonus.value || item?.status !== "settled") return;
  payTarget.value = item;
  payForm.paymentReference = "";
  payForm.note = "";
  payError.value = "";
  payDraftBaseline.value = payDraftSnapshot();
}
function toggleHistory(settlementNo) {
  expandedHistory.value =
    expandedHistory.value === settlementNo ? "" : settlementNo;
}
async function pay() {
  if (busy.value || !canPayBonus.value || !payTarget.value) return;
  busy.value = true;
  payError.value = "";
  try {
    await productionOrderApi.payBonusSettlement(
      payTarget.value.settlementNo,
      { ...payForm, crmCustomerId: crmCustomerContextId.value },
    );
    finalizePayClose();
    await load();
  } catch (reason) {
    payError.value = reason instanceof Error ? reason.message : "提成发放登记失败";
  } finally {
    busy.value = false;
  }
}
onMounted(async () => {
  const returnContext = consumeModuleReturnContext("bonus");
  restoreFiltersFromUrl();
  // Normalize generic CRM handoff aliases immediately so a refreshed/shared
  // link keeps one canonical, page-scoped customer key.
  syncFiltersToUrl();
  await load();
  await restoreBonusReturnContext(returnContext);
});
</script>

<template>
  <div class="operations-page">
    <WorkspaceTabs v-model="bonusView" :tabs="bonusViewTabs" aria-label="提成结算工作区" url-key="bonus-view" url-default="settle" />
    <div class="list-toolbar">
      <select v-model="sales" aria-label="业务员筛选" @change="submitFilters">
        <option value="">全部业务员</option>
        <option v-for="name in dashboard.filters?.sales || []" :key="name">
          {{ name }}
        </option></select
      ><label class="date-filter"><span>开始</span><input v-model="periodStart" aria-label="结算开始日期" type="date" @change="submitFilters" /></label><label class="date-filter"><span>结束</span><input
        v-model="periodEnd"
        aria-label="结算结束日期"
        type="date"
        @change="submitFilters"
      /></label><span class="toolbar-description">全部、未达成和费用列表用于核对；可结算与模拟仅统计已归档且尚未正式结算订单</span
      ><span v-if="crmCustomerContextId" class="toolbar-description" :title="`当前 CRM 客户：${crmCustomerContextId}`">CRM客户 {{ crmCustomerContextId }}</span
      ><button v-if="crmCustomerContextId" class="secondary-button" type="button" aria-label="清除CRM客户上下文" @click="clearCrmCustomerContext">清除客户</button
      ><button v-if="activeFilterCount" class="secondary-button" type="button" @click="clearFilters">清空筛选（{{ activeFilterCount }}）</button
      ><button class="icon-button" type="button" :disabled="loading" :aria-label="loading ? '正在重新计算提成' : '重新计算提成'" title="重新计算" @click="submitFilters">
        <RefreshCcw :class="{ spinning: loading }" /></button
      ><button class="secondary-button" type="button" :disabled="bonusView === 'history' ? !data.history?.length : bonusView === 'expenses' ? !expenseEntries.length : !visibleBonusOrders.length" data-ai-action="bonus.export" @click="exportBonusRows"><Download /> 导出</button
      ><button
        v-if="bonusView === 'settle'"
        class="primary-button"
        :disabled="!sales || !selected.length || busy"
        type="button"
        data-ai-action="bonus.settlement.open"
        @click="openSettle"
      >
        <Calculator /> 正式结算
      </button><button
        v-if="bonusView === 'settle'"
        class="secondary-button"
        :disabled="!sales || !eligible.length || busy"
        type="button"
        data-ai-action="bonus.simulate"
        @click="simulate"
      >
        <Calculator /> 模拟结算
      </button>
    </div>
    <p v-if="loadError || error" class="inline-alert is-error" role="alert"><span>{{ loadError || error }}</span><button v-if="loadError" class="text-button" type="button" :disabled="loading" @click="load">{{ loading ? "重试中" : "重试" }}</button></p>
    <p v-if="loading" class="loading-copy" role="status">正在读取提成数据…</p>
    <div class="bonus-summary">
      <div>
        <span>{{ bonusView === "history" ? "历史结算批次" : bonusView === "expenses" ? "费用记录" : bonusView === "unreached" ? "未达成订单" : bonusView === "settle" ? "可结算订单" : "未结算订单" }}</span><b>{{ displayCount }}</b
        ><small>{{ bonusView === "settle" ? "当前周期符合条件" : bonusView === "history" ? "已保留结算记录" : bonusView === "expenses" ? "当前筛选范围" : "尚未正式结算" }}</small>
      </div>
      <div>
        <span>订单金额（不含税）</span
        ><b>¥{{ money(displayMetrics.sales) }}</b
        ><small>销售额提成 ¥{{ money(displayMetrics.salesBonus) }}</small>
      </div>
      <div>
        <span>订单成本（不含税）</span
        ><b>¥{{ money(displayMetrics.cost) }}</b
        ><small>毛利 ¥{{ money(displayMetrics.grossProfit) }}</small>
      </div>
      <div>
        <span>自有产品金额</span
        ><b>¥{{ money(displayMetrics.ownFactory) }}</b
        ><small>奖励 ¥{{ money(displayMetrics.ownProductBonus) }}</small>
      </div>
      <div>
        <span>订单费用</span
        ><b>¥{{ money(displayMetrics.expense) }}</b
        ><small>已归集费用</small>
      </div>
      <div>
        <span>净利润</span
        ><b>¥{{ money(displayMetrics.netProfit) }}</b
        ><small>净利润提成 ¥{{ money(displayMetrics.netProfitBonus) }}</small>
      </div>
      <div class="bonus-total">
        <span>预计提成合计</span
        ><b>¥{{ money(displayMetrics.totalBonus) }}</b
        ><small>销售提成率 {{ data.summary.rates?.salesRate ?? "-" }}% · 自有产品奖励率 {{ data.summary.rates?.ownRate ?? "-" }}% · 净利润提成率 {{ data.summary.rates?.profitRate ?? "-" }}%</small>
      </div>
    </div>
    <section v-if="['all', 'unreached', 'settle'].includes(bonusView)" class="unframed-section">
      <div class="section-title-row">
        <div>
          <h2>{{ bonusView === "unreached" ? "未达成订单" : bonusView === "settle" ? "本周期可结算订单" : "全部未结算订单" }}</h2>
          <p>{{ bonusView === "settle" ? "正式结算后订单不可再次进入其他结算批次。" : "订单完成归档后才会进入可结算列表。" }}</p>
        </div>
      </div>
      <div class="table-scroll" :aria-busy="loading || undefined">
        <table class="data-table bonus-order-table">
          <thead>
            <tr>
              <th>
                  <button
                    v-if="bonusView === 'settle'"
                    class="icon-button compact-icon"
                  type="button"
                  aria-label="全选待结算订单"
                  title="全选"
                  :disabled="bonusView !== 'settle'"
                  @click="toggleAll"
                  >
                    <CheckSquare v-if="allSelected" /><Square v-else />
                  </button>
                  <span v-else class="selection-icon" title="查看订单"><ExternalLink /></span>
              </th>
              <th>当前状态</th>
              <th>订单编号 / 摘要</th>
              <th>客户名称</th>
              <th>业务员</th>
              <th>归档时间</th>
              <th>订单金额（不含税）</th>
              <th>订单成本（不含税）</th>
              <th>订单毛利</th>
              <th>销售额提成</th>
              <th>自有产品金额（不含税出厂价）</th>
              <th>自有产品奖励金额</th>
              <th>订单费用</th>
              <th>净利润</th>
              <th>净利润提成</th>
              <th>奖金合计</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in visibleBonusOrders"
              :key="item.orderNo"
              :class="{ selected: bonusView === 'settle' && selected.includes(item.orderNo) }"
              tabindex="0"
              :aria-selected="bonusView === 'settle' && selected.includes(item.orderNo)"
              :aria-label="bonusView === 'settle' ? `${selected.includes(item.orderNo) ? '取消选择' : '选择'}订单 ${item.orderNo}` : `查看订单 ${item.orderNo}`"
              data-ai-action="bonus.order.select"
              :data-bonus-order-no="item.orderNo"
              @click="activateBonusOrder(item)"
              @keydown.space.prevent="activateBonusOrder(item)"
              @keydown.enter.prevent="activateBonusOrder(item)"
            >
              <td>
                <CheckSquare
                  v-if="bonusView === 'settle' && selected.includes(item.orderNo)"
                  class="selection-icon"
                /><Square v-else-if="bonusView === 'settle'" class="selection-icon" /><ExternalLink v-else class="selection-icon" />
              </td>
              <td>
                <StatusBadge :status="item.status" :label="bonusStatusLabel(item)" />
              </td>
              <td>
                <strong>{{ item.orderNo }}</strong
                ><span>{{ item.title || "未命名订单" }}</span>
              </td>
              <td>
                <strong>{{ item.customer || "-" }}</strong
                ><small v-if="item.crmCustomerId">CRM {{ item.crmCustomerId }}</small>
              </td>
              <td>{{ item.sales }}</td>
              <td>{{ item.completedAt?.slice(0, 10) || "-" }}</td>
              <td class="money-cell">
                ¥{{ money(bonusSalesAmount(item)) }}
              </td>
              <td class="money-cell">
                ¥{{ money(bonusCostAmount(item)) }}
              </td>
              <td class="money-cell">
                ¥{{ money(bonusGrossProfit(item)) }}
              </td>
              <td class="money-cell">
                ¥{{ money(item.salesBonus) }}
              </td>
              <td class="money-cell">
                ¥{{ money(bonusOwnFactoryAmount(item)) }}
              </td>
              <td class="money-cell">
                ¥{{ money(item.ownProductBonus) }}
              </td>
              <td class="money-cell">
                ¥{{ money(item.expenseAmount) }}
              </td>
              <td class="money-cell">
                ¥{{ money(bonusNetProfit(item)) }}
              </td>
              <td class="money-cell">
                ¥{{ money(item.netProfitBonus) }}
              </td>
              <td class="money-cell">
                ¥{{ money(item.totalBonus) }}
              </td>
            </tr>
            <tr v-if="!loading && !loadError && !visibleBonusOrders.length">
              <td colspan="16" class="empty-table">
                当前筛选下没有订单
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
    <section v-else-if="bonusView === 'expenses'" class="unframed-section">
      <div class="section-title-row">
        <div>
          <h2>费用列表</h2>
          <p>按当前业务员和 CRM 客户范围汇总费用登记及订单分摊，作为净利润提成的核对依据。</p>
        </div>
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>费用编号</th><th>日期</th><th>费用类别 / 科目</th><th>客户</th><th>业务员</th><th>金额</th><th>分摊状态</th><th>来源 / 备注</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in expenseEntries" :key="`${item.expenseNo}-${item.date}`">
              <td><strong>{{ item.expenseNo }}</strong></td>
              <td>{{ item.date?.slice(0, 16).replace("T", " ") || "-" }}</td>
              <td><span>{{ item.category }}</span><small>{{ item.subject || "-" }}</small></td>
              <td><span>{{ item.customer || "-" }}</span><small v-if="item.crmCustomerId">CRM {{ item.crmCustomerId }}</small></td>
              <td>{{ item.sales || "-" }}</td>
              <td class="money-cell"><span>¥{{ money(item.amount) }}</span><small>已分摊 ¥{{ money(item.allocatedAmount) }} · 剩余 ¥{{ money(item.remainingAmount) }}</small></td>
              <td><StatusBadge :status="item.status" :label="item.statusLabel" /></td>
              <td><span>{{ item.source || "-" }}</span><small>{{ item.note || "-" }}</small></td>
            </tr>
            <tr v-if="!loading && !loadError && !expenseEntries.length"><td colspan="8" class="empty-table">当前范围暂无费用记录</td></tr>
          </tbody>
        </table>
      </div>
    </section>
    <section v-else class="unframed-section">
      <div class="section-title-row">
        <div>
          <h2>历史结算</h2>
          <p>保留结算周期、当时比例、订单金额明细、审核人、发放人和凭证。</p>
        </div>
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>结算编号</th>
              <th>业务员</th>
              <th>周期 / 订单数</th>
              <th>结算比例</th>
              <th>提成合计</th>
              <th>审核 / 发放</th>
              <th>凭证</th>
              <th>状态 / 操作</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="item in data.history" :key="item.settlementNo"
              ><tr>
                <td>
                  <strong>{{ item.settlementNo }}</strong
                  ><span>{{ item.note }}</span>
                </td>
                <td>{{ item.sales }}</td>
                <td>
                  <span>{{ item.periodStart }} 至 {{ item.periodEnd }}</span
                  ><small>{{ item.items?.length || 0 }} 个订单</small>
                </td>
                <td>
                  <span>销售 {{ item.rateSnapshot?.salesRate ?? "-" }}%</span
                  ><small
                    >自有 {{ item.rateSnapshot?.ownRate ?? "-" }}% · 净利
                    {{ item.rateSnapshot?.profitRate ?? "-" }}%</small
                  >
                </td>
                <td class="money-cell">
                  ¥{{ money(item.totalBonus) }}
                </td>
                <td>
                  <span
                    >{{ item.reviewer || "-" }} ·
                    {{ item.settledAt?.slice(0, 10) || "-" }}</span
                  ><small>{{
                    item.paidAt
                      ? `${item.paidBy || "-"} · ${item.paidAt.slice(0, 10)}`
                      : "尚未发放"
                  }}</small>
                </td>
                <td>{{ item.paymentReference || "-" }}</td>
                <td>
                  <div class="row-actions">
                    <button
                      class="text-button"
                      type="button"
                      @click="toggleHistory(item.settlementNo)"
                    >
                      <ChevronUp
                        v-if="expandedHistory === item.settlementNo"
                      /><ChevronDown v-else /> 明细</button
                    ><StatusBadge
                      :status="item.status"
                      :label="item.statusLabel"
                    /><button
                      v-if="canPayBonus && item.status === 'settled'"
                      class="text-button"
                      type="button"
                      data-ai-action="bonus.payment.open"
                      @click="openPay(item)"
                    >
                      <Banknote /> 登记发放
                    </button>
                  </div>
                </td>
              </tr>
              <tr
                v-if="expandedHistory === item.settlementNo"
                class="history-detail-row"
              >
                <td colspan="13">
                  <div class="table-scroll">
                    <table class="data-table compact-table">
                      <thead>
                        <tr>
                          <th>订单编号 / 摘要</th>
                          <th>客户</th>
                          <th>订单状态</th>
                          <th>销售额（不含税）</th>
                          <th>成本（不含税）</th>
                          <th>毛利</th>
                          <th>费用</th>
                          <th>自有产品产值</th>
                          <th>净利润</th>
                          <th>销售额提成</th>
                          <th>自有产品奖励</th>
                          <th>净利润提成</th>
                          <th>合计</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="row in item.items" :key="row.id">
                          <td>
                            <strong>{{ row.orderNo || row.orderLabel }}</strong>
                            <small>{{ row.title || row.orderLabel }}</small>
                          </td>
                          <td>{{ row.customer || "-" }}</td>
                          <td><StatusBadge :status="row.status" :label="row.statusLabel || '已归档'" /></td>
                          <td>¥{{ money(bonusSalesAmount(row)) }}</td>
                          <td>¥{{ money(bonusCostAmount(row)) }}</td>
                          <td>¥{{ money(bonusGrossProfit(row)) }}</td>
                          <td>¥{{ money(row.expenseAmount) }}</td>
                          <td>¥{{ money(bonusOwnFactoryAmount(row)) }}</td>
                          <td>¥{{ money(bonusNetProfit(row)) }}</td>
                          <td>
                            ¥{{ money(row.salesBonus) }}
                          </td>
                          <td>
                            ¥{{ money(row.ownProductBonus) }}
                          </td>
                          <td>
                            ¥{{ money(row.netProfitBonus) }}
                          </td>
                          <td class="money-cell">
                            ¥{{ money(numberValue(row.salesBonus) + numberValue(row.ownProductBonus) + numberValue(row.netProfitBonus)) }}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </td>
              </tr></template
            >
            <tr v-if="!loading && !loadError && !data.history.length">
              <td colspan="8" class="empty-table">暂无历史结算</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
    <ModalDialog
      v-if="settleOpen"
      title="确认正式结算"
      :busy="busy"
      @close="requestSettleClose"
      ><div class="form-stack">
        <p v-if="settleError" class="inline-alert is-error" role="alert">{{ settleError }}</p>
        <div class="summary-band">
          <span>{{ sales }} · {{ selected.length }} 个订单</span
          ><strong
            >预计合计 ¥{{
              money(selectedBonusTotal)
            }}</strong
          >
        </div>
        <div class="form-grid columns-2">
          <label
            ><span>审核人</span
            ><input v-model.trim="settleForm.reviewer" /></label
          ><label class="span-2"
            ><span>结算说明</span
            ><textarea v-model.trim="settleForm.note" rows="3" />
          </label>
        </div>
      </div>
      <template #footer
        ><button class="secondary-button" type="button" :disabled="busy" @click="requestSettleClose">
          取消</button
        ><button
          class="primary-button"
          type="button"
          :disabled="busy || !settleForm.reviewer"
          data-ai-action="bonus.settlement.submit"
          @click="settle"
        >
          {{ busy ? "结算中" : "确认结算" }}
        </button></template
      ></ModalDialog
    >
    <ModalDialog
      v-if="simulationOpen && simulation"
      title="模拟结算结果"
      wide
      @close="simulationOpen = false"
    >
      <div class="form-stack">
        <div class="summary-band">
          <span>{{ sales }} · {{ simulation.selectedOrderNos?.length || 0 }} 个订单 · {{ periodStart }} 至 {{ periodEnd }}</span>
          <strong>预计提成合计 ¥{{ money(simulationMetrics.totalBonus) }}</strong>
        </div>
        <div class="metric-strip production-metrics bonus-simulation-metrics">
          <div><span>订单金额（不含税）</span><b>¥{{ money(simulationMetrics.sales) }}</b></div>
          <div><span>订单成本（不含税）</span><b>¥{{ money(simulationMetrics.cost) }}</b></div>
          <div><span>毛利</span><b>¥{{ money(simulationMetrics.grossProfit) }}</b></div>
          <div><span>自有产品金额</span><b>¥{{ money(simulationMetrics.ownFactory) }}</b></div>
          <div><span>订单费用</span><b>¥{{ money(simulationMetrics.expense) }}</b></div>
          <div><span>净利润</span><b>¥{{ money(simulationMetrics.netProfit) }}</b></div>
          <div><span>净利润提成</span><b>¥{{ money(simulationMetrics.netProfitBonus) }}</b></div>
        </div>
        <div class="table-scroll">
          <table class="data-table compact-table bonus-simulation-table">
            <thead><tr><th>状态</th><th>订单编号 / 摘要</th><th>客户</th><th>订单金额（不含税）</th><th>订单成本（不含税）</th><th>毛利</th><th>自有产品金额</th><th>费用</th><th>净利润</th><th>销售额提成</th><th>自有产品奖励</th><th>净利润提成</th><th>合计</th></tr></thead>
            <tbody>
              <tr v-for="item in simulation.eligibleOrders || []" :key="item.orderNo">
                <td><StatusBadge :status="item.status" :label="bonusStatusLabel(item)" /></td>
                <td><strong>{{ item.orderNo }}</strong><small>{{ item.title || "未命名订单" }}</small></td>
                <td>{{ item.customer || "-" }}</td>
                <td>¥{{ money(bonusSalesAmount(item)) }}</td>
                <td>¥{{ money(bonusCostAmount(item)) }}</td>
                <td>¥{{ money(bonusGrossProfit(item)) }}</td>
                <td>¥{{ money(bonusOwnFactoryAmount(item)) }}</td>
                <td>¥{{ money(item.expenseAmount) }}</td>
                <td>¥{{ money(bonusNetProfit(item)) }}</td>
                <td>¥{{ money(item.salesBonus) }}</td>
                <td>¥{{ money(item.ownProductBonus) }}</td>
                <td>¥{{ money(item.netProfitBonus) }}</td>
                <td class="money-cell">¥{{ money(item.totalBonus) }}</td>
              </tr>
              <tr v-if="!(simulation.eligibleOrders || []).length"><td colspan="13" class="empty-table">当前选择没有可模拟结算订单</td></tr>
            </tbody>
          </table>
        </div>
        <p class="form-hint">模拟只读取当前订单和提成设置，不创建结算批次，也不会锁定订单。</p>
      </div>
      <template #footer><button class="secondary-button" type="button" @click="simulationOpen = false">关闭</button></template>
    </ModalDialog>
    <ModalDialog v-if="payTarget" title="登记提成发放" :busy="busy" @close="requestPayClose"
      ><div class="form-stack">
        <p v-if="payError" class="inline-alert is-error" role="alert">{{ payError }}</p>
        <div class="summary-band">
          <span>{{ payTarget.settlementNo }} · {{ payTarget.sales }}</span
          ><strong>¥{{ money(payTarget.totalBonus) }}</strong>
        </div>
        <div class="form-grid columns-2">
          <label class="span-2"
            ><span>付款凭证或流水号</span
            ><input v-model.trim="payForm.paymentReference" /></label
          ><label class="span-2"
            ><span>发放说明</span
            ><textarea v-model.trim="payForm.note" rows="3" />
          </label>
        </div>
      </div>
      <template #footer
        ><button class="secondary-button" type="button" :disabled="busy" @click="requestPayClose">取消</button
        ><button
          class="primary-button"
          type="button"
          :disabled="busy || !payForm.paymentReference"
          data-ai-action="bonus.payment.submit"
          @click="pay"
        >
          <Banknote /> {{ busy ? "提交中" : "确认已发放" }}
        </button></template
      ></ModalDialog
    >
    <UnsavedChangesDialog :open="discardConfirmOpen" :message="discardMessage" fallback-focus-selector="[data-ai-action='bonus.settlement.open'], [data-ai-action='bonus.payment.open']" @cancel="cancelDiscard" @confirm="confirmDiscard" />
  </div>
</template>
