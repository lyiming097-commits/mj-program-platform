<script setup>
import { Contrast, Eye, EyeOff, LoaderCircle } from '@lucide/vue';
defineProps({ visible: Boolean, loading: Boolean, disabled: Boolean, monochrome:Boolean });
defineEmits(['toggle','toggle-monochrome']);
</script>
<template>
  <div class="preview-marker-controls">
    <button type="button" class="button preview-marker-toggle" aria-label="显示标注" :aria-pressed="visible"
      :aria-busy="loading" :title="loading ? '正在读取标注' : visible ? '隐藏全部标注' : '显示全部标注'"
      :disabled="disabled" @click="$emit('toggle')">
      <LoaderCircle v-if="loading" :size="16" class="animate-spin" aria-hidden="true"/>
      <Eye v-else-if="visible" :size="16" aria-hidden="true"/>
      <EyeOff v-else :size="16" aria-hidden="true"/>
    </button>
    <button type="button" class="button preview-marker-toggle" aria-label="黑白模式" data-preview-display-toggle :aria-pressed="monochrome"
      :title="monochrome ? '恢复彩色预览' : '开启黑白模式'" :disabled="disabled" @click="$emit('toggle-monochrome')">
      <Contrast :size="16" aria-hidden="true"/>
    </button>
  </div>
</template>
<style scoped>
.preview-marker-controls{display:flex;align-items:center;gap:8px;min-width:0}
.preview-marker-toggle{display:inline-flex;flex-shrink:0;align-items:center;justify-content:center;width:var(--mj-control-height,32px);height:var(--mj-control-height,32px);padding:0;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-control-radius,6px);background:var(--mj-surface,#fff);cursor:pointer}
.preview-marker-toggle:disabled{opacity:.5;cursor:not-allowed}.preview-marker-toggle:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}
.preview-marker-toggle[aria-pressed="true"]{color:var(--mj-primary,#2563eb);background:var(--mj-selected,#eff6ff);border-color:var(--mj-primary,#2563eb)}
</style>
