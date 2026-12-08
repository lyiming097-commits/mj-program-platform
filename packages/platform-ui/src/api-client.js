import { loginSessionIdentityKey } from "./session-keepalive.js";


export const AUTH_FAILURE_CODES = new Set([
  "INVALID_AUTH_TOKEN",
  "MISSING_AUTH_TOKEN",
  "AUTH_SESSION_REVOKED",
  "AUTH_SESSION_NOT_FOUND",
  "AUTH_SESSION_MISMATCH",
  "AUTH_SESSION_CHANGED",
  "AUTH_VERSION_MISMATCH",
  "EMPLOYEE_INACTIVE",
  "ACCOUNT_DISABLED",
  "EMPLOYEE_NOT_ALLOWED",
  "PROXY_ACTOR_NOT_FOUND",
  "PROXY_ACTOR_INACTIVE",
  "PROXY_ACTOR_ACCOUNT_DISABLED",
  "PROXY_AUTH_VERSION_MISMATCH",
  "PROXY_ACTOR_NOT_SYSTEM_ADMIN",
]);

function checkCancelled(signal) {
  if (signal?.aborted) throw new DOMException("请求已取消", "AbortError");
}

function sessionChangedError() {
  const error = new Error("登录身份已切换，请刷新页面后继续操作");
  error.code = "AUTH_SESSION_CHANGED";
  return error;
}

export function createPlatformApiClient({
  apiBaseUrl,
  sessionStore,
  loginPath = "/auth/",
  defaultTimeoutMs = 15000,
  identityKey = loginSessionIdentityKey,
} = {}) {
  let authRevalidationPromise = null;

  function sessionIdentityKey(session) {
    if (!session?.sessionId && !session?.userId && !session?.actorUserId) return "";
    return identityKey(session);
  }

  function currentIdentityKey() {
    return sessionIdentityKey(sessionStore.loadLoginSession());
  }

  function checkIdentity(startedIdentityKey) {
    if (startedIdentityKey && startedIdentityKey !== currentIdentityKey()) throw sessionChangedError();
  }

  function buildUrl(path, params = null) {
    const url = new URL(path, apiBaseUrl);
    Object.entries(params || {}).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== "") url.searchParams.set(key, String(value));
    });
    return url.toString();
  }

  async function parseJson(response) {
    try {
      return await response.json();
    } catch {
      return {};
    }
  }

  function responseError(response, data, fallback) {
    const error = new Error(data?.error || data?.message || fallback);
    error.status = response.status;
    error.code = data?.code || "";
    error.data = data;
    error.requestId = data?.requestId || response.headers?.get?.("X-Request-Id") || "";
    return error;
  }

  function redirectToLogin(message) {
    sessionStore.clearLoginSession();
    const params = new URLSearchParams();
    if (message) params.set("error", message);
    const target = params.toString() ? `${loginPath}?${params.toString()}` : loginPath;
    window.location.assign(target);
  }

  async function validateAndSaveSession(signal) {
    const current = sessionStore.loadLoginSession() || {};
    const validated = await sessionStore.validateLoginSession(current, signal ? { signal } : undefined);
    if (!signal) {
      const next = { ...current, ...validated };
      sessionStore.saveLoginSession(next, { broadcast: false });
      return next;
    }

    checkCancelled(signal);
    const startedIdentity = sessionIdentityKey(current);
    checkIdentity(startedIdentity);
    const latest = sessionStore.loadLoginSession() || {};
    const validatedIdentity = sessionIdentityKey({ ...current, ...validated });
    const latestIdentity = sessionIdentityKey(latest);
    if (latestIdentity && validatedIdentity !== latestIdentity) throw sessionChangedError();
    const next = { ...latest, ...validated };
    sessionStore.saveLoginSession(next, { broadcast: false });
    return next;
  }

  async function revalidateCurrentSession(signal) {
    if (signal) return validateAndSaveSession(signal);
    if (!authRevalidationPromise) {
      authRevalidationPromise = validateAndSaveSession().finally(() => {
        authRevalidationPromise = null;
      });
    }
    return authRevalidationPromise;
  }

  async function handleRejectedAuthResponse(error, startedIdentityKey, signal, hasOverallTimeout) {
    const recoveryIdentity = hasOverallTimeout ? currentIdentityKey() : "";
    let current;
    try {
      current = await revalidateCurrentSession(hasOverallTimeout ? signal : undefined);
    } catch (validationError) {
      checkCancelled(signal);
      if (hasOverallTimeout && recoveryIdentity !== currentIdentityKey()) throw sessionChangedError();
      if ([401, 403].includes(Number(validationError?.status || 0))) redirectToLogin(error.message);
      throw validationError;
    }
    checkCancelled(signal);
    const nextIdentityKey = identityKey(current);
    if (startedIdentityKey && nextIdentityKey && startedIdentityKey !== nextIdentityKey) {
      throw sessionChangedError();
    }
    return current;
  }

  async function fetchResponse(path, options, params, { signal, timeoutMs = defaultTimeoutMs }, hasOverallTimeout) {
    const url = buildUrl(path, params);
    const fetchOptions = { ...options, credentials: "include", headers: options.headers || {} };
    if (hasOverallTimeout) return fetch(url, { ...fetchOptions, signal });

    const controller = new AbortController();
    const fetchSignal = signal && typeof AbortSignal.any === "function"
      ? AbortSignal.any([controller.signal, signal]) : controller.signal;
    const linkedSignal = fetchSignal === controller.signal ? signal : null;
    const cancel = () => controller.abort();
    linkedSignal?.addEventListener("abort", cancel, { once: true });
    const timeoutId = window.setTimeout(() => controller.abort(), Number(timeoutMs || defaultTimeoutMs));
    try {
      return await fetch(url, { ...fetchOptions, signal: fetchSignal });
    } catch (error) {
      checkCancelled(signal);
      if (error?.name === "AbortError") throw new Error("请求超时，请稍后重试");
      throw error;
    } finally {
      window.clearTimeout(timeoutId);
      linkedSignal?.removeEventListener("abort", cancel);
    }
  }

  async function fetchChecked(path, options = {}, params = null, requestOptions = {}, timedRequest = null) {
    const { signal } = requestOptions;
    checkCancelled(signal);
    const startedIdentityKey = currentIdentityKey();
    if (timedRequest) {
      checkIdentity(timedRequest.identityKey);
      timedRequest.identityKey ||= startedIdentityKey;
    }
    const response = await fetchResponse(path, options, params, requestOptions, Boolean(timedRequest));
    checkCancelled(signal);
    if (response.status === 401 || response.status === 403) {
      const data = await parseJson(response.clone());
      const unauthorized = response.status === 401;
      const error = responseError(response, data, unauthorized ? "登录已失效" : "当前账号没有操作权限");
      const authFailure = unauthorized || AUTH_FAILURE_CODES.has(error.code) || String(error.message).includes("登录已失效");
      if (!authFailure || requestOptions.__retriedAfterSessionRecovery) throw error;
      checkCancelled(signal);
      if (timedRequest) checkIdentity(timedRequest.identityKey);
      await handleRejectedAuthResponse(error, startedIdentityKey, signal, Boolean(timedRequest));
      checkCancelled(signal);
      return fetchChecked(path, options, params, {
        ...requestOptions,
        __retriedAfterSessionRecovery: true,
      }, timedRequest);
    }
    if (!response.ok) {
      const data = await parseJson(response.clone());
      throw responseError(response, data, "请求失败");
    }
    if (!timedRequest) sessionStore.applyAuthTokenRefreshFromResponse(response);
    return response;
  }

  async function request(path, options = {}, params = null, requestOptions = {}) {
    const { signal, overallTimeoutMs } = requestOptions;
    if (!Number.isFinite(overallTimeoutMs) || overallTimeoutMs <= 0) {
      const data = await parseJson(await fetchChecked(path, options, params, requestOptions));
      checkCancelled(signal);
      return data;
    }

    checkCancelled(signal);
    const timedRequest = { identityKey: currentIdentityKey() };
    const controller = new AbortController();
    const cancel = () => controller.abort();
    signal?.addEventListener("abort", cancel, { once: true });
    let timedOut = false;
    const timer = window.setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, overallTimeoutMs);
    try {
      const response = await fetchChecked(path, options, params, { ...requestOptions, signal: controller.signal }, timedRequest);
      const data = await parseJson(response);
      checkCancelled(controller.signal);
      checkIdentity(timedRequest.identityKey);
      sessionStore.applyAuthTokenRefreshFromResponse(response);
      return data;
    } catch (error) {
      if (timedOut) throw new Error("请求超时，请稍后重试");
      throw error;
    } finally {
      window.clearTimeout(timer);
      signal?.removeEventListener("abort", cancel);
    }
  }

  const jsonOptions = (method, body) => ({
    method,
    headers: { "Content-Type": "application/json" },
    body: body === null ? null : JSON.stringify(body),
  });

  return {
    apiFetchRaw: fetchChecked,
    apiGet: (path, params = null, requestOptions = {}) => request(path, {}, params, requestOptions),
    apiPost: (path, body = null, requestOptions = {}) => request(path, jsonOptions("POST", body), null, requestOptions),
    apiPatch: (path, body = null, requestOptions = {}) => request(path, jsonOptions("PATCH", body), null, requestOptions),
    apiPut: (path, body = null, requestOptions = {}) => request(path, jsonOptions("PUT", body), null, requestOptions),
    apiUpload: (path, formData, requestOptions = {}) => request(
      path,
      { method: "POST", body: formData },
      null,
      { timeoutMs: 60000, ...requestOptions },
    ),
    apiDelete: (path, requestOptions = {}) => {
      const { body = null, ...options } = requestOptions || {};
      return request(path, body === null ? { method: "DELETE" } : jsonOptions("DELETE", body), null, options);
    },
  };
}
