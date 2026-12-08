import { onBeforeUnmount, reactive } from 'vue';

const isControl = event => Boolean(event.target?.closest?.('button,input,select,textarea,a,[role="button"],[contenteditable="true"],.crm-filter-menu,[data-map-control],nav'));
const dragThreshold = 5;

export function isMapPrimaryClick(params) {
  const event = params?.event?.event;
  return event?.button == null || event.button === 0;
}

// A primary press remains a click until it moves; both buttons can then pan.
export function useCustomerMapDrag({ canStart = () => true, onStart, onMove }) {
  const mapDrag = reactive({ active: false });
  let origin = null;
  let button = null;
  let moved = false;
  let suppressClick = false;
  let suppressDoubleClick = false;
  let surface = null;
  let startX = 0;
  let startY = 0;
  function captureClick(event) {
    const suppressed = event.type === 'dblclick' ? suppressDoubleClick : suppressClick;
    if (!suppressed || isControl(event) || event.detail === 0) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }
  function endMapDrag(event) {
    if (event?.type === 'mouseup' && event.button !== button) return;
    if (moved) { suppressClick = true; suppressDoubleClick = true; }
    mapDrag.active = false;
    origin = null;
    button = null;
    moved = false;
    window.removeEventListener('mousemove', moveMapDrag, true);
    window.removeEventListener('mouseup', endMapDrag, true);
    window.removeEventListener('blur', endMapDrag);
  }
  function moveMapDrag(event) {
    if (button === null) return;
    if (!(event.buttons & (button === 0 ? 1 : 2)) || !canStart()) { endMapDrag(); return; }
    const dx = event.clientX - startX;
    const dy = event.clientY - startY;
    if (!moved && Math.hypot(dx, dy) <= dragThreshold) return;
    moved = true;
    mapDrag.active = true;
    event.preventDefault();
    onMove({ dx, dy, origin });
  }
  function startMapDrag(event) {
    if (![0, 2].includes(event.button) || isControl(event) || !canStart()) return;
    event.preventDefault();
    endMapDrag();
    suppressClick = false;
    if (event.detail < 2) suppressDoubleClick = false;
    button = event.button;
    surface?.removeEventListener('click', captureClick, true);
    surface?.removeEventListener('dblclick', captureClick, true);
    surface = event.currentTarget;
    // Capture before ECharts receives the release click on a moved map shape.
    surface.addEventListener('click', captureClick, true);
    surface.addEventListener('dblclick', captureClick, true);
    startX = event.clientX;
    startY = event.clientY;
    origin = onStart(event);
    mapDrag.active = button === 2;
    // Release outside the map or lose focus without leaving a stuck drag.
    window.addEventListener('mousemove', moveMapDrag, true);
    window.addEventListener('mouseup', endMapDrag, true);
    window.addEventListener('blur', endMapDrag);
  }
  function handleMapContextMenu(event) {
    if (!isControl(event)) event.preventDefault();
  }
  onBeforeUnmount(() => {
    endMapDrag();
    surface?.removeEventListener('click', captureClick, true);
    surface?.removeEventListener('dblclick', captureClick, true);
  });
  return { mapDrag, startMapDrag, endMapDrag, handleMapContextMenu };
}
