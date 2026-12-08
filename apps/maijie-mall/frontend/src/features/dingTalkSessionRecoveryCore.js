const DING_REAUTH_TIMEOUT_MS = 10000;
const AUTH_REQUEST_TIMEOUT_MS = 15000;
const WORKBENCH_LOGIN_TYPE = "workbench";
const RECOVERABLE_AUTH_CODES = new Set(["MISSING_AUTH_TOKEN"]);

const SDK_SCRIPTS = [
  {
    id: "dingtalk-jsapi-sdk",
    src: "https://g.alicdn.com/dingding/dingtalk-jsapi/2.10.3/dingtalk.open.js",
    integrity: "sha384-AFiQLNEd6/dNLR14eCWZz9rXdQ8yaKFad664hIU7mkH77vpEY7he9D7zfBbUWNTa",
  },
  {
    id: "dingtalk-pc-sdk",
    src: "https://g.alicdn.com/dingding/dingtalk-pc-api/2.7.0/index.js",
    integrity: "sha384-J+AIIwGqfc/kfdsgBIDk/LdchFivOV/zRf5EUYGkH5Y2Pi5715+p9OkYa/SH4YRG",
  },
];

export function loginSessionPrincipalKey(session) {
  if (!session?.userId && !session?.actorUserId) return "";
  return [
    String(session.userId || ""),
    String(session.actorUserId || ""),
    session.isProxying ? "proxy" : "direct",
  ].join(":");
}

function hasSessionIdentity(session) {
  return Boolean(session?.sessionId || session?.userId || session?.actorUserId);
}

function formatDingTalkError(value) {
  if (!value) return "未知钉钉错误";
  if (typeof value === "string") return value;
  if (typeof value?.errorMessage === "string" && value.errorMessage.trim()) return value.errorMessage;
  if (typeof value?.message === "string" && value.message.trim()) return value.message;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

async function parseJsonResponse(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

export function createDingTalkSessionRecovery({
  apiBaseUrl,
  corpId,
  sessionStore,
  windowObject = window,
  documentObject = document,
  navigatorObject = navigator,
  fetchImpl = (...args) => windowObject.fetch(...args),
} = {}) {
  let recoveryPromise = null;
  const loadingScripts = new Map();

  function isDesktopDingTalk() {
    const userAgent = navigatorObject?.userAgent || "";
    return /dingtalk/i.test(userAgent)
      && !/(android|iphone|ipad|ipod|mobile|harmonyos)/i.test(userAgent)
      && /(windows|macintosh|mac os x)/i.test(userAgent);
  }

  function getDingTalkRuntime() {
    if (isDesktopDingTalk() && windowObject.DingTalkPC?.runtime?.permission?.requestAuthCode) {
      return { sdk: windowObject.DingTalkPC, platform: "pc" };
    }
    if (windowObject.dd?.runtime?.permission?.requestAuthCode || windowObject.dd?.getAuthCode) {
      return { sdk: windowObject.dd, platform: "h5" };
    }
    if (windowObject.DingTalkPC?.runtime?.permission?.requestAuthCode) {
      return { sdk: windowObject.DingTalkPC, platform: "pc" };
    }
    return null;
  }

  function isDingTalkContainer() {
    if (/dingtalk/i.test(navigatorObject?.userAgent || "")) return true;
    const runtime = getDingTalkRuntime();
    return Boolean(runtime?.sdk?.env?.platform && runtime.sdk.env.platform !== "notInDingTalk");
  }

  function loadScript(definition) {
    if (loadingScripts.has(definition.id)) return loadingScripts.get(definition.id);
    const existing = documentObject?.getElementById?.(definition.id);
    if (existing?.dataset?.loaded === "true") return Promise.resolve();

    const promise = new Promise((resolve, reject) => {
      const script = existing || documentObject?.createElement?.("script");
      if (!script) {
        reject(new Error("当前页面无法加载钉钉安全组件"));
        return;
      }
      script.id = definition.id;
      script.src = definition.src;
      script.integrity = definition.integrity;
      script.crossOrigin = "anonymous";
      script.referrerPolicy = "no-referrer";
      script.async = true;
      script.addEventListener("load", () => {
        script.dataset.loaded = "true";
        resolve();
      }, { once: true });
      script.addEventListener("error", () => {
        loadingScripts.delete(definition.id);
        reject(new Error(`钉钉安全组件加载失败：${definition.id}`));
      }, { once: true });
      if (!existing) documentObject.head.appendChild(script);
    });
    loadingScripts.set(definition.id, promise);
    return promise;
  }

  async function ensureDingTalkRuntimeSdk() {
    if (getDingTalkRuntime()) return;
    await Promise.all(SDK_SCRIPTS.map(loadScript));
  }

  function waitForDingTalkRuntime() {
    const startedAt = Date.now();
    return new Promise((resolve) => {
      const poll = () => {
        const runtime = getDingTalkRuntime();
        if (runtime) {
          resolve(runtime);
          return;
        }
        if (Date.now() - startedAt >= DING_REAUTH_TIMEOUT_MS) {
          resolve(null);
          return;
        }
        windowObject.setTimeout(poll, 80);
      };
      poll();
    });
  }

  function requestDingTalkAuthCode(runtime) {
    return new Promise((resolve, reject) => {
      let settled = false;
      const finish = (result) => {
        if (settled) return;
        settled = true;
        windowObject.clearTimeout(timeoutId);
        const code = result?.code || result?.authCode || result?.auth_code || "";
        if (!code) {
          reject(new Error(`钉钉免登未返回 code：${formatDingTalkError(result)}`));
          return;
        }
        resolve(code);
      };
      const fail = (reason) => {
        if (settled) return;
        settled = true;
        windowObject.clearTimeout(timeoutId);
        reject(new Error(formatDingTalkError(reason)));
      };
      const timeoutId = windowObject.setTimeout(() => fail("钉钉免登授权超时"), DING_REAUTH_TIMEOUT_MS);
      const sdk = runtime?.sdk;
      const requestAuthCode = sdk?.runtime?.permission?.requestAuthCode;
      try {
        if (typeof requestAuthCode === "function") {
          const result = requestAuthCode({
            corpId,
            onSuccess: finish,
            success: finish,
            onFail: fail,
            fail,
          });
          if (result && typeof result.then === "function") result.then(finish).catch(fail);
          windowObject.setTimeout(() => {
            if (!settled && typeof sdk?.getAuthCode === "function") {
              const fallbackResult = sdk.getAuthCode({
                corpId,
                onSuccess: finish,
                success: finish,
                onFail: fail,
                fail,
              });
              if (fallbackResult && typeof fallbackResult.then === "function") fallbackResult.then(finish).catch(fail);
            }
          }, 2500);
          return;
        }
        if (typeof sdk?.getAuthCode === "function") {
          const result = sdk.getAuthCode({
            corpId,
            onSuccess: finish,
            success: finish,
            onFail: fail,
            fail,
          });
          if (result && typeof result.then === "function") result.then(finish).catch(fail);
          return;
        }
        fail("当前钉钉容器不支持免登授权接口");
      } catch (error) {
        fail(error);
      }
    });
  }

  function canRecover(error, previousSession) {
    if (!hasSessionIdentity(previousSession) || !isDingTalkContainer()) return false;
    if (Number(error?.status || 0) !== 401) return false;
    const code = String(error?.code || "").trim();
    if (RECOVERABLE_AUTH_CODES.has(code)) return true;
    return !code && /missing auth token/i.test(String(error?.message || ""));
  }

  async function completeDingTalkRelogin(previousSession) {
    if (!String(corpId || "").trim()) throw new Error("缺少钉钉 corpId 配置");
    await ensureDingTalkRuntimeSdk();
    const runtime = await waitForDingTalkRuntime();
    if (!runtime) throw new Error("钉钉 JS-SDK 未加载完成");
    const authCode = await requestDingTalkAuthCode(runtime);
    const controller = new AbortController();
    const timeoutId = windowObject.setTimeout(() => controller.abort(), AUTH_REQUEST_TIMEOUT_MS);
    let response;
    try {
      response = await fetchImpl(new URL("/api/auth/code", apiBaseUrl).toString(), {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ authCode, loginType: WORKBENCH_LOGIN_TYPE }),
        signal: controller.signal,
      });
    } catch (error) {
      if (error?.name === "AbortError") throw new Error("钉钉免登请求超时");
      throw error;
    } finally {
      windowObject.clearTimeout(timeoutId);
    }
    const data = await parseJsonResponse(response);
    if (!response.ok) {
      const error = new Error(data?.error || data?.message || "钉钉免登失败");
      error.status = response.status;
      error.code = data?.code || "";
      throw error;
    }

    sessionStore.saveLoginSession(data);
    const previousPrincipal = loginSessionPrincipalKey(previousSession);
    const nextPrincipal = loginSessionPrincipalKey(data);
    if (previousPrincipal && nextPrincipal && previousPrincipal !== nextPrincipal) {
      const error = new Error("登录身份已切换，正在重新加载商城");
      error.code = "AUTH_SESSION_CHANGED";
      windowObject.location.reload();
      throw error;
    }
    return data;
  }

  function validateOrRecoverLoginSession(savedSession = sessionStore.loadLoginSession()) {
    if (!recoveryPromise) {
      recoveryPromise = (async () => {
        const previousSession = savedSession || sessionStore.loadLoginSession();
        try {
          const validated = await sessionStore.validateLoginSession(previousSession);
          const nextSession = { ...(previousSession || {}), ...validated };
          sessionStore.saveLoginSession(nextSession, { broadcast: false });
          return { session: nextSession, recovered: false };
        } catch (error) {
          if (!canRecover(error, previousSession)) throw error;
          try {
            const nextSession = await completeDingTalkRelogin(previousSession);
            return { session: nextSession, recovered: true };
          } catch (recoveryError) {
            if (recoveryError?.code === "AUTH_SESSION_CHANGED") throw recoveryError;
            recoveryError.status = Number(recoveryError?.status || 0) || 401;
            recoveryError.code = recoveryError?.code || "DINGTALK_SESSION_RECOVERY_FAILED";
            throw recoveryError;
          }
        }
      })().finally(() => {
        recoveryPromise = null;
      });
    }
    return recoveryPromise;
  }

  return {
    isDingTalkContainer,
    validateOrRecoverLoginSession,
  };
}
