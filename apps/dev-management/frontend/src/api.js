import { AUTH_FAILURE_CODES, createPlatformApiClient, loginSessionIdentityKey } from "@platform-ui";
import { API_BASE_URL } from "@/config";
import * as sessionStore from "@/session";
import { createProgressUploadClient } from "@/api/progress-upload";

export const { apiFetchRaw, apiGet, apiPost, apiPatch, apiPut, apiUpload, apiDelete } =
  createPlatformApiClient({ apiBaseUrl: API_BASE_URL, sessionStore });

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

export const apiUploadWithProgress = progressUploadClient.upload;
