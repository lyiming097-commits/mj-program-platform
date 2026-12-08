<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { loadCrmDashboard } from './crm-api_web.js';
import CrmDashboardRow from './CrmDashboardRow_web.vue';
import CrmDashboardProductYears from './CrmDashboardProductYears_web.vue';
import CrmWorkbenchPersonalTree from './CrmWorkbenchPersonalTree_web.vue';

const ANNUAL_TABS = [
  { id: 'companySummary', label: '公司概览' },
  { id: 'salesSummary', label: '销售概览' },
  { id: 'contract', label: '合同' },
  { id: 'invoice', label: '开票' },
  { id: 'receipt', label: '收款' },
  { id: 'delivery', label: '发货' },
];

const FINANCE_PANELS = [
  { id: 'salesPerformance', name: '销售业绩', min: 296, width: 480, weight: 29 },
  { id: 'funnel', name: '销售漏斗', min: 244, width: 320, weight: 15 },
  { id: 'salesExpense', name: '销售费用', min: 320, width: 408, weight: 22 },
  { id: 'commission', name: '提成计算', min: 352, width: 500, weight: 34 },
];
const ACTIVITY_PANELS = [
  { id: 'productContribution', name: '产品分布', min: 320, width: 450, weight: 29 },
  { id: 'channelExpansion', name: '渠道拓展', min: 320, width: 430, weight: 29 },
  { id: 'salesVisit', name: '拜访与奖励', min: 385, width: 590, weight: 42 },
];
const WIDGETS = [...FINANCE_PANELS, ...ACTIVITY_PANELS];
const DENSITY = { compact: 0.9, standard: 1, large: 1.16 };

const DEFAULT_FUNNEL_STAGES = ['中标待签', '待审合同'];
const HIDDEN_FUNNEL_STAGES = new Set(['已签合同']);

const dashboard = ref(null);
const previousDashboard = ref(null);
const loading = ref(true);
const refreshing = ref(false);
const compareLoading = ref(false);
const loadError = ref('');
const requestVersion = ref(0);
const activeAnnualTab = ref('companySummary');
const activeVisitMode = ref('visits');
const activeChartMonth = ref('');
const selectedFunnelStages = ref(new Set());
const expandedProducts = ref([]);
const expandedChannels = ref([]);
const expandedExpenses = ref([]);
const channelsOpen = ref(true);
const yearCompare = ref({});
const customizeOpen = ref(false);
const visibleWidgetIds = ref(new Set(WIDGETS.map(item => item.id)));
const density = ref('standard');
const adaptive = ref(true);
const weights = ref({});
const departmentId = ref('');
const personId = ref('');
const scopeMode = ref('');
const scopeId = ref('');
const financePanels = computed(() => FINANCE_PANELS.filter(panel => widgetVisible(panel.id)));
const activityPanels = computed(() => ACTIVITY_PANELS.filter(panel => widgetVisible(panel.id)));
const directory = computed(() => dashboard.value?.scopeDirectory);
const scopedDepartment = computed(() => directory.value?.departments?.find(item => item.id === departmentId.value));
const members = computed(() => (directory.value?.people || []).filter(
  item => !scopedDepartment.value || scopedDepartment.value.userIds.includes(item.id),
));
const selectionParams = computed(() => scopeMode.value ? { mode: scopeMode.value, scopeId: scopeId.value } : {});
const scopedModes = computed(() => [
  ...(directory.value?.companyAllowed || !directory.value ? [{ id: 'company', name: '公司', disabled: !directory.value }] : []),
  { id: 'department', name: '部门', disabled: !directory.value?.departments?.length },
  { id: 'person', name: '个人', disabled: !directory.value?.people?.length },
]);

const beijingNow = new Date(new Date().toLocaleString('en-US', { timeZone: 'Asia/Shanghai' }));
const beijingYear = beijingNow.getFullYear();
const yearFromUrl = Number(new URLSearchParams(window.location.search).get('dashboardYear'));
const selectedYear = ref(
  Number.isInteger(yearFromUrl) && yearFromUrl >= 2000 && yearFromUrl <= 2100
    ? yearFromUrl
    : beijingYear,
);

const availableYears = computed(() => {
  const values = Array.isArray(dashboard.value?.availableYears)
    ? dashboard.value.availableYears.map(Number).filter(Number.isFinite)
    : [];
  if (!values.includes(selectedYear.value)) values.push(selectedYear.value);
  return [...new Set(values)].sort((left, right) => right - left);
});
const annual = computed(() => dashboard.value?.annualPerformance || {});
const funnel = computed(() => dashboard.value?.funnel || { stages: [] });
const channels = computed(() => dashboard.value?.channels || { rows: [] });
const visits = computed(() => dashboard.value?.visits || {});
const products = computed(() => dashboard.value?.products || { rows: [] });
const periodExpenses = computed(() => dashboard.value?.periodExpenses || { rows: [] });
const salesExpenses = computed(() => dashboard.value?.salesExpenses || { rows: [] });
const commission = computed(() => dashboard.value?.commission || {});

function asNumber(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}

function formatNumber(value, maximumFractionDigits = 0) {
  return new Intl.NumberFormat('zh-CN', { maximumFractionDigits }).format(asNumber(value));
}

function formatMoney(value) {
  if (value === null || value === undefined || value === '') return '--';
  const amount = asNumber(value);
  const absolute = Math.abs(amount);
  if (absolute >= 100000000) return `${(amount / 100000000).toFixed(1)}亿`;
  if (absolute >= 10000) {
    const digits = absolute >= 1000000 ? 0 : 1;
    return `${(amount / 10000).toFixed(digits)}万`;
  }
  return `${new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 0 }).format(amount)}元`;
}

function formatPercent(value) {
  return `${asNumber(value).toFixed(1)}%`;
}

function formatGeneratedAt(value) {
  if (!value) return '-';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return String(value);
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(parsed);
}

function updateYearInUrl() {
  const url = new URL(window.location.href);
  if (selectedYear.value === beijingYear) url.searchParams.delete('dashboardYear');
  else url.searchParams.set('dashboardYear', String(selectedYear.value));
  window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`);
}

function initializeSelections(payload) {
  const stageRows = visibleFunnelRows(payload?.funnel?.stages);
  const availableStages = new Set(stageRows.map(row => row.stage));
  const retainedStages = [...selectedFunnelStages.value].filter(stage => availableStages.has(stage));
  if (!retainedStages.length) {
    const defaults = DEFAULT_FUNNEL_STAGES.filter(stage => availableStages.has(stage));
    const fallback = stageRows.find(row => asNumber(row.amount) > 0)?.stage
      || stageRows[0]?.stage;
    selectedFunnelStages.value = new Set(defaults.length ? defaults : (fallback ? [fallback] : []));
  } else if (retainedStages.length !== selectedFunnelStages.value.size) {
    selectedFunnelStages.value = new Set(retainedStages);
  }
}

async function loadDashboard({ manual = false } = {}) {
  const version = requestVersion.value + 1;
  requestVersion.value = version;
  loadError.value = '';
  compareLoading.value = false;
  previousDashboard.value = null;
  yearCompare.value = {};
  if (dashboard.value) refreshing.value = true;
  else loading.value = true;
  try {
    const payload = await loadCrmDashboard({
      year: selectedYear.value,
      ...selectionParams.value,
      ...(manual ? { refreshAt: Date.now() } : {}),
    });
    if (version !== requestVersion.value) return;
    dashboard.value = payload || null;
    if (Number(payload?.year)) selectedYear.value = Number(payload.year);
    initializeSelections(payload);
    updateYearInUrl();
  } catch (error) {
    if (version !== requestVersion.value) return;
    loadError.value = error?.message || '数据看板加载失败';
  } finally {
    if (version === requestVersion.value) {
      loading.value = false;
      refreshing.value = false;
    }
  }
}

function changeScope(mode, id = '') {
  scopeMode.value = mode;
  scopeId.value = id;
  loadDashboard();
}

function changeDepartment() {
  personId.value = '';
  changeScope(departmentId.value ? 'department' : '', departmentId.value);
}

function changePerson() {
  if (personId.value) changeScope('person', personId.value);
  else changeDepartment();
}

function selectVisitMode(mode) {
  if (mode === 'company') {
    departmentId.value = '';
    personId.value = '';
    changeScope('company');
  } else if (mode === 'department' && directory.value?.departments?.length) {
    departmentId.value ||= directory.value.departments[0].id;
    changeDepartment();
  } else if (mode === 'person' && members.value.length) {
    personId.value ||= members.value.find(item => item.id === directory.value.actorId)?.id || members.value[0].id;
    changePerson();
  }
}

function handleYearChange() {
  activeChartMonth.value = '';
  updateYearInUrl();
  loadDashboard();
}

async function toggleYearCompare(widgetId, checked) {
  yearCompare.value = { ...yearCompare.value, [widgetId]: checked };
  if (!checked || previousDashboard.value || compareLoading.value) return;
  const version = requestVersion.value;
  compareLoading.value = true;
  try {
    const result = await loadCrmDashboard({ year: selectedYear.value - 1, ...selectionParams.value });
    if (version === requestVersion.value) previousDashboard.value = result;
  } catch (error) {
    if (version === requestVersion.value) {
      yearCompare.value = {};
      loadError.value = error?.message || '年度对比数据加载失败';
    }
  } finally {
    if (version === requestVersion.value) compareLoading.value = false;
  }
}

function widgetVisible(widgetId) {
  return visibleWidgetIds.value.has(widgetId);
}

function toggleWidget(widgetId) {
  const next = new Set(visibleWidgetIds.value);
  if (next.has(widgetId)) next.delete(widgetId);
  else next.add(widgetId);
  visibleWidgetIds.value = next;
}

function updateWeights(changes) {
  weights.value = { ...weights.value, ...changes };
}

watch(() => directory.value?.actorId, actorId => {
  if (!actorId) return;
  try {
    const saved = JSON.parse(localStorage.getItem('crm-dashboard-layout:' + actorId));
    density.value = Object.hasOwn(DENSITY, saved?.density) ? saved.density : 'standard';
    adaptive.value = saved?.adaptive !== false;
    weights.value = Object.fromEntries(WIDGETS.flatMap(({ id }) => {
      const weight = saved?.weights?.[id];
      return Number.isFinite(weight) && weight > 0 ? [[id, weight]] : [];
    }));
  } catch {}
});

watch([density, adaptive, weights], () => {
  const actorId = directory.value?.actorId;
  if (!actorId) return;
  try {
    localStorage.setItem('crm-dashboard-layout:' + actorId, JSON.stringify({
      density: density.value, adaptive: adaptive.value, weights: weights.value,
    }));
  } catch {}
});

function barWidth(value, rows, key = 'amount') {
  const maximum = Math.max(...rows.map(row => asNumber(row[key])), 1);
  const current = asNumber(value);
  if (current <= 0) return '0%';
  return `${Math.max(0.6, current / maximum * 100).toFixed(2)}%`;
}

function visibleFunnelRows(rows) {
  return (Array.isArray(rows) ? rows : []).filter(row => !HIDDEN_FUNNEL_STAGES.has(row.stage));
}

const funnelRows = computed(() => visibleFunnelRows(funnel.value?.stages));
const selectedFunnelAmount = computed(() => funnelRows.value.reduce(
  (sum, row) => selectedFunnelStages.value.has(row.stage) ? sum + asNumber(row.amount) : sum,
  0,
));

const annualTable = computed(() => {
  const data = annual.value;
  const tab = activeAnnualTab.value;
  const signed = asNumber(data.signedProjectAmount);
  const pipeline = selectedFunnelAmount.value;
  const contract = asNumber(data.contractLedgerAmount);
  const issued = asNumber(data.issuedInvoiceAmount);
  const pendingInvoice = Math.max(asNumber(data.pendingInvoiceAmount), contract - issued, 0);
  const payment = asNumber(data.paymentAmount);
  const pendingPayment = Math.max(contract - payment, 0);
  if (tab === 'companySummary' || tab === 'salesSummary') {
    const expenseSource = tab === 'companySummary' ? periodExpenses.value : salesExpenses.value;
    const expense = asNumber(expenseSource.totalAmount);
    const expenseValue = expenseSource.available === false
      ? '--'
      : formatMoney(expense ? -expense : 0);
    return {
      columns: ['金额', '毛利润', '毛利率'],
      rows: [
        { name: '已签合同', amount: signed, cells: [formatMoney(signed), '--', '--'] },
        { name: '销售漏斗', amount: pipeline, cells: [formatMoney(pipeline), '--', '--'] },
        { name: tab === 'companySummary' ? '期间费用' : '销售费用', amount: 0, tone: 'negative', cells: [expenseValue, '--', '--'] },
        { name: '毛利差异调整', amount: 0, tone: 'negative', cells: ['--', '--', '--'] },
      ],
      total: { name: '合计', amount: signed + pipeline, cells: [formatMoney(signed + pipeline), '--', '--'] },
    };
  }
  if (tab === 'contract') {
    return {
      columns: ['金额', '毛利润', '毛利率'],
      rows: [{ name: '当期签订合同金额', amount: contract, cells: [formatMoney(contract), '--', '--'] }],
      total: { name: '合计', amount: contract, cells: [formatMoney(contract), '--', '--'] },
    };
  }
  if (tab === 'invoice') {
    return {
      columns: ['金额', '应完成总额', '占应完成总额'],
      rows: [
        { name: '前期未开票金额', amount: null, cells: ['--', formatMoney(contract), '--'] },
        { name: '当期需开票金额', amount: contract, cells: [formatMoney(contract), formatMoney(contract), formatPercent(contract ? 100 : 0)] },
        { name: '当期已开票金额', amount: issued, cells: [formatMoney(issued), formatMoney(contract), formatPercent(contract ? issued / contract * 100 : 0)] },
        { name: '当期未开票金额', amount: pendingInvoice, cells: [formatMoney(pendingInvoice), formatMoney(contract), formatPercent(contract ? pendingInvoice / contract * 100 : 0)] },
      ],
      total: { name: '合计应开票金额', amount: contract, cells: [formatMoney(contract), formatMoney(contract), formatPercent(contract ? 100 : 0)] },
    };
  }
  if (tab === 'receipt') {
    return {
      columns: ['金额', '应完成总额', '占应完成总额'],
      rows: [
        { name: '前期未收款金额', amount: null, cells: ['--', formatMoney(contract), '--'] },
        { name: '当期需收款金额', amount: contract, cells: [formatMoney(contract), formatMoney(contract), formatPercent(contract ? 100 : 0)] },
        { name: '当期已收款金额', amount: payment, cells: [formatMoney(payment), formatMoney(contract), formatPercent(contract ? payment / contract * 100 : 0)] },
        { name: '当期未收款金额', amount: pendingPayment, cells: [formatMoney(pendingPayment), formatMoney(contract), formatPercent(contract ? pendingPayment / contract * 100 : 0)] },
      ],
      total: { name: '合计应收款金额', amount: contract, cells: [formatMoney(contract), formatMoney(contract), formatPercent(contract ? 100 : 0)] },
    };
  }
  const contractCount = asNumber(data.contractLedgerCount);
  const shipmentCount = asNumber(data.shipmentCount);
  return {
    columns: ['数量', '发货口径', '完成情况'],
    rows: [
      { name: '待发货合同', amount: Math.max(contractCount - shipmentCount, 0), cells: [`${formatNumber(Math.max(contractCount - shipmentCount, 0))}份`, '按合同统计', '--'] },
      { name: '发货流水', amount: shipmentCount, cells: [`${formatNumber(shipmentCount)}笔`, '已登记流水', '--'] },
      { name: '已发产品数量', amount: asNumber(data.shipmentQuantity), cells: [`${formatNumber(data.shipmentQuantity, 2)}件`, '按产品数量', '--'] },
    ],
    total: { name: '发货数据合计', amount: shipmentCount, cells: [`${formatNumber(shipmentCount)}笔`, `${formatNumber(data.shipmentQuantity, 2)}件`, '--'] },
  };
});

const annualMaximum = computed(() => Math.max(
  ...annualTable.value.rows.map(row => asNumber(row.amount)),
  asNumber(annualTable.value.total?.amount),
  1,
));

function annualBarWidth(amount) {
  if (!asNumber(amount)) return '0%';
  return `${Math.max(0.6, asNumber(amount) / annualMaximum.value * 100).toFixed(2)}%`;
}

function toggleFunnelStage(stage) {
  const next = new Set(selectedFunnelStages.value);
  if (next.has(stage)) next.delete(stage);
  else next.add(stage);
  selectedFunnelStages.value = next;
}

function productTree(source) {
  return source?.tree || (source?.rows || []).map(row => ({
    id: row.name, name: row.name, amount: row.amount,
    share: source.totalAmount ? row.amount / source.totalAmount * 100 : null,
    children: (row.details || []).map(detail => ({
      ...detail, id: row.name + '/' + detail.name, share: row.amount ? detail.amount / row.amount * 100 : null,
    })),
  }));
}

function expenseTree(source) {
  if (Array.isArray(source?.tree)) return source.tree;
  const rows = source?.rows || [];
  const total = rows.reduce((sum, row) => sum + Math.abs(row.amount), 0);
  return rows.map(row => ({ ...row, id: row.name, share: total ? Math.abs(row.amount) / total * 100 : null }));
}

const channelRows = computed(() => channels.value.tree || (channels.value.rows || []).map(row => ({
  ...row, id: row.name, share: channels.value.totalCustomers ? row.count / channels.value.totalCustomers * 100 : null,
})));
const visitColors = ['#0f937e', '#437be8', '#eaa21e', '#8655d4', '#db6387', '#567997'];
const visitColor = index => visitColors[index % visitColors.length];
const hasVisitComparison = computed(() => Boolean(visits.value.monthlyComparison?.length));
const visitSeries = computed(() => hasVisitComparison.value ? visits.value.monthlyComparison : [{
  year: dashboard.value?.year, months: visits.value.monthly || [],
}]);
const visitMonths = computed(() => (visitSeries.value[0]?.months || []).filter(
  item => selectedYear.value !== beijingYear || item.month <= beijingNow.getMonth() + 1,
));
const visitField = computed(() => activeVisitMode.value === 'reward' ? 'reward' : 'count');
const visitUnit = computed(() => activeVisitMode.value === 'reward' ? '元' :
  hasVisitComparison.value && dashboard.value?.scope?.mode !== 'person' ? '次/人' : '次');
const visitMaximum = computed(() => Math.max(1, ...visitSeries.value.flatMap(series => (
  series.months.map(item => asNumber(item[visitField.value]))
))));
const selectedMonth = computed(() => activeChartMonth.value || visitMonths.value.at(-1)?.month);

function visitValue(series, month) {
  return series.months.find(item => item.month === month)?.[visitField.value];
}

function visitValueText(value, series) {
  if (value == null) return '';
  if (activeVisitMode.value === 'reward') return formatMoney(value);
  return formatNumber(value, 2) + (series.unit || visitUnit.value);
}

function compareMetric(widgetId, source) {
  if (!source) return 0;
  if (widgetId === 'salesPerformance') {
    return asNumber(source.annualPerformance?.signedProjectAmount) + asNumber(source.annualPerformance?.pipelineAmount);
  }
  if (widgetId === 'funnel') return asNumber(source.funnel?.totalAmount);
  if (widgetId === 'channelExpansion') return asNumber(source.channels?.totalCustomers);
  if (widgetId === 'salesVisit') return asNumber(source.visits?.total);
  if (widgetId === 'productContribution') return asNumber(source.products?.totalAmount);
  if (widgetId === 'periodExpense') return asNumber(source.periodExpenses?.totalAmount);
  if (widgetId === 'salesExpense') return asNumber(source.salesExpenses?.totalAmount);
  return 0;
}

function compareSummary(widgetId) {
  if (!yearCompare.value[widgetId] || !previousDashboard.value) return null;
  const current = compareMetric(widgetId, dashboard.value);
  const previous = compareMetric(widgetId, previousDashboard.value);
  const delta = current - previous;
  const rate = previous ? delta / previous * 100 : null;
  const countWidget = ['channelExpansion', 'salesVisit'].includes(widgetId);
  const formatter = countWidget
    ? value => formatNumber(value)
    : value => formatMoney(value);
  return {
    current: formatter(current),
    previous: formatter(previous),
    delta: countWidget ? formatNumber(delta) : formatMoney(delta),
    rate: rate === null ? '--' : formatPercent(rate),
    tone: delta > 0 ? 'up' : delta < 0 ? 'down' : '',
  };
}

onMounted(() => loadDashboard());
</script>

<template>
  <div class="prototype-dashboard-page min-h-0 flex-1" data-testid="crm.dashboard.page">
    <div class="prototype-dashboard-shell">
      <header class="prototype-dashboard-head">
        <div class="prototype-dashboard-title">
          <h1>数据看板</h1>
          <span>{{ dashboard?.scope?.label || '当前账号可见范围' }}，数据更新 {{ formatGeneratedAt(dashboard?.generatedAt) }}</span>
        </div>
        <div class="dashboard-scope-fields" aria-label="数据看板部门与成员">
          <select v-model="departmentId" aria-label="看板部门" :disabled="loading || !directory?.departments?.length" @change="changeDepartment">
            <option value="">{{ directory && !directory.companyAllowed ? '当前可见部门' : '全部部门' }}</option>
            <option v-for="department in directory?.departments" :key="department.id" :value="department.id">{{ department.name }}</option>
          </select>
          <select v-model="personId" aria-label="看板人员" :disabled="loading || !members.length" @change="changePerson">
            <option value="">全部成员</option>
            <option v-for="member in members" :key="member.id" :value="member.id">{{ member.name }}</option>
          </select>
        </div>
        <div class="prototype-dashboard-actions">
          <button
            type="button"
            class="prototype-dashboard-button is-secondary"
            :disabled="loading || refreshing"
            @click="loadDashboard({ manual: true })"
          >
            {{ refreshing ? '刷新中' : '刷新数据' }}
          </button>
          <button type="button" class="prototype-dashboard-button" @click="customizeOpen = !customizeOpen">
            看板定制
          </button>
          <div v-if="customizeOpen" class="prototype-dashboard-customize" role="dialog" aria-label="看板定制">
            <div class="prototype-dashboard-customize-head">
              <strong>看板定制</strong>
              <button type="button" @click="customizeOpen = false">关闭</button>
            </div>
            <label class="prototype-dashboard-customize-field">
              <span>统计年份</span>
              <select v-model.number="selectedYear" @change="handleYearChange">
                <option v-for="year in availableYears" :key="year" :value="year">{{ year }}年</option>
              </select>
            </label>
            <div class="dashboard-layout-controls">
              <label class="prototype-dashboard-customize-field">
                <span>窗口大小</span>
                <select v-model="density"><option value="compact">紧凑</option><option value="standard">标准</option><option value="large">宽松</option></select>
              </label>
              <label class="prototype-dashboard-toggle"><input v-model="adaptive" type="checkbox">自适应</label>
            </div>
            <div class="prototype-dashboard-customize-list">
              <label v-for="widget in WIDGETS" :key="widget.id">
                <input type="checkbox" :checked="widgetVisible(widget.id)" @change="toggleWidget(widget.id)">
                <span>{{ widget.name }}</span>
              </label>
            </div>
          </div>
        </div>
      </header>

      <div class="prototype-dashboard-content">
        <div v-if="loadError" class="prototype-dashboard-error" role="alert">
          <span>{{ loadError }}</span>
          <button type="button" @click="loadDashboard({ manual: true })">重新加载</button>
        </div>
        <div v-if="loading && !dashboard" class="prototype-dashboard-loading" role="status">正在加载数据看板</div>

        <div v-else-if="dashboard" class="prototype-dashboard-grid">
          <CrmDashboardRow :panels="financePanels" label="销售与财务四窗" :weights="weights" :scale="DENSITY[density]" :adaptive="adaptive" @resize="updateWeights">
            <template #salesPerformance>
              <section class="prototype-dashboard-widget" data-dashboard-widget="salesPerformance">
                <div class="prototype-dashboard-widget-scroll">
                  <div class="prototype-dashboard-widget-inner">
                    <div class="prototype-dashboard-widget-head">
                      <div class="prototype-dashboard-widget-title">
                        <h2>销售业绩</h2>
                        <span>{{ activeAnnualTab === 'companySummary' ? '公司汇总' : dashboard.scope?.label }}</span>
                      </div>
                      <div class="prototype-dashboard-control-bar">
                        <div class="prototype-dashboard-tabs" role="tablist" aria-label="年度业绩视图">
                          <button
                            v-for="tab in ANNUAL_TABS"
                            :key="tab.id"
                            type="button"
                            role="tab"
                            :aria-selected="activeAnnualTab === tab.id"
                            :class="{ 'is-active': activeAnnualTab === tab.id }"
                            @click="activeAnnualTab = tab.id"
                          >{{ tab.label }}</button>
                        </div>
                        <label class="prototype-dashboard-toggle">
                          <input
                            type="checkbox"
                            :checked="Boolean(yearCompare.salesPerformance)"
                            @change="toggleYearCompare('salesPerformance', $event.target.checked)"
                          >
                          <span>年度对比</span>
                        </label>
                        <span class="prototype-dashboard-scope-chip">{{ dashboard.scope?.label || '当前范围' }}</span>
                      </div>
                    </div>
                    <div class="prototype-dashboard-widget-body">
                      <div v-if="compareSummary('salesPerformance')" class="prototype-dashboard-compare-strip">
                        <div><span>{{ selectedYear }}年</span><strong>{{ compareSummary('salesPerformance').current }}</strong></div>
                        <div><span>{{ selectedYear - 1 }}年</span><strong>{{ compareSummary('salesPerformance').previous }}</strong></div>
                        <div :class="`is-${compareSummary('salesPerformance').tone}`"><span>增减额</span><strong>{{ compareSummary('salesPerformance').delta }}</strong></div>
                        <div :class="`is-${compareSummary('salesPerformance').tone}`"><span>同比</span><strong>{{ compareSummary('salesPerformance').rate }}</strong></div>
                      </div>
                      <div class="prototype-dashboard-sales-matrix">
                        <div class="prototype-dashboard-sales-head">
                          <span>类型</span><span></span>
                          <span v-for="column in annualTable.columns" :key="column">{{ column }}</span>
                        </div>
                        <div
                          v-for="row in annualTable.rows"
                          :key="row.name"
                          class="prototype-dashboard-sales-row"
                          :class="row.tone ? `is-${row.tone}` : ''"
                        >
                          <span class="prototype-dashboard-sales-name">{{ row.name }}</span>
                          <div class="prototype-dashboard-bar-track"><div class="prototype-dashboard-bar-fill is-green" :style="{ width: annualBarWidth(row.amount) }" /></div>
                          <strong v-for="(cell, index) in row.cells" :key="index" class="prototype-dashboard-sales-value">{{ cell }}</strong>
                        </div>
                        <div class="prototype-dashboard-sales-row is-total">
                          <span class="prototype-dashboard-sales-name">{{ annualTable.total.name }}</span>
                          <div class="prototype-dashboard-bar-track"><div class="prototype-dashboard-bar-fill is-green" style="width:100%" /></div>
                          <strong v-for="(cell, index) in annualTable.total.cells" :key="index" class="prototype-dashboard-sales-value">{{ cell }}</strong>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            </template>
            <template #funnel>
              <section class="prototype-dashboard-widget" data-dashboard-widget="funnel">
                <div class="prototype-dashboard-widget-scroll">
                  <div class="prototype-dashboard-widget-inner">
                    <div class="prototype-dashboard-widget-head">
                      <div class="prototype-dashboard-widget-title"><h2>销售漏斗</h2><span>勾选阶段后显示选中汇总金额</span></div>
                      <div class="prototype-dashboard-widget-head-actions">
                        <label class="prototype-dashboard-toggle">
                          <input type="checkbox" :checked="Boolean(yearCompare.funnel)" @change="toggleYearCompare('funnel', $event.target.checked)">
                          <span>年度对比</span>
                        </label>
                        <span class="prototype-dashboard-scope-chip">{{ dashboard.scope?.label || '当前范围' }}</span>
                      </div>
                    </div>
                    <div class="prototype-dashboard-widget-body">
                      <div v-if="compareSummary('funnel')" class="prototype-dashboard-compare-strip">
                        <div><span>{{ selectedYear }}年</span><strong>{{ compareSummary('funnel').current }}</strong></div>
                        <div><span>{{ selectedYear - 1 }}年</span><strong>{{ compareSummary('funnel').previous }}</strong></div>
                        <div :class="`is-${compareSummary('funnel').tone}`"><span>增减额</span><strong>{{ compareSummary('funnel').delta }}</strong></div>
                        <div :class="`is-${compareSummary('funnel').tone}`"><span>同比</span><strong>{{ compareSummary('funnel').rate }}</strong></div>
                      </div>
                      <div v-if="funnelRows.length" class="prototype-dashboard-funnel-list">
                        <label v-for="row in funnelRows" :key="row.stage" class="prototype-dashboard-funnel-row">
                          <input type="checkbox" :checked="selectedFunnelStages.has(row.stage)" @change="toggleFunnelStage(row.stage)">
                          <span class="prototype-dashboard-funnel-name">{{ row.stage }}</span>
                          <div class="prototype-dashboard-bar-track"><div class="prototype-dashboard-bar-fill is-violet" :style="{ width: barWidth(row.amount, funnelRows) }" /></div>
                          <strong>{{ formatMoney(row.amount) }}</strong>
                        </label>
                      </div>
                      <div v-else class="prototype-dashboard-empty">暂无销售漏斗数据</div>
                      <div class="prototype-dashboard-funnel-total"><span>已选阶段汇总金额</span><strong>{{ formatMoney(selectedFunnelAmount) }}</strong></div>
                    </div>
                  </div>
                </div>
              </section>
            </template>
            <template #salesExpense>
              <section class="prototype-dashboard-widget" data-dashboard-widget="salesExpense">
                <header class="prototype-dashboard-widget-head">
                  <div class="prototype-dashboard-widget-title"><h2>销售费用</h2><span>{{ selectedYear }}年</span></div>
                  <div class="prototype-dashboard-widget-head-actions">
                    <label class="prototype-dashboard-toggle">
                      <input type="checkbox" :checked="Boolean(yearCompare.salesExpense)" @change="toggleYearCompare('salesExpense', $event.target.checked)">年度对比
                    </label>
                    <span class="prototype-dashboard-scope-chip">{{ dashboard.scope?.label }}</span>
                  </div>
                </header>
                <div class="prototype-dashboard-widget-body dashboard-tree-body">
                  <CrmWorkbenchPersonalTree v-model:expanded="expandedExpenses" kind="expenses"
                    :rows="expenseTree(salesExpenses)" :previous-rows="expenseTree(previousDashboard?.salesExpenses)"
                    :compare="Boolean(yearCompare.salesExpense && previousDashboard)" :previous-period="`${selectedYear - 1}年`" />
                  <div v-if="salesExpenses.rows?.length" class="dashboard-expense-total"><strong>合计</strong><strong>{{ formatMoney(salesExpenses.totalAmount) }}</strong><span>{{ salesExpenses.recordCount }}笔</span></div>
                  <p v-else class="prototype-dashboard-empty">暂无销售费用数据</p>
                </div>
              </section>
            </template>
            <template #commission>
              <section class="prototype-dashboard-widget is-commission" data-dashboard-widget="commission">
                <div class="prototype-dashboard-widget-scroll"><div class="prototype-dashboard-widget-inner is-commission">
                  <div class="prototype-dashboard-widget-head"><div class="prototype-dashboard-widget-title"><h2>提成计算</h2><span>按公司、部门、个人口径查看正式提成明细</span></div><span class="prototype-dashboard-scope-chip">{{ dashboard.scope?.label || '当前范围' }}</span></div>
                  <div class="prototype-dashboard-widget-body">
                    <p class="dashboard-commission-note">{{ commission.message || '当前 CRM 尚无已确认的提成规则与结算数据源' }}</p>
                    <div class="prototype-dashboard-table-wrap">
                      <table class="prototype-dashboard-table prototype-dashboard-commission-table"><thead><tr><th rowspan="2">人员</th><th colspan="4">合同与回款</th><th colspan="6" class="is-commission-group">到款订单提成</th></tr><tr><th>订单金额</th><th>已收款</th><th>未收款</th><th>利润合计</th><th>销售额提成</th><th>自有产品A1金额</th><th>A1产品提成</th><th>利润提成</th><th>其他奖扣</th><th>提成合计</th></tr></thead><tbody><tr><td colspan="11"></td></tr></tbody></table>
                    </div>
                  </div>
                </div></div>
              </section>
            </template>
          </CrmDashboardRow>
          <CrmDashboardRow :panels="activityPanels" label="产品、渠道与拜访三窗" :weights="weights" :scale="DENSITY[density]" :adaptive="adaptive" @resize="updateWeights">
            <template #productContribution>
              <CrmDashboardProductYears :year="selectedYear" :scope="dashboard.scope" :available-years="availableYears" v-slot="{ series }">
                <CrmWorkbenchPersonalTree v-model:expanded="expandedProducts" :rows="productTree(products)"
                  :year-series="series.map(entry => ({ year: entry.year, color: entry.color, rows: productTree(entry.products) }))" />
              </CrmDashboardProductYears>
            </template>
            <template #channelExpansion>
              <section class="prototype-dashboard-widget" data-dashboard-widget="channelExpansion">
                <header class="prototype-dashboard-widget-head">
                  <div class="prototype-dashboard-widget-title">
                    <h2><button type="button" :aria-expanded="channelsOpen" @click="channelsOpen = !channelsOpen">{{ channelsOpen ? '⌄' : '›' }} 渠道拓展</button></h2>
                  </div>
                  <div class="prototype-dashboard-widget-head-actions">
                    <span class="dashboard-period">{{ selectedYear }}年</span>
                    <label class="prototype-dashboard-toggle">
                      <input type="checkbox" :checked="Boolean(yearCompare.channelExpansion)" @change="toggleYearCompare('channelExpansion', $event.target.checked)">年度对比
                    </label>
                    <span class="prototype-dashboard-scope-chip">{{ dashboard.scope?.label }}</span>
                    <span class="dashboard-period">{{ channels.totalCustomers }} 家</span>
                  </div>
                </header>
                <div v-if="channelsOpen" class="prototype-dashboard-widget-body dashboard-tree-body">
                  <div v-if="compareSummary('channelExpansion')" class="dashboard-channel-comparison">
                    <span>{{ selectedYear }}年 {{ compareSummary('channelExpansion').current }} 家</span>
                    <span>{{ selectedYear - 1 }}年 {{ compareSummary('channelExpansion').previous }} 家</span>
                    <span>增减 {{ compareSummary('channelExpansion').delta }} 家</span>
                    <span>同比 {{ compareSummary('channelExpansion').rate }}</span>
                  </div>
                  <CrmWorkbenchPersonalTree v-model:expanded="expandedChannels" kind="channels" :rows="channelRows" channel-share-label="拜访比例" />
                </div>
              </section>
            </template>
            <template #salesVisit>
              <section class="prototype-dashboard-widget" data-dashboard-widget="salesVisit">
                <header class="prototype-dashboard-widget-head dashboard-visit-head">
                  <div class="prototype-dashboard-widget-title"><h2>拜访与奖励</h2></div>
                  <div class="prototype-dashboard-visit-controls">
                    <div class="prototype-dashboard-tabs" aria-label="拜访与奖励">
                      <button type="button" :class="{ 'is-active': activeVisitMode === 'visits' }" @click="activeVisitMode = 'visits'">拜访</button>
                      <button type="button" :class="{ 'is-active': activeVisitMode === 'reward' }" @click="activeVisitMode = 'reward'">奖励</button>
                    </div>
                    <div class="prototype-dashboard-tabs" aria-label="拜访范围">
                      <button v-for="mode in scopedModes" :key="mode.id" type="button" :disabled="mode.disabled"
                        :class="{ 'is-active': (scopeMode || (scopedModes[0]?.id === 'company' ? 'company' : '')) === mode.id }"
                        @click="selectVisitMode(mode.id)">{{ mode.name }}</button>
                    </div>
                    <select v-if="scopeMode === 'department'" v-model="departmentId" class="dashboard-visit-year" aria-label="月度对比部门" @change="changeDepartment">
                      <option v-for="department in directory?.departments" :key="department.id" :value="department.id">{{ department.name }}</option>
                    </select>
                    <select v-if="scopeMode === 'person'" v-model="personId" class="dashboard-visit-year" aria-label="月度对比人员" @change="changePerson">
                      <option v-for="member in members" :key="member.id" :value="member.id">{{ member.name }}</option>
                    </select>
                    <select v-model.number="selectedYear" class="dashboard-visit-year" aria-label="拜访年份" @change="handleYearChange">
                      <option v-for="year in availableYears" :key="year" :value="year">{{ year }}年</option>
                    </select>
                  </div>
                </header>
                <div class="prototype-dashboard-widget-body dashboard-visit-body">
                  <div class="dashboard-visit-legend">
                    <span v-for="(series, index) in visitSeries" :key="series.id || series.year">
                      <i :style="{ backgroundColor: visitColor(index) }"></i>{{ series.label || series.year + '年' }} <small v-if="series.peopleCount != null">{{ series.peopleCount }}人</small>
                    </span>
                  </div>
                  <div class="dashboard-visit-graph">
                    <div class="dashboard-visit-axis" aria-hidden="true">
                      <small>{{ visitUnit }}</small>
                      <span v-for="step in [1, 0.75, 0.5, 0.25, 0]" :key="step">{{ activeVisitMode === 'reward' ? '' : formatNumber(visitMaximum * step, 2) }}</span>
                    </div>
                    <div class="dashboard-visit-months">
                      <button v-for="item in visitMonths" :key="item.month" type="button" class="dashboard-visit-month"
                        :class="{ 'is-active': selectedMonth === item.month }" :aria-label="item.month + '月'"
                        @pointerenter="activeChartMonth = item.month" @focus="activeChartMonth = item.month" @click="activeChartMonth = item.month">
                        <span class="dashboard-visit-bars" aria-hidden="true">
                          <i v-for="(series, index) in visitSeries" :key="series.id || series.year" class="prototype-dashboard-visit-bar-fill"
                            :style="{ height: asNumber(visitValue(series, item.month)) / visitMaximum * 100 + '%', backgroundColor: visitColor(index) }"></i>
                        </span>
                        <span>{{ item.month }}月</span>
                      </button>
                    </div>
                  </div>
                  <div class="dashboard-visit-detail">
                    <strong v-if="selectedMonth">{{ selectedMonth }}月</strong>
                    <span v-for="(series, index) in visitSeries" :key="series.id || series.year">
                      <i :style="{ backgroundColor: visitColor(index) }"></i>{{ series.label || series.year + '年' }} <strong>{{ visitValueText(visitValue(series, selectedMonth), series) }}</strong>
                    </span>
                  </div>
                  <div class="dashboard-visit-caption">{{ activeVisitMode === 'reward' ? '暂无奖励结算数据' : '线下拜访，同人同日同客户计1次' }}</div>
                </div>
              </section>
            </template>
          </CrmDashboardRow>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.prototype-dashboard-page {
  overflow: hidden;
  background: #edf2f7;
  color: #0f172a;
  font-family: Inter, system-ui, -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
}

.prototype-dashboard-shell {
  display: grid;
  height: 100%;
  min-height: 0;
  grid-template-rows: auto minmax(0, 1fr);
  gap: 8px;
  padding: 10px;
}

.prototype-dashboard-head {
  position: relative;
  display: grid;
  grid-template-columns: minmax(10rem, 14rem) minmax(0, 1fr) auto;
  gap: 0.8rem;
  align-items: center;
  border: 1px solid #dbe4ee;
  border-radius: 8px;
  background: #fff;
  padding: 10px 12px;
  box-shadow: 0 8px 20px rgba(15, 23, 42, 0.06);
}

.prototype-dashboard-title { display: grid; min-width: 0; gap: 0.16rem; }
.prototype-dashboard-title h1 { margin: 0; font-size: 1.02rem; line-height: 1.3rem; font-weight: 950; }
.prototype-dashboard-title span { color: #64748b; font-size: 0.72rem; line-height: 1rem; font-weight: 760; }
.prototype-dashboard-actions { display: flex; justify-content: flex-end; gap: 0.42rem; }

.prototype-dashboard-button {
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 7px;
  background: #0f766e;
  padding: 0.34rem 0.72rem;
  color: #fff;
  font-size: 0.76rem;
  line-height: 1rem;
  font-weight: 900;
}
.prototype-dashboard-button:hover { background: #115e59; }
.prototype-dashboard-button:disabled { cursor: not-allowed; opacity: 0.55; }
.prototype-dashboard-button.is-secondary { border: 1px solid #cbd5e1; background: #f8fafc; color: #334155; }
.prototype-dashboard-button.is-secondary:hover { background: #e2e8f0; }

.prototype-dashboard-customize {
  position: absolute;
  top: calc(100% + 0.48rem);
  right: 0;
  z-index: 90;
  width: 22rem;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #fff;
  padding: 0.72rem;
  box-shadow: 0 18px 42px rgba(15, 23, 42, 0.2);
}
.prototype-dashboard-customize-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 0.62rem; }
.prototype-dashboard-customize-head strong { font-size: 0.86rem; }
.prototype-dashboard-customize-head button { border: 0; background: transparent; color: #64748b; font-size: 0.72rem; font-weight: 850; }
.prototype-dashboard-customize-field { display: grid; gap: 0.18rem; }
.prototype-dashboard-customize-field span { color: #64748b; font-size: 0.68rem; font-weight: 800; }
.prototype-dashboard-customize-field select { height: 2rem; border: 1px solid #cbd5e1; border-radius: 7px; background: #fff; padding: 0 0.5rem; font-size: 0.74rem; }
.prototype-dashboard-customize-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.36rem; margin-top: 0.62rem; }
.prototype-dashboard-customize-list label { display: flex; align-items: center; gap: 0.34rem; min-height: 2rem; border: 1px solid #e2e8f0; border-radius: 7px; background: #f8fafc; padding: 0.3rem 0.42rem; font-size: 0.72rem; font-weight: 800; }
.prototype-dashboard-customize-list input { width: 0.9rem; height: 0.9rem; accent-color: #0f766e; }

.prototype-dashboard-content {
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
  border: 1px solid #dbe4ee;
  border-radius: 8px;
  background: #f8fafc;
  padding: 8px;
}
.prototype-dashboard-grid { display: grid; min-height: 100%; grid-template-rows: repeat(2, minmax(330px, 1fr)); gap: 8px; }


.prototype-dashboard-widget { display: flex; flex-direction: column; height: 100%; min-width: 0; overflow: hidden; border: 1px solid #dbe4ee; border-radius: 8px; background: #fff; box-shadow: 0 8px 18px rgba(15, 23, 42, 0.05); }
.prototype-dashboard-widget-scroll { box-sizing: border-box; width: 100%; height: 100%; min-height: 0; overflow: auto; border-radius: inherit; }
.prototype-dashboard-widget-inner { box-sizing: border-box; display: grid; width: 100%; min-width: 100%; height: 100%; grid-template: auto minmax(0, 1fr) / minmax(0, 1fr); }

.prototype-dashboard-widget-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 6px; border-bottom: 1px solid #e2e8f0; background: #fff; padding: 8px; }
.prototype-dashboard-widget-title { display: grid; flex: 0 0 auto; min-width: max-content; gap: 0.12rem; }
.prototype-dashboard-widget-title h2 { margin: 0; color: #0f172a; font-size: 0.86rem; line-height: 1.16rem; font-weight: 950; white-space: nowrap; }
.prototype-dashboard-widget-title span { color: #64748b; font-size: 0.68rem; line-height: 0.95rem; font-weight: 760; white-space: nowrap; }
.prototype-dashboard-widget-head-actions, .prototype-dashboard-control-bar, .prototype-dashboard-visit-controls { display: flex; min-width: 0; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 0.42rem; }
.prototype-dashboard-widget-body { min-width: 0; min-height: 0; padding: 7px; overflow: auto; }

.prototype-dashboard-tabs { display: inline-flex; align-items: center; gap: 0.24rem; border: 1px solid #dbe4ee; border-radius: 8px; background: #f8fafc; padding: 0.18rem; }
.prototype-dashboard-tabs button { display: inline-flex; min-height: 25px; align-items: center; justify-content: center; border: 0; border-radius: 7px; background: transparent; padding: 3px 6px; color: #475569; font-size: 0.72rem; line-height: 1rem; font-weight: 920; white-space: nowrap; }
.prototype-dashboard-tabs button:hover { background: #e0f2fe; color: #0369a1; }
.prototype-dashboard-tabs button.is-active { background: #ccfbf1; color: #0f766e; box-shadow: inset 0 0 0 1px #99f6e4; }

.prototype-dashboard-toggle, .prototype-dashboard-scope-chip { display: inline-flex; min-height: 25px; align-items: center; gap: 0.3rem; border: 1px solid #cbd5e1; border-radius: 7px; background: #fff; padding: 0.22rem 0.5rem; color: #334155; font-size: 0.68rem; line-height: 1rem; font-weight: 900; white-space: nowrap; }
.prototype-dashboard-toggle:has(input:checked), .prototype-dashboard-scope-chip { border-color: #99f6e4; background: #ccfbf1; color: #0f766e; }
.prototype-dashboard-toggle input { width: 0.9rem; height: 0.9rem; accent-color: #0f766e; }

.prototype-dashboard-bar-track { height: 0.62rem; overflow: hidden; border-radius: 999px; background: #e2e8f0; }
.prototype-dashboard-bar-fill { height: 100%; min-width: 0; border-radius: inherit; background: #2563eb; }
.prototype-dashboard-bar-fill.is-green { background: #059669; }
.prototype-dashboard-bar-fill.is-orange { background: #ea580c; }
.prototype-dashboard-bar-fill.is-violet { background: #7c3aed; }

.prototype-dashboard-sales-matrix { display: grid; gap: 5px; }
.prototype-dashboard-sales-head, .prototype-dashboard-sales-row { display: grid; grid-template-columns: minmax(60px, max-content) minmax(20px, 1fr) repeat(3, minmax(32px, max-content)); gap: 6px; align-items: center; }
.prototype-dashboard-sales-head { color: #64748b; font-size: 0.66rem; line-height: 0.9rem; font-weight: 900; text-align: right; }
.prototype-dashboard-sales-head span:first-child, .prototype-dashboard-sales-head span:nth-child(2) { text-align: left; }
.prototype-dashboard-sales-row { color: #334155; font-size: 0.72rem; line-height: 1rem; font-weight: 820; }
.prototype-dashboard-sales-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.prototype-dashboard-sales-value { text-align: right; white-space: nowrap; }
.prototype-dashboard-sales-row.is-negative .prototype-dashboard-sales-name, .prototype-dashboard-sales-row.is-negative .prototype-dashboard-sales-value { color: #dc2626; }
.prototype-dashboard-sales-row.is-total { margin-top: 0.28rem; border-top: 1px solid #dbe4ee; background: #f8fafc; padding-top: 0.42rem; }
.prototype-dashboard-sales-row.is-total .prototype-dashboard-sales-name, .prototype-dashboard-sales-row.is-total .prototype-dashboard-sales-value { color: #0f172a; font-weight: 950; }

.prototype-dashboard-funnel-list { display: grid; gap: 5px; }
.prototype-dashboard-funnel-row { display: grid; grid-template-columns: 15px 58px minmax(24px, 1fr) minmax(45px, max-content); gap: 4px; align-items: center; color: #334155; font-size: 0.72rem; line-height: 1rem; font-weight: 820; }
.prototype-dashboard-funnel-row input { width: 0.95rem; height: 0.95rem; accent-color: #7c3aed; }
.prototype-dashboard-funnel-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.prototype-dashboard-funnel-total { display: flex; align-items: center; justify-content: space-between; gap: 0.62rem; margin-top: 0.72rem; border: 1px solid #ddd6fe; border-radius: 7px; background: #f5f3ff; padding: 0.56rem 0.68rem; color: #5b21b6; font-size: 0.74rem; line-height: 1rem; font-weight: 900; }
.prototype-dashboard-funnel-total strong { color: #4c1d95; font-size: 0.9rem; font-weight: 950; }





.prototype-dashboard-table-wrap { overflow-x: auto; }
.prototype-dashboard-table { width: 100%; min-width: 100%; border-collapse: collapse; color: #334155; font-size: 0.72rem; line-height: 1rem; font-weight: 760; }
.prototype-dashboard-table th { border-bottom: 1px solid #dbe4ee; background: #f8fafc; color: #64748b; font-weight: 900; text-align: left; }
.prototype-dashboard-table th, .prototype-dashboard-table td { padding: 0.46rem 0.5rem; border-bottom: 1px solid #edf2f7; vertical-align: middle; white-space: nowrap; }
.prototype-dashboard-table tr:hover td { background: #f8fafc; }
.prototype-dashboard-table strong { color: #0f172a; font-weight: 920; }
.prototype-dashboard-table tr.is-total td { border-top: 1px solid #dbe4ee; background: #f8fafc; color: #0f172a; font-weight: 950; }
.prototype-dashboard-commission-table { min-width: 82rem; }
.prototype-dashboard-commission-table th:not(:first-child):not(:nth-child(2)), .prototype-dashboard-commission-table td:not(:first-child):not(:nth-child(2)) { text-align: right; }
.prototype-dashboard-commission-table th.is-commission-group { background: #fff7ed; color: #c2410c; text-align: center; }

.prototype-dashboard-compare-strip { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.3rem; margin-bottom: 0.68rem; }
.prototype-dashboard-compare-strip > div { border: 1px solid #dbe4ee; border-radius: 7px; background: #f8fafc; padding: 0.5rem 0.58rem; }
.prototype-dashboard-compare-strip span { display: block; color: #64748b; font-size: 0.64rem; line-height: 0.88rem; font-weight: 850; }
.prototype-dashboard-compare-strip strong { display: block; margin-top: 0.12rem; font-size: 0.84rem; line-height: 1.1rem; font-weight: 950; }
.prototype-dashboard-compare-strip .is-up strong { color: #dc2626; }
.prototype-dashboard-compare-strip .is-down strong { color: #16a34a; }

.prototype-dashboard-empty { display: grid; min-height: 8rem; place-items: center; border: 1px dashed #cbd5e1; border-radius: 7px; background: #f8fafc; padding: 1rem; color: #64748b; font-size: 0.76rem; line-height: 1.08rem; font-weight: 820; text-align: center; }
.prototype-dashboard-loading { display: grid; min-height: 20rem; place-items: center; color: #64748b; font-size: 0.8rem; font-weight: 850; }
.prototype-dashboard-error { display: flex; align-items: center; justify-content: space-between; border: 1px solid #fecaca; border-radius: 7px; background: #fef2f2; padding: 0.58rem 0.68rem; color: #b91c1c; font-size: 0.76rem; }
.prototype-dashboard-error button { border: 0; background: transparent; color: #b91c1c; font-weight: 900; text-decoration: underline; }


.prototype-dashboard-control-bar { flex-wrap: nowrap; overflow: auto; justify-content: flex-start; }
.prototype-dashboard-control-bar > * { flex: none; }
.prototype-dashboard-toggle { font-weight: 600; }
.prototype-dashboard-scope-chip { max-width: 9rem; overflow: hidden; text-overflow: ellipsis; }
.prototype-dashboard-widget[data-dashboard-widget="salesPerformance"] .prototype-dashboard-widget-head,
.prototype-dashboard-widget[data-dashboard-widget="funnel"] .prototype-dashboard-widget-head { align-items: center; }
.prototype-dashboard-widget-title h2 button { border: 0; background: transparent; padding: 0; }
.prototype-dashboard-tabs button:disabled { opacity: 0.45; cursor: not-allowed; }
.dashboard-scope-fields, .dashboard-layout-controls { display: flex; align-items: center; gap: 6px; }
.dashboard-layout-controls { margin-top: 8px; justify-content: space-between; align-items: flex-end; }
.dashboard-scope-fields select, .dashboard-visit-year {
  min-width: 0; width: 120px; height: 30px; border: 1px solid #c8d7e9; border-radius: 5px;
  background: #fff; padding: 0 8px; color: #283d54; font-size: 12px;
}
.dashboard-scope-fields select:disabled { background: #f5f8fb; color: #718198; }
.dashboard-visit-year { width: 78px; }
.dashboard-tree-body { --personal-tree-columns: minmax(86px, 1.15fr) minmax(35px, 1fr) 70px 41px; }
.dashboard-tree-body :deep(.tree-level.is-channel) { --personal-tree-columns: minmax(69px, 1fr) minmax(24px, 1.3fr) 83px 46px; }
.dashboard-expense-total, .dashboard-visit-detail { display: flex; align-items: center; gap: 8px; background: #f4f7fa; padding: 7px; font-size: 12px; }
.dashboard-expense-total strong:nth-child(2) { margin-left: auto; }
.dashboard-period, .dashboard-visit-caption, .dashboard-channel-comparison { color: #60748d; font-size: 11px; }
.dashboard-commission-note { margin: 0 0 8px; color: #64748b; font-size: 11px; }
.dashboard-channel-comparison { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 5px; }
.dashboard-visit-head { align-items: center; }
.dashboard-visit-body { flex: 1; display: flex; flex-direction: column; min-height: 0; gap: 6px; }
.dashboard-visit-legend, .dashboard-visit-detail { display: flex; flex-wrap: wrap; gap: 8px; font-size: 12px; }
.dashboard-visit-legend i, .dashboard-visit-detail i { display: inline-block; width: 9px; height: 9px; margin-right: 4px; border-radius: 2px; }
.dashboard-visit-legend small { color: #60748d; }
.dashboard-visit-graph { flex: 1; display: flex; min-height: 160px; }
.dashboard-visit-axis { display: flex; width: 40px; flex: none; flex-direction: column; justify-content: space-between; padding: 0 7px 22px 0; color: #60748d; font-size: 10px; text-align: right; }
.dashboard-visit-months { display: flex; flex: 1; min-width: 0; }
.dashboard-visit-month { display: flex; flex: 1; flex-direction: column; align-items: stretch; border: 0; background: transparent; color: #526883; font-size: 10px; padding: 0; }
.dashboard-visit-month.is-active { background: #f1f7f7; }
.dashboard-visit-month > span:last-child { padding-top: 4px; white-space: nowrap; }
.dashboard-visit-bars { flex: 1; display: flex; align-items: flex-end; justify-content: center; gap: 1px; border-bottom: 1px solid #b7c9dd; background: repeating-linear-gradient(to top, transparent 0 calc(25% - 1px), #dfe8f1 calc(25% - 1px) 25%); }
.prototype-dashboard-visit-bar-fill { display: block; width: 25%; max-width: 9px; border-radius: 3px 3px 0 0; }
</style>
