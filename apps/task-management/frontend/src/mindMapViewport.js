export const MIND_MAP_VIEWPORT = Symbol("mind-map-viewport");
export const VIEWPORT_OVERSCAN = 400;
export const VIEWPORT_NODE_THRESHOLD = 200;

// Retain a generous window, refreshing it only when the viewport approaches
// its edge. Small pointer deltas therefore do not invalidate the scene.
export function mindMapRenderWindow(viewport, zoom, previous = null) {
  const margin = VIEWPORT_OVERSCAN / Math.max(0.01, zoom);
  const guard = margin / 4;
  const right = viewport.x + viewport.width, bottom = viewport.y + viewport.height;
  if (previous && viewport.x >= previous.x + guard && viewport.y >= previous.y + guard
    && right <= previous.right - guard && bottom <= previous.bottom - guard) return previous;
  return { x: viewport.x - margin, y: viewport.y - margin,
    right: right + margin, bottom: bottom + margin };
}

export function intersectsMindMapWindow(box, window) {
  return box.x <= window.right && box.y <= window.bottom
    && box.right >= window.x && box.bottom >= window.y;
}

export function visibleMindMapLayout(layout, window, retain) {
  if (!window) return layout;
  const nodes = layout.nodes.filter(node => retain(node) || intersectsMindMapWindow({
    x: node.x, y: node.y, right: node.x + node.width,
    bottom: node.y + node.height + (node.afterHeight || 0),
  }, window));
  // A connecting segment can cross the viewport even with both cards outside.
  const edges = layout.edges.filter(edge => intersectsMindMapWindow({
    x: Math.min(edge.x1, edge.x2), y: Math.min(edge.y1, edge.y2),
    right: Math.max(edge.x1, edge.x2), bottom: Math.max(edge.y1, edge.y2),
  }, window));
  return { ...layout, nodes, edges };
}
