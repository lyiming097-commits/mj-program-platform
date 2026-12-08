<script setup>
defineProps({
  current: Boolean,
  manual: Boolean,
  editable: Boolean,
  supported: Boolean,
  saving: Boolean,
  selected: Boolean,
  selectable: Boolean,
})
defineEmits(['set-cover', 'reset-cover'])
</script>

<template>
  <div class="card-cover-actions" role="group" tabindex="-1" :aria-busy="saving" aria-label="卡片封面设置">
    <span v-if="current" class="card-cover-label" role="status">卡片封面</span>
    <template v-if="editable">
      <el-button size="small" :loading="saving" :disabled="!supported || !selectable || (current && manual) || saving" @click="$emit('set-cover')">设为卡片封面</el-button>
      <el-button v-if="selected" size="small" :disabled="!supported || saving" @click="$emit('reset-cover')">恢复默认封面</el-button>
      <span v-if="!supported" class="card-cover-note" role="status">封面设置待发布后启用</span>
    </template>
  </div>
</template>

<style scoped>
.card-cover-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding: 10px 0; }
.card-cover-actions :deep(.el-button + .el-button) { margin-left: 0; }
.card-cover-label { color: var(--el-color-primary); background: var(--el-color-primary-light-9); border: 1px solid var(--el-color-primary-light-7); border-radius: var(--el-border-radius-small); padding: 3px 8px; font-size: var(--el-font-size-small); }
.card-cover-note { color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); }
@media (max-width: 767px) { .card-cover-actions :deep(.el-button) { min-height: 40px; } }
</style>
