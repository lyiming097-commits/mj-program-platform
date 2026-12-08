<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { computed } from 'vue';
import { urgeLists } from '../../domain/urges.js';
const props=defineProps({state:Object,task:Object,writable:Boolean});
const emit=defineEmits(['action']);
const lists=computed(()=>urgeLists(props.state,props.task.id));
</script>
<template><div class="pm-toolbar">
 <ProcurementDisabledHint :disabled="!writable||task.stage==='completed'" :reason="(!writable) ? (readOnlyReason(state)) : (task.stage==='completed') ? ('任务已完成，不能继续发起催办。') : ''"><button type="button" class="pm-button pm-danger" :disabled="!writable||task.stage==='completed'" @click="emit('action','urge',{taskId:task.id,nodeId:'purchase'})">发起催办</button></ProcurementDisabledHint>
 <button type="button" class="pm-button" @click="emit('action','myUrges',{taskId:task.id,tab:'sent'})">我的催办 <span>{{lists.sent.length}}</span></button>
 <button type="button" class="pm-button" @click="emit('action','myUrges',{taskId:task.id,tab:'received'})">别人催我的 <span>{{lists.received.length}}</span></button>
</div></template>
