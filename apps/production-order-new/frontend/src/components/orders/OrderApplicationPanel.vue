<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import { apiGet, apiPost } from '@/api';
import { loadCustomers } from '@/api/crmParityApi';
import { useUnsavedChangesGuard } from '@/composables/useUnsavedChangesGuard';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';

const props = defineProps({ order: Object, creating: Boolean, suspended: Boolean });
const emit = defineEmits(['blocked', 'saved', 'cancel']);
const emptyDraft = () => ({ name: '', customerId: '', businessUserId: '', requirements: '' });
const draft = ref(emptyDraft());
const busy = ref(false), loading = ref(false), error = ref(''), customerError = ref('');
const handlers = ref([]), customers = ref([]), searching = ref(false), available = ref(false), discardOpen = ref(false);
const errors = ref(new Set());
const requiredMessage = '请填写项目名称，并选择客户和负责商务。';
watch(draft, value => {
  if (!errors.value.size) return;
  errors.value = new Set([...errors.value].filter(key => !String(value[key] || '').trim()));
  if (!errors.value.size && error.value === requiredMessage) error.value = '';
}, { deep: true });
const application = computed(() => props.order?.application);
const dirty = computed(() => props.creating && Object.values(draft.value).some(value => String(value).trim()));
const blocked = computed(() => busy.value || dirty.value || discardOpen.value);
let searchSequence = 0, searchTimer, loadSequence = 0;
useUnsavedChangesGuard(() => blocked.value);
watch(blocked, value => emit('blocked', value), { flush: 'sync' });

async function load() {
  if (!props.creating) return;
  const sequence = ++loadSequence;
  loading.value = true; error.value = ''; available.value = false;
  try {
    const data = await apiGet('/api/production-order-new/order-applications');
    if (sequence !== loadSequence) return;
    handlers.value = data.handlers || []; available.value = data.canApply === true;
    if (!available.value) error.value = '仅业务员可提交订单申请。';
  } catch (failure) {
    if (sequence !== loadSequence) return;
    error.value = failure.status === 404 ? '订单申请功能尚未发布，暂不能提交。' : failure.message;
  } finally { if (sequence === loadSequence) loading.value = false; }
}
function searchCustomers(value = '') {
  clearTimeout(searchTimer); const sequence = ++searchSequence;
  searching.value = true; customerError.value = '';
  searchTimer = setTimeout(async () => {
    try {
      const data = await loadCustomers({ q: value, page: 1, pageSize: 50 });
      if (sequence === searchSequence) customers.value = data.customers || [];
    } catch (failure) { if (sequence === searchSequence) customerError.value = failure.message; }
    finally { if (sequence === searchSequence) searching.value = false; }
  }, 200);
}
async function submit() {
  if (busy.value || props.suspended || !available.value) return;
  errors.value = new Set(['name', 'customerId', 'businessUserId'].filter(key => !draft.value[key].trim()));
  if (errors.value.size) { error.value = requiredMessage; return; }
  busy.value = true; error.value = '';
  try {
    const result = await apiPost('/api/production-order-new/order-applications', draft.value);
    draft.value = emptyDraft(); busy.value = false;
    emit('saved', result.item);
  } catch (failure) { error.value = failure.message || '提交失败，已保留申请内容。'; }
  finally { busy.value = false; }
}
function finishCancel() { draft.value = emptyDraft(); discardOpen.value = false; emit('cancel'); }
function cancel() { if (busy.value) return; if (dirty.value) discardOpen.value = true; else finishCancel(); }
defineExpose({ requestClose: cancel });
onMounted(load);
onBeforeUnmount(() => { ++loadSequence; ++searchSequence; clearTimeout(searchTimer); emit('blocked', false); });
</script>

<template>
  <section class="space-y-4" aria-label="订单申请" :aria-busy="busy || loading">
    <div class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
      <h3 class="flex items-center gap-2 text-sm font-semibold text-slate-900"><span class="h-3.5 w-1 rounded-sm bg-blue-600" aria-hidden="true" />订单申请</h3>
      <p class="mt-2 text-xs text-slate-500">业务员提交申请，由负责商务录入订单资料。</p>
      <p v-if="error" role="alert" class="mt-3 text-sm text-red-600">{{ error }} <button v-if="!available && creating" type="button" class="underline" :disabled="loading" @click="load">重新读取</button></p>
      <form v-if="creating" class="mt-4 grid grid-cols-2 gap-4" novalidate @submit.prevent="submit">
        <label class="col-span-2 text-xs text-slate-500">项目名称 <span class="text-red-500">*</span><input v-model="draft.name" class="order-field" aria-label="申请项目名称" maxlength="255" required :aria-invalid="errors.has('name') || undefined" :disabled="busy || suspended" /></label>
        <label class="text-xs text-slate-500">客户 <span class="text-red-500">*</span><PlatformSearchSelect :model-value="draft.customerId" :options="customers.map(row => ({ value: String(row.id), label: row.name || row.fullName }))" :loading="searching" :disabled="busy || suspended" :invalid="errors.has('customerId')" required aria-label="申请客户" placeholder="选择客户" @change="draft.customerId = $event" @focusin="searchCustomers('')" @input="searchCustomers($event.target.value)" /><span v-if="customerError" role="alert" class="mt-1 block text-red-600">{{ customerError }}</span></label>
        <label class="text-xs text-slate-500">负责商务 <span class="text-red-500">*</span><PlatformSearchSelect :model-value="draft.businessUserId" :options="handlers.map(row => ({ value: row.userId, label: row.name }))" :loading="loading" :disabled="busy || suspended" :invalid="errors.has('businessUserId')" required aria-label="申请负责商务" placeholder="选择负责商务" empty-text="暂无可选商务，请联系管理员配置商务岗位" @change="draft.businessUserId = $event" /></label>
        <label class="col-span-2 text-xs text-slate-500">申请说明<textarea v-model="draft.requirements" class="order-field min-h-28" aria-label="申请说明" maxlength="5000" placeholder="填写产品需求、交付要求等申请内容" :disabled="busy || suspended" /></label>
        <div class="col-span-2 flex justify-center gap-2"><button type="button" class="secondary-button" :disabled="busy" @click="cancel">取消</button><button type="submit" class="primary-button" :disabled="busy || loading || !available || suspended">{{ busy ? '提交中…' : '提交申请' }}</button></div>
      </form>
      <dl v-else-if="application" class="mt-4 grid grid-cols-2 gap-4 text-sm text-slate-800">
        <div class="col-span-2"><dt class="text-xs text-slate-500">项目名称</dt><dd class="mt-1">{{ application.name }}</dd></div>
        <div><dt class="text-xs text-slate-500">申请业务员</dt><dd class="mt-1">{{ application.applicantName }}</dd></div>
        <div><dt class="text-xs text-slate-500">负责商务</dt><dd class="mt-1">{{ application.businessUserName || '待分配' }}</dd></div>
        <div><dt class="text-xs text-slate-500">客户</dt><dd class="mt-1">{{ application.customerName }}</dd></div>
        <div><dt class="text-xs text-slate-500">申请时间</dt><dd class="mt-1">{{ application.submittedAt ? new Date(application.submittedAt).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—' }}</dd></div>
        <div class="col-span-2"><dt class="text-xs text-slate-500">申请说明</dt><dd class="mt-1 whitespace-pre-wrap">{{ application.requirements || '—' }}</dd></div>
      </dl>
      <p v-else class="mt-4 text-sm text-slate-500">暂无订单申请记录。</p>
    </div>
    <UnsavedChangesDialog :open="discardOpen" @cancel="discardOpen = false" @confirm="finishCancel" />
  </section>
</template>

<style scoped>
@reference "../../styles.css";
.order-field { @apply mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50; }
.order-field[aria-invalid="true"] { @apply border-red-400 ring-2 ring-red-100; }
</style>
