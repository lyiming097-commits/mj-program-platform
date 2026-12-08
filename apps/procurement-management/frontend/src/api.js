import { createPlatformApiClient } from "@platform-ui";
import { API_BASE_URL } from "@/config";
import * as sessionStore from "@/session";
import { invalidatePendingItems } from './domain/pending-items.js';

const client = createPlatformApiClient({ apiBaseUrl: API_BASE_URL, sessionStore });
export const { apiFetchRaw, apiGet } = client;
const write = method => async (path, ...args) => {
  const result = await client[method](path, ...args);
  if (/\/api\/procurement-management\/(tasks|demands|purchases|reminders|settlement)(\/|$)/.test(path)) invalidatePendingItems();
  return result;
};
export const apiPost=write('apiPost'), apiPatch=write('apiPatch'), apiPut=write('apiPut'), apiUpload=write('apiUpload'), apiDelete=write('apiDelete');
