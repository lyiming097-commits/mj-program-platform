<script setup>
import { computed } from 'vue';
import VChart from 'vue-echarts';
import { use } from 'echarts/core';
import { BarChart, LineChart, PieChart } from 'echarts/charts';
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { BarChart3, TrendingUp, Users } from '@lucide/vue';
import { customers } from './mock-data_phone.js';

use([BarChart, LineChart, PieChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer]);

const props = defineProps({ subPage: String });

const monthLabels = ['1月', '2月', '3月', '4月', '5月', '6月'];
const salesTrend = [
  { month: '1月', 销售额: 180, 回款额: 140 },
  { month: '2月', 销售额: 220, 回款额: 190 },
  { month: '3月', 销售额: 160, 回款额: 150 },
  { month: '4月', 销售额: 310, 回款额: 280 },
  { month: '5月', 销售额: 275, 回款额: 240 },
  { month: '6月', 销售额: 340, 回款额: 300 },
];
const custTrend = [
  { month: '1月', 新增客户: 8, 流失客户: 1 },
  { month: '2月', 新增客户: 12, 流失客户: 2 },
  { month: '3月', 新增客户: 7, 流失客户: 0 },
  { month: '4月', 新增客户: 15, 流失客户: 3 },
  { month: '5月', 新增客户: 11, 流失客户: 1 },
  { month: '6月', 新增客户: 18, 流失客户: 2 },
];
const weekData = [
  { day: '周一', 拜访数: 18, 商机数: 6 },
  { day: '周二', 拜访数: 12, 商机数: 4 },
  { day: '周三', 拜访数: 20, 商机数: 8 },
  { day: '周四', 拜访数: 15, 商机数: 5 },
  { day: '周五', 拜访数: 22, 商机数: 9 },
];

const pieColors = ['#3b82f6', '#22c55e', '#f59e0b', '#ef4444', '#8b5cf6', '#06b6d4'];
const industryData = computed(() => ['互联网', '制造业', '金融', '医疗', '教育', '零售'].map((name, i) => ({
  name,
  value: customers.filter(c => c.industry === name).length,
  itemStyle: { color: pieColors[i] },
})));

const cardCls = 'rounded-lg border border-gray-200 bg-white p-4';
const statCards = [
  { title: '本月销售额', value: '¥1,280万', icon: BarChart3, color: 'text-blue-600 bg-blue-50', sub: '环比 +12%' },
  { title: '客户总量', value: customers.length, icon: Users, color: 'text-green-600 bg-green-50' },
  { title: '商机转化率', value: '35%', icon: TrendingUp, color: 'text-purple-600 bg-purple-50' },
];

const baseGrid = { left: 8, right: 16, top: 36, bottom: 4, containLabel: true };

const salesOption = computed(() => ({
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, formatter: p => p.map(s => `${s.marker}${s.seriesName}: ${s.value}万`).join('<br/>') },
  legend: { data: ['销售额', '回款额'], top: 0, itemWidth: 12, itemHeight: 8, textStyle: { fontSize: 12 } },
  grid: baseGrid,
  xAxis: { type: 'category', data: salesTrend.map(d => d.month), axisLabel: { fontSize: 12 } },
  yAxis: { type: 'value', axisLabel: { fontSize: 12, formatter: v => `${v}万` } },
  series: [
    { name: '销售额', type: 'bar', data: salesTrend.map(d => d.销售额), barWidth: 24, itemStyle: { color: '#3b82f6', borderRadius: [4, 4, 0, 0] } },
    { name: '回款额', type: 'bar', data: salesTrend.map(d => d.回款额), barWidth: 24, itemStyle: { color: '#22c55e', borderRadius: [4, 4, 0, 0] } },
  ],
}));

const customerOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['新增客户', '流失客户'], top: 0, itemWidth: 12, itemHeight: 8, textStyle: { fontSize: 12 } },
  grid: baseGrid,
  xAxis: { type: 'category', data: custTrend.map(d => d.month), axisLabel: { fontSize: 12 } },
  yAxis: { type: 'value', axisLabel: { fontSize: 12 } },
  series: [
    { name: '新增客户', type: 'line', smooth: true, data: custTrend.map(d => d.新增客户), lineStyle: { width: 2, color: '#3b82f6' }, itemStyle: { color: '#3b82f6' }, symbolSize: 6 },
    { name: '流失客户', type: 'line', smooth: true, data: custTrend.map(d => d.流失客户), lineStyle: { width: 2, color: '#ef4444' }, itemStyle: { color: '#ef4444' }, symbolSize: 6 },
  ],
}));

const industryOption = computed(() => ({
  tooltip: { trigger: 'item', formatter: '{b}: {c}' },
  series: [{
    type: 'pie',
    radius: ['40%', '64%'],
    center: ['50%', '52%'],
    data: industryData.value,
    label: { fontSize: 11, formatter: '{b}: {c}' },
  }],
}));

const trendOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['拜访数', '商机数'], top: 0, itemWidth: 12, itemHeight: 8, textStyle: { fontSize: 12 } },
  grid: baseGrid,
  xAxis: { type: 'category', data: weekData.map(d => d.day), axisLabel: { fontSize: 12 } },
  yAxis: { type: 'value', axisLabel: { fontSize: 12 } },
  series: [
    { name: '拜访数', type: 'line', smooth: true, data: weekData.map(d => d.拜访数), lineStyle: { width: 2, color: '#3b82f6' }, itemStyle: { color: '#3b82f6' } },
    { name: '商机数', type: 'line', smooth: true, data: weekData.map(d => d.商机数), lineStyle: { width: 2, color: '#8b5cf6' }, itemStyle: { color: '#8b5cf6' } },
  ],
}));
</script>

<template>
  <div v-if="subPage === 'crm-reports-sales'" class="space-y-4">
    <div :class="cardCls">
      <h3 class="mb-3 text-sm text-gray-700">销售额与回款趋势</h3>
      <v-chart :option="salesOption" style="height:280px" autoresize />
    </div>
  </div>

  <div v-else-if="subPage === 'crm-reports-customer'" class="space-y-4">
    <div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <div :class="cardCls">
        <h3 class="mb-3 text-sm text-gray-700">客户增长趋势</h3>
        <v-chart :option="customerOption" style="height:250px" autoresize />
      </div>
      <div :class="cardCls">
        <h3 class="mb-3 text-sm text-gray-700">行业分布</h3>
        <v-chart :option="industryOption" style="height:250px" autoresize />
      </div>
    </div>
  </div>

  <div v-else-if="subPage === 'crm-reports-trend'" :class="cardCls">
    <h3 class="mb-3 text-sm text-gray-700">本周业务趋势</h3>
    <v-chart :option="trendOption" style="height:280px" autoresize />
  </div>

  <div v-else class="space-y-4">
    <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <div v-for="card in statCards" :key="card.title" class="flex items-start gap-3 rounded-lg border border-gray-200 bg-white p-4">
        <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg" :class="card.color">
          <component :is="card.icon" class="h-5 w-5" />
        </div>
        <div class="min-w-0">
          <p class="truncate text-sm text-gray-500">{{ card.title }}</p>
          <p class="mt-0.5 text-2xl text-gray-900">{{ card.value }}</p>
          <p v-if="card.sub" class="mt-0.5 text-xs text-gray-400">{{ card.sub }}</p>
        </div>
      </div>
    </div>
    <div :class="cardCls">
      <h3 class="mb-3 text-sm text-gray-700">销售额与回款趋势</h3>
      <v-chart :option="salesOption" style="height:280px" autoresize />
    </div>
  </div>
</template>

<style scoped>
.space-y-4 {
  min-height: 0;
}

.rounded-lg {
  border-radius: 10px !important;
}

.grid.grid-cols-2 {
  gap: 0.65rem;
}

@media (max-width: 420px) {
  .grid.grid-cols-2 {
    grid-template-columns: minmax(0, 1fr);
  }
}

.border.border-gray-200.bg-white {
  box-shadow: 0 10px 26px rgba(148, 163, 184, 0.12);
}

.text-2xl {
  font-size: 1.35rem !important;
  line-height: 1.75rem !important;
}
</style>
