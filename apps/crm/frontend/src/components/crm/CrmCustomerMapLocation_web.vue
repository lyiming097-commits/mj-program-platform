<script setup>
import { computed, nextTick, onMounted, ref, useId } from 'vue';
import { X } from '@lucide/vue';
import { saveCustomer } from './crm-api_web.js';
import { customerMapAddressKey, customerMapLocation } from './customer-map-location_web.js';

const props = defineProps({ customer: { type: Object, required: true }, validateLocation: Function });
const emit = defineEmits(['close', 'saved']);
const titleId = useId();
const dialog = ref(null), continueButton = ref(null);
const initial = customerMapLocation(props.customer);
const longitude = ref(initial?.lng ?? ''), latitude = ref(initial?.lat ?? '');
const saving = ref(false), error = ref(''), confirm = ref(false);
const offset = ref({ x: 0, y: 0 });
const dirty = computed(() => String(longitude.value) !== String(initial?.lng ?? '') || String(latitude.value) !== String(initial?.lat ?? ''));
const searchText = computed(() => [props.customer.city, props.customer.address || props.customer.name].filter(Boolean).join(' '));
let drag, confirmTrigger;

onMounted(() => dialog.value.showModal());
defineExpose({ dirty, saving });

function requestClose() {
  if (saving.value) return;
  if (!dirty.value) { dialog.value.close(); return; }
  if (!confirm.value) {
    confirmTrigger = document.activeElement;
    confirm.value = true;
    nextTick(() => continueButton.value?.focus());
  }
}

function continueEditing() {
  confirm.value = false;
  nextTick(() => confirmTrigger?.focus());
}

function cancelDialog() {
  if (confirm.value) continueEditing();
  else requestClose();
}

function startDrag(event) {
  if (event.button !== 0 || event.target.closest('button')) return;
  event.currentTarget.setPointerCapture(event.pointerId);
  drag = { pointerId: event.pointerId, x: event.clientX, y: event.clientY,
    offset: offset.value, rect: dialog.value.getBoundingClientRect() };
}

function moveDrag(event) {
  if (drag?.pointerId !== event.pointerId) return;
  const dx = Math.max(8 - drag.rect.left, Math.min(window.innerWidth - drag.rect.right - 8, event.clientX - drag.x));
  const dy = Math.max(8 - drag.rect.top, Math.min(window.innerHeight - drag.rect.bottom - 8, event.clientY - drag.y));
  offset.value = { x: drag.offset.x + dx, y: drag.offset.y + dy };
}

async function save() {
  if (saving.value || confirm.value || props.customer.canEdit !== true) return;
  const lng = Number(longitude.value), lat = Number(latitude.value);
  if (longitude.value === '' || latitude.value === '' || !Number.isFinite(lng) || !Number.isFinite(lat)
    || Math.abs(lng) > 180 || Math.abs(lat) > 90) {
    error.value = '请输入有效的经纬度';
    return;
  }
  error.value = props.validateLocation?.(props.customer, { lng, lat }) || '';
  if (error.value) return;
  if (!dirty.value) { dialog.value.close(); return; }
  if (!props.customer.updatedAt) { error.value = '请刷新客户列表后重试'; return; }
  saving.value = true;
  error.value = '';
  try {
    const location = { lng, lat, source: 'manual', addressKey: customerMapAddressKey(props.customer),
      label: props.customer.name, precision: '人工标注' };
    const item = await saveCustomer({ id: props.customer.id, updatedAt: props.customer.updatedAt, locationOnly: true, location });
    if (!item?.id) throw new Error('地图位置保存失败');
    emit('saved', item);
    dialog.value.close();
  } catch (reason) {
    error.value = reason?.message || '地图位置保存失败';
  } finally { saving.value = false; }
}
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="crm-location-editor" :aria-labelledby="titleId"
      :style="{ transform: `translate(${offset.x}px, ${offset.y}px)` }" @cancel.prevent="cancelDialog" @close="emit('close')">
      <header @pointerdown="startDrag" @pointermove="moveDrag" @lostpointercapture="drag = null">
        <h2 :id="titleId">地图位置 · {{ customer.name }}</h2>
        <button type="button" :disabled="saving || confirm" aria-label="关闭地图位置" @click="requestClose"><X :size="16" aria-hidden="true" /></button>
      </header>
      <form v-show="!confirm" @submit.prevent="save">
        <p>{{ [customer.province, customer.city, 'WGS84'].filter(Boolean).join(' · ') }}</p>
        <p v-if="customer.address" class="break-words">客户地址：{{ customer.address }}</p>
        <div class="crm-location-search">
          <input type="search" aria-label="客户名称或详细地址" placeholder="客户名称、校区或详细地址" :value="searchText" disabled />
          <button type="button" title="公开地点查询暂不可用" disabled>查找位置</button>
        </div>
        <p v-if="initial?.label && !dirty" class="break-words">当前位置：{{ [initial.label, initial.precision].filter(Boolean).join(' · ') }}</p>
        <div class="crm-location-coordinates">
          <label>经度<input v-model="longitude" type="number" step="any" min="-180" max="180" required :disabled="saving" /></label>
          <label>纬度<input v-model="latitude" type="number" step="any" min="-90" max="90" required :disabled="saving" /></label>
        </div>
        <p v-if="error" role="alert" class="text-red-700">{{ error }}</p>
        <footer>
          <button type="button" :disabled="saving" @click="requestClose">取消</button>
          <button type="submit" :disabled="saving">{{ saving ? '保存中…' : '确认并保存位置' }}</button>
        </footer>
      </form>
      <section v-if="confirm" class="crm-location-confirm" role="alertdialog" aria-label="是否放弃修改">
        <p class="font-semibold text-slate-900">是否放弃修改</p>
        <p>当前地图位置尚未保存。</p>
        <footer>
          <button ref="continueButton" type="button" @click="continueEditing">继续编辑</button>
          <button type="button" @click="dialog.close()">确认放弃</button>
        </footer>
      </section>
    </dialog>
  </Teleport>
</template>

<style scoped>
.crm-location-editor { width:min(540px,calc(100vw - 24px)); max-height:calc(100dvh - 24px); margin:auto; padding:0; overflow:auto; border:1px solid var(--mj-border,#cbd5e1); border-radius:var(--mj-dialog-radius,8px); background:var(--mj-surface,#fff); color:var(--mj-body,#475569); box-shadow:0 16px 40px #0f172a30; font-size:13px; }
.crm-location-editor::backdrop { background:#0f172a20; }
header { display:flex; justify-content:space-between; align-items:center; gap:8px; padding:10px 14px; border-bottom:1px solid var(--mj-border,#e2e8f0); color:var(--mj-text,#0f172a); cursor:move; touch-action:none; user-select:none; }
h2 { margin:0; font-size:14px; font-weight:600; overflow-wrap:anywhere; }
header button { display:grid; flex:none; place-items:center; width:28px; height:28px; border-radius:4px; }
header button:hover:not(:disabled) { background:#f1f5f9; }
form,.crm-location-confirm { display:grid; gap:10px; padding:12px 14px; }
p { margin:0; }
.crm-location-search { display:flex; gap:6px; }
.crm-location-search input { flex:1; }
input,.crm-location-search button,footer button { min-width:0; padding:5px 8px; border:1px solid var(--mj-border,#cbd5e1); border-radius:4px; }
.crm-location-coordinates { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }
.crm-location-coordinates label { display:grid; gap:3px; }
.crm-location-coordinates input { width:100%; color:var(--mj-text,#0f172a); }
footer { display:flex; justify-content:flex-end; gap:8px; }
footer button[type="submit"] { border-color:var(--mj-primary,#1d4ed8); background:var(--mj-primary,#1d4ed8); color:#fff; }
button:disabled,input:disabled { cursor:default; opacity:.45; }
</style>
