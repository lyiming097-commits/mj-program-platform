function parsedJson(value) {
  try {
    return JSON.parse(value || "{}");
  } catch {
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

  function uploadOnce(path, formData, { timeoutMs, onProgress, signal }) {
    return new Promise((resolve, reject) => {
      if (signal?.aborted) {
        reject(cancelledError());
        return;
      }

      const request = createRequest();
      let settled = false;
      const cleanup = () => signal?.removeEventListener?.("abort", abortRequest);
      const finish = (callback, value) => {
        if (settled) return;
        settled = true;
        cleanup();
        callback(value);
      };
      const abortRequest = () => request.abort();

      request.open("POST", new URL(path, apiBaseUrl).toString(), true);
      request.withCredentials = true;
      request.timeout = Number(timeoutMs || 0);
      request.upload.onprogress = (event) => {
        const total = event.lengthComputable ? Number(event.total || 0) : Number(formData?.get?.("file")?.size || 0);
        const loaded = Number(event.loaded || 0);
        try {
          onProgress?.({ loaded, total, phase: loaded >= total && total > 0 ? "processing" : "uploading" });
        } catch {
          // Progress rendering must never interrupt the request.
        }
      };
      request.upload.onload = () => {
        const total = Number(formData?.get?.("file")?.size || 0);
        try {
          onProgress?.({ loaded: total, total, phase: "processing" });
        } catch {
          // Progress rendering must never interrupt the request.
        }
      };
      request.onload = () => finish(resolve, {
        data: parsedJson(request.responseText),
        request,
        status: Number(request.status || 0),
      });
      request.onerror = () => finish(reject, new Error("网络连接异常，附件上传失败"));
      request.ontimeout = () => finish(reject, new Error("上传超时，请稍后重试"));
      request.onabort = () => finish(reject, cancelledError());
      signal?.addEventListener?.("abort", abortRequest, { once: true });
      request.send(formData);
    });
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
      return response.data;
    }

    return execute();
  }

  return { upload };
}
