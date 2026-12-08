import { canvasWheelViewport } from "./canvas-viewport.js";

export const REQUIREMENT_MIND_MAP_MIN_ZOOM = 0.3;
export const REQUIREMENT_MIND_MAP_MAX_ZOOM = 2;

export function normalizeRequirementMindMapZoom(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return Math.min(
    REQUIREMENT_MIND_MAP_MAX_ZOOM,
    Math.max(REQUIREMENT_MIND_MAP_MIN_ZOOM, value),
  );
}

export function requirementMindMapWheelViewport(viewport, zoomDelta, anchor) {
  return canvasWheelViewport(viewport, zoomDelta, anchor, {
    minZoom: REQUIREMENT_MIND_MAP_MIN_ZOOM,
    maxZoom: REQUIREMENT_MIND_MAP_MAX_ZOOM,
  });
}
