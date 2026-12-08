import { computed, nextTick, onBeforeUnmount, ref, shallowRef } from 'vue';

export const MAP_FLIGHT_MOTION = { zoom: 240, reveal: 100, hide: 80, easing: 'cubic-bezier(0.16, 1, 0.3, 1)' };
export const MAP_FLIGHT_CSS_VARS = {
  '--crm-map-flight-duration': `${MAP_FLIGHT_MOTION.zoom}ms`,
  '--crm-map-return-duration': `${MAP_FLIGHT_MOTION.zoom}ms`,
  '--crm-map-flight-easing': MAP_FLIGHT_MOTION.easing,
};

const finiteRect = rect => rect && [rect.x, rect.y, rect.width, rect.height].every(Number.isFinite)
  && rect.width > 0 && rect.height > 0;

// Both layers use ECharts' projected pixel bounds. This keeps the silhouette at the
// same screen position throughout the flight, including after national pan/zoom.
export function mapFlightLayout(source, target, frame) {
  if (!finiteRect(source) || !finiteRect(target) || !frame) return null;
  const scale = target.width / source.width;
  return { scale, x: target.x - source.x * scale, y: target.y - source.y * scale,
    focusScale: 1 / scale,
    focusX: source.x - frame.x - (target.x - frame.x) / scale,
    focusY: source.y - frame.y - (target.y - frame.y) / scale };
}

export function provinceOutlinePath(geometry) {
  const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
  return polygons.map(polygon => polygon.map(ring => ring.map(([x,y],index) => `${index ? 'L' : 'M'}${x},${-y}`).join('') + 'Z').join('')).join('');
}

export function useCustomerMapFlight() {
  const phase = ref('national');
  const progress = ref(0);
  const reveal = ref(0);
  const layout = shallowRef(null);
  let frame = 0;
  let timer = 0;
  let cancelPending = null;
  let startPending = false;
  let revision = 0;
  const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function cancel() {
    revision += 1;
    startPending = false;
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    cancelPending?.(false);
    cancelPending = null;
  }
  function waitForMotion(duration) {
    if (reducedMotion()) return Promise.resolve(true);
    return new Promise(resolve => {
      cancelPending = resolve;
      timer = window.setTimeout(() => { timer = 0; cancelPending = null; resolve(true); }, duration);
    });
  }
  async function paintStart() {
    await nextTick();
    if (reducedMotion()) return true;
    return new Promise(resolve => {
      cancelPending = resolve;
      frame = requestAnimationFrame(() => {
        frame = requestAnimationFrame(() => { frame = 0; cancelPending = null; resolve(true); });
      });
    });
  }
  function prepare() {
    cancel();
    layout.value = null;
    progress.value = 0;
    reveal.value = 0;
    phase.value = 'loading';
  }
  async function arrive(nextLayout) {
    if (JSON.stringify(layout.value) !== JSON.stringify(nextLayout)) layout.value = nextLayout;
    if (phase.value !== 'loading' || startPending) return;
    if (!nextLayout) {
      progress.value = reveal.value = 1;
      phase.value = 'cities';
      return;
    }
    const current = revision;
    startPending = true;
    // Only write endpoints. The browser animates the layers without re-rendering
    // the customer table or recalculating map projections on every frame.
    // Paint the aligned start pose without a transition before enabling motion.
    if (!await paintStart() || current !== revision) return;
    startPending = false;
    phase.value = 'zooming';
    progress.value = 1;
    await nextTick();
    // Reveal city boundaries during the tail of the zoom, so the camera does
    // not stop before the second half of the transition can begin.
    if (current !== revision || !await waitForMotion(MAP_FLIGHT_MOTION.zoom - MAP_FLIGHT_MOTION.reveal) || current !== revision) return;
    phase.value = 'splitting';
    reveal.value = 1;
    await nextTick();
    if (current !== revision || !await waitForMotion(MAP_FLIGHT_MOTION.reveal) || current !== revision) return;
    phase.value = 'cities';
  }
  async function returnToNational(finish) {
    cancel();
    const current = revision;
    phase.value = 'returning';
    if (layout.value) {
      reveal.value = 0;
      progress.value = 0;
      await nextTick();
      if (current !== revision || !await waitForMotion(MAP_FLIGHT_MOTION.zoom) || current !== revision) return;
    }
    progress.value = reveal.value = 0;
    layout.value = null;
    phase.value = 'national';
    finish();
  }
  onBeforeUnmount(cancel);
  const transition = computed(() => !reducedMotion() && ['zooming', 'splitting', 'returning'].includes(phase.value)
    ? `transform ${MAP_FLIGHT_MOTION.zoom}ms ${MAP_FLIGHT_MOTION.easing}, opacity ${MAP_FLIGHT_MOTION.zoom}ms ${MAP_FLIGHT_MOTION.easing}` : 'none');
  const nationalStyle = computed(() => {
    const step = progress.value;
    const scale = 1 + ((layout.value?.scale || 1) - 1) * step;
    return { transformOrigin:'0 0', transform:`translate(${(layout.value?.x || 0)*step}px, ${(layout.value?.y || 0)*step}px) scale(${scale})`,
      // Retain the chart for projection alignment and returning to the saved view,
      // but show only the selected province once the camera arrives.
      opacity:1 - step, visibility:phase.value === 'cities' ? 'hidden' : 'visible', transition:transition.value,
      willChange:['loading', 'zooming', 'splitting', 'returning'].includes(phase.value) ? 'transform, opacity' : 'auto' };
  });
  const focusStyle = computed(() => {
    const remaining = 1 - progress.value;
    return { transformOrigin:'0 0', visibility:phase.value === 'loading' ? 'hidden' : 'visible', transition:transition.value,
      transform:`translate(${(layout.value?.focusX || 0)*remaining}px, ${(layout.value?.focusY || 0)*remaining}px) scale(${1 + ((layout.value?.focusScale || 1)-1)*remaining})`,
      willChange:['loading', 'zooming', 'splitting', 'returning'].includes(phase.value) ? 'transform' : 'auto' };
  });
  return { phase, progress, reveal, nationalStyle, focusStyle, prepare, arrive, returnToNational };
}
