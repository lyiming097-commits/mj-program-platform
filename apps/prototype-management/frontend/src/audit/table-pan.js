// App-local table panning; native scrollbars and interactive cells keep their gestures.
const cleaners = new WeakMap();
export const tablePan = {
 mounted(element) {
  let start = 0, left = 0, tracking = false, dragged = false;
  function down(event) {
   if (event.pointerType !== 'mouse' || event.button || event.shiftKey || event.ctrlKey || event.metaKey || event.altKey || event.target.closest('button,a,input,select,textarea,label,[contenteditable]')) return;
   const bounds = element.getBoundingClientRect();
   if (event.clientX >= bounds.left + element.clientLeft + element.clientWidth || event.clientY >= bounds.top + element.clientTop + element.clientHeight) return;
   start = event.clientX; left = element.scrollLeft; tracking = true; dragged = false;
  }
  function move(event) { if (!tracking) return; if (Math.abs(event.clientX - start) > 6) dragged = true; if (dragged) { element.scrollLeft = left - event.clientX + start; event.preventDefault(); } }
  function up() { tracking = false; }
  function click(event) { if (dragged) { event.preventDefault(); event.stopImmediatePropagation(); dragged = false; } }
  element.addEventListener('pointerdown', down); element.addEventListener('click', click, true);
  window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
  cleaners.set(element, () => { element.removeEventListener('pointerdown', down); element.removeEventListener('click', click, true); window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); });
 },
 unmounted(element) { cleaners.get(element)?.(); cleaners.delete(element); },
};
