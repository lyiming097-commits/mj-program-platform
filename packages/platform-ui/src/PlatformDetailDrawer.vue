<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import { backdropDismiss as vBackdropDismiss } from "./backdrop-dismiss.js";
import { hasOpenChildPicker, pickerContains } from './picker-dom.js';

const props = defineProps({
  open: { type: Boolean, default: false },
  labelledBy: { type: String, default: "platform-detail-drawer-title" },
  suspended: { type: Boolean, default: false },
  closeOnBackdrop: { type: Boolean, default: true },
  closeOnEscape: { type: Boolean, default: true },
  restoreFocusPreventScroll: { type: Boolean, default: false },
  zIndex: { type: Number, default: null },
});

const emit = defineEmits(["close", "update:open"]);
const panelRef = ref(null);
let previousFocus = null;
let restoreFocusTimer = null;

const FOCUSABLE_SELECTOR = [
  "button:not([disabled])",
  "a[href]",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[contenteditable=\"true\"]",
  "[tabindex]:not([tabindex=\"-1\"])",
].join(",");

function focusableElements() {
  if (!panelRef.value) return [];
  const menus = [...document.querySelectorAll('[data-platform-picker-trigger]')]
    .filter(menu => !panelRef.value.contains(menu) && pickerContains(panelRef.value, menu));
  return [panelRef.value, ...menus].flatMap(container => [...container.querySelectorAll(FOCUSABLE_SELECTOR)])
    .filter((element) => element.getClientRects().length > 0);
}

function close() {
  if (!props.open || props.suspended) return;
  emit("update:open", false);
  emit("close");
}

function handleKeydown(event) {
  if (!props.open || props.suspended) return;
  if (event.key === "Escape" && props.closeOnEscape) {
    if (hasOpenChildPicker(panelRef.value)) return;
    event.preventDefault();
    event.stopPropagation();
    close();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = focusableElements();
  if (!focusable.length) {
    event.preventDefault();
    panelRef.value?.focus?.();
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  const active = document.activeElement;
  if (event.shiftKey && (active === first || !pickerContains(panelRef.value, active))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (active === last || !pickerContains(panelRef.value, active))) {
    event.preventDefault();
    first.focus();
  }
}

async function prepareDrawer() {
  previousFocus = document.activeElement;
  document.body.classList.add("platform-detail-drawer-open");
  window.addEventListener("keydown", handleKeydown);
  await nextTick();
  const [first] = focusableElements();
  (first || panelRef.value)?.focus?.();
}

function cleanupDrawer() {
  window.removeEventListener("keydown", handleKeydown);
  document.body.classList.remove("platform-detail-drawer-open");
  const focusTarget = previousFocus;
  previousFocus = null;
  window.clearTimeout(restoreFocusTimer);
  restoreFocusTimer = window.setTimeout(() => {
    restoreFocusTimer = null;
    if (focusTarget?.isConnected) focusTarget.focus?.({ preventScroll: props.restoreFocusPreventScroll });
  }, 0);
}

watch(() => props.open, async (open, wasOpen) => {
  if (open && !wasOpen) await prepareDrawer();
  else if (!open && wasOpen) cleanupDrawer();
}, { immediate: true });

onBeforeUnmount(() => {
  window.clearTimeout(restoreFocusTimer);
  if (props.open) cleanupDrawer();
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="platform-detail-drawer-root"
      :style="zIndex === null ? undefined : { zIndex }"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="labelledBy"
      :aria-hidden="suspended ? 'true' : undefined"
      :inert="suspended ? true : undefined"
      data-platform-detail-presentation="drawer"
    >
      <div
        class="platform-detail-drawer-backdrop"
        aria-hidden="true"
        v-backdrop-dismiss="() => { if (closeOnBackdrop) close(); }"
      />
      <aside ref="panelRef" class="platform-detail-drawer-panel" tabindex="-1" @click.stop>
        <slot />
      </aside>
    </div>
  </Teleport>
</template>

<style>
.platform-detail-drawer-root {
  position: fixed;
  inset: 0;
  z-index: 70;
  display: flex;
  justify-content: flex-end;
}

.platform-detail-drawer-backdrop {
  position: absolute;
  inset: 0;
  background: rgb(15 23 42 / 32%);
}

.platform-detail-drawer-panel {
  position: relative;
  display: flex;
  width: 100%;
  height: 100%;
  flex-direction: column;
  background: #f8fafc;
  box-shadow: -18px 0 42px rgb(15 23 42 / 16%);
  outline: none;
  animation: platform-detail-drawer-in 220ms cubic-bezier(0.16, 1, 0.3, 1) both;
}

@media (min-width: 768px) {
  .platform-detail-drawer-panel {
    width: 50vw;
  }
}

body.platform-detail-drawer-open {
  overflow: hidden;
}

@keyframes platform-detail-drawer-in {
  from { transform: translateX(100%); }
  to { transform: translateX(0); }
}
  html[data-platform-layout="desktop"] .platform-detail-drawer-panel {
    width: calc(var(--platform-layout-width, 100vw) * 0.5);
  }
  html[data-platform-layout="desktop"] .platform-detail-drawer-root { overflow: auto; justify-content: normal; }
  html[data-platform-layout="desktop"] .platform-detail-drawer-panel { flex-shrink: 0; margin-left: auto; }
</style>
