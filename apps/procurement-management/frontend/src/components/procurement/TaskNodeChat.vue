<script setup>
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { computed, onBeforeUnmount, ref, watch } from 'vue';
import TaskUrges from './TaskUrges.vue';
import { nodeChatRecords } from '../../domain/node-chat.js';
import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';

const props = defineProps({ task: Object, state: Object, writable: Boolean, command: Function });
const emit = defineEmits(['action', 'dirty-change']);
const text = ref(''), pendingFiles = ref([]), error = ref(''), fileInput = ref(null);
const localFiles = ref(new Map());
const validation = createValidationGate(), fieldErrors = ref({}), saving = ref(false);
const records = computed(() => nodeChatRecords(props.task, 'purchase'));
watch(() => Boolean(text.value || pendingFiles.value.length), value => emit('dirty-change', value), { flush: 'sync' });

function discard() {
  validation.reset(); fieldErrors.value = {};
  text.value = ''; pendingFiles.value = []; error.value = '';
  if (fileInput.value) fileInput.value.value = '';
}
async function send() {
  if (!props.writable || saving.value || !validation.validate()) return;
  saving.value = true; error.value = ''; fieldErrors.value = {};
  try {
    const result = await props.command('saveNodeRecord', { taskId: props.task.id, nodeId: 'purchase', text: text.value,
      files: pendingFiles.value.map(file => ({ name: file.name, size: file.size, type: file.type })) });
    const next = new Map(localFiles.value);
    next.set(result.recordId, pendingFiles.value.map(file => ({ name: file.name, url: URL.createObjectURL(file) })));
    localFiles.value = next;
    discard();
  } catch (cause) { fieldErrors.value = serverFieldErrors(cause); error.value = cause.message; }
  finally { saving.value = false; }
}
function selectFiles(event) { pendingFiles.value = [...event.target.files]; if (pendingFiles.value.length) send(); }
function enter(event) {
  if (event.shiftKey || event.isComposing) return;
  event.preventDefault(); send();
}
defineExpose({ discard });
onBeforeUnmount(() => {
  for (const files of localFiles.value.values()) files.forEach(file => URL.revokeObjectURL(file.url));
  emit('dirty-change', false);
});
</script>
<template>
  <section class="pm-info-section" aria-label="备料节点聊天记录">
    <h3>备料节点聊天记录</h3>
    <p class="pm-muted">备料 · 登记人和登记时间由系统自动生成，不直接修改下属产品进度。</p>
    <div class="pm-node-chat-records" aria-live="polite">
      <article v-for="(record, index) in records" :key="record.id || index" class="pm-node-chat-record">
        <small>{{ record.by }} · {{ record.time }}</small><p>{{ record.text }}</p>
        <a v-for="file in localFiles.get(record.id) || []" :key="file.url" :href="file.url" target="_blank" rel="noopener">{{ file.name }}</a>
      </article>
      <article v-if="!records.length" class="pm-node-chat-record"><small>暂无记录</small><p>备料节点还没有登记内容。</p></article>
    </div>
    <p v-if="error" class="pm-inline-error" role="alert">{{ error }}</p>
    <div v-form-validation="{ gate: validation, errors: fieldErrors, rules: () => [{ key: 'text', value: text.trim() || (pendingFiles.length ? '附件' : ''), required: true, label: '聊天内容或附件' }] }" class="pm-node-chat-composer" :aria-busy="saving">
      <ProcurementDisabledHint :disabled="!writable || saving" :reason="saving ? '正在发送，请稍候。' : readOnlyReason(state)"><textarea v-validation-field="{ key: 'text', value: text }" v-model="text" rows="2" :disabled="!writable || saving" aria-label="备料聊天内容" placeholder="输入聊天内容，按 Enter 发送，Shift + Enter 换行。" @keydown.enter="enter"/></ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="!writable || saving" :reason="saving ? '正在发送，请稍候。' : readOnlyReason(state)" label="上传备料聊天附件"><AttachmentUploadButton label="上传附件"><input ref="fileInput" type="file" multiple accept="image/*,video/*,.pdf,.doc,.docx,.xls,.xlsx" aria-label="上传备料聊天附件" :disabled="!writable || saving" @change="selectFiles"/></AttachmentUploadButton></ProcurementDisabledHint>
    </div>
    <TaskUrges :task="task" :state="state" :writable="writable" @action="(kind, payload) => emit('action', kind, payload)"/>
  </section>
</template>
