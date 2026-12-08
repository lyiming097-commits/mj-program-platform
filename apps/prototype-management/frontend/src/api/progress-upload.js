import { xhrTransfer } from '../ui/attachment-transfer.js';
function parsedJson(value, successful = false) {
  try {
    return JSON.parse(value || "{}");
  } catch {
    if (successful) throw new Error("保存响应无法识别，请先核对原记录，勿重复提交。");
    return {};
  }
}

function requestError(status, data, requestId, fallback) {
  const error = new Error(data?.error || data?.message || fallback);
  error.status = Number(status || 0);
  error.code = data?.code || "";
  error.data = data;
  error.requestId = data?.requestId || requestId || "";
  return error;
}

function cancelledError() {
  const error = new Error("上传已取消");
  error.name = "AbortError";
  error.code = "UPLOAD_CANCELLED";
  return error;
}

export function createProgressUploadClient({
  apiBaseUrl,
  sessionStore,
  identityKey,
  authFailureCodes = new Set(),
  createRequest = () => new XMLHttpRequest(),
  redirectToLogin = () => {},
} = {}) {
  let authRevalidationPromise = null;

  function currentIdentityKey() {
    const session = sessionStore.loadLoginSession();
    if (!session?.sessionId && !session?.userId && !session?.actorUserId) return "";
    return identityKey(session);
  }

  function revalidateCurrentSession() {
    if (!authRevalidationPromise) {
      authRevalidationPromise = (async () => {
        const current = sessionStore.loadLoginSession() || {};
        const validated = await sessionStore.validateLoginSession(current);
        const next = { ...current, ...validated };
        sessionStore.saveLoginSession(next, { broadcast: false });
        return next;
      })().finally(() => {
        authRevalidationPromise = null;
      });
    }
    return authRevalidationPromise;
  }

  async function uploadOnce(path, formData, { timeoutMs, onProgress, signal, method = 'POST' }) {
    const response = await xhrTransfer({ url: new URL(path, apiBaseUrl).toString(), method, body: formData, credentials: true, signal, onProgress, timeoutMs, createRequest });
    return { data: parsedJson(await response.text(), response.ok), request: { getResponseHeader: name => response.headers.get(name) }, status: response.status };
  }

  async function upload(path, formData, requestOptions = {}) {
    const startedIdentityKey = currentIdentityKey();

    async function execute(retriedAfterSessionRecovery = false) {
      const response = await uploadOnce(path, formData, requestOptions);
      const requestId = response.request.getResponseHeader?.("X-Request-Id") || "";
      const error = requestError(response.status, response.data, requestId, "附件上传失败");
      const authenticationFailure = response.status === 401 || (
        response.status === 403
        && (authFailureCodes.has(error.code) || String(error.message).includes("登录已失效"))
      );

      if (authenticationFailure) {
        if (retriedAfterSessionRecovery) throw error;
        let current;
        try {
          current = await revalidateCurrentSession();
        } catch (validationError) {
          if ([401, 403].includes(Number(validationError?.status || 0))) {
            redirectToLogin(error.message);
          }
          throw validationError;
        }
        const nextIdentityKey = identityKey(current);
        if (startedIdentityKey && nextIdentityKey && startedIdentityKey !== nextIdentityKey) {
          const changed = new Error("登录身份已切换，请重新选择附件");
          changed.code = "AUTH_SESSION_CHANGED";
          throw changed;
        }
        if (requestOptions.signal?.aborted) throw cancelledError();
        return execute(true);
      }

      if (response.status === 403 || response.status < 200 || response.status >= 300) throw error;
      sessionStore.applyAuthTokenRefreshFromResponse({
        headers: { get: (name) => response.request.getResponseHeader?.(name) || "" },
      });
      if (startedIdentityKey && currentIdentityKey() !== startedIdentityKey) throw cancelledError();
      requestOptions.signal?.throwIfAborted();
      return response.data;
    }

    return execute();
  }

  return { upload };
}
