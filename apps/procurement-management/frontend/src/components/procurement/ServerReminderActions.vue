<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { computed, watch } from 'vue';
import { remindersGateway, useReminderResource } from '../../composables/useReminders.js';
const props=defineProps({state:Object,taskId:String,purchaseId:String,nodeId:{type:String,default:'order'},writable:Boolean,compact:Boolean,sentLabel:{type:String,default:'我发起的'}});
const emit=defineEmits(['action']);
const source=computed(()=>props.taskId?{taskId:props.taskId}:{purchaseOrderId:props.state.purchases.find(row=>row.id===props.purchaseId)?.server.id});
const reminders=useReminderResource(async()=>{
  const params={...source.value,node:props.nodeId,status:'open',pageSize:1};
  const [options,sent,received]=await Promise.all([remindersGateway.options(source.value),remindersGateway.list({...params,scope:'sent'}),remindersGateway.list({...params,scope:'received'})]);
  return {options,sent:sent.total,received:received.total};
});
watch([()=>props.taskId,()=>props.purchaseId,()=>props.nodeId,()=>props.state.context.account,()=>props.state.context.userId,()=>props.state.server.dataRevision,()=>props.state.server.reminderRevision],()=>reminders.load(),{immediate:true});
function action(kind,scope){emit('action',kind,{...source.value,purchaseId:props.purchaseId,nodeId:props.nodeId,scope});}
</script>
<template>
  <div v-if="compact" class="pm-node-reminder-actions" role="group" aria-label="节点催办">
    <span class="pm-node-reminder-label">节点催办</span>
    <span v-if="reminders.loading.value" class="pm-muted" role="status">正在加载…</span>
    <p v-if="reminders.error.value" class="pm-node-reminder-error" role="alert">{{reminders.error.value}} <button type="button" class="pm-link" @click="reminders.load()">重试</button></p>
    <div class="pm-toolbar"><ProcurementDisabledHint v-if="reminders.data.value?.options.canCreate" :disabled="!writable" :reason="readOnlyReason(state)"><button type="button" class="pm-button" :disabled="!writable" @click="action('urge')">发起催办</button></ProcurementDisabledHint><button type="button" class="pm-button" @click="action('myUrges','sent')">{{sentLabel}}<template v-if="reminders.data.value"> <span class="pm-reminder-count">{{reminders.data.value.sent}}</span></template></button><button type="button" class="pm-button" @click="action('myUrges','received')">别人催我的<template v-if="reminders.data.value"> <span class="pm-reminder-count">{{reminders.data.value.received}}</span></template></button></div>
  </div>
  <section v-else class="pm-info-section" aria-label="节点催办">
    <div class="pm-section-heading"><h3>节点催办</h3><span v-if="reminders.loading.value" role="status">正在加载催办…</span></div>
    <p v-if="reminders.error.value" role="alert">{{reminders.error.value}} <button type="button" class="pm-link" @click="reminders.load()">重试催办</button></p>
    <div class="pm-toolbar"><ProcurementDisabledHint v-if="reminders.data.value?.options.canCreate" :disabled="!writable" :reason="readOnlyReason(state)"><button type="button" class="pm-button" :disabled="!writable" @click="action('urge')">发起催办</button></ProcurementDisabledHint><button type="button" class="pm-button" @click="action('myUrges','sent')">{{sentLabel}}<template v-if="reminders.data.value"> {{reminders.data.value.sent}}</template></button><button type="button" class="pm-button" @click="action('myUrges','received')">别人催我的<template v-if="reminders.data.value"> {{reminders.data.value.received}}</template></button></div>
  </section>
</template>
