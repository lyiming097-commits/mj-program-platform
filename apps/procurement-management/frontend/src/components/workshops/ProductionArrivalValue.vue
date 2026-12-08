<script setup>
import { computed } from 'vue';
const props = defineProps({ line: { type: Object, default: () => ({}) } });
const reason = computed(() => props.line.arrivalReasons?.join('；') || '待下发后自动计算，到料不足不影响生产任务下发');
const label = computed(() => props.line.arrivalState === 'ready' ? '已齐备'
  : props.line.arrivalDate || (props.line.automaticArrival ? '待定' : '待计算'));
</script>
<template>
  <span tabindex="0" :title="line.arrivalState === 'ready' ? '真实有效预留已覆盖全部用料' : reason">{{ label }}</span>
  <small v-if="!line.arrivalDate && line.arrivalState !== 'ready'">{{ reason }}</small>
  <small v-if="line.arrivalUpdatedAt">更新于 {{ new Date(line.arrivalUpdatedAt).toLocaleString('zh-CN', { timeZone:'Asia/Shanghai', hour12:false }) }}</small>
</template>
