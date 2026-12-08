import { nextTick, onBeforeUnmount, watch } from "vue";
import { pickerContains } from "@platform-ui/picker-dom.js";

const focusable = 'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]';

// Capture before the underlying detail drawer; a higher confirmation owns focus.
export function useModalFocus(open, panel, { initialFocus, onEscape, suspended, fallbackFocus } = {}) {
  let previousFocus = null;
  let suspendedFocus = null;
  let focusCaptured = false;
  function layer(element) {
    let value = 0;
    for (let node = element; node; node = node.parentElement) {
      value = Math.max(value, Number.parseInt(getComputedStyle(node).zIndex, 10) || 0);
    }
    return value;
  }
  function ownsFocus() {
    if (!open.value || suspended?.value || !panel.value) return false;
    const top = [...document.querySelectorAll('[aria-modal="true"]')]
      .filter(dialog => dialog.getClientRects().length && dialog.getAttribute('aria-hidden') !== 'true')
      .sort((a,b) => layer(a)-layer(b)).at(-1);
    return !top || top === panel.value || top.contains(panel.value);
  }
  function handleKeydown(event) {
    if (!ownsFocus()) return;
    if (event.key === "Escape") {
      // The open selector is the top interaction layer; its first Escape only
      // closes the candidate menu and leaves the business draft open.
      if (event.target?.closest?.('[data-platform-picker-trigger], [aria-expanded="true"][aria-controls]')) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      onEscape?.();
    } else if (event.key === "Tab") {
      const menus = [...document.querySelectorAll('[data-platform-picker-trigger]')]
        .filter(menu => !panel.value.contains(menu) && pickerContains(panel.value, menu));
      const items = [panel.value, ...menus].flatMap(container => [...container.querySelectorAll(focusable)])
        .filter(el => el.getClientRects().length && !el.closest('[inert]') && el.getAttribute('tabindex') !== '-1');
      const first = items[0] || panel.value;
      const last = items.at(-1) || panel.value;
      const inside = pickerContains(panel.value, document.activeElement);
      if (!inside || (event.shiftKey ? document.activeElement === first : document.activeElement === last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
      event.stopPropagation();
    }
  }
  async function focusPanel() {
    await nextTick();
    if (!ownsFocus()) return;
    const target = suspendedFocus?.isConnected && panel.value.contains(suspendedFocus)
      ? suspendedFocus : initialFocus?.value || [...panel.value.querySelectorAll(focusable)].find(el => !el.closest('[inert]') && el.getClientRects().length) || panel.value;
    suspendedFocus = null;
    target?.focus();
  }
  async function restoreFocus() {
    // An initially closed (or already closed) dialog has no focus to return.
    if (!focusCaptured) return;
    focusCaptured = false;
    const target = previousFocus;
    previousFocus = null;
    suspendedFocus = null;
    await nextTick();
    const nextTarget = target?.isConnected && target.getClientRects().length ? target : fallbackFocus?.();
    if (!nextTarget?.isConnected || !nextTarget.getClientRects().length) return;
    const modal = [...document.querySelectorAll('[aria-modal="true"]')]
      .filter(element => element.getClientRects().length && element.getAttribute("aria-hidden") !== "true")
      .sort((a, b) => layer(a) - layer(b)).at(-1);
    if (!modal || modal.contains(nextTarget)) nextTarget.focus();
  }
  watch(open, (value) => {
    if (value) {
      previousFocus = document.activeElement;
      focusCaptured = true;
      if (!suspended?.value) {
        window.addEventListener("keydown", handleKeydown, true);
        focusPanel();
      }
    } else {
      window.removeEventListener("keydown", handleKeydown, true);
      restoreFocus();
    }
  }, { immediate: true });
  if (suspended) watch(suspended, (value) => {
    if (!open.value) return;
    if (value) {
      if (panel.value?.contains(document.activeElement)) suspendedFocus = document.activeElement;
      window.removeEventListener("keydown", handleKeydown, true);
    } else {
      window.addEventListener("keydown", handleKeydown, true);
      focusPanel();
    }
  });
  onBeforeUnmount(() => {
    window.removeEventListener("keydown", handleKeydown, true);
    restoreFocus();
  });
}
