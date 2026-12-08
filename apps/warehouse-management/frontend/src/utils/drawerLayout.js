export const DRAWER_PREFERRED_WIDTH = 720;
export const DRAWER_NAVIGATION_GAP = 7;

// Round the available space down so fractional sidebar pixels never overlap.
export function drawerAvailableWidth({ viewportWidth, sidebarRight = 0 }) {
  return Math.max(0, Math.floor(viewportWidth - Math.max(0, sidebarRight) - DRAWER_NAVIGATION_GAP));
}

export function drawerWidth({ viewportWidth, sidebarRight = 0, contentWidth = 0 }) {
  return Math.min(drawerAvailableWidth({ viewportWidth, sidebarRight }), Math.ceil(Math.max(DRAWER_PREFERRED_WIDTH, contentWidth)));
}

export function pixelWidth(value) {
  return /^\d+(\.\d+)?px$/.test(value || "") ? Number.parseFloat(value) : 0;
}

export function isVisibleDrawerContent(element, root) {
  if (!element.isConnected || !element.getClientRects().length) return false;
  for (let node = element; node; node = node.parentElement) {
    if (node.hidden || node.getAttribute("aria-hidden") === "true") return false;
    const style = getComputedStyle(node);
    if (style.display === "none" || style.visibility === "hidden" || style.visibility === "collapse") return false;
    if (node === root) return true;
  }
  return false;
}

function horizontalInsets(element) {
  const style = getComputedStyle(element);
  return [style.paddingLeft, style.paddingRight, style.borderLeftWidth, style.borderRightWidth]
    .reduce((sum, value) => sum + pixelWidth(value), 0);
}

export function drawerContentWidth(root) {
  let width = 0;
  for (const element of root.querySelectorAll("table, [data-warehouse-drawer-width]")) {
    if (!isVisibleDrawerContent(element, root)) continue;
    // Use declared widths, never the stretched width of a 100% table, so the
    // measured content requirement does not depend on the panel's current size.
    const columns = [...element.querySelectorAll(":scope > colgroup > col")]
      .reduce((sum, column) => sum + pixelWidth(column.style.width), 0);
    let required = Math.max(
      pixelWidth(element.dataset.warehouseDrawerWidth),
      pixelWidth(getComputedStyle(element).minWidth),
      columns,
    );
    if (!required) continue;
    for (let node = element.parentElement; node; node = node.parentElement) {
      required += horizontalInsets(node);
      if (node === root) break;
    }
    width = Math.max(width, required);
  }
  return width;
}
