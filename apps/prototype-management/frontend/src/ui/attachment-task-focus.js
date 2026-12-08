// The feedback panel lives at body level so drawer transforms cannot move it.
// Treat it as a logical extension of the active modal without moving its DOM.
const selector = '[data-testid="attachment-task-panel"]';
const focusable = 'button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex]:not([tabindex="-1"]),[contenteditable="true"],iframe,video[controls]';
const visible = element => !!element?.getClientRects().length && !element.closest('[inert],[aria-hidden="true"]');
function layer(element) {
  let value = 0;
  for (let node = element; node; node = node.parentElement) value = Math.max(value, parseInt(getComputedStyle(node).zIndex) || 0);
  return value;
}
export function attachmentTaskModal() {
  return [...document.querySelectorAll('[aria-modal="true"]')].filter(visible).sort((a, b) => layer(a) - layer(b)).at(-1);
}
export function attachmentTaskPaused(modal = attachmentTaskModal()) {
  return !!document.querySelector('[data-prototype-capture-active]') || !!modal && (
    modal.getAttribute('role') === 'alertdialog' || /confirm|unsaved|discard/.test(modal.className)
    || modal.matches('[data-attachment-confirming="true"]') || !!modal.querySelector('[data-attachment-confirming="true"]')
  );
}
function taskScope(scope) {
  const panel = document.querySelector(selector), modal = attachmentTaskModal();
  if (!visible(panel) || attachmentTaskPaused(modal) || !modal || scope && scope !== modal && !modal.contains(scope) && !scope.contains(modal)) return null;
  return { panel, modal };
}
export function attachmentTaskContains(scope, target) {
  return !!taskScope(scope)?.panel.contains(target);
}
export function attachmentTaskTab(event, scope) {
  if (event.key !== 'Tab' || event.defaultPrevented) return false;
  const current = taskScope(scope);
  if (!current) return false;
  const { panel, modal } = current;
  // Portalled selectors retain their own keyboard handling until dismissed.
  if (!panel.contains(event.target) && modal.querySelector('[role="combobox"][aria-expanded="true"], [data-composer-popup]')) return false;
  const content = modal.querySelector('.platform-detail-drawer-panel') || modal;
  const fields = [...new Set([content, panel].flatMap(root => [...root.querySelectorAll(focusable)]))].filter(visible);
  if (!fields.length) return false;
  const index = fields.indexOf(document.activeElement), step = event.shiftKey ? -1 : 1;
  const next = index < 0 ? (event.shiftKey ? fields.at(-1) : fields[0]) : fields[(index + step + fields.length) % fields.length];
  event.preventDefault(); event.stopImmediatePropagation(); next.focus({ preventScroll: true });
  return true;
}
