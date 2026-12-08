// Keep task management's pointer anchoring; maps use twice its wheel step.
// Keep this desktop-only: geographic maps do not import another app's internals.
export function createMapWheelZoom() {
  let remainder = 0;
  return {
    reset() { remainder = 0; },
    next(event, current, min, max, height) {
      const pixels = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? height : 1);
      if (!Number.isFinite(pixels) || !pixels) return current;
      remainder -= pixels * 0.002;
      const quantized = Math.trunc(remainder * 100) / 100;
      const step = Math.max(-0.2, Math.min(0.2, quantized));
      remainder = Math.abs(quantized) > 0.2 ? 0 : remainder - step;
      const next = Math.max(min, Math.min(max, current + step));
      if (next === min || next === max) remainder = 0;
      return next;
    },
  };
}

export function zoomMapAt(position, anchor, ratio) {
  return { x: anchor.x - (anchor.x - position.x) * ratio,
    y: anchor.y - (anchor.y - position.y) * ratio };
}

// Both layers share a camera in viewport coordinates, even though the city
// chart's local origin is below the fixed controls. Undo it during the return.
export function mapCameraStyle(style, camera, progress, frame = { x: 0, y: 0 }) {
  const scale = 1 + (camera.scale - 1) * progress;
  const x = camera.x * progress + (scale - 1) * frame.x;
  const y = camera.y * progress + (scale - 1) * frame.y;
  return { ...style, transform: `translate(${x}px, ${y}px) scale(${scale}) ${style.transform}` };
}
