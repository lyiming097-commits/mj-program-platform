import { attachmentTaskContains, attachmentTaskTab } from '../ui/attachment-task-focus.js';
import { nextTick, onBeforeUnmount, watch } from "vue";

const focusable = 'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"], [contenteditable="true"], iframe, video[controls]';

// Capture before the underlying detail drawer; a higher confirmation owns focus.
export function useModalFocus(open, panel, { initialFocus, returnFocus, onEscape } = {}) {
  let previousFocus = null;
  function layer(element) {
    let value = 0;
    for (let node = element; node; node = node.parentElement) {
      value = Math.max(value, Number.parseInt(getComputedStyle(node).zIndex, 10) || 0);
    }
    return value;
  }
  function ownsFocus() {
    if (!open.value || !panel.value || panel.value.closest("[inert]")) return false;
    return ![...document.querySelectorAll('[aria-modal="true"]')].some((dialog) => (
      dialog !== panel.value && dialog.getClientRects().length && layer(dialog) > layer(panel.value)
    ));
  }
  function containFocus(event) {
    if (ownsFocus() && event.target instanceof Node && !panel.value.contains(event.target) && !attachmentTaskContains(panel.value, event.target) && ![...panel.value.querySelectorAll('[aria-expanded="true"][aria-controls]')].some(control => document.getElementById(control.getAttribute("aria-controls"))?.contains(event.target))) (initialFocus?.value || panel.value)?.focus({ preventScroll: true });
  }
  function handleKeydown(event) {
    if (!ownsFocus() || event.defaultPrevented || attachmentTaskTab(event, panel.value)) return;
    if (event.key === "Escape") {
      if (event.target.closest?.('[data-testid="attachment-task-panel"]')) return;
      // An expanded picker handles Escape before its containing modal.
      if (panel.value.querySelector('[role="combobox"][aria-expanded="true"], [data-composer-popup], [data-voice-active]')) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      onEscape?.();
    } else if (event.key === "Tab") {
      // The device settings popover owns its nested keyboard loop.
      if (panel.value.querySelector('[data-preview-device-popup]')) return;
      const items = [...panel.value.querySelectorAll(focusable)].filter((el) => el.getClientRects().length && !el.closest("[inert]"));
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
      previousFocus = returnFocus?.value || document.activeElement;
      window.addEventListener("keydown", handleKeydown, true);
      document.addEventListener("focusin", containFocus, true);
      await nextTick();
      if (open.value) (initialFocus?.value || panel.value?.querySelector(focusable) || panel.value)?.focus();
    } else {
      window.removeEventListener("keydown", handleKeydown, true);
      document.removeEventListener("focusin", containFocus, true);
      const target = previousFocus;
      previousFocus = null;
      await nextTick();
      if (target?.isConnected) target.focus();
    }
  }, { immediate: true });
  onBeforeUnmount(() => {
    window.removeEventListener("keydown", handleKeydown, true);
    document.removeEventListener("focusin", containFocus, true);
    const target = previousFocus;
    previousFocus = null;
    void nextTick(() => { if (target?.isConnected && !target.closest('[inert]')) target.focus({ preventScroll: true }); });
  });
}
