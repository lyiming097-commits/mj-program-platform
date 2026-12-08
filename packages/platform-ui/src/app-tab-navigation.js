const APP_TAB_PREFIX = "mj-program-app-";
const APP_TAB_STORAGE_PREFIX = "mj_program_open_app_";
const APP_TAB_HEARTBEAT_MS = 30_000;
const APP_TAB_STALE_MS = 24 * 60 * 60 * 1000;

export function platformAppTabName(appId) {
  return `${APP_TAB_PREFIX}${String(appId || "").replace(/[^a-z0-9-]/gi, "-")}`;
}

function appIdFromBaseUrl(baseUrl) {
  const pathname = new URL(baseUrl, window.location.origin).pathname;
  return pathname.split("/").filter(Boolean)[0] || "";
}

export function registerPlatformAppTab(baseUrl) {
  if (typeof window === "undefined") return () => {};
  const appId = appIdFromBaseUrl(baseUrl);
  if (!appId) return () => {};

  const name = platformAppTabName(appId);
  if (window.name && window.name !== name) return () => {};
  window.name = name;

  const key = `${APP_TAB_STORAGE_PREFIX}${appId}`;
  const tabId = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`;
  function publish() {
    try {
      window.localStorage.setItem(key, JSON.stringify({ tabId, seenAt: Date.now() }));
    } catch {
      // Storage is only a hint; the named window is checked before reuse.
    }
  }
  function release() {
    try {
      if (JSON.parse(window.localStorage.getItem(key) || "null")?.tabId === tabId) {
        window.localStorage.removeItem(key);
      }
    } catch {
      // Private browsing may disallow storage.
    }
  }

  publish();
  const timer = window.setInterval(publish, APP_TAB_HEARTBEAT_MS);
  window.addEventListener("focus", publish);
  window.addEventListener("pagehide", release);
  return () => {
    window.clearInterval(timer);
    window.removeEventListener("focus", publish);
    window.removeEventListener("pagehide", release);
    release();
  };
}

export function hasRecentPlatformAppTab(appId) {
  try {
    const entry = JSON.parse(window.localStorage.getItem(`${APP_TAB_STORAGE_PREFIX}${appId}`) || "null");
    return Boolean(entry?.tabId && Date.now() - entry.seenAt < APP_TAB_STALE_MS);
  } catch {
    return false;
  }
}
