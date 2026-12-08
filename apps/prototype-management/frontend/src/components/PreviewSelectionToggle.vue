<script setup>
import { computed } from 'vue';
import { LoaderCircle, MousePointer2 } from '@lucide/vue';

const props = defineProps({ picking: Boolean, region: Boolean, disabled: Boolean, busy: Boolean });
defineEmits(['toggle']);
const label = computed(() => props.picking ? '结束选择' : props.region ? '选择区域' : '选择元素');
</script>

<template>
  <button type="button" class="icon-button prototype-icon-button preview-selection-toggle"
    :aria-label="label" :title="busy ? '正在打开当前预览' : label" :aria-pressed="picking" :aria-busy="busy || undefined"
    :disabled="disabled || busy" @click="$emit('toggle')">
    <LoaderCircle v-if="busy" class="preview-selection-spinner" :size="15" aria-hidden="true"/>
    <MousePointer2 v-else :size="15" aria-hidden="true"/>
  </button>
</template>

<style scoped>
.preview-selection-toggle {
  width: var(--preview-header-control-height, 32px);
  height: var(--preview-header-control-height, 32px);
  min-height: var(--preview-header-control-height, 32px);
}
.preview-selection-toggle[aria-pressed="true"] {
  background: var(--mj-primary);
  border-color: var(--mj-primary);
  color: var(--mj-surface);
}
@media (prefers-reduced-motion: no-preference) {
  .preview-selection-spinner { animation: preview-selection-spin .8s linear infinite; }
}
@keyframes preview-selection-spin { to { transform: rotate(360deg); } }
</style>
