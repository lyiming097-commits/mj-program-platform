<script setup>
import { LoaderCircle } from '@lucide/vue';

defineProps({ page: Boolean, fullscreen: Boolean });
</script>

<template>
  <div class="preview-loading-indicator" :class="{ 'is-page': page, 'is-fullscreen': fullscreen }" :tabindex="fullscreen ? -1 : undefined" role="status" aria-live="polite">
    <span class="preview-loading-icon"><LoaderCircle class="preview-loading-spinner" aria-hidden="true" /></span>
    <span class="preview-loading-label">正在加载预览</span>
  </div>
</template>

<style scoped>
.preview-loading-indicator {
  --preview-loading-icon-size: 32px;
  position: absolute;
  inset: 0;
  z-index: 2;
  display: grid;
  place-items: center;
  background: var(--mj-surface);
  color: var(--mj-primary);
}
.preview-loading-icon { display: grid; place-items: center; pointer-events: none; }
.is-fullscreen { position: fixed; z-index: var(--mj-layer-dialog); outline: none; }
.is-page .preview-loading-icon { position: fixed; inset: 0; }
.preview-loading-spinner {
  width: var(--preview-loading-icon-size);
  height: var(--preview-loading-icon-size);
  animation: preview-loading-spin 1s linear infinite;
}
.preview-loading-label { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0; }
@keyframes preview-loading-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) {
  .preview-loading-spinner { animation-duration: 2s; }
}
</style>
