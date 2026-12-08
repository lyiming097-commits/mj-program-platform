// Card drawers use the browser top layer to escape clipped list columns.
// Their hints must share that layer; a document z-index cannot cover it.
export function showTaskTooltip(element) {
  if (!element?.isConnected || !element.showPopover) return;
  element.setAttribute("popover", "manual");
  element.setAttribute("data-task-tooltip-layer", "");
  if (!element.matches(":popover-open")) element.showPopover();
}

export function raiseTaskTooltips() {
  // Pointerover can create a hint before pointerenter opens its card. Restore
  // that hint's priority in the same frame, without changing focus or layout.
  for (const element of document.querySelectorAll("[data-task-tooltip-layer]:popover-open")) {
    element.hidePopover();
    element.showPopover();
  }
}
