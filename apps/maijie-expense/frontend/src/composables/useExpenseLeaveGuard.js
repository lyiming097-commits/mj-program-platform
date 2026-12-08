import { shallowRef } from "vue";

export function useExpenseLeaveGuard(dirty, busy, onBlocked = () => {}) {
  const confirmOpen = shallowRef(false);
  let pending = null;
  function requestLeave(action) {
    if (busy.value) { onBlocked(); return; }
    if (!dirty.value) { action(); return; }
    pending = action;
    confirmOpen.value = true;
  }
  function cancelLeave() { pending = null; confirmOpen.value = false; }
  function discardLeave() {
    if (busy.value) { onBlocked(); return; }
    const action = pending;
    cancelLeave();
    action?.();
  }
  return { confirmOpen, requestLeave, cancelLeave, discardLeave };
}
