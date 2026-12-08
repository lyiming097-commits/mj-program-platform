const PREFIX = "mj-program-platform:page-state:v1:task-management:view-exit:";
const keyFor = (owner, projection) => owner && projection
  ? `${PREFIX}${encodeURIComponent(owner)}:${encodeURIComponent(projection)}` : "";
const ids = value => Array.isArray(value) && value.every(id => typeof id === "string");

export function loadTaskViewExitState(owner, projection) {
  try {
    const key = keyFor(owner, projection);
    const state = key && JSON.parse(window.localStorage.getItem(key) || "null");
    if (state?.schemaVersion !== 1 || !ids(state.collapse?.expandedNodeIds)
      || !ids(state.collapse?.collapsedNodeIds) || !ids(state.pane?.collapsedIds)
      || !ids(state.pane?.selectedTreeNodeIds) || !Number.isFinite(state.pane?.zoom)
      || !state.pane.viewModes || typeof state.pane.viewModes !== "object" || Array.isArray(state.pane.viewModes)
      || Object.values(state.pane.viewModes).some(mode => !["mindmap", "list"].includes(mode))
      || state.pane.zoom < .3 || state.pane.zoom > 2
      || !Number.isFinite(state.pane?.viewport?.centerX) || !Number.isFinite(state.pane?.viewport?.centerY)) return null;
    return state;
  } catch { return null; }
}

export function saveTaskViewExitState(owner, projection, state) {
  try {
    const key = keyFor(owner, projection);
    if (!key) return false;
    window.localStorage.setItem(key, JSON.stringify({ ...state, schemaVersion: 1 }));
    return true;
  } catch { return false; }
}
