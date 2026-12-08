import { createPlatformApiClient } from "@platform-ui";
import { API_BASE_URL } from "@/config";
import * as sessionStore from "@/session";

export const EMBED_AUTH_REQUIRED_EVENT = 'production-scheduling:embedded-auth-required';
const embeddedStore = {
  ...sessionStore,
  async validateLoginSession(...args) {
    try { return await sessionStore.validateLoginSession(...args); }
    catch (reason) {
      if (window.parent !== window && new URLSearchParams(location.search).get('embed') === 'procurement'
        && [401, 403].includes(reason?.status)) {
        // The host owns login navigation. Avoid the shared client's iframe redirect.
        window.dispatchEvent(new Event(EMBED_AUTH_REQUIRED_EVENT));
        throw Object.assign(new Error(reason.message), { code: 'EMBED_AUTH_REQUIRED' });
      }
      throw reason;
    }
  },
};
export const { apiFetchRaw, apiGet, apiPost, apiPatch, apiPut, apiUpload, apiDelete } =
  createPlatformApiClient({ apiBaseUrl: API_BASE_URL, sessionStore: embeddedStore });
