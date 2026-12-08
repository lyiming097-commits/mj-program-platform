// Normalize horizontal gestures locally; touch scrolling remains native.
const cleaners = new WeakMap();

function hasScrollableChild(target, table, delta) {
  for (let child = target instanceof Element ? target : null; child && child !== table; child = child.parentElement) {
    const style = getComputedStyle(child);
    if (!['auto', 'scroll'].includes(style.overflowX)) continue;
    const limit = child.scrollWidth - child.clientWidth;
    if (limit > 1 && (delta > 0 ? child.scrollLeft < limit : child.scrollLeft > 0)) return true;
  }
  return false;
}

export const versionTableWheel = {
  mounted(element) {
    let remainingX = 0, remainingY = 0, lastLeft = element.scrollLeft, lastTop = element.scrollTop;
    function wheel(event) {
      if (event.defaultPrevented || !event.cancelable
          || event.ctrlKey || event.metaKey || element.closest('[inert]')) return;
      const limit = element.scrollWidth - element.clientWidth;
      if (limit <= 1) return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest('input,select,textarea,[contenteditable]:not([contenteditable="false"])')) return;

      // Some devices send Shift+wheel as deltaY, others already send deltaX.
      const horizontal = event.shiftKey ? event.deltaX || event.deltaY
        : Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : 0;
      if (!horizontal || hasScrollableChild(target, element, horizontal)) return;
      const line = parseFloat(getComputedStyle(element).lineHeight) || 20;
      const unit = event.deltaMode === 1 ? line : event.deltaMode === 2 ? element.clientWidth : 1;
      if (element.scrollLeft !== lastLeft) remainingX = 0;
      if (element.scrollTop !== lastTop) remainingY = 0;
      const next = Math.max(0, Math.min(limit, element.scrollLeft + horizontal * unit + remainingX));
      if (next === element.scrollLeft && (next === 0 || next === limit)) {
        remainingX = 0;
        return;
      }

      event.preventDefault();
      element.scrollLeft = next;
      // Keep subpixel trackpad deltas even on browsers that round scroll offsets.
      remainingX = next - element.scrollLeft;
      lastLeft = element.scrollLeft;
      // Preserve the vertical part of a diagonal trackpad gesture.
      if (!event.shiftKey && event.deltaY) {
        const verticalUnit = event.deltaMode === 2 ? element.clientHeight : unit;
        const nextTop = Math.max(0, Math.min(element.scrollHeight - element.clientHeight,
          element.scrollTop + event.deltaY * verticalUnit + remainingY));
        element.scrollTop = nextTop;
        remainingY = nextTop - element.scrollTop;
        lastTop = element.scrollTop;
      }
    }
    element.addEventListener('wheel', wheel, { passive: false });
    cleaners.set(element, () => element.removeEventListener('wheel', wheel));
  },
  unmounted(element) {
    cleaners.get(element)?.();
    cleaners.delete(element);
  },
};
