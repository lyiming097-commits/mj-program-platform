import { computed, onBeforeUnmount, ref, watch } from 'vue';
export function usePreviewSplit(blocked, { initialWidth = 360 } = {}) {
  const minimum = 320;
  const body = ref(null), sidebar = ref(null), collapsed = ref(false), width = ref(initialWidth), available = ref(window.innerWidth - 32), dragging = ref(false);
  const maximum = computed(() => Math.max(minimum, Math.min(600, available.value - 360)));
  const clamp = value => Math.max(minimum, Math.min(maximum.value, value));
  let observer, pointer = null, handle = null, offset = 0;
  watch(body, element => {
    observer?.disconnect();
    if (!element) return;
    observer = new ResizeObserver(([entry]) => {
      // A hidden tab reports zero width; keep the user's split until visible again.
      if (entry.contentRect.width <= 0) return;
      available.value = entry.contentRect.width; width.value = clamp(width.value);
    });
    observer.observe(element);
  }, { flush: 'post' });
  function stop() {
    const target = handle, id = pointer;
    dragging.value = false; pointer = null; handle = null;
    if (id !== null && target?.hasPointerCapture(id)) target.releasePointerCapture(id);
  }
  function start(event) {
    if (blocked() || collapsed.value || !body.value || event.button !== 0 || event.isPrimary === false) return;
    event.preventDefault(); stop(); pointer = event.pointerId; handle = event.currentTarget;
    offset = body.value.getBoundingClientRect().right - event.clientX - width.value;
    handle.setPointerCapture(pointer); handle.focus({ preventScroll: true }); dragging.value = true;
  }
  function move(event) {
    if (!dragging.value || event.pointerId !== pointer) return;
    if (blocked() || !body.value) { stop(); return; }
    width.value = clamp(body.value.getBoundingClientRect().right - event.clientX - offset);
  }
  function end(event) { if (event.pointerId === pointer) stop(); }
  function key(event) {
    if (blocked()) return;
    const step = event.shiftKey ? 40 : 16;
    const values = { ArrowLeft: width.value + step, ArrowRight: width.value - step, Home: minimum, End: maximum.value };
    if (event.key in values) { event.preventDefault(); event.stopPropagation(); width.value = clamp(values[event.key]); }
  }
  function toggle() { if (!blocked()) collapsed.value = !collapsed.value; }
  watch(() => Boolean(blocked()) || collapsed.value, value => { if (value) stop(); }, { flush: 'sync' });
  onBeforeUnmount(() => { stop(); observer?.disconnect(); });
  return { body, sidebar, collapsed, width, minimum, maximum, dragging, start, move, end, key, toggle };
}
