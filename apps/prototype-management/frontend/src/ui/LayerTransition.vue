<script setup>
const props = defineProps({
  kind: {
    type: String,
    default: "dialog",
    validator: (value) => ["drawer", "dialog", "popover", "sheet"].includes(value),
  },
  appear: { type: Boolean, default: true },
});

const emit = defineEmits([
  "after-enter",
  "before-leave",
  "after-leave",
  "leave-cancelled",
]);

const leavingState = new WeakMap();

function handleAfterEnter(element) {
  emit("after-enter", element);
}

function handleBeforeLeave(element) {
  leavingState.set(element, {
    ariaHidden: element.getAttribute("aria-hidden"),
    inert: element.inert,
  });
  element.classList.add("dev-management-layer-is-leaving");
  element.setAttribute("aria-hidden", "true");
  element.inert = true;
  emit("before-leave", element);
}

function restoreLeavingState(element) {
  const previous = leavingState.get(element);
  element.classList.remove("dev-management-layer-is-leaving");
  if (previous?.ariaHidden === null || previous?.ariaHidden === undefined) {
    element.removeAttribute("aria-hidden");
  } else {
    element.setAttribute("aria-hidden", previous.ariaHidden);
  }
  element.inert = Boolean(previous?.inert);
  leavingState.delete(element);
}

function handleAfterLeave(element) {
  leavingState.delete(element);
  emit("after-leave", element);
}

function handleLeaveCancelled(element) {
  restoreLeavingState(element);
  emit("leave-cancelled", element);
}
</script>

<template>
  <Transition
    :name="`dev-management-${props.kind}`"
    :appear="props.appear"
    @after-enter="handleAfterEnter"
    @before-leave="handleBeforeLeave"
    @after-leave="handleAfterLeave"
    @leave-cancelled="handleLeaveCancelled"
  >
    <slot />
  </Transition>
</template>

<style>
.dev-management-layer-is-leaving {
  pointer-events: none !important;
}

.dev-management-drawer-enter-active,
.dev-management-drawer-leave-active,
.dev-management-sheet-enter-active,
.dev-management-sheet-leave-active {
  transition: opacity var(--dev-management-motion-drawer-duration, 220ms) ease;
}

.dev-management-drawer-enter-active > [data-dev-management-layer-panel],
.dev-management-drawer-leave-active > [data-dev-management-layer-panel],
.dev-management-sheet-enter-active [data-dev-management-layer-panel],
.dev-management-sheet-leave-active [data-dev-management-layer-panel] {
  transition: transform var(--dev-management-motion-drawer-duration, 220ms) var(--dev-management-motion-emphasized-easing, cubic-bezier(0.16, 1, 0.3, 1)), opacity var(--dev-management-motion-drawer-duration, 220ms) ease;
  will-change: transform;
}

.dev-management-drawer-enter-from,
.dev-management-drawer-leave-to,
.dev-management-sheet-enter-from,
.dev-management-sheet-leave-to,
.dev-management-dialog-enter-from,
.dev-management-dialog-leave-to,
.dev-management-popover-enter-from,
.dev-management-popover-leave-to {
  opacity: 0;
}

.dev-management-drawer-enter-from > [data-dev-management-layer-panel],
.dev-management-drawer-leave-to > [data-dev-management-layer-panel] {
  opacity: 0;
  transform: translateX(100%);
}

.dev-management-sheet-enter-from [data-dev-management-layer-panel],
.dev-management-sheet-leave-to [data-dev-management-layer-panel] {
  opacity: 0;
  transform: translateX(-100%);
}

.dev-management-dialog-enter-active,
.dev-management-dialog-leave-active {
  transition: opacity var(--dev-management-motion-dialog-duration, 160ms) ease;
}

.dev-management-dialog-enter-active > [data-dev-management-layer-panel],
.dev-management-dialog-leave-active > [data-dev-management-layer-panel] {
  transition: transform var(--dev-management-motion-dialog-duration, 160ms) var(--dev-management-motion-standard-easing, cubic-bezier(0.2, 0, 0, 1)), opacity var(--dev-management-motion-dialog-duration, 160ms) ease;
  will-change: transform;
}

.dev-management-dialog-enter-from > [data-dev-management-layer-panel],
.dev-management-dialog-leave-to > [data-dev-management-layer-panel] {
  opacity: 0;
  transform: translateY(6px) scale(0.98);
}

.dev-management-popover-enter-active,
.dev-management-popover-leave-active {
  transition: transform var(--dev-management-motion-popover-duration, 120ms) var(--dev-management-motion-standard-easing, cubic-bezier(0.2, 0, 0, 1)), opacity var(--dev-management-motion-popover-duration, 120ms) ease;
  transform-origin: var(--dev-management-popover-transform-origin, top center);
  will-change: transform;
}

.dev-management-popover-enter-from,
.dev-management-popover-leave-to {
  transform: translateY(var(--dev-management-popover-shift-y, -4px)) scale(0.98);
}

@media (prefers-reduced-motion: reduce) {
  .dev-management-drawer-enter-active,
  .dev-management-drawer-leave-active,
  .dev-management-sheet-enter-active,
  .dev-management-sheet-leave-active,
  .dev-management-dialog-enter-active,
  .dev-management-dialog-leave-active,
  .dev-management-popover-enter-active,
  .dev-management-popover-leave-active,
  .dev-management-drawer-enter-active > [data-dev-management-layer-panel],
  .dev-management-drawer-leave-active > [data-dev-management-layer-panel],
  .dev-management-sheet-enter-active [data-dev-management-layer-panel],
  .dev-management-sheet-leave-active [data-dev-management-layer-panel],
  .dev-management-dialog-enter-active > [data-dev-management-layer-panel],
  .dev-management-dialog-leave-active > [data-dev-management-layer-panel] {
    transition-duration: 1ms !important;
  }

  .dev-management-drawer-enter-from > [data-dev-management-layer-panel],
  .dev-management-drawer-leave-to > [data-dev-management-layer-panel],
  .dev-management-sheet-enter-from [data-dev-management-layer-panel],
  .dev-management-sheet-leave-to [data-dev-management-layer-panel],
  .dev-management-dialog-enter-from > [data-dev-management-layer-panel],
  .dev-management-dialog-leave-to > [data-dev-management-layer-panel],
  .dev-management-popover-enter-from,
  .dev-management-popover-leave-to {
    transform: none !important;
  }
}

</style>
