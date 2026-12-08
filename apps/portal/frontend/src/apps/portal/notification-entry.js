// Keep only the notification ID across Auth's existing return to the home page.
// The server still checks the newly authenticated user's recipient record.
const PENDING_KEY = "mj_portal_pending_notification";
const MAX_AGE_MS = 30 * 60 * 1000;
const validId = value => /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value || "");

export function clearPendingNotification() {
  try { window.sessionStorage.removeItem(PENDING_KEY); } catch { /* Storage may be unavailable. */ }
}

export function readNotificationTarget() {
  const url = new URL(window.location.href);
  const requested = url.searchParams.get("noticeId") || "";
  if (requested) {
    const id = validId(requested) ? requested.toLowerCase() : requested.slice(0, 100);
    try {
      if (validId(id)) window.sessionStorage.setItem(PENDING_KEY, JSON.stringify({ id, savedAt: Date.now() }));
      else clearPendingNotification();
    } catch { /* The URL continues to work when storage is unavailable. */ }
    return id;
  }
  try {
    const pending = JSON.parse(window.sessionStorage.getItem(PENDING_KEY) || "null");
    if (!url.searchParams.has("app") && validId(pending?.id) && Number.isFinite(pending.savedAt)
      && Date.now() >= pending.savedAt && Date.now() - pending.savedAt < MAX_AGE_MS) {
      url.searchParams.set("noticeId", pending.id);
      window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
      return pending.id;
    }
    clearPendingNotification();
  } catch { /* Invalid or inaccessible storage does not block home. */ }
  return "";
}
