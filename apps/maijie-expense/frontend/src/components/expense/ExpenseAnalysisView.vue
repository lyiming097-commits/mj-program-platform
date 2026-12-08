<script setup>
import { computed, shallowRef } from "vue";
import { Building2, ChartPie, CircleDollarSign, Clock3, FileCheck2, TrendingUp, UsersRound, WalletCards } from "lucide-vue-next";

import ExpenseDateRangePicker from "@/components/expense/ExpenseDateRangePicker.vue";
import ExpenseRankingChart from "@/components/expense/ExpenseRankingChart.vue";
import { buildExpenseRanking } from "@/utils/expenseRanking";
import { formatCompactCurrency, formatCurrency, sumBy } from "@/utils/formatters";
import { reportDate } from "@/utils/expenseReportFacts";

const props = defineProps({
  claims: { type: Array, default: () => [] },
  scope: { type: String, default: "personal" },
  access: { type: Object, default: () => ({}) },
  session: { type: Object, default: () => ({}) },
});
const SCOPE_CONFIG = {
  personal: { title: "个人报销分析", description: "查看本人的费用规模、构成与公司人均水平。", label: "本人" },
  department: { title: "部门报销分析", description: "查看本部门费用、成员分布与公司部门差异。", label: "本部门" },
  company: { title: "公司报销分析", description: "查看公司整体费用、审批进度与部门差异。", label: "全公司" },
};
const completedStatuses = new Set(["completed", "paid"]);
const pendingStatuses = new Set(["approving", "finance", "payment"]);

function localDateString(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

const initialEndDate = new Date();
const initialStartDate = new Date(initialEndDate.getFullYear(), initialEndDate.getMonth() - 11, 1);
const period = shallowRef("12m");
const startDate = shallowRef(localDateString(initialStartDate));
const endDate = shallowRef(localDateString(initialEndDate));
const hoveredCategory = shallowRef(-1);

const config = computed(() => SCOPE_CONFIG[props.scope] || SCOPE_CONFIG.personal);
const currentDepartment = computed(() => String(props.access?.currentDepartment || "未设置部门"));
const monthlyBenchmarks = computed(() => new Map((props.access?.monthlyBenchmarks || []).map((row) => [row.month, row])));
const showBenchmark = computed(() => props.scope !== "company");
const benchmarkLabel = computed(() => props.scope === "personal" ? "公司人均" : "公司部门均值");
const submittedClaims = computed(() => props.claims.filter((claim) => claim.status !== "draft"));
const scopeClaims = computed(() => submittedClaims.value.filter((claim) => {
  if (props.scope === "personal") return claim.applicantId === props.session?.userId;
  if (props.scope === "department") return String(claim.department || "未设置部门") === currentDepartment.value;
  return true;
}));
const visibleClaims = computed(() => scopeClaims.value.filter((claim) => (
  (!startDate.value || reportDate(claim) >= startDate.value) && (!endDate.value || reportDate(claim) <= endDate.value)
)));
const monthKeys = computed(() => {
  const start = new Date(`${startDate.value}T00:00:00`);
  const end = new Date(`${endDate.value}T00:00:00`);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime()) || start > end) return [];
  const result = [];
  const cursor = new Date(start.getFullYear(), start.getMonth(), 1);
  const limit = new Date(end.getFullYear(), end.getMonth(), 1);
  while (cursor <= limit && result.length < 24) {
    result.push(`${cursor.getFullYear()}-${String(cursor.getMonth() + 1).padStart(2, "0")}`);
    cursor.setMonth(cursor.getMonth() + 1);
  }
  return result;
});
const periodLabel = computed(() => {
  if (period.value === "6m") return "近 6 个月";
  if (period.value === "12m") return "近 12 个月";
  if (period.value === "year") return "本年度";
  return `${startDate.value || "未设置"} 至 ${endDate.value || "未设置"}`;
});

function setPeriod(value) {
  period.value = value;
  const end = new Date();
  const start = new Date(end);
  if (value === "year") start.setMonth(0, 1);
  else start.setMonth(start.getMonth() - (value === "6m" ? 5 : 11), 1);
  startDate.value = localDateString(start);
  endDate.value = localDateString(end);
}

function setCustomPeriod() {
  period.value = "custom";
}

function previousRangeClaims() {
  const start = new Date(`${startDate.value}T00:00:00`);
  const end = new Date(`${endDate.value}T23:59:59`);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return [];
  const duration = Math.max(0, end.getTime() - start.getTime());
  const previousEnd = new Date(start.getTime() - 1);
  const previousStart = new Date(previousEnd.getTime() - duration);
  const from = localDateString(previousStart);
  const to = localDateString(previousEnd);
  return scopeClaims.value.filter((claim) => reportDate(claim) >= from && reportDate(claim) <= to);
}

const ranking = computed(() => buildExpenseRanking(visibleClaims.value, props.scope));
const categoryRows = computed(() => ranking.value.categories);
const distribution = computed(() => {
  const total = sumBy(categoryRows.value, (row) => row.amount);
  let offset = 0;
  return categoryRows.value.map((row) => {
    const share = total ? (row.amount / total) * 100 : 0;
    const result = { ...row, percent: Math.round(share), share, offset };
    offset += share;
    return result;
  });
});
const activeDistributionRow = computed(() => distribution.value[hoveredCategory.value] || distribution.value[0] || null);

function paymentCycleDays(claim) {
  if (!claim.submittedAt || !claim.payment?.date) return 0;
  const start = new Date(claim.submittedAt);
  const end = new Date(`${claim.payment.date}T23:59:59`);
  return Math.max(0, (end.getTime() - start.getTime()) / 86400000);
}

const summary = computed(() => {
  const claims = visibleClaims.value;
  const total = sumBy(claims, (claim) => claim.amount);
  const completed = claims.filter((claim) => completedStatuses.has(claim.status));
  const pending = claims.filter((claim) => pendingStatuses.has(claim.status));
  const completedAmount = sumBy(completed, (claim) => claim.amount);
  const pendingAmount = sumBy(pending, (claim) => claim.amount);
  const previousTotal = sumBy(previousRangeClaims(), (claim) => claim.amount);
  const change = previousTotal ? ((total - previousTotal) / previousTotal) * 100 : total ? 100 : 0;
  const people = new Set(claims.map((claim) => claim.applicantId).filter(Boolean));
  const cycles = completed.map(paymentCycleDays).filter((value) => value > 0);
  const averageCycle = cycles.length ? sumBy(cycles, (value) => value) / cycles.length : 0;
  const highest = claims.reduce((result, claim) => Number(claim.amount || 0) > Number(result?.amount || 0) ? claim : result, null);
  const common = { total, completedAmount, pendingAmount, completedCount: completed.length, pendingCount: pending.length, change, changeAmount: Math.abs(total - previousTotal) };
  if (props.scope === "personal") {
    return {
      ...common,
      metrics: [
        { label: "已完成报销", value: formatCurrency(completedAmount), note: `${completed.length} 张单据已完成`, icon: FileCheck2 },
        { label: "审批中金额", value: formatCurrency(pendingAmount), note: `${pending.length} 张单据处理中`, icon: Clock3 },
        { label: "个人月均报销", value: formatCurrency(total / Math.max(monthKeys.value.length, 1)), note: `按 ${Math.max(monthKeys.value.length, 1)} 个自然月计算`, icon: WalletCards },
        { label: "平均到账周期", value: `${averageCycle.toFixed(1)} 天`, note: "按已完成单据计算", icon: TrendingUp },
      ],
    };
  }
  if (props.scope === "department") {
    return {
      ...common,
      metrics: [
        { label: "部门报销人数", value: `${people.size} 人`, note: `${claims.length} 张报销单`, icon: UsersRound },
        { label: "部门人均报销", value: formatCurrency(total / Math.max(people.size, 1)), note: "按实际申报人数计算", icon: WalletCards },
        { label: "已完成金额", value: formatCurrency(completedAmount), note: `完成率 ${total ? ((completedAmount / total) * 100).toFixed(1) : "0.0"}%`, icon: FileCheck2 },
        { label: "高额报销单", value: `${claims.filter((claim) => Number(claim.amount) > 10000).length} 单`, note: "单笔超过 ¥10,000", icon: CircleDollarSign },
      ],
    };
  }
  return {
    ...common,
    metrics: [
      { label: "报销人数", value: `${people.size} 人`, note: `${claims.length} 张报销单`, icon: UsersRound },
      { label: "已完成金额", value: formatCurrency(completedAmount), note: `完成率 ${total ? ((completedAmount / total) * 100).toFixed(1) : "0.0"}%`, icon: FileCheck2 },
      { label: "审批中金额", value: formatCurrency(pendingAmount), note: `${pending.length} 张单据处理中`, icon: Clock3 },
      { label: "单笔最高报销", value: formatCurrency(highest?.amount || 0), note: highest?.reason || "暂无单据", icon: CircleDollarSign },
    ],
  };
});

function claimsByMonth(claims, key) {
  return claims.filter((claim) => reportDate(claim).slice(0, 7) === key);
}

const trend = computed(() => {
  const actual = monthKeys.value.map((key) => sumBy(claimsByMonth(visibleClaims.value, key), (claim) => claim.amount));
  const benchmark = showBenchmark.value ? monthKeys.value.map((key) => {
    if (props.scope === "personal") return Number(monthlyBenchmarks.value.get(key)?.companyPerPerson || 0);
    return Number(monthlyBenchmarks.value.get(key)?.companyPerDepartment || 0);
  }) : [];
  const max = Math.max(...actual, ...benchmark, 1);
  const points = (values) => values.map((value, index) => {
    const width = 700;
    const x = values.length <= 1 ? width / 2 : 10 + (index * (width - 20)) / (values.length - 1);
    const y = 150 - (value / max) * 120;
    return { x, y, value, label: monthKeys.value[index]?.replace("-", "/") || "" };
  });
  return { actual: points(actual), benchmark: points(benchmark), max };
});
const actualPoints = computed(() => trend.value.actual.map((point) => `${point.x},${point.y}`).join(" "));
const benchmarkPoints = computed(() => trend.value.benchmark.map((point) => `${point.x},${point.y}`).join(" "));
const trendInsights = computed(() => {
  const values = trend.value.actual.map((point) => point.value);
  const total = sumBy(values, (value) => value);
  const peak = Math.max(...values, 0);
  const peakIndex = values.indexOf(peak);
  const insights = [
    { label: "月度峰值", value: formatCompactCurrency(peak), note: trend.value.actual[peakIndex]?.label || "暂无数据" },
    { label: "期间累计", value: formatCompactCurrency(total), note: `${values.length} 个自然月` },
  ];
  if (showBenchmark.value) {
    const benchmarkTotal = sumBy(trend.value.benchmark, (point) => point.value);
    const comparison = benchmarkTotal ? ((total - benchmarkTotal) / benchmarkTotal) * 100 : total ? 100 : 0;
    insights.push({ label: "对比基准", value: `${comparison >= 0 ? "+" : ""}${comparison.toFixed(1)}%`, note: `对比${benchmarkLabel.value}` });
  }
  return insights;
});
const rankingRows = computed(() => ranking.value.rows);
</script>

<template>
  <div class="space-y-3">
    <section class="expense-panel flex flex-wrap items-center gap-4 px-5 py-4">
      <div class="mr-auto min-w-[240px]">
        <p class="text-xs font-semibold text-blue-600">数据范围 · {{ scope === "department" ? currentDepartment : config.label }}</p>
        <h1 class="mt-1 text-xl font-bold text-slate-950">{{ config.title }}</h1>
        <p class="mt-1 text-xs text-slate-500">{{ config.description }}</p>
      </div>
      <div class="flex rounded-lg bg-slate-100 p-1">
        <button v-for="item in [{ id: '6m', label: '近 6 个月' }, { id: '12m', label: '近 12 个月' }, { id: 'year', label: '本年度' }]" :key="item.id" type="button" class="h-8 rounded-md px-3 text-xs font-semibold transition-colors" :class="period === item.id ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-500 hover:text-slate-800'" @click="setPeriod(item.id)">{{ item.label }}</button>
      </div>
      <ExpenseDateRangePicker v-model:start="startDate" v-model:end="endDate" aria-label="筛选分析报表日期范围" @change="setCustomPeriod" />
    </section>

    <div class="grid gap-3 xl:grid-cols-[1.18fr_.82fr]">
      <section class="expense-panel overflow-hidden">
        <header class="expense-panel-header"><CircleDollarSign class="h-5 w-5 text-blue-600" /><div><h2 class="expense-section-title">报销概览</h2><p class="mt-0.5 text-xs text-slate-400">数据范围 · {{ scope === "department" ? currentDepartment : config.label }}</p></div></header>
        <div class="grid lg:grid-cols-[.9fr_1.55fr]">
          <div class="border-b border-slate-100 bg-blue-50/50 p-6 lg:border-b-0 lg:border-r">
            <p class="text-sm text-slate-500">{{ periodLabel }}报销金额</p>
            <strong class="mt-3 block text-3xl text-slate-950">{{ formatCurrency(summary.total) }}</strong>
            <p class="mt-2 text-xs text-slate-400">共 {{ visibleClaims.length }} 张报销单，涉及 {{ categoryRows.length }} 类费用</p>
            <div class="mt-7 flex items-center gap-2 border-t border-blue-100 pt-5"><strong class="rounded-md bg-white px-2 py-1 text-sm" :class="summary.change >= 0 ? 'text-emerald-700' : 'text-rose-700'">{{ summary.change >= 0 ? '+' : '' }}{{ summary.change.toFixed(1) }}%</strong><span class="text-xs leading-5 text-slate-500">较上一等长周期<br />{{ summary.change >= 0 ? '增加' : '减少' }} {{ formatCurrency(summary.changeAmount) }}</span></div>
          </div>
          <div class="grid sm:grid-cols-2">
            <div v-for="(metric, index) in summary.metrics" :key="metric.label" class="flex min-h-[118px] items-start gap-3 p-5" :class="[index < 2 ? 'border-b border-slate-100' : '', index % 2 === 0 ? 'sm:border-r sm:border-slate-100' : '']">
              <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-600"><component :is="metric.icon" class="h-5 w-5" /></span>
              <div class="min-w-0"><p class="text-xs text-slate-500">{{ metric.label }}</p><strong class="mt-1 block truncate text-lg text-slate-900" :title="metric.value">{{ metric.value }}</strong><small class="mt-1 block text-xs leading-5 text-slate-400">{{ metric.note }}</small></div>
            </div>
          </div>
        </div>
        <footer class="flex items-center gap-2 border-t border-slate-100 px-5 py-3 text-xs text-slate-500"><TrendingUp class="h-4 w-4 text-blue-600" /><span v-if="distribution[0]">{{ distribution[0].name }}占所选期间报销的 {{ distribution[0].percent }}%，是当前最大费用类型。</span><span v-else>所选时间范围内暂无报销数据。</span></footer>
      </section>

      <section class="expense-panel overflow-hidden">
        <header class="expense-panel-header"><ChartPie class="h-5 w-5 text-blue-600" /><div><h2 class="expense-section-title">{{ config.label }}费用构成</h2><p class="mt-0.5 text-xs text-slate-400">{{ periodLabel }} · 按费用类型</p></div></header>
        <div class="grid min-h-[310px] items-center gap-4 p-5 sm:grid-cols-[176px_minmax(0,1fr)] xl:grid-cols-1 2xl:grid-cols-[176px_minmax(0,1fr)]">
          <div class="expense-donut-wrap mx-auto" @mouseleave="hoveredCategory = -1">
            <svg class="expense-donut" viewBox="0 0 200 200" role="img" :aria-label="`${config.label}费用构成`">
              <circle class="expense-donut-track" cx="100" cy="100" r="70" fill="none" pathLength="100" />
              <circle
                v-for="(row, index) in distribution"
                :key="row.name"
                class="expense-donut-segment"
                :class="{ 'expense-donut-segment-active': hoveredCategory === index, 'expense-donut-segment-muted': hoveredCategory >= 0 && hoveredCategory !== index }"
                cx="100"
                cy="100"
                r="70"
                fill="none"
                pathLength="100"
                :stroke="row.color"
                :stroke-dasharray="`${row.share} ${100 - row.share}`"
                :stroke-dashoffset="-row.offset"
                transform="rotate(-90 100 100)"
                @mouseenter="hoveredCategory = index"
              ><title>{{ row.name }}：{{ formatCurrency(row.amount) }}（{{ row.percent }}%）</title></circle>
            </svg>
            <div class="expense-donut-center" :class="{ 'expense-donut-center-active': hoveredCategory >= 0 }">
              <strong>{{ activeDistributionRow?.percent || 0 }}%</strong>
              <span :title="activeDistributionRow?.name">{{ activeDistributionRow?.name || "暂无数据" }}</span>
              <small>{{ formatCompactCurrency(activeDistributionRow?.amount || 0) }}</small>
            </div>
          </div>
          <div class="expense-composition-legend divide-y divide-slate-100">
            <div
              v-for="(row, index) in distribution"
              :key="row.name"
              class="expense-composition-row grid grid-cols-[minmax(0,1fr)_auto_36px] items-center gap-2 py-2 text-sm"
              :class="{ 'expense-composition-row-active': hoveredCategory === index, 'expense-composition-row-muted': hoveredCategory >= 0 && hoveredCategory !== index }"
              :style="{ '--category-color': row.color }"
              tabindex="0"
              @mouseenter="hoveredCategory = index"
              @mouseleave="hoveredCategory = -1"
              @focus="hoveredCategory = index"
              @blur="hoveredCategory = -1"
            ><span class="flex min-w-0 items-center gap-2"><i class="h-2.5 w-2.5 shrink-0 rounded-sm" :style="{ backgroundColor: row.color }" /><span class="break-words text-xs leading-5" :title="row.name">{{ row.name }}</span></span><strong class="whitespace-nowrap text-right text-slate-800">{{ formatCompactCurrency(row.amount) }}</strong><em class="text-right text-xs not-italic text-slate-400">{{ row.percent }}%</em></div>
            <p v-if="!distribution.length" class="py-10 text-center text-sm text-slate-400">暂无费用构成数据</p>
          </div>
        </div>
      </section>
    </div>

    <section class="expense-panel overflow-hidden">
        <header class="expense-panel-header"><TrendingUp class="h-5 w-5 text-blue-600" /><div class="mr-auto"><h2 class="expense-section-title">{{ config.label }}月度报销趋势</h2><p class="mt-0.5 text-xs text-slate-400">{{ periodLabel }} · 每个坐标点代表一个自然月</p></div><div class="flex gap-4 text-xs text-slate-500"><span class="flex items-center gap-1.5"><i class="h-0.5 w-5 bg-blue-600" />实际报销</span><span v-if="showBenchmark" class="flex items-center gap-1.5"><i class="h-0.5 w-5 border-t border-dashed border-slate-500" />{{ benchmarkLabel }}</span></div></header>
      <div class="overflow-x-auto px-5 py-4"><svg class="h-[220px] min-w-[760px] w-full" viewBox="0 0 720 190" role="img" aria-label="月度报销趋势图"><g stroke="#e2e8f0" stroke-width="1"><line v-for="y in [30, 70, 110, 150]" :key="y" x1="10" :y1="y" x2="710" :y2="y" /></g><polyline :points="actualPoints" fill="none" stroke="#2563eb" stroke-linecap="round" stroke-linejoin="round" stroke-width="3" /><polyline v-if="showBenchmark" :points="benchmarkPoints" fill="none" stroke="#64748b" stroke-dasharray="7 6" stroke-linecap="round" stroke-width="2.25" /><g v-for="point in trend.actual" :key="point.label"><circle :cx="point.x" :cy="point.y" r="4" fill="#2563eb"><title>{{ point.label }}：{{ formatCurrency(point.value) }}</title></circle><text :x="point.x" y="176" text-anchor="middle" fill="#94a3b8" font-size="10">{{ point.label.slice(5) }}</text></g></svg></div>
      <footer class="grid border-t border-slate-100" :class="showBenchmark ? 'sm:grid-cols-3' : 'sm:grid-cols-2'"><div v-for="(item, index) in trendInsights" :key="item.label" class="px-5 py-3" :class="index ? 'border-t border-slate-100 sm:border-l sm:border-t-0' : ''"><span class="text-xs text-slate-400">{{ item.label }}</span><strong class="mt-1 block text-sm text-slate-800">{{ item.value }}</strong><small class="text-xs text-slate-400">{{ item.note }}</small></div></footer>
    </section>

    <section v-if="rankingRows.length" class="expense-panel overflow-hidden">
      <header class="expense-panel-header"><component :is="scope === 'company' ? Building2 : UsersRound" class="h-5 w-5 text-blue-600" /><div><h2 class="expense-section-title">{{ scope === "company" ? "部门费用排行" : "成员报销排行" }}</h2><p class="mt-0.5 text-xs text-slate-400">{{ periodLabel }} · 按实际报销金额排序</p></div></header>
      <ExpenseRankingChart :rows="rankingRows" :categories="ranking.categories" :entity-label="scope === 'company' ? '部门' : '成员'" />
    </section>
  </div>
</template>

<style scoped>
.expense-donut-wrap { position: relative; width: 176px; height: 176px; }
.expense-donut { display: block; width: 100%; height: 100%; overflow: visible; filter: drop-shadow(0 5px 9px rgb(37 99 235 / 8%)); }
.expense-donut-track { stroke: #e8edf4; stroke-width: 32; }
.expense-donut-segment { stroke-width: 32; cursor: pointer; transition: opacity 170ms ease, stroke-width 170ms ease, filter 170ms ease; }
.expense-donut-segment-active { stroke-width: 39; filter: drop-shadow(0 3px 4px rgb(15 23 42 / 18%)); }
.expense-donut-segment-muted { opacity: .28; }
.expense-donut-center { position: absolute; inset: 36px; display: flex; align-items: center; justify-content: center; flex-direction: column; border-radius: 50%; background: #fff; pointer-events: none; transition: transform 170ms ease, box-shadow 170ms ease; }
.expense-donut-center-active { transform: scale(1.035); box-shadow: 0 5px 18px rgb(15 23 42 / 8%); }
.expense-donut-center strong { color: #0f172a; font-size: 28px; line-height: 1; }
.expense-donut-center span { max-width: 78px; margin-top: 6px; overflow: hidden; color: #64748b; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.expense-donut-center small { margin-top: 3px; color: #94a3b8; font-size: 10px; }
.expense-composition-legend { max-height: 320px; overflow-y: auto; margin: 0 -8px; padding: 0 8px; }
.expense-composition-row { position: relative; margin: 0 -8px; padding-right: 8px; padding-left: 8px; border-radius: 6px; outline: none; transition: opacity 150ms ease, transform 150ms ease, background-color 150ms ease; }
.expense-composition-row::before { position: absolute; top: 8px; bottom: 8px; left: 0; width: 3px; background: var(--category-color); border-radius: 2px; opacity: 0; content: ""; transform: scaleY(.45); transition: opacity 150ms ease, transform 150ms ease; }
.expense-composition-row-active { z-index: 1; transform: translateX(3px); background: #f8fafc; }
.expense-composition-row-active::before { opacity: 1; transform: scaleY(1); }
.expense-composition-row-muted { opacity: .45; }
.expense-composition-row:focus-visible { box-shadow: 0 0 0 2px rgb(59 130 246 / 18%); }
@media (min-width: 768px) {
  .expense-composition-legend { overflow-x: hidden; }
  /* Keep highlighting inside the list so it cannot add scrollbar height. */
  .expense-composition-row-active { transform: none; }
}
@media (max-width: 767px) {
  .expense-composition-legend { scrollbar-width: thin; scrollbar-color: #cbd5e1 transparent; }
  .expense-composition-legend::-webkit-scrollbar { width: 4px; }
  .expense-composition-legend::-webkit-scrollbar-thumb { border-radius: 2px; background: #cbd5e1; }
}
@media (prefers-reduced-motion: reduce) {
  .expense-donut-segment,
  .expense-donut-center,
  .expense-composition-row,
  .expense-composition-row::before { transition: none; }
}
</style>
