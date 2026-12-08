export const CANVAS_BACKGROUND_GRAY_MIN = 0;
export const CANVAS_BACKGROUND_GRAY_MAX = 255;
export const DEFAULT_CANVAS_BACKGROUND_GRAY = 241;

function clampGray(value) {
  const parsed = Number(value);
  if (!Number.isInteger(parsed)) return DEFAULT_CANVAS_BACKGROUND_GRAY;
  return Math.min(CANVAS_BACKGROUND_GRAY_MAX, Math.max(CANVAS_BACKGROUND_GRAY_MIN, parsed));
}

export function normalizeCanvasAppearance(data = {}) {
  const source = data?.canvasAppearance || data || {};
  return {
    backgroundGray: clampGray(source.backgroundGray),
    showGrid: source.showGrid !== false,
  };
}

export function grayHex(value) {
  const channel = clampGray(value).toString(16).padStart(2, "0");
  return `#${channel}${channel}${channel}`.toUpperCase();
}

export function applyCanvasAppearance(data = {}, root = globalThis.document?.documentElement) {
  const appearance = normalizeCanvasAppearance(data);
  if (!root?.style) return appearance;

  const gray = appearance.backgroundGray;
  const dark = gray < 144;
  const gridGray = dark ? Math.min(255, gray + 64) : Math.max(0, gray - 64);
  root.style.setProperty("--pd-canvas-surface-color", grayHex(gray));
  root.style.setProperty("--pd-canvas-grid-color", grayHex(gridGray));
  root.style.setProperty("--pd-canvas-muted-text-color", dark ? "#E2E8F0" : "#526176");
  root.style.setProperty("--pd-canvas-strong-text-color", dark ? "#FFFFFF" : "#334155");
  root.style.setProperty("--pd-canvas-error-text-color", dark ? "#FECDD3" : "#9B3B45");
  if (appearance.showGrid) delete root.dataset.pdCanvasGrid;
  else root.dataset.pdCanvasGrid = "hidden";
  return appearance;
}
