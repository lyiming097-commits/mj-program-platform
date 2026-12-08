import { WAREHOUSE_TOAST } from '@/composables/useWarehouseToast.js';
import { notifyDisabled } from '@/composables/useDisabledToast.js';
import { ownsInteraction } from './interactionLayer.js';

const regions = new WeakMap();
function update(element, binding) {
  const entry = regions.get(element);
  entry.options = binding.value || {};
  if (entry.options.disabled) {
    element.classList.add('wm-disabled-region');
    element.setAttribute('tabindex', '0');
    element.setAttribute('title', entry.options.reason);
    element.setAttribute('aria-description', entry.options.reason);
  } else {
    element.classList.remove('wm-disabled-region');
    for (const name of ['tabindex', 'title', 'aria-description']) {
      const original = entry.attributes[name];
      if (original === null) element.removeAttribute(name);
      else element.setAttribute(name, original);
    }
  }
}

// The owning table receives pointer hits retargeted from its inert tbody.
// Enabled headers and their filter controls retain their original behavior.
export const disabledRegion = {
  mounted(element, binding) {
    const entry = { options: {}, attributes: Object.fromEntries(['tabindex', 'title', 'aria-description'].map(name => [name, element.getAttribute(name)])) };
    const feedback = binding.instance?.$?.provides[WAREHOUSE_TOAST];
    entry.activate = event => {
      if (!entry.options.disabled || event.target !== element) return;
      if (event.type === 'keydown' && (event.repeat || !['Enter', ' '].includes(event.key))) return;
      event.preventDefault(); event.stopPropagation();
      if (!ownsInteraction(element)) return;
      if (feedback) notifyDisabled(feedback, entry.options.reason);
    };
    regions.set(element, entry); update(element, binding);
    element.addEventListener('click', entry.activate, true);
    element.addEventListener('keydown', entry.activate, true);
  },
  updated: update,
  unmounted(element) {
    const entry = regions.get(element);
    element.removeEventListener('click', entry.activate, true);
    element.removeEventListener('keydown', entry.activate, true);
    regions.delete(element);
  },
};
