import { pickerContains } from '@platform-ui/picker-dom.js';

export function ownsInteraction(element) {
  if (!element || element.closest('[inert]')) return false;
  const layer = node => {
    let result = 0;
    for (; node; node = node.parentElement) result = Math.max(result, parseInt(getComputedStyle(node).zIndex, 10) || 0);
    return result;
  };
  const top = [...element.ownerDocument.querySelectorAll('[aria-modal="true"]')]
    .filter(node => node.getClientRects().length && node.getAttribute('aria-hidden') !== 'true')
    .sort((a,b) => layer(a)-layer(b)).at(-1);
  return !top || pickerContains(top, element);
}
