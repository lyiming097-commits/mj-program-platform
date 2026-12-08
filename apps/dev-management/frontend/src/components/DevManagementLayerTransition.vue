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
