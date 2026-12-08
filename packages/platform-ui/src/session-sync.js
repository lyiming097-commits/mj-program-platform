const CHANNEL_NAME = "mj-program-auth-session";
const STORAGE_EVENT_KEY = "mj_program_auth_session_event";
const SOURCE_ID = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`;
const listeners = new Set();
const seenMessageIds = new Set();

let channel = null;

function notifyListeners(message) {
  if (!message || message.sourceId === SOURCE_ID) {
    return;
  }
  const messageId = String(message.messageId || `${message.sourceId || "unknown"}:${message.sentAt || 0}`);
  if (seenMessageIds.has(messageId)) {
    return;
  }
  seenMessageIds.add(messageId);
  window.setTimeout(() => seenMessageIds.delete(messageId), 5000);
  listeners.forEach((listener) => listener(message.session ?? null));
}

if (typeof window !== "undefined") {
  if (typeof window.BroadcastChannel === "function") {
    channel = new window.BroadcastChannel(CHANNEL_NAME);
    channel.addEventListener("message", (event) => notifyListeners(event.data));
  }
  window.addEventListener("storage", (event) => {
    if (event.key !== STORAGE_EVENT_KEY || !event.newValue) {
      return;
    }
    try {
      notifyListeners(JSON.parse(event.newValue));
    } catch {
      // Ignore malformed cross-tab notifications.
    }
  });
}

export function subscribeLoginSessionState(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function publishLoginSessionState(session) {
  const message = {
    messageId: globalThis.crypto?.randomUUID?.() || `${SOURCE_ID}-${Date.now()}-${Math.random()}`,
    sourceId: SOURCE_ID,
    sentAt: Date.now(),
    session: session ?? null,
  };
  channel?.postMessage(message);
  try {
    const serialized = JSON.stringify(message);
    window.localStorage?.setItem(STORAGE_EVENT_KEY, serialized);
    window.setTimeout(() => {
      if (window.localStorage?.getItem(STORAGE_EVENT_KEY) === serialized) {
        window.localStorage.removeItem(STORAGE_EVENT_KEY);
      }
    }, 0);
  } catch {
    // BroadcastChannel already handled modern browsers.
  }
}
