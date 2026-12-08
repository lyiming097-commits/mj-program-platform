import { API } from './server/common.js';

/** Reminders are loaded on demand, independently of the procurement bootstrap. */
export function createRemindersGateway(api) {
  const path = `${API}/reminders`;
  return {
    list: params => api.get(path, params),
    summary: params => api.get(`${path}/summary`, params).then(result => result.item),
    options: target => api.get(`${path}/options`, target).then(result => result.item),
    detail: id => api.get(`${path}/${id}`).then(result => result.item),
    purchase: id => api.get(`${API}/purchases/${id}`).then(result => result.item),
    audit: id => api.get(`${API}/audit`, {objectType:'reminder',objectId:id,pageSize:100}),
    export: params => api.raw(`${path}/export`, {}, params),
    download: id => api.raw(`${API}/attachments/${id}`),
    async create(draft, ledgerId) {
      const payload = {
        ledgerId, operationId:draft.operationId,
        ...(draft.taskId ? {taskId:draft.taskId} : {purchaseOrderId:draft.purchaseOrderId}),
        nodeKey:draft.nodeKey, recipientUserId:draft.recipientUserId,
        content:draft.content || '', dueDate:draft.dueDate || null,
      };
      if (!draft.files?.length) return (await api.post(path, payload)).item;
      const body = new FormData();
      body.append('payload', JSON.stringify(payload));
      for (const entry of draft.files) {
        if (!(entry.file instanceof Blob)) throw new Error('附件已失效，请重新选择文件。');
        body.append('files', entry.file, entry.name);
      }
      return (await api.upload(path, body)).item;
    },
    complete: (draft, ledgerId) => api.post(`${path}/${draft.reminder.id}/complete`, {
      ledgerId, operationId:draft.operationId, expectedVersion:draft.expectedVersion, note:draft.note || '',
    }).then(result => result.item),
  };
}

export const REMINDER_METRIC_ROUTES = Object.freeze({
  open: Object.freeze({ scope: 'mine', status: 'open' }),
  received: Object.freeze({ scope: 'received', status: 'open' }),
  sent: Object.freeze({ scope: 'sent', status: 'open' }),
  done: Object.freeze({ scope: 'mine', status: 'done' }),
});

export function reminderMetricRoute(id) {
  const route = REMINDER_METRIC_ROUTES[id];
  return route ? { ...route } : null;
}

export function reminderClearFilterPatch() {
  return { status:null, node:null, person:null, q:null, taskId:null, purchaseOrderId:null, page:1, record:null };
}

export function reminderTarget(record) {
  return record.targetType === 'task' ? {taskId:record.targetId} : {purchaseOrderId:record.targetId};
}

export function reminderFilters(search) {
  const params = new URLSearchParams(search);
  const choice = (key, values, fallback) => values.includes(params.get(key)) ? params.get(key) : fallback;
  const positive = value => /^\d+$/.test(value || '') && Number(value) > 0 ? Number(value) : 1;
  return {
    scope:choice('scope',['received','sent','mine','all'],'mine'),
    status:choice('status',['open','done','all'],'open'),
    node:params.get('node') || 'all', person:params.get('person') || '', q:params.get('q') || '',
    page:positive(params.get('page')), pageSize:20,
    ...(params.get('taskId') ? {taskId:params.get('taskId')} : {}),
    ...(params.get('purchaseOrderId') ? {purchaseOrderId:params.get('purchaseOrderId')} : {}),
  };
}

export async function saveReminderFile(response, filename) {
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url; anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
