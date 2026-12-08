<script setup>
import { ref, computed } from 'vue';
import TaskNodeRecordComposer from './TaskNodeRecordComposer.vue';
import ServerReminderActions from './ServerReminderActions.vue';
import { apiFetchRaw } from '../../api.js';
import { taskFlowChatRecords } from '../../domain/node-chat.js';

import '../../styles/task-flow-chat.css';
const props = defineProps({ task:Object,state:Object,detail:Object,nodeId:String,writable:Boolean,command:Function });
const emit = defineEmits(['dirty-change','reload','action']);
const composer = ref(null), error = ref('');

const rows = computed(() => taskFlowChatRecords(props.detail, props.nodeId));
const currentNode = computed(() => props.detail?.taskFlow?.nodes?.find(row => row.id === props.nodeId));
const disabledReason = computed(() => props.detail?.taskFlow?.archive?.status === 'completed'
  ? '任务已归档，不能再发送节点消息。'
  : currentNode.value?.capabilities?.canComment ? '当前页面暂不可发送节点消息，请等待操作完成或选择具体账套。'
  : '当前账号没有此节点的留言权限。');
const reminderNodeId = computed(() => props.nodeId === 'intake_approval' ? 'review' : props.nodeId);
const node = computed(() => ({id:props.nodeId,capabilities:{canView:true,canEdit:props.writable}}));
const timeFormat = new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
function recordTime(value) {
  if ((!value)) return value;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : timeFormat.format(date).replaceAll('/', '-');
}
async function download(file) {
  try { const response=await apiFetchRaw(`/api/procurement-management/attachments/${file.id}`);const url=URL.createObjectURL(await response.blob());const a=document.createElement('a');a.href=url;a.download=file.filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),10000); }
  catch(cause){error.value=cause.message || '附件下载失败';}
}
defineExpose({discard:()=>composer.value?.discard()});
</script>
<template>
  <section class="pm-info-section pm-task-node-chat" aria-label="节点聊天">
    <div class="pm-section-heading"><h3>{{currentNode?.label}}节点聊天记录</h3><ServerReminderActions :state="state" :task-id="task.id" :node-id="reminderNodeId" :writable="writable" compact sent-label="我的催办" @action="(kind,payload)=>emit('action',kind,payload)"/></div>
    <p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p>
    <ol v-if="rows.length" class="pm-activity pm-chat-records"><li v-for="row in rows" :key="row.id"><strong v-if="row.note?.trim()">{{row.note}}</strong><div class="pm-toolbar"><button v-for="file in row.attachments || []" :key="file.id" class="pm-link" type="button" @click="download(file)">{{file.filename}}</button></div><small>{{row.createdByName || row.createdByUserId}} · <time :datetime="row.createdAt" :title="row.createdAt">{{recordTime(row.createdAt)}}</time></small></li></ol><p v-else class="pm-muted pm-chat-empty">暂无聊天消息</p>
    <TaskNodeRecordComposer ref="composer" :task="task" :node="node" :writable="writable" :disabled-reason="disabledReason" :command="command" :compact="true" guard-drafts chat @dirty-change="emit('dirty-change',$event)" @reload="emit('reload')"/>
  </section>
</template>
