const STORAGE_PREFIX = "mj-program-platform:page-state:v1:feedback:task-list";
const SCHEMA_VERSION = 1;

export function normalizeActionSort(value) {
  return value === "asc" || value === "desc" ? value : "";
}

export function normalizeDateSort(value) {
  return ["expected-asc", "expected-desc", "estimated-asc", "estimated-desc"].includes(value) ? value : "";
}

// Keep old single-category URLs/preferences compatible with the multi-select.
export function normalizeCategoryFilter(value) {
  const values = (Array.isArray(value) ? value : String(value ?? "").split(","))
    .map((item) => String(item).trim())
    .filter((item) => /^\d{1,19}$/.test(item))
    .map((item) => BigInt(item))
    .filter((item) => item > 0n && item <= 9223372036854775807n)
    .map(String);
  return [...new Set(values)].slice(0, 100).join(",");
}

function storageKey(owner) {
  const normalizedOwner = String(owner || "").trim();
  return normalizedOwner
    ? `${STORAGE_PREFIX}:${encodeURIComponent(normalizedOwner.slice(0, 512))}`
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

export function loadFeedbackListPreferences(owner) {
  const key = storageKey(owner);
  const storage = browserStorage();
  if (!key || !storage) return null;
  try {
    const raw = storage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (
      !parsed
      || typeof parsed !== "object"
      || Array.isArray(parsed)
      || parsed.schemaVersion !== SCHEMA_VERSION
    ) {
      storage.removeItem(key);
      return null;
    }
    return parsed;
  } catch {
    try {
      storage.removeItem(key);
    } catch {
      // Browser storage is optional; the current in-memory state still works.
    }
    return null;
  }
}

export function saveFeedbackListPreferences(owner, state) {
  const key = storageKey(owner);
  const storage = browserStorage();
  if (!key || !storage) return false;
  try {
    storage.setItem(key, JSON.stringify({
      schemaVersion: SCHEMA_VERSION,
      updatedAt: new Date().toISOString(),
      ...state,
    }));
    return true;
  } catch {
    return false;
  }
}

export function feedbackListPreferenceStorageKey(owner) {
  return storageKey(owner);
}
