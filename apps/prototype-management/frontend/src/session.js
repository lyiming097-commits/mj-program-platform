import { clearDeviceSettings } from './ui/preview-device.js';
import { clearGraphSessions } from './school/iteration/graph-session';
import { createPlatformSessionStore } from "@platform-ui";
import { API_BASE_URL } from "@/config";
import { loginSessionIdentityKey } from '@platform-ui';
import { previewBlobCache } from './preview-blob-cache.js';

const sessionStore = createPlatformSessionStore({
  apiBaseUrl: API_BASE_URL,
  additionalAllowedKeys: ["internalPrototypesUnavailable", "canViewInternalPrototypes", "canViewApp", "canEditApp", "canManageApp", "appPermission"],
});
export const {
  LOGIN_SESSION_KEY,
  LOGIN_SESSION_CHANGE_EVENT,
  loadLoginSession,
  saveLoginSession,
  clearLoginSession,
  validateLoginSession,
  logoutLoginSession,
  applyAuthTokenRefreshFromResponse,
} = sessionStore;

export function previewCacheIdentity(session) {
  return session ? JSON.stringify([
    loginSessionIdentityKey(session), session.authVersion, session.status, session.accountStatus,
    session.appPermission, session.canViewApp, session.canEditApp, session.canManageApp,
    session.canViewInternalPrototypes, session.internalPrototypesUnavailable,
  ]) : '';
}
let previousGraphIdentity;
export function syncPreviewCacheSession(session = loadLoginSession()) {
  const identity = previewCacheIdentity(session);
  previewBlobCache.setIdentity(identity);
  if (previousGraphIdentity !== identity) { if (previousGraphIdentity !== undefined) clearDeviceSettings(); clearGraphSessions(); previousGraphIdentity = identity; }
}
syncPreviewCacheSession();
window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, event => syncPreviewCacheSession(event.detail?.session ?? loadLoginSession()));
