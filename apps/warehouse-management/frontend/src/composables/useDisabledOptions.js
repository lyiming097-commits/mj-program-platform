import { onScopeDispose, watch, watchEffect } from 'vue';
import { useDisabledToast } from './useDisabledToast.js';
import { ownsInteraction } from '../utils/interactionLayer.js';

// Only listen on this selector's own teleported menu. Disabled native options
// receive pointer events but do not emit click; shared keyboard skipping stays intact.
export function useDisabledOptions(menu, reasonForValue) {
  const notify = useDisabledToast();
  let release = () => {};
  watch(menu, element => {
    release();
    if (!element) return;
    let pressed = null;
    const described = new Map();
    const restore = node => {
      const previous = described.get(node);
      if (!previous) return;
      for (const attribute of ['title', 'aria-label']) {
        if (previous[attribute] == null) node.removeAttribute(attribute);
        else node.setAttribute(attribute, previous[attribute]);
      }
      described.delete(node);
    };
    const option = event => event.target.closest?.('[role="option"][disabled]');
    const down = event => {
      pressed = event.button === 0 ? { node: option(event), x: event.clientX, y: event.clientY, id: event.pointerId } : null;
      if (pressed?.node) event.preventDefault();
    };
    const up = event => {
      const node = option(event), start = pressed;
      pressed = null;
      if (start?.node && start.node === node && start.id === event.pointerId && Math.hypot(start.x - event.clientX, start.y - event.clientY) < 6) {
        event.preventDefault(); event.stopPropagation();
        if (ownsInteraction(element)) notify(reasonForValue(node.dataset.value));
      }
    };
    const cancel = () => { pressed = null; };
    const describe = () => {
      for (const node of described.keys()) {
        if (!element.contains(node) || !node.disabled) restore(node);
      }
      element.querySelectorAll('[role="option"][disabled]').forEach(node => {
        if (!described.has(node)) described.set(node, { title: node.getAttribute('title'), 'aria-label': node.getAttribute('aria-label') });
        const reason = reasonForValue(node.dataset.value);
        node.title = reason;
        // Restore the original name as soon as this candidate becomes enabled.
        node.setAttribute('aria-label', `${node.textContent.trim()}：${reason}`);
      });
    };
    const observer = new MutationObserver(describe);
    observer.observe(element, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled', 'data-value'] });
    element.addEventListener('pointerdown', down, true);
    element.addEventListener('pointerup', up, true);
    element.addEventListener('pointercancel', cancel, true);
    const stopDescribing = watchEffect(describe, { flush: 'post' });
    release = () => {
      stopDescribing();
      observer.disconnect();
      for (const node of described.keys()) restore(node);
      element.removeEventListener('pointerdown', down, true);
      element.removeEventListener('pointerup', up, true);
      element.removeEventListener('pointercancel', cancel, true);
    };
  }, { flush: 'post' });
  onScopeDispose(() => release());
}
