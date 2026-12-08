import { WAREHOUSE_TOAST } from '../composables/useWarehouseToast.js';
import { notifyDisabled } from '../composables/useDisabledToast.js';
import { ownsInteraction } from './interactionLayer.js';
// Keep record navigation separate from controls inside the row.
const controls = "button, a, input, select, textarea, label, summary, [role='button'], [role='link'], [role='checkbox'], [role='radio'], [role='switch'], [role='combobox'], [role='listbox'], [role='option'], [role='menuitem'], [contenteditable]:not([contenteditable='false']), [tabindex]:not([data-clickable='true']), [data-row-action]";

export function isRowControl(target, row) {
  const element = target?.nodeType === 3 ? target.parentElement : target;
  const control = element?.closest?.(controls);
  return Boolean(control && control !== row && row.contains(control));
}

export function hasSelectedText(row) {
  const selection = row.ownerDocument?.getSelection?.();
  if (!selection || selection.isCollapsed) return false;
  return row.contains(selection.anchorNode) || row.contains(selection.focusNode)
    || Boolean(selection.containsNode?.(row, true));
}

export function canActivateRecordRow(event, row) {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return false;
  if (event.type === "keydown") {
    return event.target === row && !event.repeat && ["Enter", " "].includes(event.key);
  }
  return event.button === 0 && !isRowControl(event.target, row) && !hasSelectedText(row);
}

const rows = new WeakMap();

function update(element, binding) {
  const entry = rows.get(element);
  entry.options = typeof binding.value === "function" ? { open: binding.value } : binding.value || {};
  const enabled = typeof entry.options.open === "function";
  if (entry.options.disabled && entry.options.reason) {
    element.setAttribute('title', entry.options.reason);
    element.setAttribute('aria-description', entry.options.reason);
  } else if (entry.hadReason) {
    element.removeAttribute('title'); element.removeAttribute('aria-description');
  }
  entry.hadReason = Boolean(entry.options.disabled && entry.options.reason);
  if (enabled) {
    element.setAttribute("data-clickable", "true");
    element.setAttribute("tabindex", entry.options.keyboard === false ? "-1" : "0");
  } else {
    element.removeAttribute("data-clickable");
    element.removeAttribute("tabindex");
  }
}

export const recordRow = {
  mounted(element, binding) {
    const entry = { options: {}, feedback: binding.instance?.$?.provides[WAREHOUSE_TOAST] };
    entry.activate = event => {
      if (typeof entry.options.open !== "function") return;
      if (event.type === "keydown" && entry.options.keyboard === false) return;
      if (!canActivateRecordRow(event, element)) return;
      if (event.type === "keydown") event.preventDefault();
      if (entry.options.disabled) {
        event.stopPropagation();
        if (entry.feedback && ownsInteraction(element)) notifyDisabled(entry.feedback, entry.options.reason);
        return;
      }
      // The existing drawer/dialog captures activeElement for focus return.
      element.focus({ preventScroll: true });
      entry.options.open(event);
    };
    rows.set(element, entry);
    update(element, binding);
    element.addEventListener("click", entry.activate);
    element.addEventListener("keydown", entry.activate);
  },
  updated: update,
  unmounted(element) {
    const entry = rows.get(element);
    element.removeEventListener("click", entry.activate);
    element.removeEventListener("keydown", entry.activate);
    rows.delete(element);
  },
};
