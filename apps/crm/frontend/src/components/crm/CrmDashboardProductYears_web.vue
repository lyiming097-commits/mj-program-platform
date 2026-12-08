<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { loadLoginSession } from '@/session';
import { loadCrmDashboard } from './crm-api_web.js';

const props = defineProps({ year: Number, scope: Object, availableYears: Array });
const enabled = ref(false), selected = ref([]), cache = ref({});
const palette = ['#0d8170', '#b96c13', '#9757bc', '#c04463', '#207f9d', '#647b24', '#9b5a34', '#435b9a'];
const actor = String(loadLoginSession()?.userId || '');
const preference = computed(() => `crm-product-annual-years:${JSON.stringify([actor, props.scope?.mode, props.scope?.id || ''])}`);
const validYear = year => Number.isInteger(year) && year >= 2000 && year < props.year;
const ordered = years => [...new Set(years.map(Number))].filter(validYear).sort((a, b) => b - a);
const choices = computed(() => ordered([...(props.availableYears || []), ...selected.value,
  ...Array.from({ length: 5 }, (_, index) => props.year - index - 1)]));
const color = year => year === props.year ? '#2563eb' : palette[props.year - year - 1] || `hsl(${(year * 137.508) % 360} 55% 40%)`;
let generation = 0;

function save() {
  if (!actor) return;
  try { localStorage.setItem(preference.value, JSON.stringify({ enabled: enabled.value, years: selected.value })); } catch { /* preference only */ }
}

async function load(year) {
  if (cache.value[year]?.loading || cache.value[year]?.products || !props.scope?.mode) return;
  const version = generation, mode = props.scope.mode, scopeId = String(props.scope.id || '');
  cache.value = { ...cache.value, [year]: { loading: true } };
  try {
    const result = await loadCrmDashboard(mode === 'visible' ? { year } : { year, mode, scopeId });
    if (version !== generation) return;
    if (Number(result?.year) !== year || result.scope?.mode !== mode || String(result.scope?.id || '') !== scopeId || !result.products) {
      throw new Error('返回的年份或查看范围不一致');
    }
    cache.value = { ...cache.value, [year]: { products: result.products } };
  } catch (error) {
    if (version === generation) cache.value = { ...cache.value, [year]: { error: error?.message || '年份数据读取失败' } };
  }
}

function toggle(value) {
  enabled.value = value;
  save();
  if (value) selected.value.forEach(load);
}

function select(year, checked) {
  selected.value = ordered(checked ? [...selected.value, year] : selected.value.filter(item => item !== year));
  save();
  if (checked) void load(year);
}

watch([preference, () => props.year], () => {
  generation++;
  cache.value = {};
  let saved;
  if (actor) try { saved = JSON.parse(localStorage.getItem(preference.value)); } catch { /* preference only */ }
  enabled.value = saved?.enabled === true;
  selected.value = ordered(Array.isArray(saved?.years) ? saved.years : []);
  if (enabled.value) selected.value.forEach(load);
}, { immediate: true });
const series = computed(() => enabled.value ? selected.value.filter(year => cache.value[year]?.products).map(year => ({
  year, color: color(year), products: cache.value[year].products,
})) : []);
onBeforeUnmount(() => { generation++; });
</script>

<template>
  <section class="prototype-dashboard-widget" data-dashboard-widget="productContribution">
    <header class="prototype-dashboard-widget-head">
      <div class="prototype-dashboard-widget-title"><h2>产品分布</h2></div>
      <div class="prototype-dashboard-widget-head-actions">
        <label class="dashboard-year-toggle"><input type="checkbox" :checked="enabled" @change="toggle($event.target.checked)">年度对比</label>
        <span class="prototype-dashboard-scope-chip">{{ scope?.label }}</span>
      </div>
    </header>
    <template v-if="enabled">
    <div class="dashboard-year-options" role="group" aria-label="产品对比年份">
      <label :style="{ '--year-color': color(year) }"><input type="checkbox" checked disabled><i aria-hidden="true" />{{ year }}年（当前）</label>
      <label v-for="option in choices" :key="option" :style="{ '--year-color': color(option) }">
        <input type="checkbox" :checked="selected.includes(option)" :aria-label="`对比${option}年`" @change="select(option, $event.target.checked)"><i aria-hidden="true" />{{ option }}年
      </label>
    </div>
    <div class="dashboard-year-status" aria-live="polite">
      <template v-for="option in selected" :key="option">
        <span v-if="cache[option]?.loading">{{ option }}年读取中…</span>
        <span v-else-if="cache[option]?.error" role="alert">{{ option }}年：{{ cache[option].error }} <button type="button" @click="load(option)">重试{{ option }}年</button></span>
      </template>
    </div>
    </template>
    <div class="prototype-dashboard-widget-body dashboard-tree-body"><slot :series="series" /></div>
  </section>
</template>

<style scoped>
.dashboard-year-toggle, .dashboard-year-options label { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; }
.dashboard-year-toggle { font-size: 12px; }
.dashboard-year-options { display: flex; flex-wrap: wrap; gap: 5px 12px; padding: 6px 10px; border-bottom: 1px solid #e2e8f0; background: #f8fafc; font-size: 11px; }
.dashboard-year-options i { width: 7px; height: 7px; border-radius: 2px; background: var(--year-color); }
.dashboard-year-status { color: #64748b; font-size: 11px; }
.dashboard-year-status > span { display: block; padding: 3px 10px; }
.dashboard-year-status [role="alert"] { color: #be123c; }
.dashboard-year-status button { text-decoration: underline; }
</style>
