const STORAGE_PREFIX = "mj-program-platform:page-state:v1:reward:application-list";
const SCHEMA_VERSION = 2;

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

export function loadRewardListPreferences(owner) {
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
      // List preferences are optional; in-memory state remains usable.
    }
    return null;
  }
}

export function saveRewardListPreferences(owner, state) {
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

export function rewardListPreferenceStorageKey(owner) {
  return storageKey(owner);
}
