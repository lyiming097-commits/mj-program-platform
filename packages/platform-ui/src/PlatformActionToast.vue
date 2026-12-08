<script setup>
import { onBeforeUnmount, watch } from "vue";
import { CheckCircle2, Info, X, XCircle } from "@lucide/vue";

const props = defineProps({
  message: { type: String, default: "" },
  sequence: { type: Number, default: 0 },
  tone: { type: String, default: "success" },
  duration: { type: Number, default: 3000 },
});
const emit = defineEmits(["close"]);
let timer = null;

function close() {
  window.clearTimeout(timer);
  emit("close");
}

watch(() => [props.message, props.sequence, props.duration], () => {
  window.clearTimeout(timer);
  if (props.message && props.duration > 0) timer = window.setTimeout(close, props.duration);
}, { immediate: true });

onBeforeUnmount(() => window.clearTimeout(timer));
</script>

<template>
  <Teleport to="body">
    <div class="platform-action-toast-host">
      <Transition name="platform-action-toast">
        <div
          v-if="message"
          class="platform-action-toast-panel"
          :role="tone === 'error' ? 'alert' : 'status'"
          :aria-live="tone === 'error' ? 'assertive' : 'polite'"
          aria-atomic="true"
          :style="{ '--toast-duration': `${duration}ms` }"
        >
          <XCircle v-if="tone === 'error'" class="platform-action-toast-icon is-error" aria-hidden="true" />
          <Info v-else-if="tone === 'info'" class="platform-action-toast-icon is-info" aria-hidden="true" />
          <CheckCircle2 v-else class="platform-action-toast-icon is-success" aria-hidden="true" />
          <span :key="`message-${sequence}`" class="platform-action-toast-message">{{ message }}</span>
          <button
            type="button"
            class="platform-action-toast-close"
            aria-label="关闭提示"
            title="关闭提示"
            @click="close"
          ><X :size="14" aria-hidden="true" /></button>
          <span v-if="duration > 0" :key="`progress-${sequence}`" class="platform-action-toast-progress" aria-hidden="true" />
        </div>
      </Transition>
    </div>
  </Teleport>
</template>

<style scoped>
.platform-action-toast-host {
  position: fixed;
  inset: 16px 0 auto;
  z-index: var(--mj-layer-feedback, 240);
  display: flex;
  justify-content: center;
  padding: 0 16px;
  pointer-events: none;
}

.platform-action-toast-enter-active,
.platform-action-toast-leave-active {
  transition: opacity 180ms ease, transform 180ms ease;
}

.platform-action-toast-enter-from,
.platform-action-toast-leave-to {
  opacity: 0;
  transform: translateY(-24px);
}

.platform-action-toast-panel {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 8px;
  box-sizing: border-box;
  width: 420px;
  max-width: 100%;
  overflow: hidden;
  border: 1px solid var(--color-orange-300, #fdba74);
  border-radius: 6px;
  background: var(--mj-surface, #fff);
  padding: 12px;
  pointer-events: auto;
  box-shadow: 0 10px 28px rgb(249 115 22 / 18%), 0 0 14px rgb(251 146 60 / 20%);
}

.platform-action-toast-message {
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
  color: var(--color-slate-700, #334155);
  font-size: 14px;
  font-weight: 500;
  line-height: 20px;
}

.platform-action-toast-icon { width: 16px; height: 16px; flex-shrink: 0; margin-top: 2px; }
.platform-action-toast-icon.is-success { color: var(--color-emerald-600, #059669); }
.platform-action-toast-icon.is-info { color: var(--color-blue-600, #2563eb); }
.platform-action-toast-icon.is-error { color: var(--color-red-600, #dc2626); }
.platform-action-toast-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--color-slate-400, #94a3b8);
  cursor: pointer;
}
.platform-action-toast-close:hover {
  background: var(--color-slate-100, #f1f5f9);
  color: var(--color-slate-700, #334155);
}

.platform-action-toast-progress {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 3px;
  background: rgb(249 115 22);
  transform: scaleX(0);
  transform-origin: left;
  animation: platform-action-toast-progress var(--toast-duration) linear forwards;
}

@keyframes platform-action-toast-progress {
  to { transform: scaleX(1); }
}

@media (prefers-reduced-motion: reduce) {
  .platform-action-toast-enter-active,
  .platform-action-toast-leave-active { transition: none; }
  .platform-action-toast-progress { animation: none; transform: scaleX(1); }
}
</style>
