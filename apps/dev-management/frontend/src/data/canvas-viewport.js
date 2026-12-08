export function canvasWheelZoomDelta(event, platform = null) {
  const detectedPlatform = platform
    ?? globalThis.navigator?.userAgentData?.platform
    ?? globalThis.navigator?.platform
    ?? "";
  const platformFactor = event?.ctrlKey && /^Mac/i.test(detectedPlatform) ? 10 : 1;
  const modeFactor = event?.deltaMode === 1 ? 0.05 : event?.deltaMode === 2 ? 1 : 0.002;
  return -Number(event?.deltaY || 0) * modeFactor * platformFactor;
}

export function canvasWheelViewport(
  viewport,
  zoomDelta,
  anchor,
  { minZoom, maxZoom },
) {
  if (
    !Number.isFinite(viewport?.x)
    || !Number.isFinite(viewport?.y)
    || !Number.isFinite(viewport?.zoom)
    || viewport.zoom <= 0
    || !Number.isFinite(zoomDelta)
    || zoomDelta === 0
    || !Number.isFinite(anchor?.x)
    || !Number.isFinite(anchor?.y)
    || !Number.isFinite(minZoom)
    || !Number.isFinite(maxZoom)
    || minZoom <= 0
    || maxZoom < minZoom
  ) return null;

  const boundedDelta = Math.min(2, Math.max(-2, zoomDelta));
  const nextZoom = Math.min(maxZoom, Math.max(minZoom, viewport.zoom * (2 ** boundedDelta)));
  const scale = nextZoom / viewport.zoom;
  return {
    x: anchor.x - ((anchor.x - viewport.x) * scale),
    y: anchor.y - ((anchor.y - viewport.y) * scale),
    zoom: nextZoom,
  };
}
