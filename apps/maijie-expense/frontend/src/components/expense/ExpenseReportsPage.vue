<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, onBeforeUnmount, ref, shallowRef, useTemplateRef } from "vue";
import { CalendarDays, ChartBar, Download, FileCheck2, FileSpreadsheet, Search, WalletCards, X } from "lucide-vue-next";

import ExpenseAnalysisView from "@/components/expense/ExpenseAnalysisView.vue";
import ExpenseDateRangePicker from "@/components/expense/ExpenseDateRangePicker.vue";
import ExpensePagination from "@/components/expense/ExpensePagination.vue";
import ExpenseSelect from "@/components/expense/ExpenseSelect.vue";
import { formatCurrency } from "@/utils/formatters";
import { expenseCsv } from "@/utils/expenseCsv";
import { invoiceNetAmount, optionalInvoiceMoney } from "@/utils/invoiceTax";
import { reportDate, invoiceTaxRate, paymentAmount } from "@/utils/expenseReportFacts";
import { EXPENSE_WORKFLOW_STATUS_OPTIONS, workflowStatusLabel } from "@/utils/expenseStatuses";
import { useExpensePagination } from "@/composables/useExpensePagination";

const props = defineProps({
  claims: { type: Array, default: () => [] },
  access: { type: Object, default: () => ({}) },
  session: { type: Object, default: () => ({}) },
});
const emit = defineEmits(["view-document"]);

const activeReport = shallowRef("analysis");
const activeAnalysisScope = shallowRef("personal");
const keyword = shallowRef("");
const department = shallowRef("all");
const company = shallowRef("all");
const status = shallowRef("all");
const settlementFilter = shallowRef("all");
const expenseSourceFilter = shallowRef("all");
const ledgerBearerDepartmentFilter = shallowRef("all");
const monthlyBearerDepartmentFilter = shallowRef("all");
const invoiceBearerDepartmentFilter = shallowRef("all");
const invoiceTypeFilter = shallowRef("all");
const categoryFilter = shallowRef("all");
const deductibleStatusFilter = shallowRef("all");
const reportStartDate = shallowRef("");
const reportEndDate = shallowRef("");
const customExportOpen = shallowRef(false);
const monthlyDrilldown = shallowRef(null);
const exportFields = ref(["企业抬头", "费用类型", "未税金额（费用）", "抵扣税额（费用）", "费用金额（本币）"]);
const ledgerScrollbar = useTemplateRef("ledgerScrollbar");
const ledgerTableScroll = useTemplateRef("ledgerTableScroll");
const invoiceScrollbar = useTemplateRef("invoiceScrollbar");
const invoiceTableScroll = useTemplateRef("invoiceTableScroll");
let ledgerScrollFrame = 0;
let invoiceScrollFrame = 0;

const reportTabs = [
  { id: "analysis", label: "分析报表", icon: ChartBar },
  { id: "monthly", label: "财务月报", icon: CalendarDays },
  { id: "ledger", label: "费用台账", icon: WalletCards },
  { id: "invoice", label: "发票抵扣台账", icon: FileCheck2 },
];
const analysisScopeLabels = { personal: "个人报表", department: "部门报表", company: "公司报表" };
const analysisScopes = computed(() => (props.access?.allowedScopes || ["personal"])
  .filter((scope) => analysisScopeLabels[scope])
  .map((scope) => ({ id: scope, label: analysisScopeLabels[scope] })));
const allExportFields = ["企业抬头", "费用类型", "未税金额（费用）", "抵扣税额（费用）", "费用金额（本币）", "报销人", "所在部门", "关联报销单"];
const companyOptions = computed(() => [...new Set(props.claims.map((claim) => claim.company).filter(Boolean))]);
const departmentOptions = computed(() => [...new Set(props.claims.map((claim) => claim.department).filter(Boolean))]);
const companyFilterOptions = computed(() => [{ value: "all", label: "全部公司" }, ...companyOptions.value.map((item) => ({ value: item, label: item }))]);
const departmentFilterOptions = computed(() => [{ value: "all", label: "全部部门" }, ...departmentOptions.value.map((item) => ({ value: item, label: item }))]);
const reportStatusOptions = EXPENSE_WORKFLOW_STATUS_OPTIONS;
const expenseSourceFilterOptions = [{ value: "all", label: "全部来源" }, { value: "报销单", label: "报销单" }];
const deductibleStatusFilterOptions = [{ value: "all", label: "全部抵扣状态" }, { value: "待补充", label: "待补充" }, { value: "可抵扣", label: "可抵扣" }, { value: "不可抵扣", label: "不可抵扣" }];

function filterOptions(allLabel, values) {
  return [{ value: "all", label: allLabel }, ...[...new Set(values.filter(Boolean))].map((item) => ({ value: item, label: item }))];
}

function expenseStatusLabel(claim) {
  if (claim.status === "draft") return "未报销";
  if (claim.status === "returned") return "已退回";
  if (["completed", "paid"].includes(claim.status)) return "已报销";
  return "报销中";
}

function exportedExpenseStatusLabel(claim) {
  return window.matchMedia("(min-width: 768px)").matches ? workflowStatusLabel(claim.status) : expenseStatusLabel(claim);
}

function settlementMethod(claim) {
  return claim.payment ? claim.payment.settlementMethod === "corporate" ? "对公" : "个人" : "未付款";
}

function itemInvoiceCount(item) {
  return Math.max(item.receiptCount || item.receiptFiles?.length || 0, item.invoiceNo ? 1 : 0);
}

function itemTaxRate(item) {
  return invoiceTaxRate(item);
}

function itemPaymentAmount(claim, item) {
  return paymentAmount(claim, item);
}

const ledgerRows = computed(() => props.claims.flatMap((claim) => claim.items.map((item) => ({ claim, item }))).filter(({ claim, item }) => {
  const query = keyword.value.trim().toLowerCase();
  const searchable = [claim.claimNumber, claim.reason, claim.applicant, item.category, item.invoiceNo, ...(item.receiptFiles || []).map((file) => file.name)];
  return (!query || searchable.join(" ").toLowerCase().includes(query))
    && (department.value === "all" || claim.department === department.value)
    && (company.value === "all" || claim.company === company.value)
    && (status.value === "all" || claim.status === status.value);
}));

function claimInReportDateRange(claim) {
  if (!reportStartDate.value && !reportEndDate.value) return true;
  const date = reportDate(claim);
  if (!date) return false;
  return (!reportStartDate.value || date >= reportStartDate.value)
    && (!reportEndDate.value || date <= reportEndDate.value);
}

const reportLedgerRows = computed(() => ledgerRows.value.filter(({ claim }) => claimInReportDateRange(claim)));
const monthlyLedgerRows = computed(() => reportLedgerRows.value.filter(({ claim }) => (
  monthlyBearerDepartmentFilter.value === "all" || claim.bearerDepartment === monthlyBearerDepartmentFilter.value
)));

const expenseLedgerRows = computed(() => ledgerRows.value.filter(({ claim }) => (
  (settlementFilter.value === "all" || settlementMethod(claim) === settlementFilter.value)
  && (expenseSourceFilter.value === "all" || expenseSourceFilter.value === "报销单")
  && (ledgerBearerDepartmentFilter.value === "all" || claim.bearerDepartment === ledgerBearerDepartmentFilter.value)
)));

const ledgerSummary = computed(() => {
  const uniqueClaims = new Map(expenseLedgerRows.value.map(({ claim }) => [claim.recordId || claim.id, claim]));
  const claims = [...uniqueClaims.values()];
  return {
    total: expenseLedgerRows.value.reduce((total, { item }) => total + Number(item.amount || 0), 0),
    unreimbursed: claims.filter((claim) => !["completed", "paid"].includes(claim.status)).reduce((total, claim) => total + Number(claim.amount || 0), 0),
    processing: claims.filter((claim) => ["approving", "finance", "payment"].includes(claim.status)).reduce((total, claim) => total + Number(claim.amount || 0), 0),
  };
});

const monthlyRows = computed(() => {
  const groups = new Map();
  monthlyLedgerRows.value.forEach(({ claim, item }) => {
    const key = `${claim.company}:${item.category}`;
    const row = groups.get(key) || { company: claim.company, category: item.category, untaxed: 0, pendingNetCount: 0, tax: 0, amount: 0, details: [] };
    const net = invoiceNetAmount(item);
    row.amount += Number(item.amount || 0);
    row.tax += Number(item.deductibleTax || 0);
    row.untaxed += net ?? 0;
    row.pendingNetCount += net === null ? 1 : 0;
    row.details.push({
      id: `${claim.recordId || claim.id}-${item.id}`,
      bearer: claim.bearer,
      bearerDepartment: claim.bearerDepartment,
      company: claim.company,
      category: item.category,
      untaxed: net,
      tax: Number(item.deductibleTax || 0),
      amount: Number(item.amount || 0),
      claimNumber: claim.claimNumber,
    });
    groups.set(key, row);
  });
  return [...groups.values()];
});

const monthlySummary = computed(() => monthlyLedgerRows.value.reduce((summary, { item }) => {
  const amount = Number(item.amount || 0);
  const tax = optionalInvoiceMoney(item.taxAmount);
  const net = invoiceNetAmount(item);
  summary.invoiceCount += itemInvoiceCount(item);
  summary.untaxed += net ?? 0;
  summary.tax += tax ?? 0;
  summary.pendingNetCount += net === null ? 1 : 0;
  summary.pendingTaxCount += tax === null ? 1 : 0;
  summary.amount += amount;
  summary.deductibleTax += Number(item.deductibleTax || 0);
  return summary;
}, { invoiceCount: 0, untaxed: 0, tax: 0, amount: 0, deductibleTax: 0, pendingNetCount: 0, pendingTaxCount: 0 }));

const monthlyDisplayRows = computed(() => {
  const companies = new Map();
  monthlyRows.value.forEach((row) => {
    if (!companies.has(row.company)) companies.set(row.company, []);
    companies.get(row.company).push({ ...row, rowType: "category" });
  });
  return [...companies.entries()].flatMap(([companyName, rows]) => {
    const subtotal = rows.reduce((result, row) => ({
      ...result,
      untaxed: result.untaxed + row.untaxed,
      pendingNetCount: result.pendingNetCount + row.pendingNetCount,
      tax: result.tax + row.tax,
      amount: result.amount + row.amount,
    }), { company: companyName, category: "合计", untaxed: 0, pendingNetCount: 0, tax: 0, amount: 0, rowType: "subtotal" });
    return [...rows, subtotal];
  });
});

function invoiceTypeLabel(item) {
  if (item.invoiceType) return item.invoiceType;
  if (item.category === "飞机") return "航空运输电子客票";
  if (["火车", "高铁票"].includes(item.category)) return "铁路电子客票";
  if (item.category === "长途汽车") return "道路客运票";
  return "增值税电子普通发票";
}

const settlementFilterOptions = computed(() => filterOptions("全部结算方式", props.claims.map(settlementMethod)));
const bearerDepartmentFilterOptions = computed(() => filterOptions("全部承担部门", props.claims.map((claim) => claim.bearerDepartment)));
const invoiceTypeFilterOptions = computed(() => filterOptions("全部票种", props.claims.flatMap((claim) => claim.items.map(invoiceTypeLabel))));
const categoryFilterOptions = computed(() => filterOptions("全部费用类型", props.claims.flatMap((claim) => claim.items.map((item) => item.category))));


const invoiceRows = computed(() => reportLedgerRows.value.flatMap(({ claim, item }) => {
  const receipts = item.receiptFiles || [];
  const invoiceNumber = String(item.invoiceNo || "").trim();
  if (item.requiresInvoice === false && !invoiceNumber && !receipts.length) return [];
  const sources = invoiceNumber ? [receipts[0] || {}] : receipts.length ? receipts : [{}];
  const divisor = Math.max(sources.length, 1);
  return sources.map((file, index) => {
    const grossAmount = Number(item.invoiceAmount || item.amount || 0) / divisor;
    const net = invoiceNetAmount(item);
    const tax = optionalInvoiceMoney(item.taxAmount);
    const amountWithoutTax = net === null ? null : net / divisor;
    const taxAmount = tax === null ? null : tax / divisor;
    const deductibleTax = Number(item.deductibleTax || 0) / divisor;
    const fileAvailable = file.available !== false && Boolean(file.url);
    return {
      id: `${item.id}-${index}`,
      itemId: item.id,
      month: reportDate(claim).slice(0, 7),
      company: claim.company,
      invoiceDate: item.invoiceDate || "",
      invoiceNo: String(item.invoiceNo || "").trim() || "待补充",
      hasInvoiceNo: Boolean(invoiceNumber),
      workflowStatus: workflowStatusLabel(claim.status),
      workflowHint: claim.nodeHint,
      invoiceType: invoiceTypeLabel(item),
      applicant: claim.applicant,
      department: claim.department,
      bearer: claim.bearer,
      bearerDepartment: claim.bearerDepartment,
      category: item.category,
      taxRate: itemTaxRate(item),
      amountWithoutTax,
      taxAmount,
      grossAmount,
      deductibleTax,
      deductibleStatus: item.deductionStatus || (deductibleTax > 0 ? "可抵扣" : "不可抵扣"),
      deductionStatusCode: item.deductionStatusCode || (deductibleTax > 0 ? "deductible" : "non_deductible"),
      deductionReason: item.deductionReason || "",
      buyerName: item.buyerName || "",
      claimNumber: claim.claimNumber,
      file,
      fileAvailable,
      fileUrl: fileAvailable ? file.previewUrl || file.url : "",
    };
  });
}).filter((row) => (
  (invoiceTypeFilter.value === "all" || row.invoiceType === invoiceTypeFilter.value)
  && (invoiceBearerDepartmentFilter.value === "all" || row.bearerDepartment === invoiceBearerDepartmentFilter.value)
  && (categoryFilter.value === "all" || row.category === categoryFilter.value)
  && (deductibleStatusFilter.value === "all" || row.deductibleStatus === deductibleStatusFilter.value)
)));

const invoiceSummary = computed(() => invoiceRows.value.reduce((summary, row) => ({
  invoiceCount: summary.invoiceCount + 1,
  pendingTaxCount: summary.pendingTaxCount + (row.taxAmount === null ? 1 : 0),
  pendingNetCount: summary.pendingNetCount + (row.amountWithoutTax === null ? 1 : 0),
  amountWithoutTax: summary.amountWithoutTax + (row.amountWithoutTax ?? 0),
  taxAmount: summary.taxAmount + (row.taxAmount ?? 0),
  grossAmount: summary.grossAmount + row.grossAmount,
  deductibleTax: summary.deductibleTax + row.deductibleTax,
}), { invoiceCount: 0, pendingTaxCount: 0, pendingNetCount: 0, amountWithoutTax: 0, taxAmount: 0, grossAmount: 0, deductibleTax: 0 }));

const { page: monthlyPage, pages: monthlyPages, rows: pagedMonthlyRows, setPage: setMonthlyPage } = useExpensePagination(monthlyDisplayRows, {
  resetSources: [keyword, company, department, status, reportStartDate, reportEndDate, monthlyBearerDepartmentFilter],
});
const { page: ledgerPage, pages: ledgerPages, rows: pagedLedgerRows, setPage: setLedgerPage } = useExpensePagination(expenseLedgerRows, {
  resetSources: [keyword, company, department, status, settlementFilter, expenseSourceFilter, ledgerBearerDepartmentFilter],
});
const { page: invoicePage, pages: invoicePages, rows: pagedInvoiceRows, setPage: setInvoicePage } = useExpensePagination(invoiceRows, {
  resetSources: [keyword, company, department, status, reportStartDate, reportEndDate, invoiceTypeFilter, invoiceBearerDepartmentFilter, categoryFilter, deductibleStatusFilter],
});
const monthlyDetailRows = computed(() => monthlyDrilldown.value?.details || []);
const { page: monthlyDetailPage, pages: monthlyDetailPages, rows: pagedMonthlyDetails, setPage: setMonthlyDetailPage } = useExpensePagination(monthlyDetailRows, {
  resetSources: [monthlyDrilldown],
});

function syncLedgerScroll(source) {
  if (source === "table" || ledgerScrollFrame) return;
  ledgerScrollFrame = window.requestAnimationFrame(() => {
    ledgerScrollFrame = 0;
    if (!ledgerScrollbar.value || !ledgerTableScroll.value) return;
    ledgerTableScroll.value.scrollLeft = ledgerScrollbar.value.scrollLeft;
  });
}

function syncInvoiceScroll(source) {
  if (source === "table" || invoiceScrollFrame) return;
  invoiceScrollFrame = window.requestAnimationFrame(() => {
    invoiceScrollFrame = 0;
    if (!invoiceScrollbar.value || !invoiceTableScroll.value) return;
    invoiceTableScroll.value.scrollLeft = invoiceScrollbar.value.scrollLeft;
  });
}

function deductionBadgeClass(row) {
  if (row.deductionStatusCode === "deductible") return "bg-emerald-50 text-emerald-700";
  if (row.deductionStatusCode === "pending") return "bg-amber-50 text-amber-700";
  return "bg-slate-100 text-slate-500";
}





onBeforeUnmount(() => {
  window.cancelAnimationFrame(ledgerScrollFrame);
  window.cancelAnimationFrame(invoiceScrollFrame);
});

function downloadCsv(filename, headers, rows) {
  const content = expenseCsv(headers, rows);
  const url = URL.createObjectURL(new Blob([`\uFEFF${content}`], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function exportMonthly(fields = ["企业抬头", "费用类型", "未税金额（费用）", "抵扣税额（费用）", "费用金额（本币）"]) {
  const readers = {
    企业抬头: (row) => row.company,
    费用类型: (row) => row.category,
    "未税金额（费用）": (row) => row.pendingNetCount ? `已确认 ${row.untaxed.toFixed(2)}；另有 ${row.pendingNetCount} 条待确认` : row.untaxed,
    "抵扣税额（费用）": (row) => row.tax,
    "费用金额（本币）": (row) => row.amount,
    报销人: () => "汇总数据",
    所在部门: () => "汇总数据",
    关联报销单: () => "汇总数据",
  };
  downloadCsv("财务月报.csv", fields, monthlyRows.value.map((row) => fields.map((field) => readers[field]?.(row) ?? "")));
}

function exportLedger() {
  downloadCsv("费用台账.csv", ["费用类型", "付款金额", "业务场景", "费用金额", "费用状态", "结算方式", "费用来源", "报销人", "所在部门", "承担人", "承担部门", "关联报销单", "公司抬头", "责任人", "发票数量", "税率", "发票不含税金额合计", "发票税额合计", "发票价税合计", "可抵扣税额", "创建日期", "费用发生日期", "开票日期", "费用备注"], expenseLedgerRows.value.map(({ claim, item }) => [item.category, itemPaymentAmount(claim, item), claim.reason, item.amount, exportedExpenseStatusLabel(claim), settlementMethod(claim), "报销单", claim.applicant, claim.department, claim.bearer, claim.bearerDepartment, claim.claimNumber, claim.company, claim.applicant, itemInvoiceCount(item), itemTaxRate(item), item.amountWithoutTax, item.taxAmount, item.invoiceAmount || item.amount, item.deductibleTax, claim.date, item.date, item.requiresInvoice === false ? "" : item.invoiceDate, claim.note]));
}

function exportInvoices() {
  downloadCsv("发票抵扣台账.csv", ["提交月份", "公司", "发票号码", "流程状态", "票种", "报销人", "所在部门", "承担人", "承担部门", "费用类型", "税率", "发票不含税金额", "发票税额", "发票价税合计", "可抵扣税额", "抵扣状态", "开票日期", "关联报销单"], invoiceRows.value.map((row) => [row.month, row.company, row.invoiceNo, window.matchMedia("(min-width: 768px)").matches ? row.workflowStatus : row.workflowHint, row.invoiceType, row.applicant, row.department, row.bearer, row.bearerDepartment, row.category, row.taxRate, row.amountWithoutTax, row.taxAmount, row.grossAmount, row.deductibleTax, row.deductibleStatus, row.invoiceDate, row.claimNumber]));
}
</script>

<template>
  <div class="expense-page min-h-0 flex-1 overflow-y-auto">
    <section class="expense-panel flex flex-wrap items-center gap-2 px-3 py-2">
      <button v-for="tab in reportTabs" :key="tab.id" type="button" class="expense-tab" :class="activeReport === tab.id ? 'expense-tab-active' : ''" @click="activeReport = tab.id"><component :is="tab.icon" class="h-4 w-4" />{{ tab.label }}</button>
      <span class="ml-auto text-xs text-slate-400">按提交日期统计 · 付款金额以实际付款记录为准</span>
    </section>

    <section v-if="activeReport === 'analysis'" class="expense-panel mt-3 flex flex-wrap items-center gap-2 px-3 py-2">
      <button v-for="scope in analysisScopes" :key="scope.id" type="button" class="expense-tab" :class="activeAnalysisScope === scope.id ? 'expense-tab-active' : ''" @click="activeAnalysisScope = scope.id">{{ scope.label }}</button>
    </section>

    <ExpenseAnalysisView v-if="activeReport === 'analysis'" class="mt-3" :claims="claims" :scope="activeAnalysisScope" :access="access" :session="session" />

    <template v-else>
      <section v-if="activeReport === 'monthly'" class="expense-table-panel mt-3 flex min-h-[420px] flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div class="expense-table-toolbar flex shrink-0 flex-nowrap items-center gap-3 overflow-x-auto border-b border-slate-200 px-3 py-2"><div class="flex min-w-0 items-center gap-2"><FileSpreadsheet class="h-4 w-4 shrink-0 text-blue-600" /><div class="min-w-0"><h2 class="truncate text-sm font-semibold text-slate-800">财务月报</h2><p class="truncate text-[11px] text-slate-400">按企业抬头与费用类型汇总</p></div></div><div class="ml-auto flex shrink-0 flex-nowrap items-center justify-end gap-2"><ExpenseDateRangePicker v-model:start="reportStartDate" v-model:end="reportEndDate" aria-label="筛选报表日期范围" /><button type="button" class="expense-button-secondary shrink-0" @click="customExportOpen = true">自定义导出</button><button type="button" class="expense-button-primary shrink-0" @click="exportMonthly()"><Download class="h-4 w-4" />导出 CSV</button></div></div>
        <div class="overflow-x-auto border-b border-slate-200">
          <div class="grid min-w-[900px] grid-cols-5 bg-white">
            <div class="border-r border-slate-200 px-5 py-4"><span class="text-xs text-slate-400">发票数量</span><strong class="mt-1 block text-lg text-slate-900">{{ monthlySummary.invoiceCount }} 张</strong></div>
            <div class="border-r border-slate-200 px-5 py-4"><span class="text-xs text-slate-400">未税费用金额</span><strong class="mt-1 block text-lg text-slate-900">{{ formatCurrency(monthlySummary.untaxed) }}</strong><small v-if="monthlySummary.pendingNetCount" class="text-xs text-amber-600">另有 {{ monthlySummary.pendingNetCount }} 条未确认，未计入此合计</small></div>
            <div class="border-r border-slate-200 px-5 py-4"><span class="text-xs text-slate-400">发票税额合计</span><strong class="mt-1 block text-lg text-slate-900">{{ formatCurrency(monthlySummary.tax) }}</strong><small v-if="monthlySummary.pendingTaxCount" class="text-xs text-amber-600">另有 {{ monthlySummary.pendingTaxCount }} 条未确认，未计入此合计</small></div>
            <div class="border-r border-slate-200 px-5 py-4"><span class="text-xs text-slate-400">费用总金额</span><strong class="mt-1 block text-lg text-slate-900">{{ formatCurrency(monthlySummary.amount) }}</strong></div>
            <div class="px-5 py-4"><span class="text-xs text-slate-400">可抵扣税额</span><strong class="mt-1 block text-lg text-slate-900">{{ formatCurrency(monthlySummary.deductibleTax) }}</strong></div>
          </div>
        </div>
        <div class="expense-table-scroll min-h-0 flex-1 overflow-auto">
          <table class="expense-table expense-grid-table min-w-[900px] table-fixed border-separate border-spacing-0">
            <caption class="sr-only">财务月报</caption>
            <colgroup><col class="w-[260px]" /><col class="w-[180px]" /><col class="w-[160px]" /><col class="w-[160px]" /><col class="w-[170px]" /></colgroup>
            <thead class="sticky top-0 z-30 bg-white">
              <tr class="expense-table-heading-row"><th>企业抬头</th><th>费用类型</th><th class="text-right">未税金额（费用）</th><th class="text-right">抵扣税额（费用）</th><th class="text-right">费用金额（本币）</th></tr>
              <tr class="expense-table-filter-row"><th><ExpenseSelect v-model="company" :options="companyFilterOptions" variant="table" aria-label="筛选公司" :min-menu-width="220" /></th><th><label class="expense-table-search"><Search class="h-3.5 w-3.5" /><input v-model.trim="keyword" type="search" placeholder="费用类型、发票号或单号" aria-label="搜索费用类型" /></label></th><th><ExpenseSelect v-model="department" :options="departmentFilterOptions" variant="table" aria-label="筛选部门" :min-menu-width="180" /></th><th><ExpenseSelect v-model="status" :options="reportStatusOptions" variant="table" aria-label="筛选状态" :min-menu-width="160" /></th><th><ExpenseSelect v-model="monthlyBearerDepartmentFilter" :options="bearerDepartmentFilterOptions" variant="table" aria-label="筛选承担部门" :min-menu-width="180" /></th></tr>
            </thead>
            <tbody>
              <tr v-for="row in pagedMonthlyRows" :key="`${row.company}-${row.category}-${row.rowType}`" :class="row.rowType === 'subtotal' ? 'expense-monthly-subtotal' : ''"><td><strong>{{ row.company }}</strong></td><td><strong v-if="row.rowType === 'subtotal'">合计</strong><button v-else type="button" class="block text-left text-xs font-semibold text-blue-700" :aria-label="`查看${row.company}${row.category}承担人明细`" @click="monthlyDrilldown = row"><span class="block">{{ row.category }}</span><small class="mt-0.5 block font-normal text-slate-400">查看承担人明细</small></button></td><td class="text-right">{{ formatCurrency(row.untaxed) }}<small v-if="row.pendingNetCount" class="block text-xs text-amber-600">另有 {{ row.pendingNetCount }} 条待确认</small></td><td class="text-right">{{ formatCurrency(row.tax) }}</td><td class="text-right font-semibold">{{ formatCurrency(row.amount) }}</td></tr>
              <tr v-if="!monthlyRows.length"><td colspan="5" class="h-52 text-center text-sm text-slate-400">没有符合条件的月报数据</td></tr>
            </tbody>
          </table>
        </div>
        <ExpensePagination :page="monthlyPage" :pages="monthlyPages" :total="monthlyDisplayRows.length" aria-label="财务月报分页" @change="setMonthlyPage" />
      </section>

      <section v-else-if="activeReport === 'ledger'" class="expense-ledger-panel expense-table-panel mt-3 flex min-h-[420px] flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div class="expense-table-toolbar flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-3 py-2"><div class="flex items-center gap-2"><WalletCards class="h-4 w-4 text-blue-600" /><div><h2 class="text-sm font-semibold text-slate-800">费用台账</h2><p class="text-[11px] text-slate-400">费用、发票、承担信息与单据关联明细</p></div></div><button type="button" class="expense-button-primary" @click="exportLedger"><Download class="h-4 w-4" />导出筛选数据</button></div>
        <div class="grid shrink-0 border-b border-slate-200 bg-white sm:grid-cols-3">
          <div class="border-b border-slate-200 px-5 py-4 sm:border-b-0 sm:border-r"><span class="text-xs text-slate-400">费用总金额</span><strong class="mt-1 block text-xl text-slate-900">{{ formatCurrency(ledgerSummary.total) }}</strong><small class="mt-1 block text-xs text-slate-400">当前筛选的费用明细合计</small></div>
          <div class="border-b border-slate-200 px-5 py-4 sm:border-b-0 sm:border-r"><span class="text-xs text-slate-400">未报销费用总金额</span><strong class="mt-1 block text-xl text-slate-900">{{ formatCurrency(ledgerSummary.unreimbursed) }}</strong><small class="mt-1 block text-xs text-slate-400">未办结单据按整单去重</small></div>
          <div class="px-5 py-4"><span class="text-xs text-slate-400">报销中费用总金额</span><strong class="mt-1 block text-xl text-slate-900">{{ formatCurrency(ledgerSummary.processing) }}</strong><small class="mt-1 block text-xs text-slate-400">审批及付款流程中的单据</small></div>
        </div>
        <div ref="ledgerTableScroll" class="expense-table-scroll min-h-0 flex-1 overflow-x-hidden overflow-y-auto" @scroll="syncLedgerScroll('table')">
          <table class="expense-table expense-grid-table min-w-[3650px] table-fixed border-separate border-spacing-0">
            <caption class="sr-only">费用台账</caption>
            <colgroup><col class="w-[140px]" /><col class="w-[140px]" /><col class="w-[200px]" /><col class="w-[140px]" /><col class="w-[140px]" /><col class="w-[130px]" /><col class="w-[130px]" /><col class="w-[140px]" /><col class="w-[170px]" /><col class="w-[140px]" /><col class="w-[160px]" /><col class="w-[190px]" /><col class="w-[220px]" /><col class="w-[140px]" /><col class="w-[120px]" /><col class="w-[130px]" /><col class="w-[180px]" /><col class="w-[160px]" /><col class="w-[160px]" /><col class="w-[150px]" /><col class="w-[130px]" /><col class="w-[130px]" /><col class="w-[130px]" /><col class="w-[180px]" /></colgroup>
            <thead class="sticky top-0 z-30 bg-white">
              <tr class="expense-table-heading-row"><th>费用类型</th><th class="text-right">付款金额</th><th>业务场景</th><th class="text-right">费用金额</th><th>费用状态</th><th>结算方式</th><th>费用来源</th><th>报销人</th><th>所在部门</th><th>承担人</th><th>承担部门</th><th>关联报销单</th><th>公司抬头</th><th>责任人</th><th class="text-right">发票数量</th><th>税率</th><th class="text-right">发票不含税金额合计</th><th class="text-right">发票税额合计</th><th class="text-right">发票价税合计</th><th class="text-right">可抵扣税额</th><th>创建日期</th><th>费用发生日期</th><th>开票日期</th><th>费用备注</th></tr>
              <tr class="expense-table-filter-row"><th colspan="3"><label class="expense-table-search"><Search class="h-3.5 w-3.5" /><input v-model.trim="keyword" type="search" placeholder="单号、事由、费用类型或报销人" aria-label="搜索费用台账" /></label></th><th></th><th><ExpenseSelect v-model="status" :options="reportStatusOptions" variant="table" aria-label="筛选状态" :min-menu-width="160" /></th><th><ExpenseSelect v-model="settlementFilter" :options="settlementFilterOptions" variant="table" aria-label="筛选结算方式" :min-menu-width="150" /></th><th><ExpenseSelect v-model="expenseSourceFilter" :options="expenseSourceFilterOptions" variant="table" aria-label="筛选费用来源" :min-menu-width="140" /></th><th></th><th><ExpenseSelect v-model="department" :options="departmentFilterOptions" variant="table" aria-label="筛选部门" :min-menu-width="180" /></th><th></th><th><ExpenseSelect v-model="ledgerBearerDepartmentFilter" :options="bearerDepartmentFilterOptions" variant="table" aria-label="筛选承担部门" :min-menu-width="180" /></th><th></th><th><ExpenseSelect v-model="company" :options="companyFilterOptions" variant="table" aria-label="筛选公司" :min-menu-width="220" /></th><th colspan="11"></th></tr>
            </thead>
            <tbody>
              <tr v-for="({ claim, item }) in pagedLedgerRows" :key="item.id"><td>{{ item.category }}</td><td class="text-right">{{ formatCurrency(itemPaymentAmount(claim, item)) }}</td><td>{{ claim.reason }}</td><td class="text-right font-semibold">{{ formatCurrency(item.amount) }}</td><td><span class="hidden md:inline">{{ workflowStatusLabel(claim.status) }}</span><span class="md:hidden">{{ expenseStatusLabel(claim) }}</span></td><td>{{ settlementMethod(claim) }}</td><td>报销单</td><td>{{ claim.applicant }}</td><td>{{ claim.department || '-' }}</td><td>{{ claim.bearer }}</td><td>{{ claim.bearerDepartment }}</td><td class="max-w-0"><button type="button" :title="claim.claimNumber" class="block w-full truncate text-left text-xs font-semibold text-blue-600" @click="emit('view-document', claim.claimNumber)">{{ claim.claimNumber }}</button></td><td>{{ claim.company }}</td><td>{{ claim.applicant }}</td><td class="text-right">{{ itemInvoiceCount(item) }}</td><td>{{ itemTaxRate(item) }}</td><td class="text-right">{{ invoiceNetAmount(item) === null ? "待确认" : formatCurrency(invoiceNetAmount(item)) }}</td><td class="text-right">{{ optionalInvoiceMoney(item.taxAmount) === null ? "待确认" : formatCurrency(item.taxAmount) }}</td><td class="text-right">{{ formatCurrency(item.invoiceAmount || item.amount) }}</td><td class="text-right">{{ formatCurrency(item.deductibleTax) }}</td><td>{{ claim.date }}</td><td>{{ item.date || '未填写' }}</td><td>{{ item.requiresInvoice === false ? '—' : item.invoiceDate || '未填写' }}</td><td>{{ claim.note || '-' }}</td></tr>
              <tr v-if="!expenseLedgerRows.length"><td colspan="24" class="h-52 text-center text-sm text-slate-400">没有符合条件的费用数据</td></tr>
            </tbody>
          </table>
        </div>
        <div ref="ledgerScrollbar" class="expense-table-horizontal-scroll h-4 shrink-0 overflow-x-scroll overflow-y-hidden border-t border-slate-200 bg-slate-50" role="region" aria-label="横向滚动费用台账" tabindex="0" @scroll="syncLedgerScroll('bar')"><div class="h-px w-[3650px]" /></div>
        <ExpensePagination :page="ledgerPage" :pages="ledgerPages" :total="expenseLedgerRows.length" aria-label="费用台账分页" @change="setLedgerPage" />
      </section>

      <section v-else class="expense-table-panel mt-3 flex min-h-[420px] flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div class="expense-table-toolbar flex shrink-0 flex-nowrap items-center gap-3 overflow-x-auto border-b border-slate-200 px-3 py-2"><div class="flex min-w-0 items-center gap-2"><FileCheck2 class="h-4 w-4 shrink-0 text-blue-600" /><div class="min-w-0"><h2 class="truncate text-sm font-semibold text-slate-800">发票抵扣台账</h2><p class="truncate text-[11px] text-slate-400">发票税额、抵扣状态与关联报销单</p></div></div><div class="ml-auto flex shrink-0 flex-nowrap items-center justify-end gap-2"><ExpenseDateRangePicker v-model:start="reportStartDate" v-model:end="reportEndDate" aria-label="筛选报表日期范围" /><button type="button" class="expense-button-primary shrink-0" @click="exportInvoices"><Download class="h-4 w-4" />导出 CSV</button></div></div>
        <div class="overflow-x-auto border-b border-slate-200">
          <div class="grid min-w-[900px] grid-cols-5 bg-white">
            <div class="border-r border-slate-200 px-5 py-4"><span class="text-xs text-slate-400">发票数量</span><strong class="mt-1 block text-lg text-slate-900">{{ invoiceSummary.invoiceCount }} 张</strong></div>
            <div class="border-r border-slate-200 px-5 py-4"><span class="text-xs text-slate-400">发票不含税金额合计</span><strong class="mt-1 block text-lg text-slate-900">{{ formatCurrency(invoiceSummary.amountWithoutTax) }}</strong><small v-if="invoiceSummary.pendingNetCount" class="text-xs text-amber-600">另有 {{ invoiceSummary.pendingNetCount }} 张未确认，未计入此合计</small></div>
            <div class="border-r border-slate-200 px-5 py-4"><span class="text-xs text-slate-400">发票税额合计</span><strong class="mt-1 block text-lg text-slate-900">{{ formatCurrency(invoiceSummary.taxAmount) }}</strong><small v-if="invoiceSummary.pendingTaxCount" class="text-xs text-amber-600">另有 {{ invoiceSummary.pendingTaxCount }} 张未确认，未计入此合计</small></div>
            <div class="border-r border-slate-200 px-5 py-4"><span class="text-xs text-slate-400">发票价税合计</span><strong class="mt-1 block text-lg text-slate-900">{{ formatCurrency(invoiceSummary.grossAmount) }}</strong></div>
            <div class="px-5 py-4"><span class="text-xs text-slate-400">可抵扣税额</span><strong class="mt-1 block text-lg text-slate-900">{{ formatCurrency(invoiceSummary.deductibleTax) }}</strong></div>
          </div>
        </div>
        <div ref="invoiceTableScroll" class="expense-table-scroll min-h-0 flex-1 overflow-x-hidden overflow-y-auto" @scroll="syncInvoiceScroll('table')">
          <table class="expense-table expense-grid-table min-w-[2720px] table-fixed border-separate border-spacing-0">
            <caption class="sr-only">发票抵扣台账</caption>
            <colgroup><col class="w-[120px]" /><col class="w-[220px]" /><col class="w-[190px]" /><col class="w-[140px]" /><col class="w-[180px]" /><col class="w-[130px]" /><col class="w-[160px]" /><col class="w-[130px]" /><col class="w-[160px]" /><col class="w-[140px]" /><col class="w-[100px]" /><col class="w-[160px]" /><col class="w-[140px]" /><col class="w-[150px]" /><col class="w-[150px]" /><col class="w-[130px]" /><col class="w-[130px]" /><col class="w-[190px]" /></colgroup>
            <thead class="sticky top-0 z-30 bg-white">
              <tr class="expense-table-heading-row"><th>提交月份</th><th>公司</th><th>发票号码</th><th>流程状态</th><th>票种</th><th>报销人</th><th>所在部门</th><th>承担人</th><th>承担部门</th><th>费用类型</th><th>税率</th><th class="text-right">发票不含税金额</th><th class="text-right">发票税额</th><th class="text-right">发票价税合计</th><th class="text-right">可抵扣税额</th><th>抵扣状态</th><th>开票日期</th><th>关联报销单</th></tr>
              <tr class="expense-table-filter-row"><th></th><th><ExpenseSelect v-model="company" :options="companyFilterOptions" variant="table" aria-label="筛选公司" :min-menu-width="220" /></th><th><label class="expense-table-search"><Search class="h-3.5 w-3.5" /><input v-model.trim="keyword" type="search" placeholder="发票号或报销单号" aria-label="搜索发票台账" /></label></th><th><ExpenseSelect v-model="status" :options="reportStatusOptions" variant="table" aria-label="筛选状态" :min-menu-width="160" /></th><th><ExpenseSelect v-model="invoiceTypeFilter" :options="invoiceTypeFilterOptions" variant="table" aria-label="筛选票种" :min-menu-width="190" /></th><th></th><th><ExpenseSelect v-model="department" :options="departmentFilterOptions" variant="table" aria-label="筛选部门" :min-menu-width="180" /></th><th></th><th><ExpenseSelect v-model="invoiceBearerDepartmentFilter" :options="bearerDepartmentFilterOptions" variant="table" aria-label="筛选承担部门" :min-menu-width="180" /></th><th><ExpenseSelect v-model="categoryFilter" :options="categoryFilterOptions" variant="table" aria-label="筛选费用类型" :min-menu-width="160" /></th><th colspan="5"></th><th><ExpenseSelect v-model="deductibleStatusFilter" :options="deductibleStatusFilterOptions" variant="table" aria-label="筛选抵扣状态" :min-menu-width="160" /></th><th></th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="row in pagedInvoiceRows" :key="row.id"><td>{{ row.month }}</td><td>{{ row.company }}</td><td><a v-if="row.fileUrl" class="block truncate text-xs font-semibold text-blue-600" :href="row.fileUrl" target="_blank" rel="noopener" :title="row.invoiceNo">{{ row.invoiceNo }}</a><span v-else :title="row.fileAvailable ? '' : '原始票据文件缺失'">{{ row.invoiceNo }}</span></td><td><span class="hidden md:inline">{{ row.workflowStatus }}</span><span class="md:hidden">{{ row.workflowHint }}</span></td><td>{{ row.invoiceType }}</td><td>{{ row.applicant }}</td><td>{{ row.department || '-' }}</td><td>{{ row.bearer }}</td><td>{{ row.bearerDepartment }}</td><td>{{ row.category }}</td><td>{{ row.taxRate }}</td><td class="text-right">{{ row.amountWithoutTax === null ? "待确认" : formatCurrency(row.amountWithoutTax) }}</td><td class="text-right">{{ row.taxAmount === null ? "待确认" : formatCurrency(row.taxAmount) }}</td><td class="text-right">{{ formatCurrency(row.grossAmount) }}</td><td class="text-right">{{ formatCurrency(row.deductibleTax) }}</td><td><span class="rounded-md px-2 py-1 text-xs font-semibold" :class="deductionBadgeClass(row)" :title="row.deductionReason">{{ row.deductibleStatus }}</span></td><td>{{ row.invoiceDate || '未填写' }}</td><td class="max-w-0"><button type="button" :title="row.claimNumber" class="block w-full truncate text-left text-xs font-semibold text-blue-600" @click="emit('view-document', row.claimNumber)">{{ row.claimNumber }}</button></td></tr>
              <tr v-if="!invoiceRows.length"><td colspan="18" class="h-52 text-center text-sm text-slate-400">没有符合条件的发票数据</td></tr>
            </tbody>
          </table>
        </div>
        <div ref="invoiceScrollbar" class="expense-table-horizontal-scroll h-4 shrink-0 overflow-x-scroll overflow-y-hidden border-t border-slate-200 bg-slate-50" role="region" aria-label="横向滚动发票抵扣台账" tabindex="0" @scroll="syncInvoiceScroll('bar')"><div class="h-px w-[2720px]" /></div>
        <ExpensePagination :page="invoicePage" :pages="invoicePages" :total="invoiceRows.length" aria-label="发票抵扣台账分页" @change="setInvoicePage" />
      </section>
    </template>

    <Teleport to="body"><div v-if="customExportOpen" class="fixed inset-0 z-[190] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="() => { customExportOpen = false; }"><section class="w-full max-w-lg rounded-xl bg-white p-5 shadow-xl" role="dialog" aria-modal="true" aria-label="自定义导出" @click.stop><header class="flex items-center justify-between"><h2 class="text-base font-bold text-slate-900">自定义导出字段</h2><button type="button" class="expense-icon-button" aria-label="关闭自定义导出" @click="customExportOpen = false"><X class="h-4 w-4" /></button></header><div class="mt-4 grid grid-cols-2 gap-2"><label v-for="field in allExportFields" :key="field" class="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm"><input v-model="exportFields" :value="field" type="checkbox" />{{ field }}</label></div><footer class="mt-5 flex justify-end"><button type="button" class="expense-button-primary" :disabled="!exportFields.length" @click="exportMonthly(exportFields); customExportOpen = false"><Download class="h-4 w-4" />导出选定字段</button></footer></section></div></Teleport>

    <Teleport to="body"><div v-if="monthlyDrilldown" class="fixed inset-0 z-[195] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="() => { monthlyDrilldown = null; }"><section class="w-full max-w-5xl overflow-hidden rounded-lg bg-white shadow-xl" role="dialog" aria-modal="true" aria-label="承担人明细" @click.stop><header class="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4"><div><h2 class="text-base font-bold text-slate-900">{{ monthlyDrilldown.company }} · {{ monthlyDrilldown.category }}</h2><p class="mt-1 text-xs text-slate-400">按承担人和承担部门列出汇总来源</p></div><button type="button" class="expense-icon-button" aria-label="关闭承担人明细" @click="monthlyDrilldown = null"><X class="h-4 w-4" /></button></header><div class="expense-table-scroll max-h-[60vh] overflow-auto"><table class="expense-table expense-grid-table min-w-[900px] table-fixed border-separate border-spacing-0"><caption class="sr-only">承担人明细</caption><colgroup><col class="w-[130px]" /><col class="w-[160px]" /><col class="w-[130px]" /><col class="w-[220px]" /><col class="w-[130px]" /><col class="w-[130px]" /><col class="w-[140px]" /><col class="w-[180px]" /></colgroup><thead class="sticky top-0 z-10 bg-white"><tr class="expense-table-heading-row"><th>承担人</th><th>承担部门</th><th>费用类型</th><th>企业抬头</th><th class="text-right">未税金额</th><th class="text-right">抵扣税额</th><th class="text-right">费用金额</th><th>关联报销单</th></tr></thead><tbody><tr v-for="detail in pagedMonthlyDetails" :key="detail.id"><td>{{ detail.bearer }}</td><td>{{ detail.bearerDepartment }}</td><td>{{ detail.category }}</td><td>{{ detail.company }}</td><td class="text-right">{{ detail.untaxed === null ? "待确认" : formatCurrency(detail.untaxed) }}</td><td class="text-right">{{ formatCurrency(detail.tax) }}</td><td class="text-right font-semibold">{{ formatCurrency(detail.amount) }}</td><td><button type="button" class="text-xs font-semibold text-blue-600" @click="monthlyDrilldown = null; emit('view-document', detail.claimNumber)">{{ detail.claimNumber }}</button></td></tr></tbody></table></div><ExpensePagination :page="monthlyDetailPage" :pages="monthlyDetailPages" :total="monthlyDetailRows.length" aria-label="承担人明细分页" @change="setMonthlyDetailPage" /><footer class="flex justify-end border-t border-slate-200 px-5 py-3"><button type="button" class="expense-button-secondary" @click="monthlyDrilldown = null">关闭</button></footer></section></div></Teleport>

  </div>
</template>
