<script setup>
import { computed, onBeforeUnmount, watch } from "vue";
import { CheckCircle2, CircleAlert, TriangleAlert, X } from "@lucide/vue";

const props = defineProps({
  notice: { type: Object, default: null },
});
const emit = defineEmits(["close"]);

const DEFAULT_DURATION_MS = 3000;
const TONE_ICONS = {
  success: CheckCircle2,
  warning: TriangleAlert,
  error: CircleAlert,
};

let closeTimer = null;

const message = computed(() => String(props.notice?.message || "").trim());
const tone = computed(() => (
  Object.prototype.hasOwnProperty.call(TONE_ICONS, props.notice?.tone)
    ? props.notice.tone
    : "success"
));
const icon = computed(() => TONE_ICONS[tone.value]);
const durationMs = computed(() => {
  const duration = Number(props.notice?.duration);
  return Number.isFinite(duration) && duration > 0 ? duration : DEFAULT_DURATION_MS;
});
const liveRole = computed(() => (tone.value === "error" ? "alert" : "status"));
const liveMode = computed(() => (tone.value === "error" ? "assertive" : "polite"));

function clearCloseTimer() {
  window.clearTimeout(closeTimer);
  closeTimer = null;
}

function closeNotice() {
  clearCloseTimer();
  emit("close", props.notice?.key);
}

function scheduleClose() {
  clearCloseTimer();
  if (!message.value || props.notice?.persistent) return;
  const noticeKey = props.notice?.key;
  closeTimer = window.setTimeout(() => emit("close", noticeKey), durationMs.value);
}

watch(
  () => [props.notice?.key, props.notice?.message, props.notice?.persistent, props.notice?.duration],
  scheduleClose,
  { immediate: true },
);

onBeforeUnmount(clearCloseTimer);
</script>

<template>
  <Teleport to="body">
    <div class="task-notice-host">
      <Transition name="task-notice" mode="out-in">
        <div
          v-if="message"
          :key="notice?.key"
          class="task-notice-panel"
          :class="`is-${tone}`"
          :role="liveRole"
          :aria-live="liveMode"
          aria-atomic="true"
          data-ai-surface="task.notice"
          :style="{ '--task-notice-duration': `${durationMs}ms` }"
        >
          <component :is="icon" class="task-notice-icon" aria-hidden="true" />
          <span class="task-notice-message">{{ message }}</span>
          <button
            type="button"
            class="task-notice-close"
            aria-label="关闭提示"
            title="关闭提示"
            data-ai-action="task.notice.close"
            @click="closeNotice"
          >
            <X aria-hidden="true" />
          </button>
          <span
            v-if="!notice?.persistent"
            class="task-notice-progress"
            aria-hidden="true"
          />
        </div>
      </Transition>
    </div>
  </Teleport>
</template>

<style scoped>
.task-notice-host {
  position: fixed;
  inset: 16px 0 auto;
  z-index: 240;
  display: flex;
  justify-content: center;
  box-sizing: border-box;
  padding: 0 16px;
  pointer-events: none;
}

.task-notice-panel {
  --task-notice-accent: #f97316;
  position: relative;
  display: flex;
  width: 420px;
  max-width: 100%;
  box-sizing: border-box;
  align-items: flex-start;
  gap: 8px;
  overflow: hidden;
  border: 1px solid #fdba74;
  border-radius: 6px;
  background: #fff;
  padding: 12px;
  color: #334155;
  box-shadow:
    0 10px 28px rgb(249 115 22 / 18%),
    0 0 14px rgb(251 146 60 / 20%);
  pointer-events: auto;
}

.task-notice-icon {
  width: 16px;
  height: 16px;
  flex: 0 0 16px;
  margin-top: 2px;
  color: #059669;
}

.task-notice-panel.is-warning {
  --task-notice-accent: #d97706;
}

.task-notice-panel.is-warning .task-notice-icon {
  color: #d97706;
}

.task-notice-panel.is-error {
  --task-notice-accent: #dc2626;
}

.task-notice-panel.is-error .task-notice-icon {
  color: #dc2626;
}

.task-notice-message {
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
  font-size: 14px;
  font-weight: 500;
  line-height: 20px;
}

.task-notice-close {
  display: inline-flex;
  width: 24px;
  height: 24px;
  flex: 0 0 24px;
  align-items: center;
  justify-content: center;
  margin: -2px -2px -2px 0;
  border: 0;
  border-radius: 6px;
  background: transparent;
  padding: 0;
  color: #94a3b8;
  cursor: pointer;
}

.task-notice-close:hover {
  background: #f1f5f9;
  color: #334155;
}

.task-notice-close:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 1px;
}

.task-notice-close svg {
  width: 14px;
  height: 14px;
}

.task-notice-progress {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 3px;
  background: var(--task-notice-accent);
  transform: scaleX(0);
  transform-origin: left;
  animation: task-notice-progress var(--task-notice-duration) linear forwards;
}

.task-notice-enter-active,
.task-notice-leave-active {
  transition:
    opacity 180ms ease,
    transform 180ms ease;
}

.task-notice-enter-from,
.task-notice-leave-to {
  opacity: 0;
  transform: translateY(-24px);
}

@keyframes task-notice-progress {
  to { transform: scaleX(1); }
}

@media (prefers-reduced-motion: reduce) {
  .task-notice-enter-active,
  .task-notice-leave-active {
    transition: opacity 180ms ease;
  }

  .task-notice-enter-from,
  .task-notice-leave-to {
    transform: none;
  }
}
</style>
