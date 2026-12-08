<script setup>
import { proposalTypeLabel } from '../ui/proposal-types.js';
defineProps({ type: String });
</script>
<template>
  <span class="proposal-type-tag" :class="{ 'is-annotation': type === 'annotation' }" :title="!['annotation', 'normal'].includes(type) ? '当前接口尚未返回提议类型，后端部署后可查看。' : undefined">{{ proposalTypeLabel(type) }}</span>
</template>
<style scoped>
.proposal-type-tag { display:inline-flex; align-items:center; flex-shrink:0; padding:1px 5px; border:1px solid var(--mj-border,#e2e8f0); border-radius:4px; color:var(--mj-muted,#64748b); background:var(--mj-surface-soft,#f8fafc); font-size:11px; font-weight:500; line-height:16px; white-space:nowrap; }
.proposal-type-tag.is-annotation { color:var(--mj-primary,#2563eb); background:var(--mj-primary-soft,#eff6ff); border-color:transparent; }
</style>
