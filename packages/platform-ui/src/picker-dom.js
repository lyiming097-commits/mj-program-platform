// Teleported menus belong to their trigger, including menus inside other menus.
export function pickerContains(container, target, visited = new Set()) {
  if (!container || !target) return false;
  if (container === target || container.contains(target)) return true;
  const menu = target.closest?.('[data-platform-picker-trigger]');
  if (!menu || visited.has(menu)) return false;
  visited.add(menu);
  const trigger = menu.ownerDocument.getElementById(menu.dataset.platformPickerTrigger);
  return Boolean(trigger && pickerContains(container, trigger, visited));
}

export function hasOpenChildPicker(container) {
  if (!container) return false;
  return [...container.ownerDocument.querySelectorAll('[data-platform-picker-trigger]')]
    .some(menu => menu !== container && menu.getClientRects().length && pickerContains(container, menu));
}
