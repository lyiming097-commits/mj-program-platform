import { publishLoginSessionState, subscribeLoginSessionState } from "./session-sync.js";


export const PLATFORM_SESSION_KEYS = [
  "tokenType",
  "sessionId",
  "tokenExpiresAt",
  "tokenExpiresIn",
  "sessionExpiresAt",
  "sessionExpiresIn",
  "lastValidatedAt",
  "loginType",
  "reason",
  "detailWarning",
  "knownEmployee",
  "userId",
  "name",
  "nick",
  "avatarUrl",
  "status",
  "accountStatus",
  "isSystemAdmin",
  "canUseSystemAdmin",
  "isFullAccessUser",
  "canManageEmployeeAccountStatus",
  "authVersion",
  "canProxy",
  "canStartProxy",
  "canSwitchProxy",
  "isProxying",
  "actorUserId",
  "actorName",
  "actorAvatarUrl",
  "actorDisplay",
  "stateCode",
];


export function createPlatformSessionStore({
  apiBaseUrl,
  additionalAllowedKeys = [],
  sessionKey = "mj_program_login_session",
  changeEvent = "mj-program-login-session-change",
} = {}) {
  const allowedKeys = [...new Set([...PLATFORM_SESSION_KEYS, ...additionalAllowedKeys])];

  function sessionStorage() {
    try {
      return window.sessionStorage || null;
    } catch {
      return null;
    }
  }

  function localStorage() {
    try {
      return window.localStorage || null;
    } catch {
      return null;
    }
  }

  function normalize(payload) {
    if (!payload || typeof payload !== "object") return {};
    return allowedKeys.reduce((result, key) => {
      if (Object.prototype.hasOwnProperty.call(payload, key)) result[key] = payload[key];
      return result;
    }, {});
  }

  function hasIdentity(payload) {
    return Boolean(payload?.sessionId || payload?.userId || payload?.actorUserId);
  }

  function identity(payload) {
    if (!payload) return "signed-out";
    return [payload.sessionId || "", payload.userId || "", payload.actorUserId || "", payload.isProxying ? "1" : "0"].join(":");
  }

  function load() {
    const currentStorage = sessionStorage();
    try {
      const raw = currentStorage?.getItem(sessionKey);
      if (raw) {
        const normalized = normalize(JSON.parse(raw));
        if (hasIdentity(normalized)) return normalized;
        currentStorage?.removeItem(sessionKey);
      }
    } catch {
      currentStorage?.removeItem(sessionKey);
    }

    const legacyStorage = localStorage();
    try {
      const legacyRaw = legacyStorage?.getItem(sessionKey);
      legacyStorage?.removeItem(sessionKey);
      if (!legacyRaw) return null;
      const normalized = normalize(JSON.parse(legacyRaw));
      if (!hasIdentity(normalized)) return null;
      currentStorage?.setItem(sessionKey, JSON.stringify(normalized));
      return normalized;
    } catch {
      legacyStorage?.removeItem(sessionKey);
      return null;
    }
  }

  function dispatch(session, remote) {
    window.dispatchEvent(new CustomEvent(changeEvent, { detail: { session, remote } }));
  }

  function applyRemote(payload) {
    const normalized = payload ? normalize(payload) : null;
    if (normalized && !hasIdentity(normalized)) return;
    if (normalized) sessionStorage()?.setItem(sessionKey, JSON.stringify(normalized));
    else sessionStorage()?.removeItem(sessionKey);
    localStorage()?.removeItem(sessionKey);
    dispatch(normalized, true);
  }

  function save(payload, { broadcast = true } = {}) {
    const normalized = normalize(payload);
    if (!hasIdentity(normalized)) return;
    sessionStorage()?.setItem(sessionKey, JSON.stringify(normalized));
    localStorage()?.removeItem(sessionKey);
    dispatch(normalized, false);
    if (broadcast) publishLoginSessionState(normalized);
  }

  function clear({ broadcast = true } = {}) {
    sessionStorage()?.removeItem(sessionKey);
    localStorage()?.removeItem(sessionKey);
    dispatch(null, false);
    if (broadcast) publishLoginSessionState(null);
  }

  function applyRefresh(response, { persist = true } = {}) {
    const tokenExpiresAt = response?.headers?.get?.("X-Auth-Token-Expires-At") || "";
    const tokenExpiresIn = Number(response?.headers?.get?.("X-Auth-Token-Expires-In") || 0) || 0;
    if (!tokenExpiresAt && !tokenExpiresIn) return null;
    const patch = { tokenType: "Bearer", lastValidatedAt: new Date().toISOString() };
    if (tokenExpiresAt) patch.tokenExpiresAt = tokenExpiresAt;
    if (tokenExpiresIn) patch.tokenExpiresIn = tokenExpiresIn;
    if (persist) {
      const current = load();
      if (hasIdentity(current)) save({ ...current, ...patch }, { broadcast: false });
    }
    return patch;
  }

  async function validate(payload = load(), { retried = false, signal } = {}) {
    const response = await fetch(new URL("/api/auth/session/validate", apiBaseUrl).toString(), {
      credentials: "include",
      signal,
    });
    const data = await response.json().catch(() => ({}));
    if (signal?.aborted) throw new DOMException("请求已取消", "AbortError");
    if (!response.ok) {
      const current = load();
      if (!signal && !retried && [401, 403].includes(response.status) && current && identity(current) !== identity(payload)) {
        return validate(current, { retried: true });
      }
      const error = new Error(data?.error || "登录校验失败");
      error.status = response.status;
      error.code = data?.code || "";
      throw error;
    }
    // A cancellable API recovery commits the session only after checking that
    // the request still belongs to the current identity.
    const refresh = applyRefresh(response, { persist: !signal });
    return refresh ? { ...data, ...refresh } : data;
  }

  async function logout() {
    let response;
    try {
      response = await fetch(new URL("/api/auth/logout", apiBaseUrl).toString(), {
        method: "POST",
        credentials: "include",
      });
    } catch (error) {
      throw new Error("退出请求未完成，当前登录状态仍然保留", { cause: error });
    }
    if (!response.ok && response.status !== 401) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data?.error || "退出失败，当前登录状态仍然保留");
    }
    clear();
  }

  subscribeLoginSessionState(applyRemote);
  return {
    LOGIN_SESSION_KEY: sessionKey,
    LOGIN_SESSION_CHANGE_EVENT: changeEvent,
    loadLoginSession: load,
    saveLoginSession: save,
    clearLoginSession: clear,
    hasLoginSessionIdentity: hasIdentity,
    applyAuthTokenRefreshFromResponse: applyRefresh,
    validateLoginSession: validate,
    logoutLoginSession: logout,
  };
}
