<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { BarChart3, X } from "@lucide/vue";
import { numericAmount, splitAmountStages } from "./opportunityDisplay";
const props = defineProps({ groups: { type: Array, default: () => [] }, suspended: Boolean });
const open = ref(false), trigger = ref(null), panel = ref(null), style = ref({});
const selected = ref(new Set(props.groups.map(group => group.name)));
watch(() => props.groups.map(group => group.name), (names, previous = []) => {
  selected.value = new Set(names.filter(name => selected.value.has(name) || !previous.includes(name)));
});
watch(() => props.suspended, value => { if (value) close(); });
const rows = computed(() => props.groups.map(group => ({ name: group.name, total: group.items.reduce((sum, row) => sum + (numericAmount(row.ourAmount) ?? 0), 0), active: group.items.filter(row => row.projectSituation === '主动项目').reduce((sum, row) => sum + (numericAmount(row.ourAmount) ?? 0), 0), passive: group.items.filter(row => row.projectSituation === '被动项目').reduce((sum, row) => sum + (numericAmount(row.ourAmount) ?? 0), 0) })));
const totals = computed(() => rows.value.filter(row => selected.value.has(row.name)).reduce((sum, row) => ({ total: sum.total + row.total, active: sum.active + (splitAmountStages.has(row.name) ? row.active : 0), passive: sum.passive + (splitAmountStages.has(row.name) ? row.passive : 0) }), { total: 0, active: 0, passive: 0 }));
function position() {
  if (!open.value || !trigger.value) return;
  const rect = trigger.value.getBoundingClientRect();
  style.value = { left: `${Math.max(8, Math.min(rect.right - 520, window.innerWidth - 528))}px`, top: `${rect.bottom + 6}px`, maxHeight: `${window.innerHeight - rect.bottom - 16}px` };
}
async function toggle() { open.value = !open.value; if (open.value) { position(); await nextTick(); panel.value?.querySelector('button')?.focus(); } }
function close(focus = false) { open.value = false; if (focus) trigger.value?.focus(); }
function outside(event) { if (!trigger.value?.contains(event.target) && !panel.value?.contains(event.target)) close(); }
function toggleStage(name) { const next = new Set(selected.value); next.has(name) ? next.delete(name) : next.add(name); selected.value = next; }
onMounted(() => { document.addEventListener('pointerdown', outside); document.addEventListener('focusin', outside); window.addEventListener('resize', position); window.addEventListener('scroll', position, true); });
onBeforeUnmount(() => { document.removeEventListener('pointerdown', outside); document.removeEventListener('focusin', outside); window.removeEventListener('resize', position); window.removeEventListener('scroll', position, true); });
</script>
<template>
  <button ref="trigger" type="button" class="opp-toolbar-button" :class="{ 'is-active': open }" aria-haspopup="dialog" :aria-expanded="open" @click="toggle" @keydown.esc.stop.prevent="close(true)"><BarChart3 />金额统计</button>
  <Teleport to="body"><section v-if="open" ref="panel" role="dialog" aria-label="金额统计（万元）" class="opportunity-amount-stats" :style="style" @keydown.esc.stop.prevent="close(true)">
    <header><strong>金额统计 (万元)</strong><button type="button" aria-label="关闭金额统计" @click="close(true)"><X /></button></header>
    <table aria-label="商机阶段金额汇总"><thead><tr><th>阶段</th><th>合计</th><th>我方主动</th><th>我方被动</th></tr></thead><tbody><tr v-for="row in rows" :key="row.name" :class="{ 'is-muted': !selected.has(row.name) }"><th><label><input type="checkbox" :checked="selected.has(row.name)" @change="toggleStage(row.name)" />{{ row.name }}</label></th><td>{{ (row.total / 10000).toFixed(2) }}</td><td>{{ splitAmountStages.has(row.name) ? (row.active / 10000).toFixed(2) : '-' }}</td><td>{{ splitAmountStages.has(row.name) ? (row.passive / 10000).toFixed(2) : '-' }}</td></tr></tbody><tfoot><tr><th>合计 ({{ selected.size }}项)</th><td>{{ (totals.total / 10000).toFixed(2) }}</td><td>{{ (totals.active / 10000).toFixed(2) }}</td><td>{{ (totals.passive / 10000).toFixed(2) }}</td></tr></tfoot></table>
  </section></Teleport>
</template>
<style scoped>
.opportunity-amount-stats { position: fixed; z-index: 90; width: 520px; max-width: calc(100vw - 16px); overflow: auto; padding: 4px; border: 1px solid #f3f4f6; border-radius: 12px; background: white; box-shadow: 0 12px 24px rgb(0 0 0 / 12%); color: #374151; font-size: 12px; }
header { display: flex; align-items: center; justify-content: space-between; padding: 10px 12px; border-bottom: 1px solid #f9fafb; font-size: 13px; }
header button { border: 0; padding: 0; background: none; color: #9ca3af; }
header svg { width: 14px; height: 14px; }
table { width: 100%; border-collapse: collapse; }
th, td { padding: 8px; border-bottom: 1px solid #f9fafb; font-weight: 500; }
thead th { color: #6b7280; text-align: center; }
td { text-align: right; font-family: ui-monospace, monospace; }
label { display: flex; gap: 8px; align-items: center; justify-content: center; cursor: pointer; white-space: nowrap; }
input { width: 14px; height: 14px; accent-color: #2563eb; }
tfoot { background: #f9fafb; border-top: 2px solid #f3f4f6; }
tfoot th, tfoot td { font-size: 13px; font-weight: 700; }
tfoot td { color: #2563eb; }
.is-muted { opacity: .5; }
</style>
