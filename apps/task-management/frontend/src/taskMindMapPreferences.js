import { TASK_WORKFLOW_DISPLAY_STATES as TASK_WORKFLOW_STATES, expandTaskWorkflowDisplayStates } from "./taskWorkflow.js";

const STORAGE_PREFIX = "mj-program-platform:page-state:v1:task-management:mind-map";
const SCHEMA_VERSION = 8;
const listeners = new Set();

export function normalizeMindMapWorkflowFilterStates(values) {
  const selected = new Set(expandTaskWorkflowDisplayStates(Array.isArray(values)
    ? values : ["unassigned", "pending_acceptance", "not_started", "processing", "pending_confirmation", "leader_intervention"]));
  return TASK_WORKFLOW_STATES.map((state) => state.value).filter((value) => selected.has(value));
}

function preferenceStorageKey(owner, viewId = "") {
  const normalizedOwner = String(owner || "").trim();
  const normalizedView = String(viewId || "").trim();
  return normalizedOwner
    ? `${STORAGE_PREFIX}:${encodeURIComponent(normalizedOwner.slice(0, 512))}${normalizedView ? `:view:${encodeURIComponent(normalizedView)}` : ""}`
    : "";
}

function browserStorage() {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage || null;
  } catch {
    return null;
  }
}

export function loadTaskMindMapPreferences(owner, viewId = "") {
  const key = preferenceStorageKey(owner, viewId);
  const storage = browserStorage();
  if (!key || !storage) return null;
  try {
    const raw = storage.getItem(key);
    if (raw === null && String(viewId || "").trim()) {
      // Seed each view once from the old account preference. Future changes
      // only write the scoped key, including explicit all-default settings.
      const legacy = loadTaskMindMapPreferences(owner);
      saveTaskMindMapPreferences(owner, legacy || {}, viewId);
      return legacy;
    }
    const parsed = JSON.parse(raw || "null");
    if (
      !parsed
      || typeof parsed !== "object"
      || Array.isArray(parsed)
      || ![1, 2, 3, 4, 5, 6, 7, SCHEMA_VERSION].includes(parsed.schemaVersion)
    ) {
      if (parsed !== null) storage.removeItem(key);
      return null;
    }
    // Old active-stage preferences must not silently hide newly assigned work.
    // An explicit empty/closed-only selection stays empty/closed-only; schema 5
    // then remembers the two new selections independently.
    let filterStates = Array.isArray(parsed.workflowFilterStates)
      && parsed.schemaVersion < 5
      && parsed.workflowFilterStates.some(value => ["not_started", "processing"].includes(value))
      ? [...parsed.workflowFilterStates, "unassigned", "pending_acceptance"]
      : parsed.workflowFilterStates;
    // Existing active-stage selections keep newly introduced intervention work
    // visible; schema 6 remembers an explicit choice to hide it independently.
    if (parsed.schemaVersion < 6 && Array.isArray(filterStates)
      && filterStates.some(value => ["not_started", "processing", "pending_confirmation"].includes(value))) {
      filterStates = [...filterStates, "leader_intervention"];
    }
    // The new global archive stage starts hidden for every existing account,
    // including stale legacy values. Subsequent explicit choices are preserved.
    if (parsed.schemaVersion < 8 && Array.isArray(filterStates)) {
      filterStates = filterStates.filter(value => value !== "archived");
    }
    return {
      focusMode: parsed.focusMode === true,
      showGlobalMinimap: parsed.showGlobalMinimap === true,
      taskMode: parsed.taskMode === true,
      showTaskWorkflowState: parsed.showTaskWorkflowState !== false,
      showTaskPlanningHorizon: parsed.showTaskPlanningHorizon !== false,
      showTaskSource: parsed.showTaskSource !== false,
      showTaskAssignee: parsed.showTaskAssignee !== false,
      showTaskEstimatedCompletionDate: parsed.showTaskEstimatedCompletionDate !== false,
      // Previous clients did not save stage selection. Missing values initialize
      // once; explicit arrays, including none/all, remain the user's preference.
      workflowFilterStates: normalizeMindMapWorkflowFilterStates(filterStates),
    };
  } catch {
    try {
      storage.removeItem(key);
    } catch {
      // Local preferences are optional; in-memory behavior remains available.
    }
    return null;
  }
}

export function subscribeTaskMindMapPreferences(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function saveTaskMindMapPreferences(owner, preferences = {}, viewId = "") {
  const key = preferenceStorageKey(owner, viewId);
  const storage = browserStorage();
  if (!key || !storage) return false;
  try {
    const focusMode = preferences.focusMode === true;
    const showGlobalMinimap = preferences.showGlobalMinimap === true;
    const taskMode = preferences.taskMode === true;
    const hideTaskWorkflowState = preferences.showTaskWorkflowState === false;
    const hideTaskPlanningHorizon = preferences.showTaskPlanningHorizon === false;
    const hideTaskSource = preferences.showTaskSource === false;
    const hideTaskAssignee = preferences.showTaskAssignee === false;
    const hideTaskEstimatedCompletionDate = preferences.showTaskEstimatedCompletionDate === false;
    const hasWorkflowFilterStates = Array.isArray(preferences.workflowFilterStates);
    if (
      !String(viewId || "").trim()
      && !focusMode
      && !showGlobalMinimap
      && !taskMode
      && !hideTaskWorkflowState
      && !hideTaskPlanningHorizon
      && !hideTaskSource
      && !hideTaskAssignee
      && !hideTaskEstimatedCompletionDate
      && !hasWorkflowFilterStates
    ) storage.removeItem(key);
    else storage.setItem(key, JSON.stringify({
      schemaVersion: SCHEMA_VERSION,
      ...(focusMode ? { focusMode: true } : {}),
      ...(showGlobalMinimap ? { showGlobalMinimap: true } : {}),
      ...(taskMode ? { taskMode: true } : {}),
      ...(hideTaskWorkflowState ? { showTaskWorkflowState: false } : {}),
      ...(hideTaskPlanningHorizon ? { showTaskPlanningHorizon: false } : {}),
      ...(hideTaskSource ? { showTaskSource: false } : {}),
      ...(hideTaskAssignee ? { showTaskAssignee: false } : {}),
      ...(hideTaskEstimatedCompletionDate ? { showTaskEstimatedCompletionDate: false } : {}),
      ...(hasWorkflowFilterStates ? {
        workflowFilterStates: normalizeMindMapWorkflowFilterStates(preferences.workflowFilterStates),
      } : {}),
    }));
    // Parallel panes showing the same view should agree; other views/accounts
    // ignore this notification. No task data or server settings are changed.
    for (const listener of listeners) listener({
      owner: String(owner || "").trim(), viewId: String(viewId || "").trim(), preferences,
    });
    return true;
  } catch {
    return false;
  }
}
