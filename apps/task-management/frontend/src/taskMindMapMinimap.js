const DEFAULT_COVERAGE_TOLERANCE = 1;

function finiteNumber(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

export function clampMindMapPan(pan, bounds, viewport, zoom = 1, inset = 50) {
  const panX = finiteNumber(pan?.x);
  const panY = finiteNumber(pan?.y);
  const minX = finiteNumber(bounds?.minX);
  const minY = finiteNumber(bounds?.minY);
  const maxX = finiteNumber(bounds?.maxX);
  const maxY = finiteNumber(bounds?.maxY);
  const viewportWidth = finiteNumber(viewport?.width);
  const viewportHeight = finiteNumber(viewport?.height);
  const normalizedZoom = finiteNumber(zoom);
  if (
    [panX, panY, minX, minY, maxX, maxY, viewportWidth, viewportHeight, normalizedZoom]
      .some((value) => value === null)
    || viewportWidth <= 0
    || viewportHeight <= 0
    || normalizedZoom <= 0
  ) return null;

  const normalizedInset = Math.max(0, finiteNumber(inset) ?? 0);
  const insetX = Math.min(normalizedInset, viewportWidth / 2);
  const insetY = Math.min(normalizedInset, viewportHeight / 2);
  const minimumPanX = insetX - maxX * normalizedZoom;
  const maximumPanX = viewportWidth - insetX - minX * normalizedZoom;
  const minimumPanY = insetY - maxY * normalizedZoom;
  const maximumPanY = viewportHeight - insetY - minY * normalizedZoom;

  return {
    x: Math.min(maximumPanX, Math.max(minimumPanX, panX)),
    y: Math.min(maximumPanY, Math.max(minimumPanY, panY)),
  };
}

/**
 * Return whether the current world-space viewport contains the complete
 * layout bounds. A small tolerance avoids toggling the minimap when a fit or
 * an animated pan leaves a sub-pixel edge outside the bounds.
 */
export function viewportCoversBounds(viewport, bounds, tolerance = DEFAULT_COVERAGE_TOLERANCE) {
  if (!viewport || !bounds) return false;

  const viewportX = finiteNumber(viewport.x);
  const viewportY = finiteNumber(viewport.y);
  const viewportWidth = finiteNumber(viewport.width);
  const viewportHeight = finiteNumber(viewport.height);
  const minX = finiteNumber(bounds.minX);
  const minY = finiteNumber(bounds.minY);
  const maxX = finiteNumber(bounds.maxX);
  const maxY = finiteNumber(bounds.maxY);
  if ([
    viewportX,
    viewportY,
    viewportWidth,
    viewportHeight,
    minX,
    minY,
    maxX,
    maxY,
  ].some((value) => value === null)) return false;

  const normalizedTolerance = finiteNumber(tolerance);
  const edgeTolerance = normalizedTolerance === null
    ? DEFAULT_COVERAGE_TOLERANCE
    : Math.max(0, normalizedTolerance);
  const viewportRight = viewportX + Math.max(0, viewportWidth);
  const viewportBottom = viewportY + Math.max(0, viewportHeight);

  return viewportX <= minX + edgeTolerance
    && viewportY <= minY + edgeTolerance
    && viewportRight >= maxX - edgeTolerance
    && viewportBottom >= maxY - edgeTolerance;
}

export function shouldShowMindMapMinimap(viewport, bounds, tolerance = DEFAULT_COVERAGE_TOLERANCE) {
  return !viewportCoversBounds(viewport, bounds, tolerance);
}
