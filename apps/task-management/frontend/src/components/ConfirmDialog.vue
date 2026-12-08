<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { AlertTriangle, CircleAlert, Info } from "@lucide/vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: "请确认" },
  message: { type: String, default: "" },
  confirmLabel: { type: String, default: "确认" },
  cancelLabel: { type: String, default: "取消" },
  tone: {
    type: String,
    default: "danger",
    validator: (value) => ["danger", "warning", "neutral", "primary"].includes(value),
  },
});

const emit = defineEmits(["confirm", "cancel"]);

const dialogRef = ref(null);
const cancelButtonRef = ref(null);
const confirmButtonRef = ref(null);
const instanceId = useId().replace(/:/g, "");
const titleId = `confirm-dialog-${instanceId}-title`;
const messageId = `confirm-dialog-${instanceId}-message`;
let previousFocus = null;

const toneIcon = computed(() => {
  if (props.tone === "warning") return AlertTriangle;
  if (["neutral", "primary"].includes(props.tone)) return Info;
  return CircleAlert;
});

function cancel() {
  emit("cancel");
}


function confirm() {
  emit("confirm");
}

function handleKeydown(event) {
  if (!props.open) return;

  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    cancel();
    return;
  }

  if (event.key !== "Tab") return;

  const first = cancelButtonRef.value;
  const last = confirmButtonRef.value;
  const active = document.activeElement;
  const focusIsInside = dialogRef.value?.contains(active);

  if (event.shiftKey && (active === first || !focusIsInside)) {
    event.preventDefault();
    last?.focus?.();
  } else if (!event.shiftKey && (active === last || !focusIsInside)) {
    event.preventDefault();
    first?.focus?.();
  }
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      previousFocus = document.activeElement;
      window.addEventListener("keydown", handleKeydown, true);
      await nextTick();
      cancelButtonRef.value?.focus?.();
      return;
    }

    window.removeEventListener("keydown", handleKeydown, true);
    const focusTarget = previousFocus;
    previousFocus = null;
    await nextTick();
    if (focusTarget?.isConnected) focusTarget.focus?.();
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown, true);
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="confirm-dialog-backdrop"
      data-testid="confirm-dialog"
      v-backdrop-dismiss="cancel"
    >
      <section
        ref="dialogRef"
        class="confirm-dialog"
        :class="`confirm-dialog--${tone}`"
        role="alertdialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-describedby="message ? messageId : undefined"
      >
        <div class="confirm-dialog__content">
          <span class="confirm-dialog__icon" aria-hidden="true">
            <component :is="toneIcon" :size="20" :stroke-width="2" />
          </span>
          <div class="confirm-dialog__copy">
            <h2 :id="titleId">{{ title }}</h2>
            <p v-if="message" :id="messageId">{{ message }}</p>
          </div>
        </div>

        <footer class="confirm-dialog__actions">
          <button
            ref="cancelButtonRef"
            type="button"
            class="dialog-button dialog-button--secondary"
            data-ai-action="dialog.cancel"
            @click="cancel"
          >
            {{ cancelLabel }}
          </button>
          <button
            ref="confirmButtonRef"
            type="button"
            class="dialog-button dialog-button--confirm"
            data-ai-action="dialog.confirm"
            @click="confirm"
          >
            {{ confirmLabel }}
          </button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.confirm-dialog-backdrop {
  position: fixed;
  inset: 0;
  z-index: 160;
  display: grid;
  place-items: center;
  padding: 16px;
  background: rgb(15 23 42 / 42%);
}

.confirm-dialog {
  width: min(400px, calc(100vw - 32px));
  overflow: hidden;
  border: 1px solid #dbe3ed;
  border-radius: 8px;
  background: #ffffff;
  box-shadow: 0 20px 48px rgb(15 23 42 / 20%);
  color: #0f172a;
  animation: confirm-dialog-in 160ms ease-out both;
}

.confirm-dialog__content {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 20px;
}

.confirm-dialog__icon {
  display: inline-flex;
  width: 38px;
  height: 38px;
  flex: 0 0 38px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
}

.confirm-dialog--danger .confirm-dialog__icon {
  background: #fef2f2;
  color: #dc2626;
}

.confirm-dialog--warning .confirm-dialog__icon {
  background: #fffbeb;
  color: #d97706;
}

.confirm-dialog--neutral .confirm-dialog__icon {
  background: #eff6ff;
  color: #2563eb;
}

.confirm-dialog--primary .confirm-dialog__icon {
  background: #eff6ff;
  color: #2563eb;
}

.confirm-dialog__copy {
  min-width: 0;
  padding-top: 1px;
}

.confirm-dialog__copy h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  line-height: 1.5;
}

.confirm-dialog__copy p {
  margin: 6px 0 0;
  color: #64748b;
  font-size: 14px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}

.confirm-dialog__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  border-top: 1px solid #edf1f5;
  padding: 12px 16px;
  background: #f8fafc;
}

.dialog-button {
  min-width: 80px;
  min-height: 40px;
  border: 1px solid transparent;
  border-radius: 6px;
  padding: 8px 14px;
  font-size: 14px;
  font-weight: 650;
  line-height: 1.2;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}

.dialog-button:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.dialog-button--secondary {
  border-color: #cbd5e1;
  background: #ffffff;
  color: #334155;
}

.dialog-button--secondary:hover {
  background: #f1f5f9;
}

.confirm-dialog--danger .dialog-button--confirm {
  background: #dc2626;
  color: #ffffff;
}

.confirm-dialog--danger .dialog-button--confirm:hover {
  background: #b91c1c;
}

.confirm-dialog--warning .dialog-button--confirm {
  background: #d97706;
  color: #ffffff;
}

.confirm-dialog--warning .dialog-button--confirm:hover {
  background: #b45309;
}

.confirm-dialog--neutral .dialog-button--confirm {
  background: #2563eb;
  color: #ffffff;
}

.confirm-dialog--neutral .dialog-button--confirm:hover,
.confirm-dialog--primary .dialog-button--confirm:hover {
  background: #1d4ed8;
}

.confirm-dialog--primary .dialog-button--confirm {
  background: #2563eb;
  color: #ffffff;
}

@keyframes confirm-dialog-in {
  from {
    opacity: 0;
    transform: translateY(6px) scale(0.985);
  }

  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

@media (prefers-reduced-motion: reduce) {
  .confirm-dialog {
    animation: none;
  }
}
</style>
