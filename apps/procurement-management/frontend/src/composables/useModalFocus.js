import { nextTick, onBeforeUnmount, watch } from "vue";

const focusable = 'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]';

// Capture before the underlying detail drawer; a higher confirmation owns focus.
export function useModalFocus(open, panel, { initialFocus, onEscape } = {}) {
  let previousFocus = null;
  function layer(element) {
    let value = 0;
    for (let node = element; node; node = node.parentElement) {
      value = Math.max(value, Number.parseInt(getComputedStyle(node).zIndex, 10) || 0);
    }
    return value;
  }
  function ownsFocus() {
    if (!open.value || !panel.value) return false;
    return ![...document.querySelectorAll('[aria-modal="true"]')].some((dialog) => (
      dialog !== panel.value && dialog.getClientRects().length && layer(dialog) > layer(panel.value)
    ));
  }
  function handleKeydown(event) {
    if (!ownsFocus()) return;
    // A teleported choice menu handles Escape before its hosting dialog.
    if (event.key === "Escape" && event.target?.closest?.('[role="combobox"][aria-expanded="true"]')) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopImmediatePropagation();
      onEscape?.();
    } else if (event.key === "Tab") {
      const items = [...panel.value.querySelectorAll(focusable)].filter((el) => el.getClientRects().length);
      const first = items[0] || panel.value;
      const last = items.at(-1) || panel.value;
      const inside = panel.value.contains(document.activeElement);
      if (!inside || (event.shiftKey ? document.activeElement === first : document.activeElement === last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
      event.stopPropagation();
    }
  }
  watch(open, async (value) => {
    if (value) {
      previousFocus = document.activeElement;
      window.addEventListener("keydown", handleKeydown, true);
      await nextTick();
      if (open.value) (initialFocus?.value || panel.value?.querySelector(focusable) || panel.value)?.focus();
    } else {
      window.removeEventListener("keydown", handleKeydown, true);
      const target = previousFocus;
      previousFocus = null;
      await nextTick();
      if (target?.isConnected) target.focus();
    }
  }, { immediate: true });
  onBeforeUnmount(() => {
    window.removeEventListener("keydown", handleKeydown, true);
    const target = previousFocus, closingPanel = panel.value;
    previousFocus = null;
    // v-if dialogs unmount without changing `open`. Restore their trigger after
    // removal, while letting a replacement dialog keep its own initial focus.
    void nextTick(() => {
      const active = document.activeElement;
      if (target?.isConnected && (!active || active === document.body || closingPanel?.contains(active))) target.focus();
    });
  });
}
