<script setup>
import { computed } from 'vue';
import { completionDueLabel } from './customer-completion_web.js';
const props = defineProps({ progress: Object, loading: Boolean, error: String, preview: Boolean });
const emit = defineEmits(['retry']);
const pending = computed(() => props.progress && ['pending', 'overdue'].includes(props.progress.status));
const missingFields = computed(() => Math.max(0, Math.ceil((props.progress?.completeness?.total || 0) * (props.progress?.dueTargetPercent || 0) / 100) - (props.progress?.completeness?.filled || 0)));
</script>

<template>
  <div v-if="loading || error || (progress && progress.status !== 'unvisited')" class="completion-hint" :class="{ 'is-overdue': progress?.status === 'overdue', 'is-met': progress?.status === 'met' }" aria-label="客户资料补全要求">
    <span v-if="loading" role="status">正在核对补全要求…</span>
    <span v-else-if="error" role="alert">{{ error }} <button type="button" @click="emit('retry')">重试</button></span>
    <template v-else>
      <div class="completion-heading"><strong>第 {{ progress.stage }} {{ progress.visitCount > 4 ? '次及以后' : '次拜访' }} · 目标 {{ progress.targetPercent }}%</strong><span>{{ progress.status === 'met' ? '已达标' : progress.status === 'overdue' ? '已逾期' : '待完善' }}</span></div>
      <span v-if="pending">{{ completionDueLabel(progress.dueAt) }} 前达到 {{ progress.dueTargetPercent }}%<template v-if="progress.status === 'overdue'">，请尽快完善</template></span>
      <small v-if="pending && progress.completeness.percent >= progress.dueTargetPercent">按实际字段数量判定，还需填写 {{ missingFields }} 项</small>
      <small v-if="preview">规则预览，自动提醒待发布</small>
    </template>
  </div>
</template>

<style scoped>
.completion-hint { display:flex; flex-direction:column; gap:4px; padding:8px 12px; background:var(--mj-surface-subtle,#f8fafc); border-bottom:1px solid var(--mj-border,#e2e8f0); color:var(--mj-text-secondary,#475569); font-size:12px; line-height:1.5; }
.completion-heading { display:flex; justify-content:space-between; gap:8px; }
.completion-heading strong { font-weight:500; }
.completion-hint.is-overdue { color:var(--mj-warning,#b45309); }
.completion-hint.is-met .completion-heading { color:var(--mj-success,#047857); }
.completion-hint small { color:var(--mj-muted,#64748b); font-size:12px; }
.completion-hint button { color:var(--mj-primary,#2563eb); text-decoration:underline; }
</style>
