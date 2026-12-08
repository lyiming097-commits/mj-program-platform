import { nextTick, onBeforeUnmount, watch } from 'vue';

export const PREVIEW_PAGE_HOST = '#prototype-preview-page-host';
const pages = new Set();
let underlay = [], overflow = '', scroll = [0, 0];

function hideUnderlay() {
  const host = document.querySelector(PREVIEW_PAGE_HOST);
  scroll = [window.scrollX, window.scrollY];
  overflow = document.body.style.overflow;
  document.body.style.overflow = 'hidden';
  underlay = [...document.body.children].filter(element => element !== host
    && !['SCRIPT', 'STYLE', 'LINK'].includes(element.tagName)
    && !element.matches('[data-testid="attachment-task-panel"], [data-preview-page-feedback]')
    && element.getClientRects().length && getComputedStyle(element).display !== 'none')
    .map(element => {
      const state = { element, inert: element.hasAttribute('inert'), hidden: element.getAttribute('aria-hidden') };
      element.setAttribute('data-preview-page-underlay', '');
      if (!state.inert) element.inert = true;
      if (state.hidden === null) element.setAttribute('aria-hidden', 'true');
      return state;
    });
}

function restoreUnderlay() {
  for (const { element, inert, hidden } of underlay) {
    element.removeAttribute('data-preview-page-underlay');
    // Existing suspension belongs to Vue and must not be restored from a stale snapshot.
    if (!inert) element.removeAttribute('inert');
    if (hidden === null) element.removeAttribute('aria-hidden');
  }
  underlay = [];
  document.body.style.overflow = overflow;
  window.scrollTo(...scroll);
}

function focus(element) {
  if (!element?.isConnected || element.closest('[inert], [aria-hidden="true"]') || !element.getClientRects().length) return false;
  if (!element.matches('button,a,input,select,textarea,[tabindex]')) element.setAttribute('tabindex', '-1');
  element.focus({ preventScroll: true });
  return document.activeElement === element;
}

// A page has entry/return focus and Escape handling, but deliberately has no Tab trap.
export function usePreviewPage(open, panel, { initialFocus, returnFocus, onEscape, suspended = () => false } = {}) {
  const owner = {};
  let disposed = false, generation = 0, previousFocus = null, fallback = null;
  function keydown(event) {
    if (!pages.has(owner) || suspended() || event.defaultPrevented || panel.value?.closest('[inert]')) return;
    if ([...document.querySelectorAll('[aria-modal="true"]')].some(element => !element.closest('[inert], [aria-hidden="true"]') && element.getClientRects().length)) return;
    if (event.key !== 'Escape' || event.target.closest?.('[data-testid="attachment-task-panel"]') || panel.value?.querySelector('[role="combobox"][aria-expanded="true"], [data-composer-popup], [data-voice-active], .preview-selection-comment')) return;
    event.preventDefault(); event.stopImmediatePropagation(); onEscape?.();
  }
  function release(restoreFocus = true) {
    if (!pages.delete(owner)) return;
    window.removeEventListener('keydown', keydown, true);
    if (!pages.size) restoreUnderlay();
    const target = previousFocus, alternative = fallback;
    previousFocus = fallback = null;
    if (restoreFocus) void nextTick(() => { if ((disposed || !open.value) && !pages.size && !focus(target)) focus(alternative) || focus(document.querySelector('main h1, main h2, main, [role="main"]')); });
  }
  watch(open, async value => {
    const current = ++generation;
    if (!value) { release(); return; }
    previousFocus = returnFocus?.value || document.activeElement;
    fallback = previousFocus?.closest('[role="dialog"],main,[role="main"]')?.querySelector('h1,h2');
    await nextTick();
    if (!open.value || current !== generation) return;
    if (!pages.size) hideUnderlay();
    pages.add(owner);
    window.addEventListener('keydown', keydown, true);
    focus(initialFocus?.value || panel.value);
  }, { immediate: true, flush: 'post' });
  onBeforeUnmount(() => { disposed = true; generation++; release(); });
}
