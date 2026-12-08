import { parseMapPosition } from "./taskMapDocument.js";

const STORAGE_PREFIX = "mj-program-platform:task-management:node-copy:v1:";
const COPY_LIFETIME_MS = 24 * 60 * 60 * 1000;

export function taskNodeClipboardStorageKey(owner) {
  const identity = String(owner || "").trim();
  if (!identity || identity === "signed-out") return "";
  let fingerprint = 0xcbf29ce484222325n;
  for (const byte of new TextEncoder().encode(identity)) {
    fingerprint = BigInt.asUintN(64, (fingerprint ^ BigInt(byte)) * 0x100000001b3n);
  }
  return `${STORAGE_PREFIX}${fingerprint.toString(36)}`;
}

function browserStorage() {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage || null;
  } catch {
    return null;
  }
}

// Clipboard positions outlive the source pane. Keep their observed versions
// so a later paste can be checked without silently trusting the destination.
function sourceDocumentVersions(value) {
  const result = {};
  for (const [field, pattern] of [["sourceMapVersions", /^[0-9a-f-]{36}$/], ["sourceTaskVersions", /^\d+$/]]) {
    if (!value[field] || typeof value[field] !== "object" || Array.isArray(value[field])) continue;
    result[field] = Object.fromEntries(Object.entries(value[field]).filter(([key, version]) => (
      pattern.test(key) && Number.isSafeInteger(version) && version >= 0
    )));
  }
  return result;
}

function copySource(value) {
  if (value?.mode !== "copy" || !["category", "task"].includes(value.kind)) return null;
  if (value.domain === "timeline") {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value.sourceDate || "")
      || !["task", "category"].includes(value.reference?.kind)
      || (!/^\d+$/.test(String(value.reference?.id || "")) && !parseMapPosition(value.reference?.id))
      || !/^(task:)?todo-timeline:/.test(value.sourceId || "")) return null;
    return { mode: "copy", domain: "timeline", kind: value.kind, sourceId: value.sourceId,
      ...sourceDocumentVersions(value),
      entityId: String(value.reference.id), reference: { kind: value.reference.kind, id: String(value.reference.id),
        ...(value.reference.incomingEntry === true || (value.reference.kind === "task" && value.sourceId.includes(":other:"))
          ? { incomingEntry: true } : {}) },
      sourceDate: value.sourceDate, title: String(value.title || "").slice(0, 120),
      ...(typeof value.sourceDailyArrangement === "boolean" ? { sourceDailyArrangement: value.sourceDailyArrangement,
        sourceRevision: value.sourceRevision ? { baseEffectiveDate: String(value.sourceRevision.baseEffectiveDate || ""),
          baseVersion: Number(value.sourceRevision.baseVersion) || 0 } : null } : {}),
      copyScope: value.includeDescendants || value.copyScope === "subtree" ? "subtree" : "current",
      includeDescendants: value.includeDescendants === true || value.copyScope === "subtree" };
  }
  const kind = value.kind;
  const entityId = String(value.entityId || "").trim();
  const sourceNodeId = kind === "task" ? String(value.sourceNodeId || "").trim() : "";
  const taskId = kind === "task" ? String(value.taskId || "").trim() : "";
  if (!entityId || (kind === "task" && (!sourceNodeId || !taskId || entityId !== sourceNodeId))) return null;
  const sourceId = `${kind}:${entityId}`;
  if (value.sourceId !== sourceId) return null;
  const includeDescendants = value.includeDescendants === true || value.copyScope === "subtree";
  return {
    mode: "copy",
    ...sourceDocumentVersions(value),
    copyScope: includeDescendants ? "subtree" : "current",
    includeDescendants,
    sourceId,
    sourceNodeId,
    sourceTreeKey: String(value.sourceTreeKey || ""),
    sourceNodeVersion: kind === "task" ? value.sourceNodeVersion ?? null : null,
    entityId,
    taskId,
    kind,
    title: String(value.title || "").slice(0, 120),
    projectionKey: String(value.projectionKey || ""),
    displayType: kind === "category" || value.displayType === "label" ? "label" : "task",
  };
}

function copyClipboard(value) {
  const first = copySource(value);
  if (!first || ![undefined, "independent", "reference"].includes(value.copyBehavior)) return null;
  const rawSources = value.sources ?? [value];
  if (!Array.isArray(rawSources) || !rawSources.length || rawSources.length > 100) return null;
  const sources = rawSources.map(copySource);
  if (sources.some((source) => !source) || new Set(sources.map((source) => source.sourceId)).size !== sources.length) return null;
  if (sources.some((source) => source.domain !== first.domain
    || (first.domain === "timeline" && source.sourceDate !== first.sourceDate))) return null;
  // Older pages may have saved a shallow multi-selection. Multi-selection now
  // always keeps its branches, including when pasted after a page reload.
  if (sources.length > 1) {
    for (const source of [first, ...sources]) {
      source.copyScope = "subtree";
      source.includeDescendants = true;
    }
  }
  return { ...first, copyBehavior: value.copyBehavior || "independent", sources };
}

export function loadTaskNodeClipboard(owner) {
  const key = taskNodeClipboardStorageKey(owner);
  const storage = browserStorage();
  if (!key || !storage) return null;
  try {
    const raw = storage.getItem(key);
    if (!raw) return null;
    const saved = JSON.parse(raw);
    if (
      saved?.schemaVersion === 2
      && Number.isFinite(saved.savedAt)
      && saved.savedAt <= Date.now()
      && Date.now() - saved.savedAt < COPY_LIFETIME_MS
    ) {
      const clipboard = copyClipboard(saved.clipboard);
      if (clipboard) return clipboard;
    }
    storage.removeItem(key);
  } catch {
    try { storage.removeItem(key); } catch { /* Clipboard storage is optional. */ }
  }
  return null;
}

export function saveTaskNodeClipboard(owner, value) {
  const key = taskNodeClipboardStorageKey(owner);
  const clipboard = copyClipboard(value);
  const storage = browserStorage();
  if (!key || !clipboard || !storage) return false;
  try {
    storage.setItem(key, JSON.stringify({ schemaVersion: 2, savedAt: Date.now(), clipboard }));
    return true;
  } catch {
    return false;
  }
}

export function clearTaskNodeClipboard(owner) {
  const key = taskNodeClipboardStorageKey(owner);
  const storage = browserStorage();
  if (!key || !storage) return;
  try { storage.removeItem(key); } catch { /* Clipboard storage is optional. */ }
}
