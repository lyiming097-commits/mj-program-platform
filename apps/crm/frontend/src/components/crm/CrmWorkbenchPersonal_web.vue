<script setup>
import { ChevronDown, RefreshCw } from '@lucide/vue';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { apiGet } from '@/api';
import PersonalTree from './CrmWorkbenchPersonalTree_web.vue';

const props = defineProps({
  enabled: { type: Boolean, default: true },
  userId: { type: String, default: '' },
  userName: { type: String, default: '' },
});
const emit = defineEmits(['layout-change']);
const date = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
}).format(new Date());
const currentYear = Number(date.slice(0, 4));
const currentMonth = Number(date.slice(5, 7));
const year = ref(currentYear);
const month = ref('');
const size = ref('compact');
const adaptive = ref(true);
const closed = ref([]);
const funnelStages = ref(['中标待签', '待审合同']);
const visitTab = ref('visits');
const performanceTab = ref('overview');
const comparePerformance = ref(false);
const compareProduct = ref(false);
const compareExpense = ref(false);
const channelsOpen = ref([]);
const productsOpen = ref([]);
const expensesOpen = ref([]);
const defaultFinanceShare = 46;
const financeGutter = 12;
const financeSizeScales = { compact: .9, standard: 1, large: 1.16 };
const financeShare = ref(defaultFinanceShare);
const financeScroll = ref(null);
const financeResizing = ref(false);
const visitFocus = ref(null);
const visitScroll = ref(null);
const data = ref(null);
const loading = ref(false);
const error = ref('');
const updated = ref('');
const settings = { size, adaptive, closed, funnelStages, visitTab, compareProduct, compareExpense,
  channelsOpen, productsOpen, expensesOpen, financeShare };
const defaults = Object.fromEntries(Object.entries(settings).map(([key, value]) => [key, value.value]));
let sequence = 0;
let refreshTimer;
let dragCleanup;
const endpoint = '/api/crm/workbench-personal-dashboard';
const tabs = [
  ['overview', '个人概览'], ['contracts', '合同'], ['invoices', '开票'], ['payments', '收款'], ['shipments', '发货'],
];
const visitTabs = [['visits', '拜访'], ['reward', '奖励']];
const stageNames = ['在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标', '中标待签', '待审合同'];
const amountFormat = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 });
const periodLabel = computed(() => data.value?.period?.label || (month.value
  ? year.value + '年' + month.value + '月' : year.value + '年' + (year.value === currentYear ? '截至今日' : '全年')));
const months = computed(() => Array.from({ length: year.value === currentYear ? currentMonth : 12 }, (_, index) => index + 1));
const years = computed(() => [...new Set([currentYear, year.value, ...(data.value?.years || [])])].sort((a, b) => b - a));
const performance = computed(() => data.value?.performance);
const funnel = computed(() => data.value?.funnel || stageNames.map(stage => ({ stage, count: null, amount: null })));
const selectedFunnel = computed(() => {
  const rows = funnel.value.filter(row => funnelStages.value.includes(row.stage));
  if (!data.value) return { count: null, amount: null };
  return {
    count: rows.reduce((sum, row) => sum + (row.count ?? 0), 0),
    amount: rows.some(row => row.amount == null) ? null : rows.reduce((sum, row) => sum + row.amount, 0),
  };
});
const showCompare = computed(() => comparePerformance.value && performance.value?.previous != null);
const showProfit = computed(() => ['overview', 'contracts'].includes(performanceTab.value));
const showBars = computed(() => performanceTab.value !== 'shipments');
const performanceRows = computed(() => {
  const current = performance.value?.current || {};
  const previous = performance.value?.previous || {};
  const row = (label, key, profitKey, unit) => ({
    label, value: current[key], previous: previous[key], profit: current[profitKey], previousProfit: previous[profitKey], unit,
  });
  const signed = row('已签合同', 'signedAmount', 'grossProfit');
  const expense = row('销售费用', 'salesExpenses');
  expense.value = expense.value == null ? null : -expense.value;
  expense.previous = expense.previous == null ? null : -expense.previous;
  return {
    overview: [signed, { label: '销售漏斗', value: selectedFunnel.value.amount, noCompare: true }, expense],
    contracts: [row('当期签订合同金额', 'contractAmount'), { ...signed, label: '已签商机金额' }],
    invoices: [row('已开票金额', 'issuedInvoiceAmount'), row('申请开票金额', 'pendingInvoiceAmount')],
    payments: [row('已收款金额', 'paymentAmount')],
    shipments: [row('发货流水', 'shipmentCount', '', '笔'), row('已发产品数量', 'shipmentQuantity', '', '件')],
  }[performanceTab.value];
});
const performanceDisplay = computed(() => performanceRows.value.flatMap(row => showCompare.value && !row.noCompare ? [
  row, { ...row, label: performance.value.previousYear + '年同期', ariaLabel: row.label + ' ' + performance.value.previousYear + '年同期',
    value: row.previous, profit: row.previousProfit, prior: true },
] : [row]));
const salesTotal = computed(() => {
  const signed = performance.value?.current?.signedAmount;
  const pipeline = selectedFunnel.value.amount;
  return signed == null || pipeline == null ? null : Math.round((signed + pipeline) * 100) / 100;
});
const performanceMax = computed(() => Math.max(1, performanceTab.value === 'overview' ? Math.abs(salesTotal.value ?? 0) : 0,
  ...performanceDisplay.value.map(row => Math.abs(row.value ?? 0))));
const funnelMax = computed(() => Math.max(1, ...funnel.value.map(row => row.amount ?? 0)));
const channelSummary = computed(() => data.value?.channels?.length
  ? data.value.channels.reduce((sum, row) => sum + row.count, 0) : data.value ? 0 : null);
const comparison = computed(() => data.value?.visits?.monthlyComparison);
const calendarSeries = computed(() => visitTab.value === 'reward' ? [
  ['actualReward', '实际奖励', '按已评分日志和当前设置估算，正式结算金额另计'],
  ['targetReward', '标准奖励', '当月要求拜访数 × 级别单次奖励 × 中等评分系数'],
  ['peerReward', '同级平均', '同级正式业务员的已确认奖励平均值，排除本人，包含零奖励人员'],
] : [
  ['actualVisits', '实际完成', '同人、同日、同客户去重的线下拜访次数'],
  ['targetVisits', '标准要求', '当前个人考勤与月度拜访规则'],
  ['peerVisits', '同级平均', '同级正式业务员的实际拜访平均值，排除本人，包含零拜访人员'],
]);
const calendar = computed(() => (comparison.value?.months || []).filter(row => row.month <= months.value.length));
const calendarMax = computed(() => {
  const highest = Math.max(1, ...calendar.value.flatMap(row => calendarSeries.value.map(([key]) => row[key] ?? 0)));
  const step = 10 ** Math.floor(Math.log10(highest));
  return Math.ceil(highest / step) * step;
});
const selectedVisit = computed(() => calendar.value.find(row => row.month === (visitFocus.value || Number(month.value))));
const expenseTotal = computed(() => data.value?.expenseTree?.total);
const financeMetrics = computed(() => {
  const scale = financeSizeScales[size.value];
  const minimums = [270, 310].map(value => Math.round(value * scale));
  const minimumWidth = minimums[0] + minimums[1] + financeGutter;
  const shares = [financeShare.value / 100, 1 - financeShare.value / 100];
  const columns = minimums.map((value, index) => {
    const offset = value - minimumWidth * shares[index];
    return `calc(${shares[index] * 100}% ${offset < 0 ? '-' : '+'} ${Math.abs(offset)}px)`;
  });
  return {
    minimums,
    style: {
      '--finance-width': adaptive.value ? '100%' : `${Math.round(420 * scale) + Math.round(490 * scale) + financeGutter}px`,
      '--finance-min-width': `${minimumWidth + 44}px`,
      '--finance-columns': columns.join(` ${financeGutter}px `),
    },
  };
});
const commissionRows = computed(() => [
  ['销售毛利润', performance.value?.current?.grossProfit],
  ['提成利润基数', data.value?.commission?.profitBase],
  ['销售额提成', data.value?.commission?.sales],
  ['自有产品A1提成', data.value?.commission?.ownProduct],
  ['利润提成估算', data.value?.commission?.profit],
  ['合计', data.value?.commission?.total],
]);

function money(value, exact = false) {
  if (value == null || !Number.isFinite(Number(value))) return '';
  const compact = !exact && Math.abs(value) >= 10000;
  return '¥' + amountFormat.format(compact ? value / 10000 : value) + (compact ? '万' : '');
}

function quantity(value, unit = '') {
  return value == null ? '' : amountFormat.format(value) + unit;
}

function margin(row) {
  return row.value > 0 && row.profit != null
    ? (row.profit / row.value).toLocaleString('zh-CN', { style: 'percent', maximumFractionDigits: 1 }) : '';
}

function preferenceKey() {
  return 'crm-personal-workbench:' + props.userId;
}

function restorePreferences() {
  let saved = {};
  try {
    const stored = JSON.parse(localStorage.getItem(preferenceKey()));
    if (stored && typeof stored === 'object' && !Array.isArray(stored)) saved = stored;
  } catch { /* Defaults handle stored values. */ }
  const previousShare = saved.financeWeights?.salesExpense;
  if (saved.financeShare == null && Number.isFinite(previousShare)) saved.financeShare = previousShare;
  saved.funnelStages ??= saved.stages;
  saved.compareExpense ??= saved.expenseCompare;
  for (const [key, current] of Object.entries(settings)) {
    const value = saved[key];
    const initial = defaults[key];
    current.value = Array.isArray(initial) ? (Array.isArray(value) ? value.filter(item => typeof item === 'string') : initial)
      : typeof value === typeof initial ? value : initial;
  }
  if (!['compact', 'standard', 'large'].includes(size.value)) size.value = 'compact';
  if (!['visits', 'reward'].includes(visitTab.value)) visitTab.value = 'visits';
  funnelStages.value = [...new Set(funnelStages.value.filter(stage => stageNames.includes(stage)))];
  resizeFinance(financeShare.value);
  emit('layout-change', { size: size.value, adaptive: adaptive.value });
}

function persistPreferences() {
  try {
    const saved = Object.fromEntries(Object.entries(settings).map(([key, current]) => [key, current.value]));
    localStorage.setItem(preferenceKey(), JSON.stringify(saved));
  } catch { /* The controls work without browser storage. */ }
  emit('layout-change', { size: size.value, adaptive: adaptive.value });
}

async function read(clear = false) {
  const request = ++sequence;
  if (clear) data.value = null;
  error.value = '';
  if (!props.enabled || !props.userId) {
    data.value = null;
    loading.value = false;
    return;
  }
  loading.value = true;
  const params = new URLSearchParams({ year: String(year.value) });
  if (month.value) params.set('month', String(month.value));
  try {
    const next = await apiGet(endpoint + '?' + params);
    if (request !== sequence) return;
    data.value = next;
    updated.value = new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
  } catch (cause) {
    if (request !== sequence) return;
    error.value = cause.status === 404 ? '个人看板数据暂不可用' : (cause.message || '个人数据读取失败');
  } finally {
    if (request === sequence) loading.value = false;
  }
}

function scheduleRead() {
  window.clearTimeout(refreshTimer);
  refreshTimer = window.setTimeout(() => read(), 200);
}

function toggleSection(section) {
  closed.value = closed.value.includes(section) ? closed.value.filter(value => value !== section) : [...closed.value, section];
}

function selectVisit(tab) {
  visitTab.value = tab;
  visitFocus.value = null;
  if (closed.value.includes('visits')) toggleSection('visits');
}

function tabKeyboard(event, options, selected, select) {
  const index = options.findIndex(([key]) => key === selected);
  const last = options.length - 1;
  const moves = { ArrowRight: index >= last ? 0 : index + 1, ArrowLeft: index <= 0 ? last : index - 1, Home: 0, End: last };
  if (!Object.hasOwn(moves, event.key)) return;
  event.preventDefault();
  const next = moves[event.key];
  select(options[next][0]);
  event.currentTarget.parentElement.children[next]?.focus();
}

function barWidth(value, maximum) {
  return Math.abs(value ?? 0) / maximum * 100 + '%';
}

function visitText(row) {
  const unit = visitTab.value === 'reward' ? '元' : '次';
  return row.month + '月 · ' + calendarSeries.value.map(([key, label]) =>
    label + (row[key] == null ? '' : ' ' + quantity(row[key], unit))).join('；');
}

function resizeFinance(share) {
  financeShare.value = Math.max(1, Math.min(99, share));
}

function splitFinance(event) {
  if (event.button !== 0 || event.isPrimary === false || !financeScroll.value) return;
  const handle = event.currentTarget;
  const scroll = financeScroll.value;
  const [minimumLeft, minimumRight] = financeMetrics.value.minimums;
  const left = handle.previousElementSibling.getBoundingClientRect().width - minimumLeft;
  const right = handle.nextElementSibling.getBoundingClientRect().width - minimumRight;
  if (left + right < 1) return;
  dragCleanup?.();
  event.preventDefault();
  const startScroll = scroll.scrollLeft;
  handle.setPointerCapture(event.pointerId);
  financeResizing.value = true;
  const move = pointer => {
    if (pointer.pointerId !== event.pointerId) return;
    const change = pointer.clientX - event.clientX + scroll.scrollLeft - startScroll;
    resizeFinance((left + change) / (left + right) * 100);
  };
  const stop = () => {
    handle.removeEventListener('pointermove', move);
    handle.removeEventListener('lostpointercapture', stop);
    window.removeEventListener('blur', stop);
    if (handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId);
    financeResizing.value = false;
    dragCleanup = null;
  };
  handle.addEventListener('pointermove', move);
  handle.addEventListener('lostpointercapture', stop);
  window.addEventListener('blur', stop);
  dragCleanup = stop;
}

function splitKeyboard(event) {
  const step = event.shiftKey ? 15 : 5;
  const shares = { ArrowLeft: financeShare.value - step, ArrowRight: financeShare.value + step, Home: 1, End: 99 };
  if (!Object.hasOwn(shares, event.key)) return;
  event.preventDefault();
  resizeFinance(shares[event.key]);
}

watch(() => props.userId, restorePreferences, { immediate: true });
watch(Object.values(settings), persistPreferences, { deep: true });
watch([year, month, () => props.userId, () => props.enabled], () => read(true), { immediate: true });
watch([size, adaptive, () => props.userId], () => dragCleanup?.());
watch([month, year, visitTab], () => { visitFocus.value = null; });
watch([month, calendar, visitScroll], () => {
  const scroll = visitScroll.value;
  const selected = scroll?.querySelector('[data-comparison-month="' + month.value + '"]');
  if (!selected) return;
  const left = selected.offsetLeft;
  if (left < scroll.scrollLeft || left + selected.offsetWidth > scroll.scrollLeft + scroll.clientWidth) {
    scroll.scrollLeft = Math.max(0, left - (scroll.clientWidth - selected.offsetWidth) / 2);
  }
}, { flush: 'post' });
onMounted(() => window.addEventListener('focus', scheduleRead));
onBeforeUnmount(() => {
  sequence += 1;
  window.clearTimeout(refreshTimer);
  window.removeEventListener('focus', scheduleRead);
  dragCleanup?.();
});
</script>

<template>
  <aside class="crm-personal-dashboard" aria-label="个人数据看板" :aria-busy="loading"
    :data-card-size="size" :data-card-adaptive="adaptive">
    <header class="personal-toolbar">
      <div class="toolbar-controls">
        <div class="personal-title"><h2>个人看板</h2><span>{{ userName || data?.person?.name }}</span></div>
        <select v-model.number="year" aria-label="个人看板年份" @change="month = ''">
          <option v-for="value in years" :key="value" :value="value">{{ value }}年</option>
        </select>
        <select v-model="month" aria-label="个人看板月份">
          <option value="">{{ year === currentYear ? '全部（截至' + currentMonth + '月）' : '全年' }}</option>
          <option v-for="value in months" :key="value" :value="String(value)">{{ value }}月</option>
        </select>
        <select v-model="size" aria-label="工作中台卡片大小" title="工作中台卡片大小">
          <option value="compact">紧凑</option><option value="standard">标准</option><option value="large">宽松</option>
        </select>
        <label class="control-label"><input v-model="adaptive" type="checkbox" />自适应</label>
        <button type="button" class="refresh" :disabled="loading" aria-label="刷新个人看板"
          :title="updated ? '刷新个人看板 · 更新于' + updated : '刷新个人看板'" @click="read()">
          <RefreshCw :size="15" aria-hidden="true" />
        </button>
      </div>
      <slot name="fullscreen" />
    </header>

    <div class="personal-scroll">
      <p v-if="!enabled" class="empty">当前账号无权查看个人销售看板</p>
      <template v-else>
        <p v-if="error" class="load-error" role="alert">{{ error }} <button type="button" @click="read()">重试</button></p>
        <p v-if="!data && loading" class="empty" role="status">正在读取个人数据…</p>

        <template v-if="data">
        <section class="personal-performance" aria-labelledby="personal-performance-title">
          <header class="performance-head">
            <h3 id="personal-performance-title">个人业绩</h3>
            <div class="performance-controls">
              <div role="tablist" class="tabs" aria-label="个人业绩分类">
                <button v-for="[key, label] in tabs" :id="'personal-performance-tab-' + key" :key="key"
                  type="button" role="tab" :aria-selected="performanceTab === key"
                  :tabindex="performanceTab === key ? 0 : -1" aria-controls="personal-performance-panel"
                  @click="performanceTab = key"
                  @keydown="tabKeyboard($event, tabs, key, value => performanceTab = value)">{{ label }}</button>
              </div>
              <label v-if="performance?.previous" class="control-label"><input v-model="comparePerformance" type="checkbox" />年度对比</label>
            </div>
          </header>
          <div id="personal-performance-panel" class="performance-panel" role="tabpanel" tabindex="0"
            :aria-labelledby="'personal-performance-tab-' + performanceTab">
            <table v-if="performance" class="performance-table">
              <thead><tr><th scope="col" :colspan="showBars ? 2 : 1">类型</th><th scope="col">{{ showBars ? '金额' : '数量' }}</th>
                <th v-if="showProfit" scope="col">毛利润</th><th v-if="showProfit" scope="col">毛利率</th>
              </tr></thead>
              <tbody>
                <tr v-for="(row, index) in performanceDisplay" :key="index" :class="{ 'is-prior': row.prior }">
                  <th scope="row" :aria-label="row.ariaLabel">{{ row.label }}</th>
                  <td v-if="showBars" class="performance-bar" aria-hidden="true">
                    <span class="track"><i :class="{ negative: row.value < 0 }" :style="{ width: barWidth(row.value, performanceMax) }"></i></span>
                  </td>
                  <td :class="{ negative: row.value < 0 }" :title="row.unit ? '' : money(row.value, true)">{{ row.unit ? quantity(row.value, row.unit) : money(row.value) }}</td>
                  <td v-if="showProfit" :class="{ negative: row.profit < 0 }" :title="money(row.profit, true)">{{ money(row.profit) }}</td>
                  <td v-if="showProfit" :class="{ negative: row.profit < 0 }">{{ margin(row) }}</td>
                </tr>
              </tbody>
              <tfoot v-if="performanceTab === 'overview'"><tr><th scope="row" colspan="2" title="已签合同金额加所选漏斗阶段金额">销售合计</th>
                <td :title="money(salesTotal, true)">{{ money(salesTotal) }}</td><td></td><td></td></tr></tfoot>
            </table>
            <p v-else class="empty">当前账号没有可用的个人业绩数据</p>
          </div>
        </section>

        <div class="personal-sections">
          <section class="personal-section" data-personal-section="funnel">
            <header class="section-head">
              <button type="button" class="section-toggle" :aria-expanded="!closed.includes('funnel')"
                :aria-label="(closed.includes('funnel') ? '展开' : '收起') + '销售漏斗'" @click="toggleSection('funnel')">
                <ChevronDown :size="14" aria-hidden="true" /><h3>销售漏斗</h3>
              </button>
              <span class="section-summary">当前在跟</span>
            </header>
            <div v-if="!closed.includes('funnel')" class="section-body">
              <div class="funnel-list" role="group" aria-label="个人漏斗阶段">
                <label v-for="row in funnel" :key="row.stage" class="funnel-row">
                  <span><input v-model="funnelStages" type="checkbox" :value="row.stage" :aria-label="row.stage" />{{ row.stage }}</span>
                  <span class="track" aria-hidden="true"><i :style="{ width: barWidth(Math.max(0, row.amount ?? 0), funnelMax) }"></i></span>
                  <small>{{ quantity(row.count, '项') }}</small>
                  <span :title="money(row.amount, true)">{{ money(row.amount) }}</span>
                </label>
              </div>
              <div class="selected-funnel" aria-live="polite"><span>已选 {{ quantity(selectedFunnel.count) }} 项</span><strong>{{ money(selectedFunnel.amount) }}</strong></div>
            </div>
          </section>

          <section class="personal-section" data-personal-section="channels">
            <header class="section-head">
              <button type="button" class="section-toggle" :aria-expanded="!closed.includes('channels')"
                :aria-label="(closed.includes('channels') ? '展开' : '收起') + '客户拓展'" @click="toggleSection('channels')">
                <ChevronDown :size="14" aria-hidden="true" /><h3>客户拓展</h3>
              </button>
              <span class="section-summary">{{ quantity(channelSummary, ' 家') }}</span>
            </header>
            <div v-if="!closed.includes('channels')" class="section-body tree-scroll channel-tree" tabindex="0" aria-label="客户拓展分类图">
              <PersonalTree v-model:expanded="channelsOpen" :rows="data?.channels" kind="channels" />
            </div>
          </section>

          <section class="personal-section" data-personal-section="visits">
            <header class="section-head">
              <div class="visit-tabs">
                <button type="button" class="section-toggle" :aria-expanded="!closed.includes('visits')"
                  :aria-label="(closed.includes('visits') ? '展开' : '收起') + '拜访与奖励'" @click="toggleSection('visits')">
                  <ChevronDown :size="14" aria-hidden="true" />
                </button>
                <div role="tablist" class="tabs" aria-label="拜访与奖励">
                  <button v-for="[key, label] in visitTabs" :id="'personal-visit-tab-' + key" :key="key" type="button"
                    role="tab" :aria-selected="visitTab === key" :tabindex="visitTab === key ? 0 : -1"
                    aria-controls="personal-visit-panel" @click="selectVisit(key)"
                    @keydown="tabKeyboard($event, visitTabs, key, selectVisit)">{{ label }}</button>
                </div>
              </div>
              <span class="section-summary">{{ year }}年</span>
            </header>
            <div v-if="!closed.includes('visits')" id="personal-visit-panel" class="section-body" role="tabpanel"
              :aria-labelledby="'personal-visit-tab-' + visitTab">
              <div class="visit-legend" aria-label="图例">
                <span v-for="([key, label, title], index) in calendarSeries" :key="key" :title="title"><i :class="'series-' + index"></i>{{ label }}</span>
                <small title="同级平均包含零完成量的正式业务员，排除本人">{{ comparison?.grade || '未设置业务员级别' }}{{ comparison?.peerCount == null ? '' : ' · 同级' + quantity(comparison.peerCount, '人') }}</small>
              </div>
              <div class="visit-plot">
                <div class="visit-axis" aria-hidden="true">
                  <small>{{ visitTab === 'reward' ? '元' : '次' }}</small>
                  <span v-for="fraction in [1, .75, .5, .25, 0]" :key="fraction" :style="{ top: ((1 - fraction) * 160 + 18) + 'px' }">{{ quantity(calendarMax * fraction) }}</span>
                </div>
                <div ref="visitScroll" class="visit-scroll" tabindex="0" :aria-label="year + '年月度' + (visitTab === 'reward' ? '奖励' : '拜访') + '对比'">
                  <div class="visit-months" :style="{ '--month-count': calendar.length || 12 }">
                    <button v-for="row in calendar" :key="row.month" type="button" class="visit-month"
                      :class="{ 'is-selected': Number(month) === row.month }" :data-comparison-month="row.month"
                      :aria-label="visitText(row)" :title="visitText(row)"
                      @mouseenter="visitFocus = row.month" @mouseleave="visitFocus = null"
                      @focus="visitFocus = row.month" @blur="visitFocus = null" @click="visitFocus = row.month">
                      <span class="visit-bars" aria-hidden="true">
                        <i v-for="([key], index) in calendarSeries" :key="key" :class="'series-' + index"
                          :data-comparison-series="key" :data-value="row[key] ?? ''"
                          :style="{ height: Math.max(0, row[key] ?? 0) / calendarMax * 100 + '%' }"></i>
                      </span>
                      <span>{{ row.month }}月</span>
                    </button>
                  </div>
                </div>
              </div>
              <div class="visit-detail" aria-live="polite">
                <template v-if="selectedVisit">
                  <strong>{{ selectedVisit.month }}月</strong>
                  <span v-for="([key, label], index) in calendarSeries" :key="key"><i :class="'series-' + index"></i>{{ label }}
                    <b>{{ quantity(selectedVisit[key], visitTab === 'reward' ? '元' : '次') }}</b></span>
                </template>
                <span v-else>{{ !comparison?.grade ? '级别未设置，暂不计算同级平均' : comparison.peerCount == null ? '同级平均暂缺' : !comparison.peerCount ? '暂无同级同事，同级平均暂缺' : visitTab === 'reward' ? '奖励按日志所属月统计，标准按中等评分100%计算' : '同人同日同客户计1次；本月实际统计至今日' }}</span>
              </div>
            </div>
          </section>

          <section class="personal-section" data-personal-section="products">
            <header class="section-head">
              <button type="button" class="section-toggle" :aria-expanded="!closed.includes('products')"
                :aria-label="(closed.includes('products') ? '展开' : '收起') + '产品贡献'" @click="toggleSection('products')">
                <ChevronDown :size="14" aria-hidden="true" /><h3>产品贡献</h3>
              </button>
              <span class="section-summary">{{ periodLabel }}</span>
            </header>
            <div v-if="!closed.includes('products')" class="section-body">
              <div class="section-controls"><span>本人已签商机</span>
                <span v-if="compareProduct" class="product-legend" aria-label="图例">
                  <i :class="{ 'is-child': productsOpen.length }"></i>{{ year }}<i class="is-prior"></i>{{ year - 1 }}同期
                </span>
                <label class="control-label"><input v-model="compareProduct" type="checkbox" aria-label="个人产品贡献年度对比" />年度对比</label>
              </div>
              <p v-if="data?.productDistribution?.tree?.some(row => row.missingAmountCount)
                || compareProduct && data?.productDistribution?.previous?.tree?.some(row => row.missingAmountCount)"
                class="finance-basis">* 金额待完善，显示已知小计</p>
              <div class="tree-scroll product-tree" tabindex="0" aria-label="个人产品贡献分类图">
                <PersonalTree v-model:expanded="productsOpen" :rows="data?.productDistribution?.tree"
                  :previous-rows="data?.productDistribution?.previous?.tree" :compare="compareProduct"
                  :previous-period="(year - 1) + '年同期'" />
              </div>
            </div>
          </section>

          <div v-if="data.expenseTree" class="finance-section" :data-resizing="financeResizing || undefined">
            <div ref="financeScroll" class="finance-overflow" tabindex="0" role="region" aria-label="个人销售费用与提成">
              <div class="finance-row" :style="financeMetrics.style">
                <section id="personal-sales-expenses" class="finance-pane" data-personal-section="expenses">
                  <header class="section-head finance-head"><h3>销售费用</h3>
                    <span class="section-summary">{{ periodLabel }}{{ expenseTotal?.amount == null ? '' : ' · ' + money(expenseTotal.amount) }}</span>
                    <label class="control-label"><input type="checkbox" disabled />演示数据</label>
                    <label class="control-label"><input v-model="compareExpense" type="checkbox" aria-label="个人销售费用年度对比" />年度对比</label>
                    <span class="finance-scope">本人</span>
                  </header>
                  <div class="section-body tree-scroll expense-tree" tabindex="0" aria-label="销售费用分类图">
                    <PersonalTree v-model:expanded="expensesOpen" kind="expenses" :rows="data.expenseTree.tree"
                      :previous-rows="data.expenseTree.previous?.tree" :compare="compareExpense"
                      :previous-period="(year - 1) + '年' + (month ? month + '月' : '同期')" />
                  </div>
                  <div class="expense-summary" aria-live="polite"><strong>合计</strong>
                    <strong>{{ money(expenseTotal?.amount) }}</strong><span>{{ quantity(expenseTotal?.count, '笔') }}</span>
                  </div>
                  <p v-if="expenseTotal?.count === 0" class="finance-basis">本期暂无费用记录</p>
                </section>
                <div class="finance-split" role="separator" tabindex="0" aria-label="销售费用与提成计算分栏宽度"
                  title="销售费用与提成计算分栏宽度" aria-orientation="vertical"
                  aria-controls="personal-sales-expenses personal-sales-commission" :aria-valuenow="Math.round(financeShare)"
                  aria-valuemin="1" aria-valuemax="99" @pointerdown="splitFinance" @keydown="splitKeyboard"
                  @dblclick="resizeFinance(defaultFinanceShare)" />
                <section id="personal-sales-commission" class="finance-pane" data-personal-section="commission">
                  <header class="section-head finance-head"><h3>提成计算</h3>
                    <label class="control-label"><input type="checkbox" disabled />演示数据</label>
                    <span class="section-summary">{{ periodLabel }}</span><span class="finance-scope">本人</span>
                  </header>
                  <p class="finance-basis">本人已签商机提成估算 · 按原看板口径</p>
                  <div class="section-body" tabindex="0" aria-label="个人提成明细">
                    <table class="performance-table"><thead><tr><th scope="col">项目</th><th scope="col">金额</th></tr></thead>
                      <tbody><tr v-for="[label, value] in commissionRows" :key="label">
                        <th scope="row">{{ label }}</th><td :class="{ negative: value < 0 }">{{ money(value) }}</td>
                      </tr></tbody>
                    </table>
                  </div>
                </section>
              </div>
            </div>
          </div>
        </div>
        </template>
      </template>
    </div>
  </aside>
</template>

<style scoped src="./crm-workbench-personal_web.css"></style>
