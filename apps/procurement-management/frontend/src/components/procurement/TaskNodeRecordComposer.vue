<script setup>
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { computed, ref, watch } from 'vue';
import { Paperclip } from '@lucide/vue';

const validation = createValidationGate();
const props = defineProps({
  task: { type: Object, required: true },
  node: { type: Object, required: true },
  writable: Boolean,
  disabledReason: String,
  guardDrafts: Boolean,
  chat: Boolean,
  compact: Boolean,
  command: { type: Function, required: true },
});
const emit = defineEmits(['reload', 'error', 'dirty-change']);
const note = ref('');
const result = ref('');
const files = ref([]);
const saving = ref(false);
const error = ref('');
const fieldErrors = ref({});
const pendingRecord = ref(null);
const submission = ref(null), fileInput = ref(null);
let uploadedCount = 0;
const compactChat = computed(() => props.chat && props.compact);
const submitLabel = computed(() => saving.value ? '保存中…' : pendingRecord.value ? '重试上传剩余附件' : props.chat ? '发送' : '保存节点记录');
const dirty = computed(() => props.guardDrafts && Boolean(note.value || result.value || files.value.length || saving.value));
watch(dirty, value => emit('dirty-change', value), { immediate: true, flush: 'sync' });
function discard() { validation.reset(); fieldErrors.value = {}; note.value = ''; result.value = ''; files.value = []; error.value = ''; pendingRecord.value = null; submission.value = null; uploadedCount = 0; if(fileInput.value)fileInput.value.value=''; }
defineExpose({ discard });

function choose(event) { files.value = [...(event.target.files || [])]; }
async function submit() {
  if (!validation.validate()) return;
  if (!props.writable || saving.value || (!note.value.trim() && !result.value.trim() && !files.value.length)) return;
  saving.value = true; error.value = ''; fieldErrors.value = {};
  try {
    submission.value ||= {
      operationId: crypto.randomUUID(), expectedVersion: props.task.server.version,
      taskId: props.task.id,
      nodeId: props.node.id,
      kind: props.chat ? 'chat' : 'operation-note',
      note: note.value.trim(),
      resultObject: result.value.trim() ? { result: result.value.trim() } : {},
    };
    const created = pendingRecord.value || await props.command('saveNodeRecord', submission.value);
    pendingRecord.value = created;
    const recordId = created?.id || created?.recordId;
    if (recordId) {
      let attachmentVersion = Number(created.version || 1) + uploadedCount;
      for (const file of files.value.slice(uploadedCount)) {
        await props.command('uploadExecutionAttachment', {
          objectType: 'task-node-record', objectId: recordId, expectedVersion: attachmentVersion, file,
        });
        attachmentVersion += 1;
        uploadedCount += 1;
      }
    }
    discard();
    emit('reload');
  } catch (cause) {
    fieldErrors.value = serverFieldErrors(cause);
    if (!pendingRecord.value && Object.keys(fieldErrors.value).length) submission.value = null;
    error.value = cause.message || '节点记录保存失败。';
    emit('error', error.value);
  } finally { saving.value = false; }
}
</script>

<template>
<div v-form-validation="{ gate: validation, errors: fieldErrors, rules: () => note.trim() || result.trim() || files.length ? [] : [{ key: 'note', error: '请填写说明、结果或选择附件' }] }" class="pm-validation-scope">
  <section v-if="node.capabilities?.canView" class="pm-info-section" :class="{'pm-chat-composer':compactChat}" aria-label="新增节点记录">
    <div v-if="!chat" class="pm-section-heading"><div><h3>新增节点记录</h3><p class="pm-muted">记录办理备注、结果和附件，提交后由服务端生成时间与经办人。</p></div></div>
    <p v-if="error" class="pm-inline-warning" role="alert">{{ error }}</p>
    <div class="pm-form-grid">
      <label class="pm-field pm-field-wide"><span :class="{'pm-sr-only':compactChat}">{{chat ? '聊天内容' : '备注'}}</span><ProcurementDisabledHint :disabled="!writable || saving || Boolean(submission)" :reason="(!writable) ? (disabledReason || readOnlyReason()) : (saving) ? ('正在保存，请稍候再操作。') : (Boolean(submission)) ? ('记录已保存，当前仅可重试处理附件。') : ''"><textarea v-validation-field="{ key: 'note', value: note }" v-model="note" :rows="compactChat ? 2 : 3" :disabled="!writable || saving || Boolean(submission)" :placeholder="compactChat ? '输入消息…' : '记录节点办理情况、异常或补充说明。'" /></ProcurementDisabledHint></label>
      <label v-if="!chat" class="pm-field pm-field-wide"><span>结果/对象</span><ProcurementDisabledHint :disabled="!writable || saving || Boolean(submission)" :reason="(!writable) ? (disabledReason || readOnlyReason()) : (saving) ? ('正在保存，请稍候再操作。') : (Boolean(submission)) ? ('记录已保存，当前仅可重试处理附件。') : ''"><input v-validation-field="{ key: 'result', value: result }" v-model="result" :disabled="!writable || saving || Boolean(submission)" placeholder="可选，例如合同编号、回执号或处理结论" /></ProcurementDisabledHint></label>
      <label v-if="!compactChat" class="pm-field pm-field-wide"><span>附件</span><ProcurementDisabledHint :disabled="!writable || saving || Boolean(submission)" :reason="(!writable) ? (disabledReason || readOnlyReason()) : (saving) ? ('正在保存，请稍候再操作。') : (Boolean(submission)) ? ('记录已保存，当前仅可重试处理附件。') : ''"><AttachmentUploadButton><input v-validation-field="{key:'file',value:files}" ref="fileInput" type="file" aria-label="附件" multiple :disabled="!writable || saving || Boolean(submission)" @change="choose" /></AttachmentUploadButton></ProcurementDisabledHint><small v-if="files.length" class="pm-muted">已选择 {{ files.length }} 个文件</small></label>
    </div>
    <template v-if="compactChat">
      <ul v-if="files.length" class="pm-chat-pending-files" aria-label="待发送附件"><li v-for="(file,index) in files" :key="index"><Paperclip :size="14" aria-hidden="true"/><span>{{file.name}}</span></li></ul>
      <div class="pm-chat-composer-toolbar">
        <input v-validation-field="{key:'file',value:files}" ref="fileInput" class="pm-sr-only" type="file" aria-label="附件" tabindex="-1" multiple :disabled="!writable || saving || Boolean(submission)" @change="choose"/>
        <ProcurementDisabledHint :disabled="!writable || saving || Boolean(submission)" :reason="(!writable) ? (disabledReason || readOnlyReason()) : (saving) ? ('正在保存，请稍候再操作。') : (Boolean(submission)) ? ('记录已保存，当前仅可重试处理附件。') : ''"><button type="button" class="pm-button pm-chat-attach" :disabled="!writable || saving || Boolean(submission)" @click="fileInput?.click()"><Paperclip :size="15" aria-hidden="true"/>选择附件<span v-if="files.length" class="pm-chat-file-count">{{files.length}}</span></button></ProcurementDisabledHint>
        <ProcurementDisabledHint :disabled="!writable || saving" :reason="(!writable) ? (disabledReason || readOnlyReason()) : (saving) ? ('正在保存，请稍候再操作。') : (!note.trim() && !result.trim() && !files.length) ? ('请先填写说明、结果或选择附件，再发送记录。') : ''"><button data-validation-submit type="button" class="pm-button pm-primary" :disabled="!writable || saving" @click="submit">{{submitLabel}}</button></ProcurementDisabledHint>
      </div>
    </template>
    <ProcurementDisabledHint v-else :disabled="!writable || saving" :reason="(!writable) ? (disabledReason || readOnlyReason()) : (saving) ? ('正在保存，请稍候再操作。') : (!note.trim() && !result.trim() && !files.length) ? ('请先填写说明、结果或选择附件，再发送记录。') : ''"><button data-validation-submit type="button" class="pm-button pm-primary" :disabled="!writable || saving" @click="submit">{{submitLabel}}</button></ProcurementDisabledHint>
  </section>

</div>
</template>
