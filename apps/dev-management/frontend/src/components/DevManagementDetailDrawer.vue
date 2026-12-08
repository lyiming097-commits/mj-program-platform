<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import DevManagementLayerTransition from "./DevManagementLayerTransition.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  presentation: {
    type: String,
    default: "drawer",
    validator: (value) => ["drawer", "dialog"].includes(value),
  },
  labelledBy: { type: String, default: "" },
  ariaLabel: { type: String, default: "" },
  suspended: { type: Boolean, default: false },
  closeOnBackdrop: { type: Boolean, default: true },
  closeOnEscape: { type: Boolean, default: true },
  restoreFocus: { type: Boolean, default: true },
  zIndex: { type: [Number, String], default: 70 },
});

const emit = defineEmits(["close", "after-leave"]);
const rootRef = ref(null);
let previousFocus = null;
let bodyLocked = false;
const BODY_LOCK_COUNT_ATTRIBUTE = "data-dev-management-detail-drawer-lock-count";

const FOCUSABLE_SELECTOR = [
  "button:not([disabled])",
  "a[href]",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[contenteditable=\"true\"]",
  "[tabindex]:not([tabindex=\"-1\"])",
].join(",");

function panelElement() {
  return rootRef.value?.querySelector("[data-dev-management-layer-panel]") || null;
}

function focusableElements() {
  const panel = panelElement();
  if (!panel) return [];
  return [...panel.querySelectorAll(FOCUSABLE_SELECTOR)]
    .filter((element) => element.getClientRects().length > 0);
}

function lockBody() {
  if (bodyLocked || typeof document === "undefined") return;
  bodyLocked = true;
  const lockCount = Number.parseInt(document.body.getAttribute(BODY_LOCK_COUNT_ATTRIBUTE) || "0", 10);
  document.body.setAttribute(BODY_LOCK_COUNT_ATTRIBUTE, String(Number.isFinite(lockCount) ? lockCount + 1 : 1));
  document.body.classList.add("dev-management-detail-drawer-open");
}

function unlockBody() {
  if (!bodyLocked || typeof document === "undefined") return;
  bodyLocked = false;
  const lockCount = Number.parseInt(document.body.getAttribute(BODY_LOCK_COUNT_ATTRIBUTE) || "1", 10);
  const nextLockCount = Math.max(0, (Number.isFinite(lockCount) ? lockCount : 1) - 1);
  if (nextLockCount > 0) {
    document.body.setAttribute(BODY_LOCK_COUNT_ATTRIBUTE, String(nextLockCount));
    return;
  }
  document.body.removeAttribute(BODY_LOCK_COUNT_ATTRIBUTE);
  document.body.classList.remove("dev-management-detail-drawer-open");
}

function requestClose() {
  if (!props.open || props.suspended) return;
  emit("close");
}

function handleKeydown(event) {
  if (!props.open || props.suspended) return;
  if (event.key === "Escape" && props.closeOnEscape) {
    event.preventDefault();
    event.stopPropagation();
    requestClose();
    return;
  }
  if (event.key !== "Tab") return;

  const panel = panelElement();
  const focusable = focusableElements();
  if (!focusable.length) {
    event.preventDefault();
    panel?.focus?.();
    return;
  }
  const first = focusable[0];
  const last = focusable.at(-1);
  const active = document.activeElement;
  if (event.shiftKey && (active === first || !panel?.contains(active))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (active === last || !panel?.contains(active))) {
    event.preventDefault();
    first.focus();
  }
}

async function prepareDrawer() {
  if (typeof document === "undefined") return;
  if (!previousFocus || !rootRef.value?.contains(previousFocus)) {
    previousFocus = document.activeElement;
  }
  lockBody();
  window.addEventListener("keydown", handleKeydown);
  await nextTick();
  const [first] = focusableElements();
  (first || panelElement())?.focus?.({ preventScroll: true });
}

function handleAfterLeave() {
  if (props.open) return;
  window.removeEventListener("keydown", handleKeydown);
  unlockBody();
  const focusTarget = previousFocus;
  previousFocus = null;
  emit("after-leave");
  if (props.restoreFocus && focusTarget?.isConnected) {
    nextTick(() => focusTarget.focus?.({ preventScroll: true }));
  }
}

watch(
  () => props.open,
  async (open, wasOpen) => {
    if (open && !wasOpen) {
      await prepareDrawer();
      return;
    }
    if (!open && wasOpen) {
      window.removeEventListener("keydown", handleKeydown);
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown);
  unlockBody();
  previousFocus = null;
});
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition :kind="presentation" @after-leave="handleAfterLeave">
      <div
        v-if="open"
        ref="rootRef"
        class="dev-management-detail-drawer-root"
        :class="{ 'is-dialog': presentation === 'dialog' }"
        :style="{ zIndex }"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="labelledBy || undefined"
        :aria-label="labelledBy ? undefined : ariaLabel"
        :aria-hidden="suspended ? 'true' : undefined"
        :inert="suspended || undefined"
        :data-dev-management-detail-drawer="presentation === 'drawer' ? '' : undefined"
        :data-dev-management-modal="presentation === 'dialog' ? '' : undefined"
      >
        <div
          class="dev-management-detail-drawer-backdrop"
          aria-hidden="true"
          data-dev-management-layer-backdrop
          v-backdrop-dismiss="() => { if (closeOnBackdrop) requestClose(); }"
        />
        <slot />
      </div>
    </DevManagementLayerTransition>
  </Teleport>
</template>

<style scoped>
.dev-management-detail-drawer-root.is-dialog {
  align-items: center;
  justify-content: center;
  padding: 24px;
}
</style>
