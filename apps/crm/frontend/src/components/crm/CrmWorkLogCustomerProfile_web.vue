<script setup>
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { ChevronRight } from '@lucide/vue';
import { loadCustomer } from './crm-api_web.js';
import { loadCustomerCompleteness } from './customer-completeness-loader_web.js';

const CustomerDetail = defineAsyncComponent(() => import('./CrmCustomerManagement_web.vue'));
const props = defineProps({ customerId: { type: String, default: '' }, customerName: { type: String, default: '' }, externalBusy: Boolean,
  compact: Boolean, plain: Boolean, label: { type: String, default: '' }, compactValue: { type: Object, default: null }, readOnly: Boolean });
const emit = defineEmits(['saved', 'detail-open-change', 'completeness-change', 'retry', 'detail-error']);
const customer = ref(null);
const completeness = ref(null);
const loading = ref(false);
const error = ref('');
const detailTarget = ref(null);
const detailOpen = ref(false);
const detailRef = ref(null);
const rowRef = ref(null);
const opening = ref('');
let serial = 0;
let returnFocusTarget = null;
const busy = computed(() => Boolean(opening.value || detailRef.value?.isBusy?.()));
const dirty = computed(() => Boolean(detailRef.value?.hasPendingChanges?.()));
const completenessText = computed(() => completeness.value ? `${completeness.value.percent}%` : loading.value ? '读取中…' : '—');
const compactText = computed(() => props.compactValue?.percent != null ? `${props.compactValue.percent}%` : props.compactValue?.loading ? '读取中…' : '—');

async function load() {
  const request = ++serial;
  completeness.value = null;
  error.value = '';
  if (!props.customerId) { customer.value = null; loading.value = false; return; }
  loading.value = true;
  try {
    const result = await loadCustomerCompleteness(props.customerId);
    if (request !== serial) return;
    customer.value = result.customer;
    completeness.value = result.completeness;
    emit('completeness-change', { customerId: props.customerId, companyRatingLevel: result.companyRatingLevel, ...result.completeness });
  } catch (cause) {
    if (request === serial) error.value = cause?.message || '客户完善度读取失败，请重试';
  } finally { if (request === serial) loading.value = false; }
}

async function openDetail(event, edit = true) {
  if ((edit && props.readOnly) || !props.customerId || props.externalBusy || opening.value || detailOpen.value) return;
  returnFocusTarget = event?.currentTarget || rowRef.value;
  opening.value = edit ? 'edit' : 'view';
  error.value = '';
  try {
    const record = await loadCustomer(props.customerId);
    if (!record?.id) throw new Error('客户不存在或无权查看');
    customer.value = record;
    detailTarget.value = { id: record.id, at: Date.now(), edit };
    detailOpen.value = true;
    emit('detail-open-change', true);
  } catch (cause) { error.value = cause?.message || '客户详情打开失败，请重试'; emit('detail-error', error.value); }
  finally { opening.value = ''; }
}

async function closeDetail() {
  detailOpen.value = false;
  detailTarget.value = null;
  emit('detail-open-change', false);
  await nextTick();
  (returnFocusTarget?.isConnected ? returnFocusTarget : rowRef.value)?.focus({ preventScroll: true });
  await load();
  if (customer.value && !error.value) emit('saved', customer.value);
}

watch(() => props.customerId, () => { if (!props.compact) void load(); }, { immediate: true });
onBeforeUnmount(() => { serial += 1; if (detailOpen.value) emit('detail-open-change', false); });
defineExpose({ busy, dirty, completenessText, openDetail, openViewDetail: event => openDetail(event, false), reload: load });
</script>

<template>
  <div v-if="compact" class="customer-completeness-compact" :class="{ 'is-plain': plain }">
    <span class="customer-completeness-value">
      <span v-if="label" class="customer-completeness-caption">{{ label }}</span>
      <button v-if="compactValue?.error" type="button" class="customer-completeness-retry" :title="compactValue.error" :aria-label="`重试读取${customerName}的客户信息完整度`" @click="emit('retry')">重试</button>
      <span v-else class="customer-completeness-badge" :title="compactValue?.total ? `已填写 ${compactValue.filled} / ${compactValue.total} 项，不含附件` : ''">{{ compactText }}</span>
    </span>
    <button v-if="!readOnly" ref="rowRef" type="button" class="customer-completeness-edit" :aria-label="`${customerName}客户信息，去完善`" aria-haspopup="dialog" :aria-disabled="Boolean(opening) || undefined" :disabled="!customerId || externalBusy || opening === 'edit'" @click="openDetail">{{ opening === 'edit' ? '打开中…' : '去完善' }}</button>
    <p v-if="error" role="alert" class="customer-completeness-error">{{ error }}</p>
  </div>
  <div v-else class="customer-completeness-entry">
    <component :is="readOnly ? 'div' : 'button'" ref="rowRef" :type="readOnly ? undefined : 'button'" class="customer-completeness-row" :class="{ 'is-readonly': readOnly }" :aria-label="readOnly ? '客户信息完善度' : '客户信息完善度，去完善'" :aria-haspopup="readOnly ? undefined : 'dialog'"
      :disabled="readOnly ? undefined : !customerId || externalBusy || opening === 'edit'" @click="openDetail">
      <span class="customer-completeness-badge" :title="`信息完善度 ${completenessText}`">{{ completenessText }}</span>
      <span class="customer-completeness-name" :title="customer?.name || customerName">{{ customer?.name || customerName || '客户信息' }}</span>
      <span class="customer-completeness-label">信息完善度</span>
      <strong :title="completeness ? `已填写 ${completeness.filled} / ${completeness.total} 项，不含附件` : ''">{{ completenessText }}</strong>
      <span v-if="!readOnly" class="customer-completeness-action">{{ opening === 'edit' ? '打开中…' : '去完善' }}<ChevronRight aria-hidden="true" /></span>
    </component>
    <p v-if="error" role="alert" class="customer-completeness-error">{{ error }} <button type="button" :disabled="loading" @click="load">重试</button></p>
  </div>
  <CustomerDetail v-if="detailOpen" ref="detailRef" drawer-only sub-page="crm-customer-list" :external-customers="customer ? [customer] : []"
    :read-only="readOnly" :detail-target="detailTarget" @detail-target-consumed="detailTarget = null" @close="closeDetail" />
</template>

<style scoped>
.customer-completeness-entry { min-width:0; }
.customer-completeness-compact { display:flex; align-items:center; justify-content:center; gap:6px; flex-wrap:wrap; }
.customer-completeness-value { display:inline-flex; align-items:center; gap:4px; white-space:nowrap; }
.customer-completeness-caption { color:var(--mj-muted,#64748b); font-size:12px; line-height:18px; font-weight:400; }
.customer-completeness-compact.is-plain { display:grid; grid-template-columns:max-content max-content; justify-content:end; align-items:center; gap:6px; }
.customer-completeness-compact.is-plain .customer-completeness-error { grid-column:1 / -1; }
.customer-completeness-compact.is-plain .customer-completeness-edit { flex:0 0 auto; }
.customer-completeness-compact.is-plain .customer-completeness-badge { min-height:0; padding:0; border-radius:0; background:transparent; line-height:18px; }
.customer-completeness-compact .customer-completeness-badge { min-height:26px; padding:2px 7px; font-size:12px; }
.customer-completeness-edit { display:inline-flex; align-items:center; justify-content:center; min-height:28px; padding:3px 8px; border:0; border-radius:6px; background:var(--mj-primary, #2563eb); color:white; font-size:12px; font-weight:500; white-space:nowrap; }
.customer-completeness-edit:hover:not(:disabled) { background:var(--mj-primary-hover, #1d4ed8); }
.customer-completeness-edit:focus-visible { outline:2px solid var(--mj-primary, #2563eb); outline-offset:2px; }
.customer-completeness-edit:disabled { opacity:.5; cursor:not-allowed; }
.customer-completeness-retry { border:0; padding:0; background:transparent; color:var(--mj-primary, #2563eb); font-size:12px; }
.customer-completeness-compact .customer-completeness-error { flex-basis:100%; margin:0; font-weight:400; }
.customer-completeness-row { display:flex; align-items:center; gap:12px; width:100%; min-height:64px; padding:20px var(--worklog-content-inset, 24px); border:0; background:transparent; color:var(--mj-text, #0f172a); font-size:13px; text-align:left; cursor:pointer; transition:background-color 120ms; }
.customer-completeness-row:hover:not(:disabled):not(.is-readonly) { background:var(--mj-primary-soft, #eff6ff); }
.customer-completeness-row:active:not(:disabled):not(.is-readonly) { background:#dbeafe; }
.customer-completeness-row.is-readonly { cursor:default; }
.customer-completeness-row:focus-visible { outline:2px solid var(--mj-primary, #2563eb); outline-offset:2px; }
.customer-completeness-row:disabled { cursor:default; opacity:.6; }
.customer-completeness-badge { display:inline-flex; flex-shrink:0; align-items:center; justify-content:center; min-height:24px; padding:2px 9px; border-radius:999px; background:var(--mj-primary-soft, #eff6ff); color:var(--mj-primary, #2563eb); font-size:13px; font-weight:700; font-variant-numeric:tabular-nums; }
.customer-completeness-name { flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:16px; font-weight:700; }
.customer-completeness-label { flex-shrink:0; font-weight:500; }
.customer-completeness-row strong { flex-shrink:0; color:var(--mj-primary, #2563eb); font-size:16px; font-variant-numeric:tabular-nums; }
.customer-completeness-action { display:flex; flex-shrink:0; align-items:center; gap:4px; color:var(--mj-primary, #2563eb); white-space:nowrap; }
.customer-completeness-action svg { width:16px; height:16px; }
.customer-completeness-error { margin:8px 0 0; color:var(--mj-danger, #dc2626); font-size:12px; }
.customer-completeness-error button { color:var(--mj-primary, #2563eb); margin-left:8px; }
</style>
