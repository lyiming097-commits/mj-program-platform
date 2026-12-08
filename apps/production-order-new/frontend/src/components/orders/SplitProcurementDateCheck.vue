<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { apiGet } from '@/api';
import { useUnsavedChangesGuard } from '@/composables/useUnsavedChangesGuard';

const props = defineProps({ orderId: { type: String, required: true }, busy: Boolean });
const emit = defineEmits(['edit-dates']);
const loading = ref(true), error = ref(''), issues = ref([]);
const procurementReturn = ref(null), resolutionNote = ref('');
let sequence = 0;
const resolution = computed(() => procurementReturn.value?.needsConfirmation ? {
  returnId: procurementReturn.value.returnId,
  expectedReturnVersion: procurementReturn.value.returnVersion,
  resolutionNote: resolutionNote.value.trim(),
} : undefined);
const ready = computed(() => !loading.value && !error.value && issues.value.length === 0
  && (!resolution.value || Boolean(resolution.value.resolutionNote)));
useUnsavedChangesGuard(() => Boolean(resolution.value?.resolutionNote));
async function load() {
  const request = ++sequence;
  loading.value = true; error.value = ''; issues.value = [];
  try {
    const result = await apiGet(`/api/production-order-new/crm-parity/contracts/${encodeURIComponent(props.orderId)}?checkSplitProcurementDates=1`);
    if (request !== sequence) return;
    if (!Array.isArray(result?.splitConfirmationIssues)) {
      throw new Error('拆单交期校验尚未上线，请配套更新商务后端后再确认。');
    }
    issues.value = result.splitConfirmationIssues;
    const nextReturn = result.splitProcurementReturn || null;
    if (procurementReturn.value?.returnId !== nextReturn?.returnId) resolutionNote.value = '';
    procurementReturn.value = nextReturn;
  } catch (failure) {
    if (request === sequence) error.value = failure.message || '要求交期读取失败，请重试';
  } finally { if (request === sequence) loading.value = false; }
}
watch(() => props.orderId, load, { immediate: true });
onBeforeUnmount(() => { ++sequence; });
defineExpose({ ready, resolution });
</script>

<template>
  <section aria-label="拆单要求交期核对" class="mt-3 text-sm" :aria-busy="loading || undefined">
    <p v-if="loading" role="status" class="text-slate-500">正在核对采购明细的要求交期…</p>
    <p v-else-if="error" role="alert" class="text-red-600">{{ error }}<button type="button" class="ml-2 underline" @click="load">重试核对</button></p>
    <template v-else>
      <div v-if="issues.length">
        <p role="alert" class="font-medium text-red-600">{{ issues.length }} 条采购明细的要求交期未填写或无效，不能完成拆单确认。</p>
        <ul class="my-2 max-h-48 list-disc space-y-2 overflow-y-auto pl-5 text-slate-700" aria-label="待补交期的产品">
          <li v-for="issue in issues" :key="issue.sourceLineId">
            第{{ issue.lineNumber }}行 {{ issue.itemName }}：{{ issue.message }}
            <span v-if="issue.model || issue.itemCode" class="block break-all text-xs text-slate-500">{{ [issue.model, issue.itemCode].filter(Boolean).join(' · ') }}</span>
          </li>
        </ul>
        <button type="button" class="secondary-button" :disabled="busy" @click="emit('edit-dates', issues[0].sourceLineId)">填写要求交期</button>
      </div>
      <label v-else-if="resolution" class="mt-3 block font-medium text-slate-700">
        采购退回处理说明 <span aria-hidden="true" class="text-red-600">*</span>
        <textarea v-model="resolutionNote" required maxlength="2000" rows="3" class="mt-1 block w-full"
          :disabled="busy" placeholder="填写已修改的内容或无需修改的依据" />
      </label>
    </template>
  </section>
</template>
