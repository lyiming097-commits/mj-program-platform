import { loginSessionIdentityKey } from '@platform-ui';
import { apiDelete, apiFetchRaw, apiGet, apiPatch, apiPost, apiUploadWithProgress } from '@/api';
import { loadLoginSession } from '@/session';
import { BASE } from '../school/api.js';
import { readBuildEvents } from './build-events.js';

const read = (path, signal) => apiGet(BASE + path, null, { signal, cache: 'no-store' });
function write(path, body, signal, method = 'POST') {
  const url = BASE + path;
  if (method === 'DELETE') return apiDelete(url, null, { signal });
  if (method === 'PATCH') return apiPatch(url, body, { signal });
  if (body instanceof FormData) return apiUploadWithProgress(url, body, { signal, attachmentTask: false });
  return apiPost(url, body, { signal });
}

function submitRun(id, action, data, files, signal) {
  let body = data;
  if (files.length) {
    body = new FormData();
    body.set('payload', JSON.stringify(data));
    for (const file of files) body.append('files', file, file.name);
  }
  return write(`build-sessions/${id}/${action}/`, body, signal);
}

export const buildApi = {
  workspace: (project, version, signal) => read(`projects/${project}/build-sessions/${version ? '?version_id=' + encodeURIComponent(version) : ''}`, signal),
  create: (project, data, signal) => write(`projects/${project}/build-sessions/`, data, signal),
  session: (id, signal) => read(`build-sessions/${id}/`, signal),
  rename: (id, data, signal) => write(`build-sessions/${id}/`, data, signal, 'PATCH'),
  remove: (id, signal) => write(`build-sessions/${id}/`, undefined, signal, 'DELETE'),
  send: (id, data, files, signal) => submitRun(id, 'runs', data, files, signal),
  discuss: (id, data, files, signal) => submitRun(id, 'discussions', data, files, signal),
  confirm: (id, data, signal) => write(`build-runs/${id}/confirm/`, data, signal),
  answer: (id, data, signal) => write(`build-runs/${id}/answers/`, data, signal),
  steer: (id, data, signal) => write(`build-runs/${id}/steer/`, data, signal),
  run: (id, signal) => read(`build-runs/${id}/`, signal),
  async stream(id, signal, receive) {
    const identity = loginSessionIdentityKey(loadLoginSession());
    const response = await apiFetchRaw(BASE + `build-runs/${id}/stream/`, {
      headers: { Accept: 'text/event-stream' }, cache: 'no-store',
    }, null, { signal });
    return readBuildEvents(response, signal, (type, data) => {
      if (identity !== loginSessionIdentityKey(loadLoginSession())) {
        throw Object.assign(new Error('登录身份已切换。'), { status: 401 });
      }
      return receive(type, data);
    });
  },
  stop: (id, signal) => write(`build-runs/${id}/cancel/`, {}, signal),
  retry: (id, data, signal) => write(`build-runs/${id}/retry/`, data, signal),
  retrySave: (id, signal) => write(`build-deliveries/${id}/`, {}, signal),
  delivery: (id, signal) => read(`build-deliveries/${id}/`, signal),
};
