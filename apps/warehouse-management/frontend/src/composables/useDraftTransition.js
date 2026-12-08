import { ref } from "vue";

// A source change must not replace a dirty business form without confirmation.
export function useDraftTransition({ dirty, busy, confirmOpen }) {
  const pending = ref(null);
  function request(transition) {
    if (busy.value) return;
    if (dirty.value) { pending.value = transition; confirmOpen.value = true; }
    else transition();
  }
  function cancel() { pending.value = null; confirmOpen.value = false; }
  function confirm() {
    const transition = pending.value;
    cancel();
    transition?.();
  }
  return { request, cancel, confirm };
}
