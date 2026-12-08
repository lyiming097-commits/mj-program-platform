<script setup>
import { loginSessionPrincipalKey } from "@/features/dingTalkSessionRecovery";
import { interactionPending } from "@/useQuietRefresh";
import { computed, inject, onBeforeUnmount, onMounted, ref, watch } from "vue";
import VChart from "vue-echarts";
import { BarChart, PieChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { use } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { RotateCcw } from "@lucide/vue";
import { PresalesSelect as PlatformSelect } from "@/presalesSelects";
import { serviceApi } from "@/serviceApi";
import PresalesProjectTag from "@/components/PresalesProjectTag.vue";

use([BarChart, PieChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

const desktopTheme = inject('presalesDesktopTheme', false);
const typeText = computed(() => desktopTheme.value ? '项目类型' : '项目性质');
const props = defineProps({
  session: { type: Object, default: null },
  active: Boolean,
  monetary: Boolean,
  embedded: Boolean,
  refreshKey: { type: Number, default: 0 },
});
const emit = defineEmits(["open-project"]);
function shanghaiCalendarYear() {
  return Number(new Intl.DateTimeFormat("en", { timeZone: "Asia/Shanghai", year: "numeric" }).format(new Date()));
}
const currentYear = ref(shanghaiCalendarYear());
const year = ref(currentYear.value);
const period = ref("year");
const dateBasis = ref("project_start");
const data = ref(null), loading = ref(false), error = ref("");
const identity = computed(() => loginSessionPrincipalKey(props.session));
const periodOptions = [
  { value: "week", label: "本周" }, { value: "month", label: "本月" },
  { value: "quarter", label: "本季度" }, { value: "year", label: "本年" },
  { value: "all", label: "全部" },
];
const dateBasisOptions = [
  { value: "project_start", label: "项目按启动时间" },
  { value: "scheme_penetration", label: "项目按方案渗透节点" },
];
const yearOptions = computed(() => Array.from({ length: 7 }, (_, index) => {
  const value = currentYear.value - 3 + index;
  return { value: String(value), label: `${value} 年` };
}));
const dateBasisLabel = computed(() => dateBasisOptions.find(item => item.value === dateBasis.value)?.label || "项目按启动时间");
const trendGranularity = computed(() => ({ week: "每日", month: "每周", quarter: "每月", year: "每月", all: "每年" })[period.value]);
const dateLabel = computed(() => {
  const range = data.value?.dateRange;
  if (!range?.start) return "全部历史日期";
  if (!range.endExclusive) return "全部历史日期";
  const [yearPart, monthPart, dayPart] = range.endExclusive.split("-").map(Number);
  const endDate = new Date(Date.UTC(yearPart, monthPart - 1, dayPart - 1)).toISOString().slice(0, 10);
  return `${range.start} ~ ${endDate}`;
});
const visibleData = computed(() => data.value?.year === year.value
  && data.value?.period === period.value && data.value?.dateBasis === ({
    project_start: "actualStartDateOrLocalCreatedDate",
    scheme_penetration: "crmOpportunitySchemePenetrationAt",
  })[dateBasis.value] ? data.value : null);
const metrics = computed(() => {
  const value = visibleData.value?.metrics;
  return [
    { key: "projectCount", label: "项目总数", value: value?.projectCount, unit: "个", kind: "count" },
    { key: "totalArea", label: "项目总面积", value: value?.totalArea, unit: "㎡", kind: "area" },
    { key: "designArea", label: "设计总面积", value: value?.designArea, unit: "㎡", kind: "area" },
    ...(props.monetary ? [
      {key:"projectAmount",label:"项目总金额",value:value?.projectAmount,unit:"万元",kind:"money"},
    ] : []),
    { key: "taskCount", label: "任务总数", value: value?.taskCount, unit: "项", kind: "count" },
    { key: "taskCompletionRate", label: "任务完成率", value: value?.taskCompletionRate, unit: "%", kind: "percent" },
    { key: "workHours", label: "人员投入", value: value?.workHours, unit: "小时", kind: "hours" },
  ];
});
const natureColors = ["#2563eb", "#8b5cf6", "#0ea5b7", "#24c78a", "#f59e0b", "#64748b", "#ec4899"];
const overviewChartMetrics = { captionFontSize: 12 };
const natures = computed(() => (visibleData.value?.natureDistribution || []).map((row, index) => ({
  ...row, label: desktopTheme.value && row.label==='未填写性质' ? '项目类型' : row.label, color: natureColors[index % natureColors.length],
})));
const stageMax = computed(() => Math.max(1, ...(visibleData.value?.crmStageDistribution || []).map(row => row.projectCount)));
const nodeMax = computed(() => Math.max(1, ...(visibleData.value?.nodeProgress || []).map(row => row.enabledProjectCount)));
const workloadMax = computed(() => Math.max(1, ...(visibleData.value?.workloadRanking || []).map(row => Number(row.actualHours))));
const natureDonut = computed(() => {
  const total = natures.value.reduce((sum, row) => sum + row.projectCount, 0);
  if (!total) return "conic-gradient(#e5e7eb 0deg 360deg)";
  let end = 0;
  const stops = natures.value.map(row => {
    const start = end;
    end += row.projectCount / total * 360;
    return `${row.color} ${start}deg ${end}deg`;
  });
  return `conic-gradient(${stops.join(", ")})`;
});
const trendOption = computed(() => ({
  animationDuration: 240,
  color: ["#2463eb"],
  tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: params => {
    const item = visibleData.value?.monthlyProjectAmounts?.[params?.[0]?.dataIndex];
    if (!item) return "";
    const amount = item.amount === null ? "未维护" : `${formatTenThousands(item.amount)} 万元`;
    return `${item.label}<br/>项目金额：${amount}<br/>统计项目：${item.projectCount} 个`;
  } },
  grid: { left: 48, right: 18, top: 30, bottom: 32 },
  xAxis: { type: "category", data: (visibleData.value?.monthlyProjectAmounts || []).map(row => row.label),
    axisLine: { lineStyle: { color: "#dfe3e8" } }, axisTick: { show: false }, axisLabel: { color: "#8390a3", fontSize: overviewChartMetrics.captionFontSize, hideOverlap: true } },
  yAxis: { type: "value", minInterval: 1, name: "个", nameTextStyle: { color: "#8390a3", fontSize: overviewChartMetrics.captionFontSize },
    axisLabel: { color: "#8390a3", fontSize: overviewChartMetrics.captionFontSize }, splitLine: { lineStyle: { color: "#edf1f5" } } },
  series: [{ type: "bar", name: "项目数量", barMaxWidth: 24,
    data: (visibleData.value?.monthlyProjectAmounts || []).map(row => row.projectCount),
    itemStyle: { color: "#2463eb", borderRadius: [3, 3, 0, 0] },
    label: { show: true, position: "top", color: "#8290a5", fontSize: overviewChartMetrics.captionFontSize,
      formatter: params => { const count = visibleData.value?.monthlyProjectAmounts?.[params.dataIndex]?.projectCount || 0; return count ? `${count} 个` : ""; } },
  }],
}));

let requestSequence = 0, disposed = false, pollTimer, scopeTimer;
function restoreFiltersFromLocation() {
  const query = new URLSearchParams(window.location.search);
  const current = shanghaiCalendarYear();
  const requestedYear = Number(query.get("overviewYear"));
  year.value = Number.isInteger(requestedYear) && requestedYear >= current - 3 && requestedYear <= current + 3
    ? requestedYear : current;
  period.value = periodOptions.some(item => item.value === query.get("overviewPeriod"))
    ? query.get("overviewPeriod") : "year";
  dateBasis.value = dateBasisOptions.some(item => item.value === query.get("overviewBasis"))
    ? query.get("overviewBasis") : "project_start";
  if (period.value !== "year") year.value = current;
}
restoreFiltersFromLocation();
function writeFiltersToLocation() {
  const url = new URL(window.location.href);
  const values = {
    overviewPeriod: period.value === "year" ? "" : period.value,
    overviewYear: period.value === "year" && year.value !== currentYear.value ? String(year.value) : "",
    overviewBasis: dateBasis.value === "project_start" ? "" : dateBasis.value,
  };
  for (const [key, value] of Object.entries(values)) {
    if (!value) url.searchParams.delete(key);
    else url.searchParams.set(key, value);
  }
  window.history.replaceState(window.history.state, "", url);
}
function handleHistoryChange() { restoreFiltersFromLocation(); }
function selectPeriod(value) {
  period.value = value;
  if (value !== "year") year.value = currentYear.value;
}
watch(currentYear, (next, previous) => {
  if (year.value === previous) year.value = next;
});
watch([period, year, dateBasis], writeFiltersToLocation);
function resultForFilters(result, requestedYear, requestedPeriod, requestedDateBasis) {
  let normalized = result;
  // The first production endpoint predates period/basis filters and only
  // returns annual project-start statistics. Never reuse it for other filters.
  if (result?.period === undefined && result?.dateBasis === "actualStartDateOrLocalCreatedDate") {
    if (requestedPeriod !== "year" || requestedDateBasis !== "project_start") {
      throw new Error("当前统计服务仅支持按项目启动时间查看年度数据，请选择“本年”和“项目按启动时间”。");
    }
    normalized = {
      ...result, period: "year", periodLabel: "本年",
      monthlyProjectAmounts: result.monthlyProjectAmounts?.map(row => ({ ...row, label: `${row.month}月` })),
    };
  }
  const expectedBasis = requestedDateBasis === "scheme_penetration"
    ? "crmOpportunitySchemePenetrationAt" : "actualStartDateOrLocalCreatedDate";
  if (normalized?.year !== requestedYear || normalized?.period !== requestedPeriod
    || normalized?.dateBasis !== expectedBasis || !normalized?.metrics
    || !Array.isArray(normalized?.monthlyProjectAmounts)) {
    throw new Error("返回的统计范围与当前筛选不一致，请刷新后重试。");
  }
  return normalized;
}
async function load({ silent = false } = {}) {
  if (!props.active || disposed || (silent && (document.hidden || interactionPending()))) return;
  const sequence = ++requestSequence, requestedIdentity = identity.value, requestedYear = year.value;
  const requestedPeriod = period.value, requestedDateBasis = dateBasis.value;
  if (!silent) loading.value = true;
  error.value = "";
  try {
    const result = await serviceApi.presalesOverview({
      year: requestedYear, period: requestedPeriod, basis: requestedDateBasis,
    });
    if (disposed || sequence !== requestSequence || requestedIdentity !== identity.value
      || requestedYear !== year.value || requestedPeriod !== period.value
      || requestedDateBasis !== dateBasis.value || !props.active) return;
    window.clearTimeout(scopeTimer);
    const normalized=resultForFilters(result, requestedYear, requestedPeriod, requestedDateBasis);
    if(JSON.stringify(data.value)!==JSON.stringify(normalized))data.value=normalized;
    const expiresAt = Date.parse(result.crmScopeExpiresAt || "");
    if (result.crmScopeReady && Number.isFinite(expiresAt)) {
      scopeTimer = window.setTimeout(() => { requestSequence += 1; data.value = null; void load(); }, Math.max(0, expiresAt - Date.now()));
    }
  } catch (reason) {
    if (disposed || sequence !== requestSequence || requestedIdentity !== identity.value) return;
    error.value = reason instanceof Error ? reason.message : "数据统计加载失败";
    if(!silent||[401,403].includes(Number(reason.status))) data.value = null;
  } finally {
    if (sequence === requestSequence) { loading.value = false; schedulePoll(); }
  }
}
function schedulePoll() {
  window.clearTimeout(pollTimer);
  if (disposed || !props.active) return;
  const pending = data.value?.crmSyncing || (data.value?.crmScopeReady === false && !data.value?.crmSyncError);
  const expiry = Date.parse(data.value?.crmScopeExpiresAt || "");
  const delay = Number.isFinite(expiry) && expiry > Date.now() ? Math.min(pending ? 4000 : 30000, expiry - Date.now()) : pending ? 4000 : 30000;
  pollTimer = window.setTimeout(() => {
    if (document.hidden || loading.value) schedulePoll();
    else void load({ silent: true });
  }, delay);
}
watch([() => props.active, identity, year, period, dateBasis, () => props.refreshKey], (current, previous) => {
  if (!current[0]) {
    requestSequence += 1; loading.value = false;
    window.clearTimeout(pollTimer); window.clearTimeout(scopeTimer);
    return;
  }
  if (!previous || current[1] !== previous[1] || current[2] !== previous[2]
    || current[3] !== previous[3] || current[4] !== previous[4]) data.value = null;
  void load();
}, { immediate: true });
watch(identity, () => { requestSequence += 1; data.value = null; error.value = ""; }, { flush: "sync" });
function refreshOnFocus() { if (props.active && document.visibilityState === "visible" && !loading.value) void load({ silent: true }); }
onMounted(() => {
  window.addEventListener("focus", refreshOnFocus);
  window.addEventListener("popstate", handleHistoryChange);
  document.addEventListener("visibilitychange", refreshOnFocus);
});
onBeforeUnmount(() => {
  disposed = true; requestSequence += 1;
  window.clearTimeout(pollTimer); window.clearTimeout(scopeTimer);
  window.removeEventListener("focus", refreshOnFocus);
  window.removeEventListener("popstate", handleHistoryChange);
  document.removeEventListener("visibilitychange", refreshOnFocus);
});
function formatTenThousands(value) {
  if (value === null || value === undefined || value === "") return "—";
  const number = Number(value);
  return Number.isFinite(number) ? new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 1 }).format(number / 10000) : "—";
}
function metricValue(metric) {
  if (metric.kind === "unavailable") return metric.value === null || metric.value === undefined ? "—" : formatTenThousands(metric.value);
  if (metric.value === null || metric.value === undefined) return "—";
  if (metric.kind === "money") return formatTenThousands(metric.value);
  if (metric.kind === "hours") return Number(metric.value).toLocaleString("zh-CN", { maximumFractionDigits: 1 });
  return Number(metric.value).toLocaleString("zh-CN", { maximumFractionDigits: 1 });
}
function names(values) { return Array.isArray(values) && values.length ? values.join("、") : "未分派"; }
function startDate(row) { return row.startedAt || "—"; }
function statusSummary() {
  if (visibleData.value?.crmSyncError) return `${visibleData.value.crmSyncError}；当前只统计仍具备权限的项目。`;
  if (visibleData.value?.crmSyncing) return visibleData.value.crmScopeReady ? "CRM 正在后台更新，当前可见范围内的统计仍可查看。" : "CRM 项目正在同步，当前先显示本地项目统计。";
  return "";
}
</script>

<template>
  <div class="as-page as-presales-overview" :style="{ '--as-overview-caption-size': `${overviewChartMetrics.captionFontSize}px` }" :aria-busy="loading">
    <header class="as-overview-head">
      <div><component :is="embedded?'h2':'h1'">{{embedded?'经营概览':'数据统计'}}</component><p>项目、流程节点、任务与人员工时统计</p></div>
      <button type="button" class="as-button as-button--secondary" :disabled="loading" @click="load()"><RotateCcw />刷新</button>
    </header>

    <section class="as-overview-filters" aria-label="数据统计筛选">
      <label class="as-overview-filter"><span>年份</span><PlatformSelect :model-value="String(year)" :options="yearOptions" aria-label="统计年份" :disabled="period !== 'year'" @update:model-value="year=Number($event)" /></label>
      <label class="as-overview-filter"><span>统计周期</span><PlatformSelect :model-value="period" :options="periodOptions" aria-label="统计周期" @update:model-value="selectPeriod" /></label>
      <label class="as-overview-filter"><span>统计口径</span><PlatformSelect :model-value="dateBasis" :options="dateBasisOptions" aria-label="统计口径" @update:model-value="dateBasis=$event" /></label>
    </section>

    <div v-if="error" class="as-overview-notice is-error" role="alert"><span>{{ error }}</span><button type="button" class="as-button as-button--secondary" :disabled="loading" @click="load()">重试</button></div>
    <div v-if="statusSummary()" class="as-overview-notice" role="status">{{ statusSummary() }}</div>
    <div v-if="visibleData && visibleData.metrics.knownTotalAreaCount===undefined" class="as-overview-source-note" role="note">面积汇总尚未接入。</div>

    <section class="as-overview-metrics" aria-label="经营数据指标" :aria-busy="loading">
      <article v-for="metric in metrics" :key="metric.key" class="as-overview-metric">
        <span>{{ metric.label }}</span>
        <strong>{{ loading && !visibleData ? '…' : metricValue(metric) }}</strong>
        <small v-if="metric.unit === '万元' && metric.kind === 'money'">万元</small>
        <small v-else-if="metric.unit === '小时'">小时</small>
        <small v-else>{{ metric.unit }}</small>
      </article>
    </section>
    <p v-if="visibleData && visibleData.metrics.knownProjectAmountCount < visibleData.metrics.projectCount" class="as-overview-data-note">项目金额只累计已维护金额：{{ visibleData.metrics.knownProjectAmountCount }} / {{ visibleData.metrics.projectCount }} 个项目。</p>

    <p v-if="visibleData && visibleData.metrics.knownTotalAreaCount!==undefined" class="as-overview-data-note">面积仅累计已填写值：项目总面积 {{ visibleData.metrics.knownTotalAreaCount }} / {{ visibleData.metrics.projectCount }} 个，设计面积 {{ visibleData.metrics.knownDesignAreaCount }} / {{ visibleData.metrics.projectCount }} 个；未填写不计为零。</p>
    <div class="as-overview-grid">
      <section class="as-panel as-overview-panel" aria-labelledby="as-overview-trend-title" :aria-busy="loading">
        <header class="as-overview-panel-head"><h2 id="as-overview-trend-title">项目数量趋势</h2><span>{{ dateBasisLabel }} · {{ trendGranularity }}项目数量（个）</span></header>
        <p v-if="!visibleData" class="as-overview-chart-state" role="status">{{ loading ? '正在读取项目数量…' : '统计数据暂不可用' }}</p>
        <p v-else-if="!visibleData?.monthlyProjectAmounts?.some(row => row.projectCount)" class="as-overview-chart-state">当前统计范围暂无项目</p>
        <VChart v-else class="as-overview-chart as-overview-chart--trend" :option="trendOption" autoresize role="img" aria-label="按月统计的项目数量趋势图" />
      </section>

      <section class="as-panel as-overview-panel" aria-labelledby="as-overview-nature-title" :aria-busy="loading">
        <header class="as-overview-panel-head"><h2 id="as-overview-nature-title">{{ typeText }}分布</h2><span>统计范围内全部项目 · 按数量</span></header>
        <p v-if="!visibleData" class="as-overview-chart-state" role="status">{{ loading ? '正在读取项目类型…' : '统计数据暂不可用' }}</p>
        <p v-else-if="!natures.length" class="as-overview-chart-state">当前统计范围暂无项目类型数据</p>
        <template v-else>
          <div class="as-overview-donut-wrap"><div class="as-overview-donut" :style="{ background: natureDonut }" role="img" :aria-label="`按${typeText}统计的环形分布图`"><span>{{ visibleData.metrics.projectCount }}</span><small>项目</small></div></div>
          <ul class="as-overview-legend" :aria-label="`${typeText}图例`"><li v-for="item in natures" :key="item.label"><i :style="{ backgroundColor: item.color }"></i>{{ item.label }} <span>{{ item.projectCount }}</span></li></ul>
        </template>
      </section>

      <section class="as-panel as-overview-panel" aria-labelledby="as-overview-stage-title" :aria-busy="loading">
        <header class="as-overview-panel-head"><h2 id="as-overview-stage-title">项目流程阶段统计</h2><span>当前 CRM 阶段 · {{ visibleData?.metrics.projectCount ?? '—' }} 个项目</span></header>
        <p v-if="!visibleData" class="as-overview-chart-state" role="status">{{ loading ? '正在读取 CRM 阶段…' : '统计数据暂不可用' }}</p>
        <p v-else-if="!visibleData?.crmStageDistribution?.length" class="as-overview-chart-state">本年度暂无阶段数据</p>
        <div v-else class="as-overview-bars as-overview-bars--stages" role="list" aria-label="项目当前 CRM 阶段统计图">
          <div v-for="item in visibleData.crmStageDistribution" :key="item.label" class="as-overview-bar-row" role="listitem"><span :title="item.label">{{ item.label }}</span><div class="as-overview-bar-track" aria-hidden="true"><i class="is-stage" :style="{ width: `${item.projectCount / stageMax * 100}%` }"></i></div><strong>{{ item.projectCount }}</strong></div>
        </div>
      </section>

      <section class="as-panel as-overview-panel" aria-labelledby="as-overview-node-title" :aria-busy="loading">
        <header class="as-overview-panel-head"><h2 id="as-overview-node-title">售前流程节点进度</h2><span>各节点已完成项目数 / 已启用项目数</span></header>
        <p v-if="!visibleData" class="as-overview-chart-state" role="status">{{ loading ? '正在读取节点进度…' : '统计数据暂不可用' }}</p>
        <p v-else-if="!visibleData?.metrics.projectCount" class="as-overview-chart-state">当前统计范围暂无项目节点</p>
        <div v-else class="as-overview-bars as-overview-bars--nodes" role="list" aria-label="19 个售前流程节点完成进度图">
          <div v-for="item in visibleData.nodeProgress" :key="item.nodeKey" class="as-overview-bar-row" role="listitem"><span :title="`${item.sequence}. ${item.label}`">{{ item.sequence }}. {{ item.label }}</span><div class="as-overview-bar-track" aria-hidden="true"><i class="is-node" :style="{ width: `${item.completedCount / nodeMax * 100}%` }"></i></div><strong>{{ item.completedCount }}</strong></div>
        </div>
      </section>

      <section class="as-panel as-overview-panel" aria-labelledby="as-overview-workload-title" :aria-busy="loading">
        <header class="as-overview-panel-head"><h2 id="as-overview-workload-title">人员工作量排行</h2><span>按登记任务工时（小时） · {{ dateLabel }}</span></header>
        <p v-if="!visibleData" class="as-overview-chart-state" role="status">{{ loading ? '正在读取人员工时…' : '统计数据暂不可用' }}</p>
        <p v-else-if="!visibleData?.workloadRanking?.length" class="as-overview-chart-state">当前统计范围暂无登记工时</p>
        <div v-else class="as-overview-bars as-overview-bars--workload" role="list" aria-label="人员年度任务工时排行图">
          <div v-for="item in visibleData.workloadRanking" :key="item.userId" class="as-overview-bar-row" role="listitem"><span :title="item.name">{{ item.name }}</span><div class="as-overview-bar-track" aria-hidden="true"><i class="is-workload" :style="{ width: `${Number(item.actualHours) / workloadMax * 100}%` }"></i></div><strong>{{ item.actualHours }}</strong></div>
        </div>
      </section>

      <section class="as-panel as-overview-panel" aria-labelledby="as-overview-tasks-title" :aria-busy="loading">
        <header class="as-overview-panel-head"><h2 id="as-overview-tasks-title">任务执行情况</h2><span>统计范围内项目关联任务 · 共 {{ visibleData?.taskExecution.taskCount ?? '—' }} 项</span></header>
        <div v-if="visibleData" class="as-overview-task-status">
          <article v-for="item in visibleData.taskExecution.statuses" :key="item.key" class="as-overview-task-state">
            <span>{{ item.label }}</span><strong>{{ item.count }}</strong><small>{{ visibleData.taskExecution.taskCount ? Math.round(item.count / visibleData.taskExecution.taskCount * 100) : 0 }}%</small>
          </article>
          <article class="as-overview-task-state is-completion"><span>完成率</span><strong>{{ visibleData.taskExecution.completionRate }}%</strong><small>已完成 / 关联任务</small></article>
        </div>
        <p v-else class="as-overview-chart-state" role="status">{{ loading ? '正在读取任务状态…' : '统计数据暂不可用' }}</p>
      </section>
    </div>

    <section class="as-panel as-overview-recent" aria-labelledby="as-overview-recent-title" :aria-busy="loading">
      <header class="as-overview-panel-head"><h2 id="as-overview-recent-title">近期项目</h2><span>按当前统计口径日期倒序 · 最多显示 8 个</span></header>
      <p v-if="!visibleData" class="as-overview-chart-state" role="status">{{ loading ? '正在读取近期项目…' : '统计数据暂不可用' }}</p>
      <p v-else-if="!visibleData?.recentProjects?.length" class="as-overview-chart-state">当前统计范围暂无项目</p>
      <div v-else class="as-overview-table-scroll" tabindex="0" role="region" aria-label="近期项目表格，可横向滚动">
        <table class="as-template-table"><thead><tr><th scope="col">项目名称</th><th scope="col">客户名称</th><th scope="col">{{ typeText }}</th><th scope="col">当前节点</th><th scope="col">CRM 阶段</th><th scope="col">启动时间</th><th scope="col">金额（万元）</th><th scope="col">销售</th><th scope="col">设计</th><th scope="col">方案</th><th scope="col">操作</th></tr></thead>
          <tbody>
            <tr v-for="item in visibleData.recentProjects" :key="item.id">
              <th scope="row"><button type="button" class="as-overview-project-link" @click="emit('open-project', item.id)">{{ item.name }}</button></th>
              <td>{{ item.customer || '未填写' }}</td>
              <td>
                <div v-if="item.natures.length" class="as-overview-tags"><PresalesProjectTag v-for="nature in item.natures" :key="nature" :label="nature" /></div>
                <span v-else>未填写</span>
              </td>
              <td>{{ item.currentNode }}</td>
              <td><PresalesProjectTag v-if="item.crmStage" kind="stage" :label="item.crmStage" /><span v-else>—</span></td>
              <td>{{ startDate(item) }}</td>
              <td class="as-overview-number">{{ formatTenThousands(item.amount) }}</td>
              <td>{{ item.ownerName || '未分派' }}</td>
              <td>{{ names(item.designOwnerNames) }}</td>
              <td>{{ names(item.solutionOwnerNames) }}</td>
              <td><button type="button" class="as-overview-project-link" :aria-label="`查看项目 ${item.name}`" @click="emit('open-project', item.id)">查看</button></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.as-presales-overview { --as-overview-gap: 12px; display: grid; min-width: 0; align-content: start; gap: var(--as-overview-gap); }
.as-overview-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.as-overview-head h1, .as-overview-head h2 { margin: 0; color: var(--as-text); font-size: 20px; font-weight: 650; line-height: 1.4; }
.as-overview-head p { margin: 3px 0 0; color: var(--as-muted); font-size: 11px; line-height: 16px; }
.as-overview-head button { flex: 0 0 auto; }
.as-overview-filters { display: grid; grid-template-columns: repeat(3, minmax(145px, 220px)); gap: 10px; border: 1px solid var(--as-border); border-radius: 8px; background: var(--as-panel); padding: 12px; }
.as-overview-filter { display: grid; min-width: 0; gap: 5px; color: var(--as-muted); font-size: 10px; }
.as-overview-filter > span { padding-left: 1px; }
.as-overview-filter :deep(.platform-search-select), .as-overview-filter :deep(.platform-search-select__trigger) { min-width: 0; width: 100%; }
.as-overview-static-value { display: flex; min-height: 32px; align-items: center; overflow: hidden; border: 1px solid var(--as-border); border-radius: 5px; background: var(--as-panel); padding: 0 9px; color: var(--as-text); font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.as-overview-notice { border: 1px solid #eadfbd; border-radius: 6px; background: #fffcf4; padding: 9px 12px; color: #957b41; font-size: 11px; line-height: 1.6; }
.as-overview-notice.is-error { display: flex; justify-content: space-between; gap: 10px; border-color: #f0cccc; background: #fff7f7; color: #af5454; }
.as-overview-source-note, .as-overview-data-note { margin: 0; color: var(--as-muted); font-size: 10px; line-height: 1.5; }
.as-overview-source-note { margin-top: -5px; }
.as-overview-metrics { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 8px; }
.as-overview-metric { position: relative; display: grid; min-width: 0; min-height: 84px; align-content: start; grid-template-columns: minmax(0, 1fr) auto; gap: 6px 3px; overflow: hidden; border: 1px solid var(--as-border); border-radius: 8px; background: var(--as-panel); padding: 11px 12px; }
.as-overview-metric::after { position: absolute; right: -10px; bottom: -23px; width: 58px; height: 58px; border-radius: 50%; background: #eff5ff; content: ""; }
.as-overview-metric > :is(span, strong, small) { position: relative; z-index: 1; }
.as-overview-metric > span { grid-column: 1 / -1; overflow: hidden; color: var(--as-muted); font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.as-overview-metric > strong { min-width: 0; color: var(--as-text); font-size: clamp(19px, 2vw, 24px); font-variant-numeric: tabular-nums; font-weight: 680; line-height: 1.25; overflow-wrap: anywhere; }
.as-overview-metric > small { align-self: end; padding-bottom: 2px; color: var(--as-muted); font-size: 10px; white-space: nowrap; }
.as-overview-grid { display: grid; min-width: 0; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--as-overview-gap); }
/* The grid gap replaces the vertical spacing used by stacked shared panels. */
:global(#app .as-overview-grid > .as-overview-panel) { margin-top: 0; }
.as-overview-panel { min-width: 0; padding: 12px; }
.as-overview-panel-head { display: flex; min-height: 21px; align-items: baseline; justify-content: space-between; gap: 10px; }
.as-overview-panel-head h2 { position: relative; margin: 0; padding-left: 9px; color: var(--as-text); font-size: 13px; font-weight: 650; line-height: 1.5; }
.as-overview-panel-head h2::before { position: absolute; top: 3px; bottom: 3px; left: 0; width: 3px; border-radius: 3px; background: var(--as-primary); content: ""; }
.as-overview-panel-head > span { color: #8b97aa; font-size: var(--as-overview-caption-size); line-height: 1.4; text-align: right; }
.as-overview-chart { display: block; width: 100%; }
.as-overview-chart--trend { height: 232px; }
.as-overview-donut-wrap { display: grid; min-height: 232px; place-items: center; }
.as-overview-donut { display: grid; width: 154px; height: 154px; place-items: center; align-content: center; border-radius: 50%; position: relative; color: var(--as-text); font-variant-numeric: tabular-nums; }
.as-overview-donut::after { position: absolute; inset: 27px; border-radius: 50%; background: var(--as-panel); content: ""; }
.as-overview-donut > * { position: relative; z-index: 1; }
.as-overview-donut > span { font-size: 21px; font-weight: 680; }
.as-overview-donut > small { color: var(--as-muted); font-size: var(--as-overview-caption-size); }
.as-overview-bars { display: grid; align-content: center; gap: 7px; padding: 10px 5px 5px; }
.as-overview-bars--stages { min-height: 232px; }
.as-overview-bars--nodes { min-height: 432px; align-content: space-evenly; gap: 0; padding-top: 4px; padding-bottom: 4px; }
.as-overview-bars--workload { min-height: 232px; }
.as-overview-bar-row { display: grid; min-width: 0; grid-template-columns: minmax(75px, 118px) minmax(0, 1fr) 30px; align-items: center; gap: 8px; color: var(--as-muted); font-size: 9px; }
.as-overview-bar-row > span { overflow: hidden; text-align: right; text-overflow: ellipsis; white-space: nowrap; }
.as-overview-bar-row > strong { color: #8b97aa; font-size: 9px; font-variant-numeric: tabular-nums; font-weight: 500; }
.as-overview-bar-track { height: 9px; overflow: hidden; background: transparent; }
.as-overview-bar-track > i { display: block; height: 100%; border-radius: 0 4px 4px 0; }
.as-overview-bar-track > .is-stage { background: #7c3aed; }
.as-overview-bar-track > .is-node { background: #0891b2; }
.as-overview-bar-track > .is-workload { background: #16a34a; }
.as-overview-legend { display: flex; min-height: 21px; flex-wrap: wrap; align-items: center; justify-content: center; gap: 8px 12px; margin: 0; padding: 0; list-style: none; color: var(--as-muted); font-size: var(--as-overview-caption-size); }
.as-overview-legend li { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; }
.as-overview-legend i { width: 7px; height: 7px; border-radius: 1px; }
.as-overview-legend span { color: #8b97aa; }
.as-overview-chart-state { display: grid; min-height: 210px; place-items: center; margin: 0; color: var(--as-muted); font-size: 11px; }
.as-overview-task-status { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; padding-top: 7px; }
.as-overview-task-state { display: grid; min-width: 0; min-height: 57px; grid-template-columns: minmax(0, 1fr) auto; align-content: center; gap: 2px 5px; border: 1px solid var(--as-border); border-radius: 6px; background: #fbfcfe; padding: 7px 9px; }
.as-overview-task-state > span { overflow: hidden; color: var(--as-muted); font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }
.as-overview-task-state > strong { grid-row: span 2; align-self: center; color: var(--as-text); font-size: 19px; font-variant-numeric: tabular-nums; line-height: 1.2; }
.as-overview-task-state > small { color: #94a0b2; font-size: 9px; }
.as-overview-task-state.is-completion > strong { color: #16a34a; }
.as-overview-recent { padding: 12px; }
.as-overview-table-scroll { max-width: 100%; overflow: auto; margin-top: 8px; overscroll-behavior-x: contain; scrollbar-width: thin; }
.as-overview-table-scroll table { min-width: 1120px; width: 100%; }
.as-overview-table-scroll :is(th, td) { max-width: 180px; padding: 9px 10px; vertical-align: middle; }
.as-overview-tags { display: flex; flex-wrap: wrap; gap: 4px; }
.as-overview-number { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.as-overview-project-link { max-width: 200px; overflow: hidden; border: 0; background: transparent; padding: 2px 0; color: var(--as-primary); text-align: left; text-overflow: ellipsis; white-space: nowrap; }
.as-overview-project-link:focus-visible { outline: 2px solid var(--as-primary); outline-offset: 2px; }
@media (max-width: 1180px) {
  .as-overview-metrics { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .as-overview-filters { grid-template-columns: repeat(3, minmax(130px, 1fr)); }
  .as-overview-panel-head { flex-wrap: wrap; }
}
@media (max-width: 900px) {
  .as-overview-grid { grid-template-columns: minmax(0, 1fr); }
  .as-overview-filters { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
</style>
