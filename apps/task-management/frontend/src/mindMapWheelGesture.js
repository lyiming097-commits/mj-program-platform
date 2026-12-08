const PAN_GESTURE_GAP_MS = 250;
const COARSE_WHEEL_PIXELS = 40;

// WheelEvent has no standard device type. Prefer the browser's legacy wheel
// ticks when available, then use pixel granularity and continuity. Keep this
// state local to each canvas, never to the user/device or both split panes.
export function createMindMapWheelGesture() {
  let lastPanAt = -Infinity;
  return (event) => {
    const now = event.timeStamp;
    const zoom = () => { lastPanAt = -Infinity; return "zoom"; };
    const pan = () => { lastPanAt = now; return "pan"; };
    if (event.ctrlKey) return zoom(); // Includes Chromium/Edge trackpad pinch.
    if (event.shiftKey) return "pan";
    if (event.deltaX) return pan();
    if (!event.deltaY) return "pan";
    if (event.deltaMode) return zoom(); // Discrete line/page mouse wheels.

    const legacy = Number(event.wheelDeltaY);
    // Synthetic WheelEvents may expose a same-sign legacy value: ignore it.
    const hasLegacy = Number.isFinite(legacy) && legacy * event.deltaY < 0;
    const tick = hasLegacy && Math.abs(legacy) >= 120
      && Math.abs(legacy / 120 - Math.round(legacy / 120)) < .001;
    const proportional = hasLegacy && Math.abs(legacy + event.deltaY * 3) < .01;
    if (tick && !proportional) return zoom();
    if (hasLegacy && !tick) return pan();

    // A fast touchpad swipe can emit mouse-sized deltas. Don't change mode
    // mid-gesture; a definite mouse tick above can still take over immediately.
    if (now >= lastPanAt && now - lastPanAt < PAN_GESTURE_GAP_MS) return pan();
    if (tick) return zoom();
    if (hasLegacy) return pan();
    return Number.isInteger(event.deltaY) && Math.abs(event.deltaY) >= COARSE_WHEEL_PIXELS
      ? zoom() : pan();
  };
}
