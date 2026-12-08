import { createPlatformApiClient } from "@platform-ui";
import { API_BASE_URL } from "@/config";
import { trackPageWrite } from "@/composables/useUnsavedChangesGuard";
import * as sessionStore from "@/session";

const client = createPlatformApiClient({ apiBaseUrl: API_BASE_URL, sessionStore });

export const { apiFetchRaw, apiGet } = client;
export const apiPost = (...args) => trackPageWrite(() => client.apiPost(...args));
export const apiPatch = (...args) => trackPageWrite(() => client.apiPatch(...args));
export const apiPut = (...args) => trackPageWrite(() => client.apiPut(...args));
export const apiUpload = (...args) => trackPageWrite(() => client.apiUpload(...args));
export const apiDelete = (...args) => trackPageWrite(() => client.apiDelete(...args));
