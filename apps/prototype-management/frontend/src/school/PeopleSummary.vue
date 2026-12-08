<script setup>
import { computed } from 'vue';
const props = defineProps({ people: Array, fallback: String });
const emit = defineEmits(['open']);
const names = computed(() => props.people?.map(p => p.name) || (props.fallback ? [props.fallback] : []));
</script>
<template><span class="people-summary"><span :title="names.join('、')">{{ names[0] || '未分配' }}</span><button v-if="names.length > 1" type="button" :aria-label="`查看全部${names.length}名负责人：${names.join('、')}`" :title="names.join('、')" @click.stop="emit('open')">等 {{ names.length }} 人</button></span></template>
<style scoped>
.people-summary { display:flex; align-items:center; gap:4px; max-width:100%; min-width:0; }
.people-summary>span { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; min-width:0; }
.people-summary button { min-height:20px; height:20px; flex:none; border:0; background:transparent; color:#2563eb; padding:2px 0; font-size:12px; cursor:pointer; }
.people-summary button:focus-visible { outline:2px solid #60a5fa; outline-offset:2px; }
</style>
