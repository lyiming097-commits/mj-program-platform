const INTERACTIVE = 'button,a,input,select,textarea,label,summary,[contenteditable],[role="button"],[role="link"],[role="checkbox"],[role="combobox"]';

export function openRecordFromRow(event, open) {
  if (event.defaultPrevented
    || event.button !== 0 || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
  if (event.target.closest(INTERACTIVE)) return;
  const selection = window.getSelection();
  if (selection && !selection.isCollapsed && selection.containsNode(event.currentTarget, true)) return;
  // Keep a native trigger as the drawer's focus-return target after a cell click.
  event.currentTarget.querySelector('.prototype-record-name')?.focus({ preventScroll: true });
  open();
}
