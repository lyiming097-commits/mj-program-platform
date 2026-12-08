<script setup>
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js';
import FormField from './FormField.vue';
import ProcurementLoadingState from '../common/ProcurementLoadingState.vue';
import { remindersGateway, useReminderResource } from '../../composables/useReminders.js';
const props = defineProps({draft:Object,errors:Object,complete:Boolean,state:Object});
const options = useReminderResource(remindersGateway.options);
const target = computed(() => props.draft.taskId ? {taskId:props.draft.taskId} : {purchaseOrderId:props.draft.purchaseOrderId});
watch(() => [props.draft.operationId,props.state.context.account,props.state.context.userId], () => {
  if (!props.complete) void options.load(target.value);
}, {immediate:true});
async function people({q}) {
  const rows = (options.data.value?.recipients || []).filter(person => matchesDirectorySearchKeyword(q, {
    names:[person.name],ids:[person.userId],pinyin:[person.pinyin],pinyinInitials:[person.pinyinInitials],
  })).map(person => ({value:person.userId,label:person.name,description:person.userId,
    searchText:[person.userId,person.pinyin,person.pinyinInitials].join(' ')}));
  return {items:rows,pagination:{page:1,total:rows.length}};
}
function files(event) {
  props.draft.files.push(...Array.from(event.target.files || []).map(file => ({name:file.name,size:file.size,lastModified:file.lastModified,file})));
  event.target.value = '';
}
</script>
<template>
  <div class="pm-dialog-body">
    <template v-if="complete">
      <dl class="pm-fields-grid"><div><dt>催办编号</dt><dd>{{draft.reminder.number}}</dd></div><div><dt>关联单据 / 节点</dt><dd>{{draft.reminder.targetNumber}} · {{draft.reminder.nodeLabel}}</dd></div><div><dt>发起人 / 接收人</dt><dd>{{draft.reminder.senderName}} → {{draft.reminder.recipientName}}</dd></div><div><dt>催办内容</dt><dd>{{draft.reminder.content}}</dd></div></dl>
      <FormField label="办结说明（可不填）" :error="errors.note"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="4" maxlength="10000"/></FormField>
    </template>
    <template v-else>
      <ProcurementLoadingState v-if="options.loading.value" variant="inline" label="正在加载催办选项…"/>
      <p v-if="options.error.value" class="pm-field-error" role="alert">{{options.error.value}} <button type="button" class="pm-link" @click="options.load(target)">重试加载选项</button></p>
      <p v-if="options.data.value" class="pm-muted">{{options.data.value.targetNumber}} · 要求交期 {{options.data.value.dueDate || '未指定'}}</p>
      <p v-if="options.data.value?.canCreate===false" role="alert">关联单据已结束，不能发起催办。</p>
      <FormField label="流程节点" required :error="errors.nodeKey"><ProcurementDisabledHint :disabled="!options.data.value?.canCreate" :reason="options.loading.value ? '正在加载催办权限，请稍候。' : options.error.value || '当前账号没有对该单据发起催办的权限。'"><PlatformSearchSelect v-validation-field="{ key: 'nodeKey', value: draft.nodeKey }" v-model="draft.nodeKey" :options="options.data.value?.nodes || []" aria-label="催办流程节点" :disabled="!options.data.value?.canCreate"/></ProcurementDisabledHint></FormField>
      <FormField label="催办接收人" required :error="errors.recipientUserId"><ProcurementDisabledHint :disabled="!options.data.value?.canCreate" :reason="options.loading.value ? '正在加载催办权限，请稍候。' : options.error.value || '当前账号没有对该单据发起催办的权限。'"><PlatformSearchSelect v-validation-field="{ key: 'recipientUserId', value: draft.recipientUserId }" v-model="draft.recipientUserId" :fetch-options="people" :fetch-key="String(options.data.value?.orgRevision || '')" :selected-label="options.data.value?.recipients.find(person=>person.userId===draft.recipientUserId)?.name || ''" aria-label="催办接收人" search-placeholder="姓名、用户 ID、拼音或首字母" :disabled="!options.data.value?.canCreate"/></ProcurementDisabledHint></FormField>
      <FormField label="要求办结时间（可不填）" :error="errors.dueDate"><input v-validation-field="{ key: 'dueDate', value: draft.dueDate }" v-model="draft.dueDate" aria-label="要求办结时间" type="date" :max="options.data.value?.dueDate || undefined"/></FormField>
      <FormField label="催办内容（内容与附件至少一项）" :error="errors.content"><textarea v-validation-field="{ key: 'content', value: draft.content }" v-model="draft.content" aria-label="催办内容" rows="5" maxlength="10000" placeholder="填写需要对方处理的事项"/></FormField>
      <FormField label="催办附件"><AttachmentUploadButton><input type="file" aria-label="催办附件" multiple @change="files"/></AttachmentUploadButton></FormField>
      <ul class="pm-document-list"><li v-for="(file,index) in draft.files" :key="index">{{file.name}} · {{file.size}} 字节 <button type="button" class="pm-link" @click="draft.files.splice(index,1)">移除</button></li></ul>
    </template>
  </div>
</template>
