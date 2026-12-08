<script setup>
import { computed, onBeforeUnmount, ref } from 'vue';
import { taskUrgencySuggestion } from '@/presalesTasksApi';
const props=defineProps({endDate:String,supported:Boolean,disabled:Boolean});
const emit=defineEmits(['adopt']);
const now=ref(new Date());
const timer=setInterval(()=>{now.value=new Date();},30000);
onBeforeUnmount(()=>clearInterval(timer));
const suggestion=computed(()=>taskUrgencySuggestion(props.endDate,now.value));
</script>
<template><div class="as-task-field as-task-note" aria-live="polite"><template v-if="supported"><span>建议紧急程度：<strong>{{ suggestion.level || '无建议' }}</strong> · {{ suggestion.reason }}</span><button v-if="suggestion.level" type="button" class="as-task-text-button" :disabled="disabled" @click="emit('adopt',suggestion.level)">采用建议</button><small>建议不会自动覆盖已保存的紧急程度。</small></template><span v-else>紧急程度建议未接入</span></div></template>
