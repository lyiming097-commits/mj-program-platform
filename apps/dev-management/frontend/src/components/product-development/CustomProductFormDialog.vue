<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { Check, Plus, X } from "@lucide/vue";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, required: true },
  contextLabel: { type: String, default: "" },
  context: { type: String, default: "" },
  status: { type: String, default: "" },
  statusTone: { type: String, default: "default" },
  saving: { type: Boolean, default: false },
  suspended: { type: Boolean, default: false },
  error: { type: String, default: "" },
  cancelLabel: { type: String, default: "取消" },
  showSubmit: { type: Boolean, default: true },
  submitLabel: { type: String, default: "保存" },
  busyLabel: { type: String, default: "保存中" },
  submitDisabled: { type: Boolean, default: false },
  action: { type: String, default: "save" },
  actionId: { type: String, default: "custom-product-form.submit" },
  initialFocusSelector: { type: String, default: "input:not([disabled])" },
  width: { type: String, default: "680px" },
  bodyScrollOnly: { type: Boolean, default: false },
});

const emit = defineEmits(["close", "submit"]);
const dialogRef = ref(null);
const dialogId = useId();
const titleId = `${dialogId}-title`;
const contextId = `${dialogId}-context`;
const errorId = `${dialogId}-error`;
const describedBy = computed(() => [
  props.context ? contextId : "",
  props.error ? errorId : "",
].filter(Boolean).join(" ") || undefined);
const ActionIcon = computed(() => (props.action === "create" ? Plus : Check));

function focusableElements() {
  return [...(dialogRef.value?.querySelectorAll([
    "button:not(:disabled)",
    "input:not(:disabled):not([type='hidden'])",
    "select:not(:disabled)",
    "textarea:not(:disabled)",
    "[tabindex]:not([tabindex='-1'])",
  ].join(",")) || [])].filter((element) => (
    element.tabIndex >= 0 && !element.matches(":disabled") && !element.closest("[inert]")
  ));
}

function focusInitialControl() {
  let target = null;
  try {
    target = dialogRef.value?.querySelector(props.initialFocusSelector);
  } catch {
    target = null;
  }
  if (target?.matches?.(":disabled") || target?.tabIndex < 0 || target?.closest("[inert]")) {
    target = null;
  }
  (target || focusableElements()[0] || dialogRef.value)?.focus?.();
}

function handleKeydown(event) {
  if (!props.open || props.suspended) return;
  if (event.key === "Escape" && !event.defaultPrevented) {
    event.preventDefault();
    event.stopPropagation();
    emit("close");
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = focusableElements();
  if (!focusable.length) {
    event.preventDefault();
    dialogRef.value?.focus?.();
    return;
  }
  const first = focusable[0];
  const last = focusable.at(-1);
  const activeElement = document.activeElement;
  if (event.shiftKey && (activeElement === first || !dialogRef.value?.contains(activeElement))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (activeElement === last || !dialogRef.value?.contains(activeElement))) {
    event.preventDefault();
    first.focus();
  }
}

watch(() => props.open, async (open) => {
  if (open) {
    window.addEventListener("keydown", handleKeydown);
    await nextTick();
    focusInitialControl();
  } else {
    window.removeEventListener("keydown", handleKeydown);
  }
});

onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown));
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog">
      <div v-if="open" class="custom-product-form-layer" :class="{ 'is-body-scroll-only': bodyScrollOnly }">
      <section
        ref="dialogRef"
        class="custom-product-form-dialog"
        :style="{ '--custom-product-form-width': width }"
        role="dialog"
        aria-modal="true"
        :aria-busy="saving"
        :aria-labelledby="titleId"
        :aria-describedby="describedBy"
        :inert="suspended || undefined"
        tabindex="-1"
        data-custom-product-form-dialog
        data-dev-management-layer-panel
      >
        <header class="custom-product-form-head">
          <div class="custom-product-form-heading">
            <h2 :id="titleId">{{ title }}</h2>
            <div v-if="context || status" class="custom-product-form-context-row">
              <p v-if="context" :id="contextId" :title="context">
                <span v-if="contextLabel">{{ contextLabel }}</span>
                <strong>{{ context }}</strong>
              </p>
              <span
                v-if="status"
                class="custom-product-form-status"
                :class="`is-${statusTone}`"
              >{{ status }}</span>
            </div>
          </div>
          <button
            type="button"
            class="custom-product-form-icon-button"
            title="关闭"
            :aria-label="`关闭${title}`"
            :disabled="saving"
            data-ai-action="custom-product-form.close"
            @click="emit('close')"
          >
            <X :size="18" aria-hidden="true" />
          </button>
        </header>

        <form class="custom-product-form" @submit.prevent="emit('submit')">
          <div class="custom-product-form-body">
            <p v-if="error" :id="errorId" class="pd-api-state offline custom-product-form-api-error" role="alert">
              {{ error }}
            </p>
            <slot />
          </div>
          <footer class="custom-product-form-foot">
            <div class="custom-product-form-foot-start"><slot name="footer-start" /></div>
            <div class="custom-product-form-foot-actions">
              <button
                type="button"
                class="custom-product-form-button custom-product-form-button--quiet"
                :disabled="saving"
                @click="emit('close')"
              >{{ cancelLabel }}</button>
              <button
                v-if="showSubmit"
                type="submit"
                class="custom-product-form-button custom-product-form-button--primary"
                :disabled="saving || submitDisabled"
                :aria-busy="saving"
                :data-ai-action="actionId"
              >
                <component :is="ActionIcon" :size="15" aria-hidden="true" />
                {{ saving ? busyLabel : submitLabel }}
              </button>
            </div>
          </footer>
        </form>
      </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
</template>

<style>
.custom-product-form-layer {
  position: fixed;
  z-index: 170;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow-y: auto;
  background: rgb(15 23 42 / 28%);
  padding: 68px 16px 24px;
}

.custom-product-form-dialog {
  --custom-product-form-focus-border: #60a5fa;
  --custom-product-form-focus-ring: 0 0 0 3px rgb(96 165 250 / 13%);
  --custom-product-form-selected-border: #93c5fd;
  --custom-product-form-selected-surface: #eff6ff;
  --custom-product-form-selected-text: #2563eb;
  --custom-product-form-hover-surface: #f8fbff;
  display: flex;
  width: min(var(--custom-product-form-width), calc(var(--platform-layout-width, 100vw) - 32px));
  max-height: calc(100dvh - 92px);
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #dbe5ef;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 22px 60px rgb(15 23 42 / 22%);
}

.custom-product-form-head {
  display: flex;
  min-height: 76px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid #e2e8f0;
  padding: 16px 20px;
}

.custom-product-form-heading { min-width: 0; }
.custom-product-form-heading h2 { margin: 3px 0 0; color: #0f172a; font-size: 18px; font-weight: 800; line-height: 24px; letter-spacing: 0; }
.custom-product-form-context-row { display: flex; min-width: 0; align-items: center; gap: 8px; margin-top: 4px; }
.custom-product-form-context-row p { display: flex; min-width: 0; align-items: baseline; gap: 6px; margin: 0; color: #64748b; font-size: 11px; line-height: 17px; }
.custom-product-form-context-row p span { flex: 0 0 auto; color: #94a3b8; }
.custom-product-form-context-row p strong { min-width: 0; overflow: hidden; color: #475569; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.custom-product-form-status { flex: 0 0 auto; border: 1px solid #bfdbfe; border-radius: 4px; background: #eff6ff; padding: 2px 6px; color: #246bfe; font-size: 10px; font-weight: 750; line-height: 15px; }
.custom-product-form-status.is-inactive { border-color: #fecaca; background: #fef2f2; color: #b91c1c; }

.custom-product-form-icon-button {
  display: inline-flex;
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  align-items: center;
  justify-content: center;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: #64748b;
  cursor: pointer;
}
.custom-product-form-icon-button:hover:not(:disabled) { border-color: #dbe5ef; background: #f8fafc; color: #0f172a; }

.custom-product-form { display: flex; min-height: 0; flex: 1 1 auto; flex-direction: column; }
.custom-product-form-body { display: flex; min-height: 0; flex: 1 1 auto; flex-direction: column; gap: 17px; overflow-y: auto; background: #f4f7fa; padding: 22px 20px; }
.custom-product-form-body > [data-custom-product-form] { display: grid; min-width: 0; gap: 17px; }
.custom-product-form-section { display: grid; min-width: 0; gap: 13px; margin: 0; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; padding: 14px; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.custom-product-form-section-head { display: flex; min-height: 24px; align-items: center; border-bottom: 1px solid #eef2f7; padding-bottom: 9px; }
.custom-product-form-section-head h3 { margin: 0; color: #334155; font-size: 13px; font-weight: 800; line-height: 20px; }
.custom-product-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 15px 12px; }
.custom-product-form-field { display: flex; min-width: 0; flex-direction: column; gap: 6px; }
.custom-product-form-field--wide { grid-column: 1 / -1; }
.custom-product-form-field > span:first-child { color: #475569; font-size: 11px; font-weight: 750; line-height: 16px; }
.custom-product-form-field em { color: #dc2626; font-style: normal; }
.custom-product-form-field > input,
.custom-product-form-field > textarea { width: 100%; border: 1px solid #dbe5ef; border-radius: 6px; outline: 0; background: #fff; padding: 8px 10px; color: #334155; font-size: 12px; font-weight: 600; }
.custom-product-form-field > input { height: 35px; }
.custom-product-form-field > textarea { min-height: 76px; resize: vertical; line-height: 19px; }
.custom-product-form-field > input:focus,
.custom-product-form-field > textarea:focus { border-color: var(--custom-product-form-focus-border); box-shadow: var(--custom-product-form-focus-ring); }
.custom-product-form-field > input::placeholder,
.custom-product-form-field > textarea::placeholder { color: #cbd5e1; }
.custom-product-form-field > input[aria-invalid="true"] { border-color: #dc2626; box-shadow: 0 0 0 3px rgb(220 38 38 / 9%); }
.custom-product-form-field small { color: #94a3b8; font-size: 10px; font-weight: 600; line-height: 16px; }
.custom-product-form-field-error { margin: 0; color: #b42318 !important; font-size: 10px; font-weight: 650; line-height: 16px; }
.custom-product-form-readonly { min-height: 35px; border: 1px solid #e2e8f0; border-radius: 6px; background: #f8fafc; padding: 8px 10px; color: #475569; font-size: 12px; font-weight: 650; line-height: 18px; overflow-wrap: anywhere; }

.custom-product-form-foot { display: flex; min-height: 66px; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 10px; border-top: 1px solid #e2e8f0; background: #fbfdff; padding: 12px 20px; }
.custom-product-form-foot-start:empty { display: none; }
.custom-product-form-foot-actions { display: flex; align-items: center; justify-content: flex-end; gap: 10px; margin-left: auto; }
.custom-product-form-button { appearance: none; display: inline-flex; min-height: 34px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #dbe5ef; border-radius: 6px; background: #fff; padding: 0 12px; color: #475569; cursor: pointer; font-size: 12px; font-weight: 750; white-space: nowrap; transition: border-color .15s ease, background .15s ease, color .15s ease, box-shadow .15s ease; }
.custom-product-form-button:hover:not(:disabled) { border-color: #93c5fd; background: #f8fbff; color: #1d4ed8; }
.custom-product-form-button--quiet { background: #f8fafc; }
.custom-product-form-button--primary { border-color: #2563eb; background: #2563eb; color: #fff; box-shadow: 0 3px 8px rgb(37 99 235 / 18%); }
.custom-product-form-button--primary:hover:not(:disabled) { border-color: #1d4ed8; background: #1d4ed8; color: #fff; }
.custom-product-form-button--danger { border-color: #fecaca; background: #fff; color: #b91c1c; }
.custom-product-form-button--danger:hover:not(:disabled) { border-color: #fca5a5; background: #fef2f2; color: #991b1b; }
.custom-product-form-dialog input[type="radio"]:focus-visible { outline: 2px solid #002fa7; outline-offset: 1px; }
.custom-product-form-dialog button:disabled { cursor: not-allowed; opacity: .55; }

.custom-product-form-layer.is-body-scroll-only { overflow: hidden; overscroll-behavior: contain; }

.is-body-scroll-only .custom-product-form-dialog { min-height: 0; max-height: 100%; }

.is-body-scroll-only .custom-product-form { overflow: hidden; }

.is-body-scroll-only .custom-product-form-body { overscroll-behavior-y: contain; }
</style>
