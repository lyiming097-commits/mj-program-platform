<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { watch } from 'vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import { X } from '@lucide/vue';
import ProcurementLoadingState from '../common/ProcurementLoadingState.vue';
import StatusBadge from './StatusBadge.vue';
import { remindersGateway, useReminderResource } from '../../composables/useReminders.js';
const props = defineProps({record:Object,open:Boolean,loading:Boolean,error:String,suspended:Boolean,writable:Boolean});
const emit = defineEmits(['close','retry','action','order','download']);
const audit = useReminderResource(remindersGateway.audit);
function isOverdue(record) { return record?.status !== 'done' && Boolean(record?.dueDate) && record.dueDate < new Date(Date.now()).toISOString().slice(0,10); }
watch(() => [props.record?.id,props.record?.version], () => {
  if (props.record) void audit.load(props.record.id); else audit.clear();
}, {immediate:true});
</script>
<template>
  <PlatformDetailDrawer :open="open" :suspended="suspended" labelled-by="pm-reminder-detail-title" @close="emit('close')">
    <header class="pm-drawer-header"><div><h2 id="pm-reminder-detail-title">催办详情</h2><p class="pm-reminder-detail-meta"><span>{{record?.number}}</span><StatusBadge v-if="record" :value="record.status==='done'?'已办结':'未办结'"/><span v-if="record?.dueDate" :class="{'pm-reminder-overdue':isOverdue(record)}">要求 {{record.dueDate}}</span></p></div><button type="button" class="pm-icon-button" aria-label="关闭催办详情" @click="emit('close')"><X :size="19"/></button></header>
    <div class="pm-drawer-body">
      <ProcurementLoadingState v-if="loading" variant="inline" label="正在加载催办详情…"/>
      <p v-if="error" role="alert">{{error}} <button type="button" class="pm-link" @click="emit('retry')">重新加载详情</button></p>
      <template v-if="record">
        <dl class="pm-fields-grid"><div><dt>关联单据</dt><dd><button type="button" class="pm-link" @click="emit('order',record)">{{record.targetNumber || '未关联单据'}}</button> · {{record.targetTitle || '—'}}</dd></div><div><dt>节点</dt><dd>{{record.nodeLabel}}</dd></div><div><dt>发起人</dt><dd>{{record.senderName}} · {{record.senderUserId}}</dd></div><div><dt>接收人</dt><dd>{{record.recipientName}} · {{record.recipientUserId}}</dd></div><div><dt>要求办结</dt><dd :class="{'pm-reminder-overdue':isOverdue(record)}">{{record.dueDate || '未指定'}}<small v-if="isOverdue(record)">（已逾期）</small></dd></div><div><dt>状态</dt><dd><StatusBadge :value="record.status==='done'?'已办结':'未办结'"/></dd></div></dl>
        <section class="pm-info-section"><h3>催办内容</h3><p class="pm-reminder-text">{{record.content}}</p><ul class="pm-document-list"><li v-for="file in record.attachments" :key="file.id"><button type="button" class="pm-link" @click="emit('download',file)">{{file.filename}}</button> · {{file.size}} 字节</li></ul></section>
        <section v-if="record.status==='done'" class="pm-info-section"><h3>办结信息</h3><p>{{record.completedByName}} · {{record.completedAt}}</p><p class="pm-reminder-text">{{record.completionNote || '未填写办结说明'}}</p></section>
        <section class="pm-info-section"><h3>操作记录</h3><p v-if="audit.error.value" role="alert">{{audit.error.value}} <button type="button" class="pm-link" @click="audit.load(record.id)">重试</button></p><ProcurementLoadingState v-if="audit.loading.value" variant="inline" label="正在加载操作记录…"/><ol class="pm-activity"><li v-for="item in audit.data.value?.items || []" :key="item.id"><strong>{{item.action==='create_reminder'?'发起催办':'办结催办'}}</strong><small>{{item.createdAt}} · {{item.effectiveUserId}}<template v-if="item.isProxy">（实际操作者 {{item.actorUserId}}）</template></small></li></ol></section>
      </template>
    </div>
    <footer class="pm-drawer-footer"><ProcurementDisabledHint v-if="record?.capabilities.complete" :disabled="!writable" :reason="readOnlyReason()"><button type="button" class="pm-button pm-primary" :disabled="!writable" @click="emit('action','completeUrge',record)">办结</button></ProcurementDisabledHint><ProcurementDisabledHint v-if="record?.capabilities.continue" :disabled="!writable" :reason="readOnlyReason()"><button type="button" class="pm-button" :disabled="!writable" @click="emit('action','urge',record)">继续催办</button></ProcurementDisabledHint><button type="button" class="pm-button" @click="emit('close')">关闭</button></footer>
  </PlatformDetailDrawer>
</template>
<style scoped>
.pm-reminder-text { white-space:pre-wrap; overflow-wrap:anywhere; }
.pm-reminder-detail-meta { display:flex;align-items:center;flex-wrap:wrap;gap:8px; }
.pm-reminder-overdue { color:var(--mj-danger, #b91c1c);font-weight:650; }
</style>
