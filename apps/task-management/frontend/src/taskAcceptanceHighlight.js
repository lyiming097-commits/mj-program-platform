import { shallowRef } from "vue";
import { parseMapPosition } from "./taskMapDocument.js";

export const taskAcceptanceHighlightKey = Symbol("task-acceptance-highlight");

const positionKey = (mapId, nodeId) => `${mapId}:${nodeId}`;

function nodePositions(node = {}) {
  if (!node || typeof node !== "object") return [];
  const result = [];
  if (node.mapId && node.documentNodeId) result.push(positionKey(node.mapId, node.documentNodeId));
  for (const value of [node.nodeId, node.sourceId, node.id, node.timelineNodeId, node.timelineCategoryId,
    node.timelineSourceId, ...(Array.isArray(node.viewOccurrenceIds) ? node.viewOccurrenceIds : [])]) {
    const raw = String(value || "");
    // Personal/day adapters prefix the saved position with renderer IDs.
    // A substring inside an unrelated ID is not a real map occurrence.
    const wrapped = /(?:^|:)(map:[0-9a-f-]{36}:.+)$/.exec(raw);
    const position = parseMapPosition(wrapped ? wrapped[1] : raw);
    if (position) result.push(positionKey(position.mapId, position.nodeId));
  }
  return result;
}

// Feedback belongs to the saved occurrence, never to every copy of a task.
// It does not select, expand, focus, or change the canvas viewport.
export function createTaskAcceptanceHighlights({ duration = 6000, schedule = setTimeout, cancel = clearTimeout } = {}) {
  const active = shallowRef(new Set());
  const seen = new Set(), timers = new Map();
  function illuminate(keys) {
    if (!keys.length) return false;
    const next = new Set(active.value);
    for (const key of keys) {
      if (timers.has(key)) cancel(timers.get(key));
      next.add(key);
      timers.set(key, schedule(() => {
        const remaining = new Set(active.value);
        remaining.delete(key);
        active.value = remaining;
        timers.delete(key);
      }, duration));
    }
    active.value = next;
    return true;
  }
  function highlight(placement = {}) {
    if (placement?.changed !== true || !placement.mapId || !Array.isArray(placement.nodeIds)) return false;
    const added = [...new Set(placement.nodeIds.filter(Boolean).map(id => positionKey(placement.mapId, id)))].filter(key => !seen.has(key));
    if (!added.length) return false;
    for (const key of added) seen.add(key);
    // Remember receipts for this workspace session even after their visual
    // feedback expires. A late replay must not restart an old highlight.
    return illuminate(added);
  }
  function clear() {
    for (const timer of timers.values()) cancel(timer);
    timers.clear();
    seen.clear();
    active.value = new Set();
  }
  return { highlight, clear,
    // Called after authorized navigation succeeds, including reused positions.
    // Receipt replay suppression belongs to the acceptance navigation owner.
    reveal: node => illuminate([...new Set(nodePositions(node))]),
    isHighlighted: node => nodePositions(node).some(key => active.value.has(key)) };
}
