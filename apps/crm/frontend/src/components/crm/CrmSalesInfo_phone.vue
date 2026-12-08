<script setup>
import { computed } from 'vue';
import VChart from 'vue-echarts';
import { use } from 'echarts/core';
import { BarChart } from 'echarts/charts';
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { opportunities, owners } from './mock-data_phone.js';

use([BarChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer]);

const props = defineProps({ subPage: String });

const salesPersons = computed(() => {
  return owners.map(o => {
    const mine = opportunities.filter(op => op.owner === o);
    const won = mine.filter(op => op.stage === '已签合同');
    return {
      name: o,
      total: mine.length,
      won: won.length,
      amount: won.reduce((s, op) => s + op.amount, 0),
    };
  }).sort((a, b) => b.amount - a.amount);
});

const topAmount = computed(() => salesPersons.value[0]?.amount || 1);

const rankingChartOption = computed(() => ({
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
  legend: { top: 0, data: ['商机数', '成交数', '客户数'], textStyle: { fontSize: 11 } },
  grid: { left: 8, right: 16, top: 36, bottom: 4, containLabel: true },
  xAxis: { type: 'category', data: salesPersons.value.map(s => s.name), axisLabel: { fontSize: 11 } },
  yAxis: { type: 'value', axisLabel: { fontSize: 11 } },
  series: [
    {
      name: '商机数', type: 'bar', barMaxWidth: 22,
      data: salesPersons.value.map(s => s.total),
      itemStyle: { color: '#6366f1', borderRadius: [4, 4, 0, 0] },
    },
    {
      name: '成交数', type: 'bar', barMaxWidth: 22,
      data: salesPersons.value.map(s => s.won),
      itemStyle: { color: '#22c55e', borderRadius: [4, 4, 0, 0] },
    },
  ],
}));

// Fixed seeded performance data
const perfData = [
  { month: '1月', target: 350, actual: 280 },
  { month: '2月', target: 320, actual: 310 },
  { month: '3月', target: 400, actual: 350 },
  { month: '4月', target: 380, actual: 420 },
  { month: '5月', target: 450, actual: 390 },
  { month: '6月', target: 500, actual: 460 },
];

const perfChartOption = computed(() => ({
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, formatter: (p) => p.map(s => `${s.marker}${s.seriesName}: ${s.value}万`).join('<br/>') },
  legend: { top: 0, data: ['目标', '实际'], textStyle: { fontSize: 11 } },
  grid: { left: 8, right: 16, top: 36, bottom: 4, containLabel: true },
  xAxis: { type: 'category', data: perfData.map(d => d.month), axisLabel: { fontSize: 11 } },
  yAxis: { type: 'value', axisLabel: { fontSize: 11, formatter: v => `${v}万` } },
  series: [
    {
      name: '目标', type: 'bar', barMaxWidth: 28,
      data: perfData.map(d => d.target),
      itemStyle: { color: '#94a3b8', borderRadius: [4, 4, 0, 0] },
    },
    {
      name: '实际', type: 'bar', barMaxWidth: 28,
      data: perfData.map(d => d.actual),
      itemStyle: { color: '#3b82f6', borderRadius: [4, 4, 0, 0] },
    },
  ],
}));

// Fixed seeded target data
const targetData = [
  { name: '张伟', target: 480, actual: 390 },
  { name: '李娜', target: 420, actual: 380 },
  { name: '王芳', target: 350, actual: 310 },
  { name: '刘强', target: 500, actual: 450 },
  { name: '陈静', target: 380, actual: 290 },
  { name: '赵磊', target: 300, actual: 260 },
  { name: '孙倩', target: 420, actual: 200 },
  { name: '周建', target: 360, actual: 330 },
];

function pctColor(pct) {
  return pct >= 80 ? 'bg-emerald-500' : pct >= 50 ? 'bg-sky-500' : 'bg-orange-500';
}
function pctTextColor(pct) {
  return pct >= 80 ? 'text-emerald-600' : pct >= 50 ? 'text-sky-600' : 'text-orange-600';
}
</script>

<template>
  <!-- Overview -->
  <div v-if="subPage === 'crm-sales-overview'" class="mx-auto max-w-7xl space-y-6">
    <div class="grid grid-cols-2 gap-4 xl:grid-cols-4">
      <div class="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="text-sm text-slate-500">销售团队</div>
        <div class="mt-3 text-3xl font-semibold text-sky-600">{{ owners.length }}</div>
        <div class="mt-1 text-xs text-slate-400">人</div>
      </div>
      <div class="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="text-sm text-slate-500">本月成交</div>
        <div class="mt-3 text-3xl font-semibold text-emerald-600">
          {{ Math.round(salesPersons.reduce((s, p) => s + p.amount, 0) / 10000) }}万
        </div>
      </div>
      <div class="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="text-sm text-slate-500">目标完成率</div>
        <div class="mt-3 text-3xl font-semibold text-violet-600">78%</div>
      </div>
      <div class="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm">
        <div class="text-sm text-slate-500">人均商机</div>
        <div class="mt-3 text-3xl font-semibold text-amber-600">{{ Math.round(opportunities.length / owners.length) }}</div>
        <div class="mt-1 text-xs text-slate-400">个</div>
      </div>
    </div>

    <div class="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div class="border-b border-slate-100 bg-slate-50 px-5 py-3 text-sm font-semibold text-slate-900">销售业绩排行</div>
      <div class="divide-y divide-slate-50">
        <div v-for="(s, i) in salesPersons" :key="s.name" class="flex items-center gap-4 px-5 py-3">
          <div
            class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold"
            :class="i === 0 ? 'bg-amber-400 text-white' : i === 1 ? 'bg-slate-400 text-white' : i === 2 ? 'bg-orange-400 text-white' : 'bg-slate-100 text-slate-500'"
          >
            {{ i + 1 }}
          </div>
          <span class="w-14 text-sm text-slate-800">{{ s.name }}</span>
          <div class="flex-1 h-4 overflow-hidden rounded-full bg-slate-100">
            <div
              class="h-full rounded-full bg-sky-500 transition-all"
              :style="{ width: `${topAmount > 0 ? (s.amount / topAmount) * 100 : 0}%` }"
            ></div>
          </div>
          <span class="w-20 text-right text-sm font-semibold text-slate-700">{{ Math.round(s.amount / 10000) }}万</span>
          <span class="w-16 text-right text-xs text-slate-400">{{ s.won }}单成交</span>
        </div>
      </div>
    </div>
  </div>

  <!-- Ranking Chart -->
  <div v-else-if="subPage === 'crm-sales-ranking'" class="mx-auto max-w-7xl">
    <div class="rounded-3xl border border-slate-200 bg-white p-6 shadow-sm">
      <div class="mb-4 text-sm font-semibold text-slate-900">团队业绩对比</div>
      <v-chart :option="rankingChartOption" style="height:320px" autoresize />
    </div>
  </div>

  <!-- Performance vs Target -->
  <div v-else-if="subPage === 'crm-sales-performance'" class="mx-auto max-w-7xl">
    <div class="rounded-3xl border border-slate-200 bg-white p-6 shadow-sm">
      <div class="mb-4 text-sm font-semibold text-slate-900">目标 vs 实际（近6个月）</div>
      <v-chart :option="perfChartOption" style="height:320px" autoresize />
    </div>
  </div>

  <!-- Targets -->
  <div v-else-if="subPage === 'crm-sales-targets'" class="mx-auto max-w-7xl">
    <div class="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div class="mb-5 text-sm font-semibold text-slate-900">销售目标管理</div>
      <div class="space-y-4">
        <div v-for="d in targetData" :key="d.name" class="flex items-center gap-4">
          <span class="w-14 text-sm text-slate-800">{{ d.name }}</span>
          <div class="relative flex-1 h-5 overflow-hidden rounded-full bg-slate-100">
            <div
              class="h-full rounded-full transition-all"
              :class="pctColor(Math.round(d.actual / d.target * 100))"
              :style="{ width: `${Math.min(Math.round(d.actual / d.target * 100), 100)}%` }"
            ></div>
          </div>
          <span class="w-28 text-right text-sm text-slate-600">{{ d.actual }}/{{ d.target }}万</span>
          <span
            class="w-10 text-right text-xs font-semibold"
            :class="pctTextColor(Math.round(d.actual / d.target * 100))"
          >{{ Math.round(d.actual / d.target * 100) }}%</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.max-w-7xl {
  max-width: none !important;
  width: 100%;
}

.rounded-3xl,
.rounded-2xl {
  border-radius: 10px !important;
}

.space-y-6 {
  gap: 0.75rem;
}

.grid.grid-cols-2 {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.65rem;
}

@media (max-width: 420px) {
  .grid.grid-cols-2 {
    grid-template-columns: minmax(0, 1fr);
  }
}

.border.border-slate-200.bg-white {
  box-shadow: 0 10px 26px rgba(148, 163, 184, 0.12);
}

.text-3xl {
  font-size: 1.45rem !important;
  line-height: 1.85rem !important;
}

.px-5 {
  padding-left: 0.85rem !important;
  padding-right: 0.85rem !important;
}

.p-6,
.p-5 {
  padding: 0.9rem !important;
}

.w-14,
.w-20,
.w-28 {
  width: auto !important;
}
</style>
