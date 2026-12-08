<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { loadOpportunityDuplicateReviews, updateOpportunityDuplicateReview } from './crm-api_web.js';

const props = defineProps({ requestId: { type: String, required: true } });
const emit = defineEmits(['busy-change', 'dirty-change', 'changed']);
const current = ref(null);
const loading = ref(false);
const saving = ref(false);
const error = ref('');
const note = ref('');
const dirty = computed(() => Boolean(note.value.trim()));
const labels = { pending: '待领导确认', approved: '已确认', rejected: '已退回', expired: '已过期', withdrawn: '已撤回' };
const dateTime = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', dateStyle: 'short', timeStyle: 'short' });
let request = 0;

function formatDate(value) {
  return value && Number.isFinite(Date.parse(value)) ? dateTime.format(new Date(value)) : '';
}

async function reload() {
  const sequence = ++request;
  loading.value = true;
  error.value = '';
  try {
    const data = await loadOpportunityDuplicateReviews({ id: props.requestId });
    if (sequence === request) current.value = data.item || null;
  } catch (cause) {
    if (sequence === request) error.value = cause?.message || '审批列表加载失败';
  } finally {
    if (sequence === request) loading.value = false;
  }
}

async function decide(decision) {
  if (!current.value?.canReview || saving.value) return;
  saving.value = true;
  error.value = '';
  const { id, revision } = current.value;
  try {
    await updateOpportunityDuplicateReview({ action: 'review', requestId: id, revision, decision, note: note.value.trim() });
    note.value = '';
    emit('changed');
    await reload();
  } catch (cause) {
    error.value = cause?.message || '审批失败，请重试';
  } finally {
    saving.value = false;
  }
}

watch(() => props.requestId, () => {
  current.value = null;
  note.value = '';
  void reload();
}, { immediate: true });
watch(saving, value => emit('busy-change', value), { flush: 'sync' });
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
onBeforeUnmount(() => { request++; });
</script>

<template>
  <section class="flex min-w-0 flex-col gap-3 p-3 text-sm" aria-label="重复商机审批">
    <div v-if="error" class="rounded-md bg-red-50 px-3 py-2 text-xs text-red-700" role="alert">{{ error }} <button v-if="!current" type="button" class="ml-2 underline" @click="reload">重试</button></div>
    <p v-if="loading" class="py-6 text-center text-slate-500" role="status">加载中…</p>
    <section v-else-if="current" class="space-y-3 rounded-md border border-slate-200 bg-slate-50 p-3" aria-label="审批详情">
      <dl class="grid grid-cols-2 gap-3 text-xs">
        <div v-for="[label, value] in [
          ['状态', labels[current.status]], ['关联客户', current.customerName], ['申请人', current.applicantName], ['负责业务员', current.ownerName], ['商机阶段', current.stage], ['匹配条数', current.matchCount],
          ['提交时间', formatDate(current.createdAt)], ['确认截止', formatDate(current.deadlineAt)], ['审批人', current.reviewerName], ['审批时间', formatDate(current.decidedAt)],
        ]" :key="label">
          <dt class="text-slate-500">{{ label }}</dt>
          <dd class="mt-1 font-medium text-slate-800">{{ value }}</dd>
        </div>
      </dl>
      <ul v-if="current.matches?.some(item => item.name)" class="space-y-1 text-xs text-slate-700">
        <li v-for="(item, index) in current.matches.filter(item => item.name)" :key="item.id || index">
          {{ [item.name, item.stage, item.ownerName].filter(Boolean).join(' · ') }}
        </li>
      </ul>
      <p v-if="current.note" class="text-xs text-slate-700">{{ current.note }}</p>
      <form v-if="current.canReview" class="space-y-2" @submit.prevent="decide('approve')">
        <label class="block text-xs text-slate-600">
          审批意见
          <textarea v-model="note" :disabled="saving" maxlength="500" rows="2" class="mt-1 block w-full rounded border border-slate-200 bg-white p-2 text-sm" />
        </label>
        <div class="flex justify-end gap-2">
          <button type="button" :disabled="saving" class="h-8 rounded-md border border-slate-200 bg-white px-3 font-medium text-slate-700 hover:bg-slate-100" @click="decide('reject')">退回</button>
          <button type="submit" :disabled="saving" class="h-8 rounded-md bg-blue-600 px-3 font-medium text-white hover:bg-blue-700">确认</button>
        </div>
      </form>
    </section>
  </section>
</template>
