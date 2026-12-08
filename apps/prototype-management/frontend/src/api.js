import { AUTH_FAILURE_CODES, createPlatformApiClient, loginSessionIdentityKey } from "@platform-ui";
import { API_BASE_URL } from "@/config";
import * as sessionStore from "@/session";
import { createProgressUploadClient } from "@/api/progress-upload";
import { trackUpload, attachmentTasks } from "@/ui/attachment-tasks.js";
import { withPageUpdateNotice } from "@/page-update";
import { previewBlobCache } from './preview-blob-cache.js';
import { apiErrorMessage } from './ui/api-errors.js';

const client = createPlatformApiClient({ apiBaseUrl: API_BASE_URL, sessionStore });
const withBusinessErrors = method => async (...args) => {
  try { return await method(...args); }
  catch (error) {
    if (error.data) error.message = apiErrorMessage(error.data, error.message);
    throw error;
  }
};
let businessIdentity = "";
let identityChanged = false;
export function bindBusinessIdentity(session) {
  businessIdentity = loginSessionIdentityKey(session);
  identityChanged = false;
}
export function blockBusinessWrites() { identityChanged = true; previewBlobCache.clear(); attachmentTasks.clear(); }
function assertBusinessIdentity() {
  if (identityChanged || (businessIdentity && businessIdentity !== loginSessionIdentityKey(sessionStore.loadLoginSession()))) {
    throw new Error("登录身份已变化，草稿已保留，请刷新并确认身份后再提交。");
  }
}
const protectWrite = method => withPageUpdateNotice(async (...args) => {
  assertBusinessIdentity();
  const result = await withBusinessErrors(method)(...args);
  if (/\/(?:permissions|projects|schools|accounts)(?:\/|$)/.test(String(args[0]))) previewBlobCache.clear();
  return result;
});
export const apiGet = withPageUpdateNotice(withBusinessErrors(client.apiGet));
export const apiPost = protectWrite(client.apiPost);
export const apiPatch = protectWrite(client.apiPatch);
export const apiPut = protectWrite(client.apiPut);
export const apiUpload = protectWrite(client.apiUpload);
export const apiDelete = protectWrite(client.apiDelete);
export function apiFetchRaw(path, options = {}, ...rest) {
  if (!["GET", "HEAD", "OPTIONS"].includes(String(options.method || "GET").toUpperCase())) assertBusinessIdentity();
  return withPageUpdateNotice(client.apiFetchRaw)(path, options, ...rest);
}

const progressUploadClient = createProgressUploadClient({
  apiBaseUrl: API_BASE_URL,
  sessionStore,
  identityKey: loginSessionIdentityKey,
  authFailureCodes: AUTH_FAILURE_CODES,
  redirectToLogin: (message) => {
    sessionStore.clearLoginSession();
    const params = new URLSearchParams();
    if (message) params.set("error", message);
    window.location.assign(params.toString() ? `/auth/?${params.toString()}` : "/auth/");
  },
});

export const apiUploadWithProgress = protectWrite((path, form, options = {}) => trackUpload(transfer => progressUploadClient.upload(path, form, transfer), form, options));
