// Match DataTable's mouse and keyboard browsing without intercepting form controls.
export function useHorizontalTablePan(enabled) {
  let drag = null, moved = false;
  function start(event) {
    moved = false;
    if (!enabled() || event.pointerType !== 'mouse' || event.button !== 0
      || event.target.closest('button, a, input, select, textarea, label, [contenteditable]')) return;
    const element = event.currentTarget;
    if (element.scrollWidth <= element.clientWidth) return;
    drag = { id: event.pointerId, x: event.clientX, scroll: element.scrollLeft };
    element.setPointerCapture(event.pointerId);
  }
  function move(event) {
    if (!drag || drag.id !== event.pointerId) return;
    const delta = event.clientX - drag.x;
    if (Math.abs(delta) <= 5 && !moved) return;
    moved = true;
    event.preventDefault();
    event.currentTarget.scrollLeft = drag.scroll - delta;
  }
  function finish(event) {
    if (!drag || drag.id !== event.pointerId) return;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
    drag = null;
  }
  function keydown(event) {
    if (!enabled() || event.target !== event.currentTarget || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    event.currentTarget.scrollLeft += event.key === 'ArrowRight' ? 100 : -100;
  }
  function intercept(event) {
    if (!moved) return;
    moved = false;
    event.preventDefault();
    event.stopPropagation();
  }
  return { start, move, finish, keydown, intercept };
}
