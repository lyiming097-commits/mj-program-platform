const STORAGE_PREFIX = "mj-program-platform:page-state:v1:task-management:last-view";
const FIXED_VIEWS = new Set(["personal", "archive", "todo_timeline", "others", "department", "company"]);

export function normalizeTaskWorkspaceView(view) {
  return ["todo_timeline", "others"].includes(view) ? "personal" : view;
}

function validView(view) {
  return typeof view === "string" && (FIXED_VIEWS.has(view) || /^custom:\d+$/.test(view));
}

function storageKey(owner) {
  const userId = String(owner || "").trim();
  return userId ? `${STORAGE_PREFIX}:${encodeURIComponent(userId)}` : "";
}

export function loadTaskLastView(owner) {
  const key = storageKey(owner);
  if (!key || typeof window === "undefined") return null;
  try {
    const record = JSON.parse(window.localStorage.getItem(key) || "null");
    return record?.schemaVersion === 1 && validView(record.view) ? normalizeTaskWorkspaceView(record.view) : null;
  } catch {
    return null;
  }
}

export function saveTaskLastView(owner, view) {
  view = normalizeTaskWorkspaceView(view);
  const key = storageKey(owner);
  if (!key || !validView(view) || typeof window === "undefined") return false;
  try {
    window.localStorage.setItem(key, JSON.stringify({ schemaVersion: 1, view }));
    return true;
  } catch {
    return false;
  }
}
