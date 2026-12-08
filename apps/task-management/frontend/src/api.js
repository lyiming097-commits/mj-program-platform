import { createPlatformApiClient } from "@platform-ui";
import { API_BASE_URL } from "@/config";
import * as sessionStore from "@/session";

import { defaultTaskAdministratorContext, stampTaskAdministratorResponse } from "@/taskAdministratorMode";

const client = createPlatformApiClient({ apiBaseUrl: API_BASE_URL, sessionStore });
// Keep authentication, refresh and timeout handling in the shared client. The
// workflow header belongs only to this app, and only to task API requests.
export function createTaskApiTransport(context = defaultTaskAdministratorContext) {
  async function apiFetchRaw(path, options = {}, params = null, requestOptions = {}) {
    const taskRequest = new URL(path, API_BASE_URL).pathname.startsWith("/api/task-management/");
    const generation = context.generation();
    const headers = new Headers(options.headers || {});
    headers.delete("X-Task-Administrator-Mode");
    if (taskRequest && context.enabled.value) headers.set("X-Task-Administrator-Mode", "1");
    const response = await client.apiFetchRaw(path, { ...options, headers }, params, requestOptions);
    if (taskRequest && generation !== context.generation()) {
      throw new DOMException("操作身份已切换，请重新读取任务", "AbortError");
    }
    return response;
  }
  async function request(path, options, params, requestOptions = {}) {
    const generation = context.generation();
    const response = await apiFetchRaw(path, options, params, requestOptions);
    let data;
    try { data = await response.json(); } catch { data = {}; }
    if (requestOptions.signal?.aborted || generation !== context.generation()) {
      throw new DOMException("请求已失效", "AbortError");
    }
    return stampTaskAdministratorResponse(data, context, generation);
  }
  const jsonOptions = (method, body) => ({ method, headers: { "Content-Type": "application/json" },
    body: body === null ? null : JSON.stringify(body) });
  const apiGet = (path, params = null, options = {}) => request(path, {}, params, options);
  const apiPost = (path, body = null, options = {}) => request(path, jsonOptions("POST", body), null, options);
  const apiPatch = (path, body = null, options = {}) => request(path, jsonOptions("PATCH", body), null, options);
  const apiPut = (path, body = null, options = {}) => request(path, jsonOptions("PUT", body), null, options);
  const apiUpload = (path, body, options = {}) => request(path, { method: "POST", body }, null,
    { timeoutMs: 60000, ...options });
  const apiDelete = (path, { body = null, ...options } = {}) => request(path,
    body === null ? { method: "DELETE" } : jsonOptions("DELETE", body), null, options);
  return { apiFetchRaw, apiGet, apiPost, apiPatch, apiPut, apiUpload, apiDelete };
}
export const { apiFetchRaw, apiGet, apiPost, apiPatch, apiPut, apiUpload, apiDelete } = createTaskApiTransport();
