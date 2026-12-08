import { onBeforeUnmount } from 'vue';
// Same mouse-drag and keyboard contract as the retained prototype tables.
export function useTablePan() {
  let drag = null;
  function start(event) {
    event.currentTarget.dataset.dragged = 'false';
    if (event.pointerType !== 'mouse' || event.button !== 0 || event.target.closest('button,a,input,select,textarea,[contenteditable]')) return;
    // Leave native scrollbar gestures to the browser; only pan from table content.
    const element = event.currentTarget, bounds = element.getBoundingClientRect();
    if (event.clientX >= bounds.left + element.clientLeft + element.clientWidth
        || event.clientY >= bounds.top + element.clientTop + element.clientHeight) return;
    drag = { element: event.currentTarget, pointerId: event.pointerId, x: event.clientX, start: event.currentTarget.scrollLeft };
  }
  function move(event) { if (drag && event.pointerId === drag.pointerId && Math.abs(event.clientX - drag.x) > 4) { drag.element.dataset.dragged = 'true'; event.preventDefault(); drag.element.scrollLeft = drag.start - event.clientX + drag.x; } }
  function stop() { drag = null; }
  function click(event) { if (event.currentTarget.dataset.dragged === 'true') { event.currentTarget.dataset.dragged = 'false'; if (event.detail) { event.preventDefault(); event.stopPropagation(); } } }
  function key(event) { if (event.target === event.currentTarget && ['ArrowLeft', 'ArrowRight'].includes(event.key)) { event.preventDefault(); event.currentTarget.scrollLeft += event.key === 'ArrowRight' ? 120 : -120; } }
  window.addEventListener('pointermove', move, { passive: false }); window.addEventListener('pointerup', stop); window.addEventListener('pointercancel', stop);
  onBeforeUnmount(() => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', stop); window.removeEventListener('pointercancel', stop); });
  return { pointerdown: start, clickCapture: click, keydown: key };
}
