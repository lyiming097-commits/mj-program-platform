<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import { X } from '@lucide/vue';
import { apiGet } from '@/api';
import { formatMapMetric } from './customer-map-metrics_web.js';

const props = defineProps({ opportunity: { type: Object, required: true } });
const emit = defineEmits(['close']);
const dialog = ref(null);
const item = ref(null);
const error = ref('');
const busy = ref(true);
const titleId = useId();
let sequence = 0;
let opener;
let drag;

const fields = computed(() => {
  const row = item.value;
  if (!row) return [];
  return [
    ['商机阶段', row.stage], ['状态', row.status], ['终端用户', row.customerName],
    ['项目地区', [...new Set([props.opportunity.province, props.opportunity.city, props.opportunity.district].filter(Boolean))].join(' ')],
    ['业务员', row.owner], ['业务部门', row.department || row.dept || row.departmentNames?.join('、')],
    ['我司金额', row.ourAmount == null ? '' : formatMapMetric(row.ourAmount, '现有商机')],
    ['项目总金额', row.totalAmount == null ? '' : formatMapMetric(row.totalAmount, '现有商机')],
    ['项目月份', row.projectTime], ['预计成交日期', row.expectedCloseDate], ['成交概率', row.probability == null ? '' : `${row.probability}%`],
    ['订单类型', row.orderType], ['投标日期', row.bidTime], ['阶段说明', row.stageDesc],
    ['项目概况', row.overview], ['采购需求', row.purchaseNeed], ['可参与内容', row.canParticipate], ['不可参与内容', row.cannotParticipate],
  ].filter(([, value]) => value !== undefined && value !== null && value !== '');
});

async function load() {
  const token = ++sequence;
  item.value = null;
  busy.value = true;
  error.value = '';
  try {
    const detail = await apiGet(`/api/crm/opportunities/${encodeURIComponent(props.opportunity.id)}`);
    if (!detail.item) throw new Error('商机数据不可用');
    if (token === sequence) item.value = detail.item;
  } catch (cause) {
    if (token === sequence) error.value = cause?.message || '商机详情加载失败';
  } finally {
    if (token === sequence) busy.value = false;
  }
}

function start(event) {
  if (!event.isPrimary || event.button !== 0 || event.target.closest('button')) return;
  const box = dialog.value.getBoundingClientRect();
  drag = { id: event.pointerId, x: event.clientX - box.left, y: event.clientY - box.top };
  event.preventDefault();
  event.currentTarget.setPointerCapture(event.pointerId);
}

function move(event) {
  if (event.pointerId !== drag?.id) return;
  const node = dialog.value;
  const left = Math.max(0, Math.min(window.innerWidth - node.offsetWidth, event.clientX - drag.x));
  const top = Math.max(0, Math.min(window.innerHeight - node.offsetHeight, event.clientY - drag.y));
  Object.assign(node.style, { inset: `${top}px auto auto ${left}px`, margin: '0' });
}

watch(() => props.opportunity.id, async () => {
  opener ??= document.activeElement;
  await nextTick();
  if (dialog.value && !dialog.value.open) dialog.value.showModal();
  await load();
}, { immediate: true });
onBeforeUnmount(() => {
  sequence += 1;
  if (opener?.isConnected) nextTick(() => opener.focus({ preventScroll: true }));
});
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" :aria-labelledby="titleId" class="crm-map-opportunity-detail" @keydown.esc.prevent.stop="dialog.close()" @close="emit('close')">
      <header @pointerdown="start" @pointermove="move" @lostpointercapture="drag = null">
        <h2 :id="titleId">{{ item?.name || opportunity.name }}</h2>
        <button type="button" aria-label="关闭商机详情" autofocus @click="dialog.close()"><X :size="18" /></button>
      </header>
      <p v-if="busy" class="p-4 text-sm text-slate-500" role="status">商机详情加载中…</p>
      <p v-else-if="error" class="flex gap-3 p-4 text-sm text-red-700" role="alert">{{ error }} <button type="button" class="text-blue-700 underline" @click="load">重试</button></p>
      <dl v-else>
        <div v-for="[label, value] in fields" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></div>
      </dl>
    </dialog>
  </Teleport>
</template>

<style scoped>
.crm-map-opportunity-detail { position:fixed; inset:0; width:min(620px,calc(100vw - 24px)); max-height:min(740px,calc(100dvh - 24px)); margin:auto; padding:0; overflow:auto; border:1px solid #cbd5e1; border-radius:8px; background:white; color:#0f172a; box-shadow:0 12px 36px #0f172a26; }
.crm-map-opportunity-detail::backdrop { background:#0f172a40; }
.crm-map-opportunity-detail header { position:sticky; top:0; display:flex; align-items:center; justify-content:space-between; gap:12px; padding:8px 14px; background:white; border-bottom:1px solid #e2e8f0; cursor:move; touch-action:none; }
.crm-map-opportunity-detail header button { display:grid; flex:none; place-items:center; width:30px; height:30px; border-radius:4px; color:#475569; }
.crm-map-opportunity-detail header button:hover { background:#f1f5f9; }
.crm-map-opportunity-detail h2 { margin:0; font-size:15px; font-weight:600; overflow-wrap:anywhere; }
.crm-map-opportunity-detail dl { margin:0; padding:4px 14px 10px; }
.crm-map-opportunity-detail dl div { display:grid; grid-template-columns:88px minmax(0,1fr); gap:8px; padding:7px 0; border-bottom:1px solid #f1f5f9; font-size:13px; }
.crm-map-opportunity-detail dt { color:#475569; }
.crm-map-opportunity-detail dd { margin:0; white-space:pre-wrap; overflow-wrap:anywhere; }
</style>
