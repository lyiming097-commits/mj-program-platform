import { apiFetchRaw, apiGet, apiPost, apiUpload } from '../api.js';
import { createRemindersGateway } from '../data/reminders-gateway.js';
export { useReminderResource } from './useReminderResource.js';

export const remindersGateway = createRemindersGateway({get:apiGet,post:apiPost,upload:apiUpload,raw:apiFetchRaw});

